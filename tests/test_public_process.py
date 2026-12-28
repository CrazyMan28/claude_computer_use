"""Grok's whole path over real sockets: internet side in its own process, core here."""

import base64
import hashlib
import json
import re
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import uvicorn

from claude_computer_use import config as cfg
from claude_computer_use.hub import access
from claude_computer_use.security import core as coremod
from claude_computer_use.security import policy
from fakephone import Phone
from policyhelp import edit
from test_remote import Tail


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(fn, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if v := fn():
                return v
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise AssertionError("timed out")


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    from claude_computer_use import server

    edit("hub", enabled=True)
    edit("agent_set", "claude", kind="claude", enabled=True)
    edit("pair_set", caller="grok", target="claude", mode="ask")
    remote, tail = access.get_remote(), Tail()
    remote.isolated, remote._tailscale, remote._spawn, remote._settle = lambda: True, tail.run, tail.spawn, 0
    remote._later = lambda fn: fn()
    core_port = free_port()
    core = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=core_port, lifespan="off",
                                         log_level="warning"))
    threading.Thread(target=core.run, daemon=True).start()
    phone = Phone()
    phone.pair(coremod.get_core().registry)
    yield remote, core_port, phone
    remote.close()
    core.should_exit = True
    policy._cache = None


def browser(port):
    return httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"Host": "pc.tail.ts.net"}, timeout=10)


@pytest.fixture
def world(hub, tmp_path):
    (remote, core_port, phone), public_port = hub, free_port()
    proc = subprocess.Popen([sys.executable, "-m", "claude_computer_use.hub.public_main"], stdin=subprocess.PIPE,
                            text=True)
    proc.stdin.write(json.dumps({"port": core_port, "token": cfg.role_token("hub"), "listen": public_port,
                                 "data": str(tmp_path / "public")}) + "\n")
    proc.stdin.flush()
    web = browser(public_port)
    until(lambda: web.get("/authorize").status_code == 503)  # up, and closed
    yield web, remote, phone, proc
    remote.close()
    proc.stdin.close()
    assert proc.wait(10) is not None  # it ends with its parent


def test_without_a_separate_user_ccu_runs_it_itself_and_only_while_grok_is_let_in(hub):
    (remote, core_port, phone), port = hub, free_port()
    edit("reduced_protection", on=True)
    remote.isolated, remote.server = lambda: False, access.PublicServer(core_port, port)
    web = browser(port)
    with pytest.raises(httpx.TransportError):
        web.get("/authorize")
    phone.approve(coremod.get_core(), remote.turn_on("desktop", 60)["id"])
    assert remote.state()["on"], remote.state()
    assert web.get("/.well-known/oauth-authorization-server").json()["issuer"] == "https://pc.tail.ts.net"
    remote.tick()
    assert remote.on
    remote.turn_off("desktop")
    with pytest.raises(httpx.TransportError):
        browser(port).get("/authorize")


def test_a_port_that_somebody_else_has_is_said_and_nothing_starts():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        server = access.PublicServer(1, s.getsockname()[1])
        with pytest.raises(coremod.CoreError, match="is in use"):
            server.start()
    assert not server.alive()


def test_grok_signs_in_calls_the_hub_and_is_cut_off(world):
    web, remote, phone, _ = world
    core = coremod.get_core()
    until(lambda: remote._seen)
    phone.approve(core, remote.turn_on("desktop", 60)["id"])
    assert remote.state()["on"], remote.state()
    meta = until(lambda: (r := web.get("/.well-known/oauth-authorization-server")).status_code == 200 and r.json())
    assert meta["issuer"] == "https://pc.tail.ts.net"

    cb = "https://grok.example/cb"
    cid = web.post("/register", json={"client_name": "Grok", "redirect_uris": [cb]}).json()["client_id"]
    verifier = "v" * 50
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    page = web.get("/authorize", params={"response_type": "code", "client_id": cid, "redirect_uri": cb, "state": "s",
                                         "code_challenge": challenge, "code_challenge_method": "S256"})
    code = re.search(r'id="code">([^<]+)<', page.text).group(1)
    cookie = {"Cookie": page.headers["set-cookie"].split(";")[0]}
    assert web.get("/authorize/wait", headers=cookie).status_code == 200  # still waiting
    phone.approve(core, remote.lookup(code)["request"])
    back = web.get("/authorize/wait", headers=cookie)
    got = parse_qs(urlparse(back.headers["location"]).query)["code"][0]
    tokens = web.post("/token", data={"grant_type": "authorization_code", "code": got, "client_id": cid,
                                      "redirect_uri": cb, "code_verifier": verifier}).json()

    def rpc(method, **params):
        return web.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, headers={
            "Authorization": f"Bearer {tokens['access_token']}", "Accept": "application/json, text/event-stream"})

    names = {t["name"] for t in rpc("tools/list").json()["result"]["tools"]}
    assert remote.signed_in(remote.grant) and remote.config()["pairing_until"] == 0
    assert "agent_start" in names and not any(n.startswith(("desktop", "browser", "mouse")) for n in names)
    r = rpc("tools/call", name="agent_profiles", arguments={}).json()["result"]
    assert json.loads(r["content"][0]["text"])["agents"][0]["asks_owner"] is True
    r = rpc("tools/call", name="browser_eval", arguments={"code": "1"}).json()["result"]
    assert r["isError"]

    remote.turn_off("phone")
    until(lambda: rpc("tools/list").status_code == 503, 5)


def test_core_going_away_closes_the_public_side(world):
    web, remote, phone, _ = world
    until(lambda: remote._seen)
    phone.approve(coremod.get_core(), remote.turn_on("desktop", 60)["id"])
    until(lambda: web.get("/.well-known/oauth-authorization-server").status_code == 200)
    remote.config = lambda: 1 / 0  # core answers nothing useful any more
    until(lambda: web.get("/.well-known/oauth-authorization-server").status_code == 503, 20)

"""Forge as an agent, against a stand-in that speaks its device API."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from claude_computer_use import cli
from claude_computer_use.hub import forge
from claude_computer_use.hub.broker import Broker, HubError
from claude_computer_use.security import core as coremod
from claude_computer_use.security import devices, policy
from fakephone import Phone
from policyhelp import edit


class FakeForge:
    def __init__(self):
        self.calls, self.messages, self.running, self.approvals = [], [], False, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                status, out = outer.answer(self.path, body, self.headers.get("Authorization"))
                self.send_response(status)
                self.end_headers()
                self.wfile.write(json.dumps(out).encode())

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def answer(self, path, body, auth):
        if path == "/pair":
            return (200, {"token": "t" * 43, "deviceId": "d"}) if body["code"] == "good" else (403, {"error": "Invalid pairing code."})
        if auth != "Bearer " + "t" * 43:
            return 401, {"error": "not paired"}
        m, a = body["method"], body.get("args", [])
        self.calls.append((m, a))
        if m == "sessions:create":
            if a[0]["projectDir"] == "C:\\never":
                return 200, {"ok": False, "error": "That folder has not been used on the PC yet."}
            r = {"id": "s1"}
        elif m == "agent:send":
            self.messages.append({"role": "user", "content": a[1]})
            self.running, r = True, None
        elif m == "agent:running":
            r = self.running
        elif m == "sessions:get":
            r = {"id": "s1", "messages": self.messages}
        elif m == "agent:pendingApprovals":
            r = self.approvals
        elif m == "agent:approval":
            self.approvals, r = [], None
        elif m == "agent:stop":
            self.running, r = False, None
        else:
            return 403, {"error": "Not available"}
        return 200, {"ok": True, "result": r}

    def finish(self, text):
        self.messages.append({"role": "assistant", "content": [{"type": "tool_use", "name": "bash", "input": {}},
                                                              {"type": "text", "text": text}]})
        self.running = False


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    policy._cache = None
    monkeypatch.setattr(forge, "allowed_host", lambda h: h == "127.0.0.1")
    f = FakeForge()
    core = coremod.Core(devices.DeviceRegistry(tmp_path / "devices.json"), "pc-1")
    phone = Phone()
    phone.pair(core.registry)
    b = Broker(core, lambda p: b"")
    b.bridges["forge"] = forge.Bridge(b, every=0.02)
    forge.pair(f"forge://pair?h=127.0.0.1&p={f.port}&c=good")
    edit("agent_set", "forge", kind="forge", enabled=True)
    edit("project_set", "app", path=str(tmp_path / "app"), tests=[], enabled=True)
    edit("project_set", "never", path="C:\\never", tests=[], enabled=True)
    edit("pair_set", caller="claude-code", target="forge", mode="allow")
    edit("pair_set", caller="grok", target="forge", mode="ask")
    edit("reduced_protection", on=True)
    edit("hub", enabled=True)
    b.forge, b.phone = f, phone
    yield b
    b.stop_all()
    f.http.shutdown()
    policy._cache = None


def until(fn, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if v := fn():
            return v
        time.sleep(0.01)
    raise AssertionError("timed out")


def status(b, r):
    return b.status("claude-code", r["run"])["status"]


def test_start_read_text_and_stop(rig):
    r = rig.start("claude-code", "forge", "app", "fix it", "k1")
    until(lambda: ("agent:send", ["s1", "fix it"]) in rig.forge.calls)
    until(lambda: status(rig, r) == "working")
    rig.poll([])
    rig.poll([])  # the runner never had this run, and that is fine
    assert status(rig, r) == "working"
    rig.forge.finish("Fixed.")
    until(lambda: status(rig, r) == "waiting")
    texts = [i["text"] for i in rig.output("claude-code", r["run"])["items"]]
    assert "Fixed." in texts and "fix it" not in texts and any("bash" in t for t in texts)
    rig.send("claude-code", r["run"], "now test", "k2")
    until(lambda: rig.forge.running)
    rig.stop("claude-code", r["run"])
    until(lambda: ("agent:stop", ["s1"]) in rig.forge.calls)


def test_forge_approvals_go_to_the_phone(rig):
    r = rig.start("claude-code", "forge", "app", "go", "k1")
    until(lambda: status(rig, r) == "working")
    rig.forge.approvals = [{"requestId": "a1", "sessionId": "s1", "tool": "bash", "summary": "npm publish", "input": {}},
                           {"requestId": "zz", "sessionId": "other", "tool": "bash", "summary": "not ours", "input": {}}]
    w = until(lambda: rig.core.waiting())
    assert len(w) == 1 and b"npm publish" in rig.core.raw(w[0]["id"])
    rig.phone.approve(rig.core, w[0]["id"])
    until(lambda: ("agent:approval", ["a1", "approve"]) in rig.forge.calls)


def test_the_owner_is_told_it_works_on_the_real_folder(rig):
    rig.start("grok", "forge", "app", "go", "k1")
    raw = json.loads(rig.core.raw(rig.core.waiting()[0]["id"]))
    assert "real folder" in raw["limits"]["may"] and "own copy" not in raw["limits"]["may"]


def test_errors_reach_the_caller(rig):
    r = rig.start("claude-code", "forge", "never", "go", "k1")
    until(lambda: status(rig, r) == "failed")
    assert "not been used" in rig.status("claude-code", r["run"])["why"]
    rig.forge.http.shutdown()
    rig.forge.http.server_close()
    r = rig.start("claude-code", "forge", "app", "go", "k2")
    until(lambda: status(rig, r) == "failed")
    assert "Forge" in rig.status("claude-code", r["run"])["why"]


def test_nothing_is_sent_once_a_run_was_stopped(rig, monkeypatch):
    real, held = forge._rpc, threading.Event()

    def slow(method, *a):
        out = real(method, *a)
        if method == "sessions:create":
            held.wait(5)
        return out

    monkeypatch.setattr(forge, "_rpc", slow)
    r = rig.start("claude-code", "forge", "app", "delete things", "k1")
    until(lambda: rig.forge.calls)
    rig.stop("claude-code", r["run"])
    held.set()
    until(lambda: ("agent:stop", ["s1"]) in rig.forge.calls)
    time.sleep(0.1)
    assert "agent:send" not in [m for m, _ in rig.forge.calls]


def test_a_stop_does_not_wait_for_a_slow_answer(rig, monkeypatch):
    real, held, slow = forge._rpc, threading.Event(), threading.Event()

    def rpc(method, *a):
        if method == "sessions:get" and not held.is_set():
            slow.set()
            held.wait(5)
        return real(method, *a)

    monkeypatch.setattr(forge, "_rpc", rpc)
    r = rig.start("claude-code", "forge", "app", "go", "k1")
    until(slow.is_set)
    rig.stop("claude-code", r["run"])
    until(lambda: ("agent:stop", ["s1"]) in rig.forge.calls, 2)
    assert not held.is_set()
    held.set()


def test_a_stop_that_forge_never_confirmed_is_not_called_stopped(rig, monkeypatch):
    real, tries = forge._rpc, []

    def rpc(method, *a):
        if method == "agent:stop":
            tries.append(1)
            raise HubError(forge.DOWN)
        return real(method, *a)

    monkeypatch.setattr(forge, "_rpc", rpc)
    r = rig.start("claude-code", "forge", "app", "go", "k1")
    until(lambda: rig.forge.running and status(rig, r) == "working")
    rig.stop("claude-code", r["run"])
    until(lambda: status(rig, r) == "failed")
    assert "may still be running" in rig.status("claude-code", r["run"])["why"] and len(tries) >= 3


def test_pairing(rig, monkeypatch, capsys):
    port = rig.forge.port
    for bad in ("https://x", "forge://pair?h=127.0.0.1", f"forge://pair?h=8.8.8.8&p={port}&c=good",
                f"forge://pair?h=127.0.0.1&p={port}&c=wrong"):
        with pytest.raises(HubError):
            forge.pair(bad)
    assert forge.paired()
    assert cli.main(["pair-forge", f"forge://pair?h=127.0.0.1&p={port}&c=good"]) == 0
    assert "t" * 43 not in capsys.readouterr().out


def test_only_plain_tailscale_addresses_get_the_token():
    for ok in ("100.100.1.2", "fd7a:115c:a1e0::1"):
        assert forge.allowed_host(ok)
    for bad in ("127.0.0.1", "8.8.8.8", "fd7a:115c:a1e0::1%@evil.example", "fd7a:115c:a1e0::1%eth0", "100.100.1.2@evil", ""):
        assert not forge.allowed_host(bad)


def test_ipv6_addresses_are_written_the_way_links_need_them(monkeypatch):
    seen = []

    class Opener:
        def open(self, req, timeout):
            seen.append(req.full_url)
            raise OSError

    monkeypatch.setattr(forge.urllib.request, "build_opener", lambda *a: Opener())
    with pytest.raises(HubError):
        forge._post("fd7a:115c:a1e0::1", 80, "/pair", {})
    assert seen == ["http://[fd7a:115c:a1e0::1]:80/pair"]

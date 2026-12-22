"""The only code the internet can reach. Every test is something a stranger might try."""

import asyncio
import base64
import hashlib
import json
import re
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from claude_computer_use.hub import public

URL = "https://pc.tail.ts.net"
CB = "https://grok.example/callback"
VERIFIER = "v" * 50
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b"=").decode()
MCP = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


class CoreLink:
    """Core as the public process sees it."""

    def __init__(self):
        self.now = 1_800_000_000.0
        self.open_until = self.now + 3600
        self.pairing_until = self.now + 600
        self.signins, self.calls, self.alarms, self.up = {}, [], [], True

    def config(self):
        if not self.up:
            raise ConnectionError
        return {"url": URL, "open_until": self.open_until, "pairing_until": self.pairing_until}

    def signin(self, code, client, callback):
        self.signins[code] = {"client": client, "callback": callback, "status": "waiting"}
        return code

    def signin_status(self, sid):
        return self.signins[sid]["status"]

    def tools(self, grant):
        return [{"name": "agent_list", "description": "d", "inputSchema": {"type": "object", "properties": {}}}]

    def call(self, grant, tool, args):
        self.calls.append((grant, tool, args))
        if tool == "bad":
            raise public.Refused("not allowed")
        return {"content": [{"type": "text", "text": "ok"}]}

    def alarm(self, what):
        self.alarms.append(what)
        self.open_until = 0


@pytest.fixture
def link():
    return CoreLink()


@pytest.fixture
def web(link, tmp_path):
    app = public.build_app(link, tmp_path / "grants.json", clock=lambda: link.now)
    with TestClient(app, base_url=URL, follow_redirects=False) as c:
        c.path = tmp_path / "grants.json"
        yield c


def register(web, uri=CB, **kw):
    return web.post("/register", json={"redirect_uris": [uri], "client_name": "Grok", **kw})


def authorize(web, cid, **kw):
    q = {"response_type": "code", "client_id": cid, "redirect_uri": CB, "code_challenge": CHALLENGE,
         "code_challenge_method": "S256", "state": "st", "resource": URL + "/mcp", **kw}
    return web.get("/authorize", params={k: v for k, v in q.items() if v is not None})


def shown_code(r):
    return re.search(r'id="code">([^<]+)<', r.text)[1]


def get_code(web, link, cid):
    r = authorize(web, cid)
    assert r.status_code == 200, r.text
    link.signins[shown_code(r).replace("-", "")]["status"] = "approved"
    r = web.get("/authorize/wait")
    assert r.status_code == 302, r.text
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert r.headers["location"].startswith(CB + "?") and q["state"] == ["st"]
    return q["code"][0]


def exchange(web, cid, code, **kw):
    return web.post("/token", data={"grant_type": "authorization_code", "client_id": cid, "code": code,
                                    "redirect_uri": CB, "code_verifier": VERIFIER, **kw})


def refresh(web, cid, token):
    return web.post("/token", data={"grant_type": "refresh_token", "client_id": cid, "refresh_token": token})


@pytest.fixture
def signed_in(web, link):
    cid = register(web).json()["client_id"]
    tokens = exchange(web, cid, get_code(web, link, cid)).json()
    return cid, tokens


def rpc(web, token, method="tools/list", params=None, **headers):
    h = {**MCP, **({"Authorization": f"Bearer {token}"} if token else {}), **headers}
    return web.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


# ---- the normal path

def test_sign_in_then_call_a_tool(web, link, signed_in):
    _, t = signed_in
    assert t["token_type"].lower() == "bearer" and t["expires_in"] == 600
    init = rpc(web, t["access_token"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                    "clientInfo": {"name": "g", "version": "1"}})
    assert init.status_code == 200
    r = rpc(web, t["access_token"])
    assert [x["name"] for x in r.json()["result"]["tools"]] == ["agent_list"]
    r = rpc(web, t["access_token"], "tools/call", {"name": "agent_list", "arguments": {}})
    assert r.json()["result"]["content"][0]["text"] == "ok"
    r = rpc(web, t["access_token"], "tools/call", {"name": "bad", "arguments": {}})
    assert r.json()["result"]["isError"] is True


def test_metadata_says_public_client_pkce_only(web):
    m = web.get("/.well-known/oauth-authorization-server").json()
    assert m["issuer"] == URL and m["token_endpoint_auth_methods_supported"] == ["none"]
    assert m["code_challenge_methods_supported"] == ["S256"]
    for path in ("", "/mcp"):
        r = web.get("/.well-known/oauth-protected-resource" + path).json()
        assert r["resource"] == URL + "/mcp" and r["authorization_servers"] == [URL]
    r = rpc(web, None)
    assert r.status_code == 401
    assert f'resource_metadata="{URL}/.well-known/oauth-protected-resource/mcp"' in r.headers["www-authenticate"]


# ---- closed means closed

@pytest.mark.parametrize("how", ["deadline", "core_down", "never_opened"])
def test_nothing_answers_when_closed(web, link, signed_in, how):
    _, t = signed_in
    if how == "deadline":
        link.now += 3601
    elif how == "core_down":
        link.up = False
        link.now += 11
    else:
        link.open_until = 0
        link.now += 3
    for r in (rpc(web, t["access_token"]), web.get("/.well-known/oauth-authorization-server"),
              web.get("/authorize"), register(web)):
        assert r.status_code == 503


@pytest.mark.parametrize("path", ["/", "/health", "/v1/state", "/runner/v1/poll", "/hub/v1/call", "/docs",
                                  "/openapi.json", "/mcp/", "/mcp/x", "/ws/extension", "/.well-known/x"])
def test_every_other_path_is_404(web, path):
    assert web.get(path).status_code == 404 and web.post(path).status_code == 404


def test_wrong_host_and_browser_origins_are_refused(web, signed_in):
    _, t = signed_in
    assert rpc(web, t["access_token"], Host="evil.example").status_code == 421
    assert rpc(web, t["access_token"], Origin="https://evil.example").status_code == 403


# ---- registration

def test_registration_only_in_the_pairing_window(web, link):
    link.pairing_until = 0
    link.now += 3
    assert register(web).status_code == 403


@pytest.mark.parametrize("uri", ["http://grok.example/cb", "https://user@grok.example/cb", "https://grok.example/cb#x",
                                 "javascript:alert(1)", "https:///x", "https://localhost/cb", "https://10.0.0.1/cb",
                                 "https://grok.example/\r\nx", "x" * 3000, 5])
def test_unsafe_callbacks_are_refused(web, uri):
    assert register(web, uri).status_code == 400


def test_secret_clients_are_made_public(web):
    r = register(web, token_endpoint_auth_method="client_secret_post").json()
    assert r["token_endpoint_auth_method"] == "none" and "client_secret" not in r


def test_after_the_first_sign_in_only_that_callback_can_register(web, link, signed_in):
    assert register(web, "https://evil.example/cb").status_code == 400
    assert register(web).status_code == 201


def test_registrations_are_capped(web):
    codes = [register(web).status_code for _ in range(40)]
    assert codes[0] == 201 and codes[-1] == 429


# ---- authorize

@pytest.mark.parametrize("bad", [
    {"redirect_uri": "https://evil.example/cb"}, {"redirect_uri": CB + "/"}, {"client_id": "nope"},
    {"redirect_uri": None},
])
def test_bad_client_or_callback_never_redirects(web, bad):
    cid = register(web).json()["client_id"]
    r = authorize(web, bad.pop("client_id", cid), **bad)
    assert r.status_code == 400 and "location" not in r.headers


@pytest.mark.parametrize("bad", [
    {"code_challenge": None}, {"code_challenge_method": "plain"}, {"code_challenge_method": None},
    {"response_type": "token"}, {"resource": "https://other/mcp"}, {"code_challenge": "short"}, {"scope": "admin"},
])
def test_bad_requests_go_back_as_an_error(web, bad):
    cid = register(web).json()["client_id"]
    r = authorize(web, cid, **bad)
    assert r.status_code == 302 and "error=" in r.headers["location"] and "code=" not in r.headers["location"]


def test_page_is_static_and_escapes_what_the_client_claims(web):
    cid = register(web, client_name="<script>alert(1)</script>").json()["client_id"]
    r = authorize(web, cid)
    assert "<script" not in r.text
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    cookie = r.headers["set-cookie"]
    assert all(x in cookie.lower() for x in ("__host-", "httponly", "secure", "samesite=lax"))


def test_another_browser_cannot_collect_the_owners_approval(web, link):
    cid = register(web).json()["client_id"]
    r = authorize(web, cid)
    link.signins[shown_code(r).replace("-", "")]["status"] = "approved"
    web.cookies.clear()
    assert web.get("/authorize/wait").status_code == 400


def test_each_browser_sees_its_own_code(web):
    cid = register(web).json()["client_id"]
    codes = set()
    for _ in range(3):
        web.cookies.clear()
        codes.add(shown_code(authorize(web, cid)))
    assert len(codes) == 3


def test_denied_and_slow_sign_ins_end(web, link):
    cid = register(web).json()["client_id"]
    r = authorize(web, cid)
    assert web.get("/authorize/wait").status_code == 200
    link.signins[shown_code(r).replace("-", "")]["status"] = "denied"
    assert "error=access_denied" in web.get("/authorize/wait").headers["location"]
    authorize(web, cid)
    link.now += 301
    assert web.get("/authorize/wait").status_code == 400


# ---- tokens

@pytest.mark.parametrize("bad", [{"code_verifier": "w" * 50}, {"redirect_uri": "https://evil.example/cb"},
                                 {"client_id": "other"}, {"resource": "https://other/mcp"}, {"code": "x"}])
def test_code_needs_everything_to_match(web, link, bad):
    cid = register(web).json()["client_id"]
    code = get_code(web, link, cid)
    assert exchange(web, cid, bad.pop("code", code), **bad).status_code == 400


def test_a_code_works_once_and_reuse_ends_the_grant(web, link):
    cid = register(web).json()["client_id"]
    code = get_code(web, link, cid)
    t = exchange(web, cid, code).json()
    assert exchange(web, cid, code).status_code == 400
    assert rpc(web, t["access_token"]).status_code == 401


def test_access_tokens_last_ten_minutes(web, link, signed_in):
    _, t = signed_in
    link.now += 601
    assert rpc(web, t["access_token"]).status_code == 401


def test_refresh_rotates(web, link, signed_in):
    cid, t = signed_in
    n = refresh(web, cid, t["refresh_token"]).json()
    assert n["refresh_token"] != t["refresh_token"]
    assert rpc(web, n["access_token"]).status_code == 200
    assert refresh(web, "other", n["refresh_token"]).status_code == 400


def test_stolen_refresh_token_ends_the_grant_and_raises_the_alarm(web, link, signed_in):
    cid, t = signed_in
    n = refresh(web, cid, t["refresh_token"]).json()
    link.now += 60
    assert refresh(web, cid, t["refresh_token"]).status_code == 400
    assert link.alarms and not json.loads(web.path.read_text())["grants"]
    link.open_until, link.now = link.now + 3600, link.now + 3
    assert rpc(web, n["access_token"]).status_code == 401


def test_a_quick_network_retry_is_refused_but_is_not_an_alarm(web, link, signed_in):
    cid, t = signed_in
    n = refresh(web, cid, t["refresh_token"]).json()
    link.now += 5
    assert refresh(web, cid, t["refresh_token"]).status_code == 400
    assert not link.alarms and rpc(web, n["access_token"]).status_code == 200


def test_grants_end_after_thirty_days(web, link, signed_in):
    cid, t = signed_in
    link.now += 31 * 86400
    link.open_until = link.now + 60
    assert refresh(web, cid, t["refresh_token"]).status_code == 400


def test_disconnecting_grok_in_the_app_wipes_everything(web, link, signed_in):
    _, t = signed_in
    base = link.config
    link.config = lambda: {**base(), "epoch": 1}
    link.now += 3
    assert rpc(web, t["access_token"]).status_code == 401
    saved = json.loads(web.path.read_text())
    assert not saved["grants"] and not saved["callbacks"] and not saved["clients"]
    link.now += 3
    assert register(web, "https://other.example/cb").status_code == 201


def test_revoke(web, signed_in):
    cid, t = signed_in
    assert web.post("/revoke", data={"client_id": cid, "token": t["refresh_token"]}).status_code == 200
    assert rpc(web, t["access_token"]).status_code == 401


def test_only_hashes_are_stored_and_they_survive_a_restart(web, link, signed_in):
    _, t = signed_in
    text = web.path.read_text()
    assert t["access_token"] not in text and t["refresh_token"] not in text
    with TestClient(public.build_app(link, web.path, clock=lambda: link.now), base_url=URL) as again:
        assert rpc(again, t["access_token"]).status_code == 200


def test_token_in_the_url_is_not_accepted(web, signed_in):
    _, t = signed_in
    r = web.post(f"/mcp?access_token={t['access_token']}", headers=MCP, json={})
    assert r.status_code == 401


# ---- floods

def test_junk_does_not_use_up_groks_share_or_close_anything(web, link, signed_in):
    cid, t = signed_in
    junk = [rpc(web, "junk", **{"X-Forwarded-For": "6.6.6.6"}).status_code for _ in range(200)]
    assert 429 in junk
    for _ in range(100):
        web.post("/token", data={"grant_type": "refresh_token", "client_id": "junk", "refresh_token": "x"},
                 headers={"X-Forwarded-For": "6.6.6.6"})
    assert rpc(web, t["access_token"], **{"X-Forwarded-For": "7.7.7.7"}).status_code == 200
    assert refresh(web, cid, t["refresh_token"]).status_code == 200
    assert not link.alarms


def test_a_flood_from_many_addresses_still_leaves_grok_working(web, signed_in):
    cid, t = signed_in
    for i in range(400):
        web.post("/token", data={"client_id": "junk"}, headers={"X-Forwarded-For": f"6.6.{i % 250}.{i // 250}"})
    assert refresh(web, cid, t["refresh_token"]).status_code == 200


def test_big_bodies_and_odd_bodies(web, signed_in):
    _, t = signed_in
    assert web.post("/register", content=b"x" * 70_000).status_code == 413
    for body in (b"", b"[]", b"\xff", b"{", b'{"redirect_uris": {}}'):
        assert web.post("/register", content=body).status_code == 400
    assert web.post("/token", content=b"\xff\xfe").status_code == 400
    assert web.post("/mcp", headers={**MCP, "Authorization": f"Bearer {t['access_token']}"},
                    content=b"{").status_code == 400


def test_slow_bodies_are_dropped(link, tmp_path):
    app = public.build_app(link, tmp_path / "g.json", clock=lambda: link.now, body_timeout=0.05)
    sent = []

    async def go():
        async def receive():
            await asyncio.sleep(30)

        async def send(m):
            sent.append(m)

        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
                   "scheme": "https", "path": "/register", "raw_path": b"/register", "query_string": b"",
                   "headers": [(b"host", b"pc.tail.ts.net")], "client": ("127.0.0.1", 1), "server": ("x", 1)},
                  receive, send)

    asyncio.run(asyncio.wait_for(go(), 5))
    assert sent[0]["status"] == 408

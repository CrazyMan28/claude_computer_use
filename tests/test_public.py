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
        self.grant, self.warnings = "", []

    def config(self):
        if not self.up:
            raise ConnectionError
        return {"url": URL, "open_until": self.open_until, "pairing_until": self.pairing_until,
                "grant": hashlib.sha256(self.grant.encode()).hexdigest() if self.grant else ""}

    def signin(self, code, client, callback, peer):
        self.signins[code] = {"client": client, "callback": callback, "status": "waiting", "peer": peer}
        return code

    def signin_status(self, sid):
        s = self.signins[sid]
        return {"status": s["status"], **({"grant": s["grant"]} if "grant" in s else {})}

    def approve(self, code):
        """The owner signs on the phone: core names the sign-in, and registration closes."""
        code = code.replace("-", "")
        self.grant = "grant_" + code
        self.signins[code].update(status="approved", grant=self.grant)
        self.pairing_until = 0

    def warn(self, what):
        self.warnings.append(what)

    def signed_out(self, grant):
        self.gone = grant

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
    link.approve(shown_code(r))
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
                                 "https://grok.example/\r\nx", "x" * 3000, 5,
                                 # Almost an app on the computer where the page is open
                                 "http://localhost/cb", "http://localhost:0/cb", "http://localhost:99999/cb",
                                 "https://localhost:8787/cb", "http://localhost.evil.example:8787/cb",
                                 "http://localhost:8787@evil.example/cb", "http://evil.example:80@localhost:8787/cb",
                                 "http://localhost:8787\\@evil.example/cb", "http://localhost:8787/cb?to=x",
                                 "http://localhost:8787/cb#x", "http://0.0.0.0:8787/cb", "http://127.0.0.2:8787/cb",
                                 "http://127.1:8787/cb", "http://10.0.0.1:8787/cb", "http://[::]:8787/cb",
                                 "http://pc.local:8787/cb", "http://localhost:65536/cb", "http://localhost:08787/cb",
                                 "http://localhost:+8787/cb", "http://localhost:/cb", "http://localhost:8787/cb?",
                                 "http://localhost:8787/cb#", "http://LOCALHOST:8787/cb", "http://localhost.:8787/cb",
                                 "http://user@localhost:8787/cb", "http://[0:0:0:0:0:0:0:1]:8787/cb",
                                 "http://[::1%25lo]:8787/cb", "http://[::ffff:127.0.0.1]:8787/cb",
                                 "http://127.0.0.1.nip.io:8787/cb", "http://2130706433:8787/cb",
                                 "ws://localhost:8787/cb", "http:localhost:8787/cb", "http:///localhost:8787/cb"])
def test_unsafe_callbacks_are_refused(web, uri):
    assert register(web, uri).status_code == 400


@pytest.mark.parametrize("uri", ["http://localhost:1/cb", "http://localhost:65535", "http://127.0.0.1:8787/a/b",
                                 "https://grok.example/cb", "https://grok.example/cb?x=1"])
def test_safe_callbacks(uri):
    assert public.safe_callback(uri)


@pytest.mark.parametrize("uri", ["http://localhost:8787/callback", "http://127.0.0.1:8787/callback",
                                 "http://[::1]:8787/callback"])
def test_an_app_without_a_website_gets_its_answer_on_its_own_computer(web, link, uri):
    cid = register(web, uri).json()["client_id"]
    page = authorize(web, cid, redirect_uri=uri)
    assert page.status_code == 200, page.text
    link.approve(shown_code(page))
    back = web.get("/authorize/wait").headers["location"]
    assert back.startswith(uri + "?")
    code = parse_qs(urlparse(back).query)["code"][0]
    t = exchange(web, cid, code, redirect_uri=uri).json()
    assert rpc(web, t["access_token"]).status_code == 200


def test_an_app_on_its_own_computer_keeps_its_port(web, link):
    uri, other = "http://localhost:8787/callback", "http://localhost:8788/callback"
    cid = register(web, uri).json()["client_id"]
    assert authorize(web, cid, redirect_uri=other).status_code == 400

    def code():
        link.approve(shown_code(authorize(web, cid, redirect_uri=uri)))
        link.pairing_until = link.now + 600
        return parse_qs(urlparse(web.get("/authorize/wait").headers["location"]).query)["code"][0]

    assert exchange(web, cid, code(), redirect_uri=other).status_code == 400
    assert exchange(web, cid, code(), redirect_uri=uri).status_code == 200
    link.now += 3
    assert register(web, other).status_code == 400  # pinned to the first callback, port and all
    assert register(web, uri).status_code == 201


def test_secret_clients_are_made_public(web):
    r = register(web, token_endpoint_auth_method="client_secret_post").json()
    assert r["token_endpoint_auth_method"] == "none" and "client_secret" not in r


def test_after_the_first_sign_in_only_that_callback_can_register(web, link, signed_in):
    link.now += 3
    assert register(web).status_code == 403  # the owner has to open it again
    link.pairing_until = link.now + 600
    link.now += 3
    assert register(web, "https://evil.example/cb").status_code == 400
    assert register(web).status_code == 201


def come_from(web, address):
    web.headers["X-Forwarded-For"] = address


def test_one_address_cannot_use_up_registration(web):
    come_from(web, "6.6.6.6")
    codes = [register(web).status_code for _ in range(20)]
    assert codes[0] == 201 and codes[-1] == 429
    come_from(web, "7.7.7.7")
    assert register(web).status_code == 201


def test_one_ipv6_customer_counts_as_one_address(web):
    codes = []
    for i in range(50):  # providers hand out up to a whole /48
        come_from(web, f"2001:db8:1:{i:x}::1")
        codes.append(register(web).status_code)
    assert codes[0] == 201 and codes[-1] == 429
    come_from(web, "2001:db8:2:1::1")
    assert register(web).status_code == 201


def test_a_handful_of_strangers_cannot_keep_grok_from_connecting(web, link):
    for n in range(12):
        come_from(web, f"6.6.6.{n}")
        cid = [register(web) for _ in range(12)][0].json()["client_id"]
        for _ in range(12):
            authorize(web, cid)
    come_from(web, "7.7.7.7")
    r = register(web)
    assert r.status_code == 201 and authorize(web, r.json()["client_id"]).status_code == 200


def test_bad_calls_from_groks_own_address_do_not_stop_it_from_signing_in_again(web, link):
    """Grok's servers are shared: somebody else's Grok can be pointed at this address."""
    come_from(web, "6.6.6.6")
    assert {rpc(web, "junk").status_code for _ in range(100)} == {401}  # a 429 would not make it refresh its token
    assert register(web).status_code == 201


def test_a_flood_of_registrations_does_not_drop_a_waiting_sign_in(web, link):
    cid = register(web).json()["client_id"]
    come_from(web, "7.7.7.7")
    r = authorize(web, cid)
    for i in range(150):
        come_from(web, f"6.6.{i}.6")
        register(web)
        link.now += 1.1
        if i % 40 == 0:
            web.get("/authorize/wait")
    come_from(web, "7.7.7.7")
    link.approve(shown_code(r))
    q = parse_qs(urlparse(web.get("/authorize/wait").headers["location"]).query)
    assert exchange(web, cid, q["code"][0]).status_code == 200
    assert len(json.loads(web.path.read_text())["clients"]) <= public.CLIENTS + 2


# ---- authorize

def test_core_is_told_where_the_browser_is(web, link):
    cid = register(web).json()["client_id"]
    come_from(web, "10.0.0.1, 203.0.113.7")
    r = authorize(web, cid)
    assert link.signins[shown_code(r).replace("-", "")]["peer"] == "203.0.113.7"


def test_the_page_uses_the_words_in_the_app(web):
    cid = register(web).json()["client_id"]
    assert "Enter Grok&#x27;s code" in authorize(web, cid).text


def test_no_new_sign_in_when_connecting_is_off(web, link):
    cid = register(web).json()["client_id"]
    link.pairing_until = 0
    link.now += 3
    r = authorize(web, cid)
    assert r.status_code == 403 and not link.signins and "ccu" in r.text


def test_grok_may_sign_in_again_when_connecting_is_off(web, link, signed_in):
    cid, _ = signed_in
    link.now += 3
    assert authorize(web, cid).status_code == 200


def test_sign_in_pages_are_limited_per_address(web, link):
    cid = register(web).json()["client_id"]
    come_from(web, "6.6.6.6")
    codes = [authorize(web, cid).status_code for _ in range(30)]
    assert codes[0] == 200 and codes[-1] == 429 and len(link.signins) < 20
    come_from(web, "7.7.7.7")
    assert authorize(web, cid).status_code == 200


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
    link.approve(shown_code(r))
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
    assert link.alarms == ["replay"] and not json.loads(web.path.read_text())["grants"]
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
    link.pairing_until = link.now + 600
    link.now += 3
    assert register(web, "https://other.example/cb").status_code == 201


def test_tokens_carry_the_name_core_gave_the_sign_in(web, link, signed_in):
    _, t = signed_in
    rpc(web, t["access_token"], "tools/call", {"name": "agent_list", "arguments": {}})
    assert link.calls[-1][0] == link.grant


def test_only_the_sign_in_core_knows_stays(web, link, signed_in):
    _, t = signed_in
    link.now += 3
    assert rpc(web, t["access_token"]).status_code == 200
    link.grant = "grant_other"
    link.now += 3
    assert rpc(web, t["access_token"]).status_code == 401


def test_core_hears_when_grok_signs_itself_out(web, link, signed_in):
    cid, t = signed_in
    web.post("/revoke", data={"client_id": "client_x", "token": t["access_token"]})
    assert not hasattr(link, "gone")
    web.post("/revoke", data={"client_id": cid, "token": t["access_token"]})
    assert link.gone == link.grant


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
    for _ in range(200):
        rpc(web, "junk", **{"X-Forwarded-For": "6.6.6.6"})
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


def test_a_flood_warns_the_owner_once(web, link):
    for i in range(700):
        web.post("/token", data={"client_id": "junk"}, headers={"X-Forwarded-For": f"6.6.{i % 250}.{i // 250}"})
    assert link.warnings == ["flood"]  # core has the words


def test_big_bodies_and_odd_bodies(web, link, signed_in):
    _, t = signed_in
    link.pairing_until = link.now + 600
    link.now += 3
    assert web.post("/register", content=b"x" * 70_000).status_code == 413
    for body in (b"", b"[]", b"\xff", b"{", b'{"redirect_uris": {}}'):
        assert web.post("/register", content=body).status_code == 400
    assert web.post("/token", content=b"\xff\xfe").status_code == 400
    assert web.post("/mcp", headers={**MCP, "Authorization": f"Bearer {t['access_token']}"},
                    content=b"{").status_code == 400


def raw(app, address, receive, path="/register"):
    sent = []

    async def send(m):
        sent.append(m)

    return sent, app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
                      "scheme": "https", "path": path, "raw_path": path.encode(), "query_string": b"",
                      "headers": [(b"host", b"pc.tail.ts.net"), (b"x-forwarded-for", address)],
                      "client": ("127.0.0.1", 1), "server": ("x", 1)}, receive, send)


async def never():
    await asyncio.sleep(30)


def test_slow_bodies_are_dropped(link, tmp_path):
    app = public.build_app(link, tmp_path / "g.json", clock=lambda: link.now, body_timeout=0.05)
    sent, call = raw(app, b"6.6.6.6", never)
    asyncio.run(asyncio.wait_for(call, 5))
    assert sent[0]["status"] == 408 and (b"connection", b"close") in sent[0]["headers"]
    assert public.build_app(link, tmp_path / "g.json").body_timeout <= 3


@pytest.mark.parametrize("many", [False, True])
def test_slow_bodies_only_push_each_other_out(link, tmp_path, many):
    app = public.build_app(link, tmp_path / "g.json", clock=lambda: link.now, body_timeout=0.3)

    async def quick():
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def go():
        await raw(app, b"7.7.7.7", quick)[1]  # it has asked core once
        slow = [raw(app, f"6.6.{i if many else 6}.6".encode(), never) for i in range(100 if many else 20)]
        tasks = [asyncio.create_task(c) for _, c in slow]
        for _ in range(200):  # a slow computer needs longer than any fixed time
            await asyncio.sleep(0.01)
            refused = sum(bool(s) and s[0]["status"] == 429 for s, _ in slow)
            if refused >= (70 if many else 15):
                break

        sent, call = raw(app, b"7.7.7.7", quick)
        await call
        await asyncio.gather(*tasks)
        again, call = raw(app, b"6.6.6.6", quick)
        await call
        return refused, sent[0]["status"], again[0]["status"]

    refused, other, after = asyncio.run(asyncio.wait_for(go(), 10))
    assert refused >= (70 if many else 15) and other == 400 and after == 400

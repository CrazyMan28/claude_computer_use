"""The public server: the only ccu code the internet can reach.

It signs Grok in (OAuth 2.1, public client, PKCE) and passes tool calls to core.
It can't approve anything and holds no permissions: core decides every call, and
core's own clock and switch decide whether this answers at all.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import ipaddress
import json
import os
import re
import secrets
import time
from collections import OrderedDict, deque
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qsl, urlencode, urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, Response

MAX_BODY = 64 * 1024
ACCESS_TTL = 600
GRANT_TTL = 30 * 86400
SIGN_IN_TTL = 300
CODE_TTL = 60
RETRY_GRACE = 30
STALE_AFTER = 10
SCOPE = "hub"
ALPHABET = "BCDFGHJKLMNPQRSTVWXZ23456789"  # nothing that reads as something else, or spells a word
COOKIE = "__Host-ccu"

_STYLE = ("body{font:18px/1.5 system-ui,sans-serif;max-width:26rem;margin:15vh auto;padding:0 1.5rem;"
          "color:#16211d;background:#f4f7f5}h1{font-size:1.4rem}#code{font:600 2.4rem ui-monospace,monospace;"
          "letter-spacing:.08em;margin:1.5rem 0}@media(prefers-color-scheme:dark){body{color:#e8efeb;"
          "background:#101614}}")
_CSP = ("default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-"
        + base64.b64encode(hashlib.sha256(_STYLE.encode()).digest()).decode() + "'")
_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY"}


class Refused(Exception):
    """Core said no. The message is safe for the caller."""


def _h(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "surrogatepass")).hexdigest()


def _error(code: str, status: int = 400, text: str = "", close: bool = False) -> JSONResponse:
    return JSONResponse({"error": code, **({"error_description": text} if text else {})}, status_code=status,
                        headers={"Connection": "close"} if close else None)


def safe_callback(uri) -> bool:
    """A public https address. Nothing on this computer or network."""
    if not isinstance(uri, str) or len(uri) > 500 or not re.fullmatch(r"[\x21-\x7e]+", uri):
        return False
    try:
        u = urlsplit(uri)
        host = u.hostname or ""
        u.port
    except ValueError:
        return False
    return (u.scheme == "https" and not u.fragment and "@" not in u.netloc and "\\" not in uri
            and bool(re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*", host))
            and not host.endswith((".local", ".internal", ".localhost", ".ts.net")))


def home_of(address: str) -> str:
    """One internet connection. An IPv6 connection has a whole /64 to pick addresses from."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return ""
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return str(ip) if ip.version == 4 else str(ipaddress.ip_network((int(ip), 64), strict=False))


class Grants:
    """Clients and grants. Tokens are kept only as hashes."""

    def __init__(self, path: Path, clock: Callable[[], float]) -> None:
        self._path, self._clock = Path(path), clock
        self.data: dict = {"clients": {}, "callbacks": [], "grants": {}, "epoch": 0}
        if self._path.exists():
            self.data.update(json.loads(self._path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(self.data, f)
        os.replace(tmp, self._path)

    def forget(self, epoch: int) -> None:
        """The owner disconnected Grok: nothing from before counts any more."""
        self.data = {"clients": {}, "callbacks": [], "grants": {}, "epoch": epoch}
        self.save()

    def only(self, gid: str) -> None:
        """Core knows of one sign-in, or none. Any other is over."""
        if over := [k for k in self.data["grants"] if k != gid]:
            for k in over:
                del self.data["grants"][k]
            self.save()

    def clients(self) -> set[str]:
        return {g["client"] for g in self.data["grants"].values()}

    def register(self, name: str, uris: list[str], busy: set[str]) -> str:
        now, used = self._clock(), self.clients() | busy
        keep = {c: v for c, v in self.data["clients"].items() if c in used or now - v["created"] < 3600}
        idle = [c for c in keep if c not in used]
        for c in idle[:max(0, len(idle) - 49)]:
            del keep[c]
        cid = "client_" + secrets.token_urlsafe(16)
        keep[cid] = {"name": name, "uris": uris, "created": now}
        self.data["clients"] = keep
        self.save()
        return cid

    def _tokens(self, grant: dict) -> dict:
        now = self._clock()
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        grant["access"] = {k: v for k, v in grant["access"].items() if v > now}
        grant["access"][_h(access)] = now + ACCESS_TTL
        grant["refresh"] = _h(refresh)
        self.save()
        return {"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_TTL,
                "refresh_token": refresh, "scope": SCOPE}

    def create(self, gid: str, client: str, callback: str) -> dict:
        g = {"client": client, "created": self._clock(), "access": {}, "refresh": "", "old": {}}
        self.data["grants"][gid] = g
        if callback not in self.data["callbacks"]:
            self.data["callbacks"].append(callback)
        return self._tokens(g)

    def end(self, gid: str) -> None:
        if self.data["grants"].pop(gid, None) is not None:
            self.save()

    def access(self, token: str) -> Optional[str]:
        now, h = self._clock(), _h(token)
        for gid, g in self.data["grants"].items():
            if g["access"].get(h, 0) > now and now - g["created"] < GRANT_TTL:
                return gid
        return None

    def refresh(self, client: str, token: str) -> tuple[Optional[dict], bool]:
        """(new tokens or None, whether an old token was replayed)."""
        now, h = self._clock(), _h(token)
        for gid, g in list(self.data["grants"].items()):
            if g["client"] != client:
                continue
            if h in g["old"]:
                if now - g["old"][h] <= RETRY_GRACE:
                    return None, False  # most likely a retry after a lost reply
                self.end(gid)
                return None, True
            if hmac.compare_digest(h, g["refresh"]):
                if now - g["created"] >= GRANT_TTL:
                    self.end(gid)
                    return None, False
                g["old"][h] = now
                return self._tokens(g), False
        return None, False

    def revoke(self, client: str, token: str) -> None:
        h = _h(token)
        for gid, g in list(self.data["grants"].items()):
            if g["client"] == client and (h == g["refresh"] or h in g["access"]):
                self.end(gid)


class Budget:
    """At most ``limit`` per minute per key, with a bounded memory."""

    def __init__(self, limit: int, clock: Callable[[], float], keys: int = 4000) -> None:
        self._limit, self._clock, self._keys = limit, clock, keys
        self._hits: OrderedDict[str, deque] = OrderedDict()

    def full(self, key: str) -> bool:
        q = self._hits.get(key)
        while q and q[0] <= self._clock() - 60:
            q.popleft()
        return bool(q) and len(q) >= self._limit

    def hit(self, key: str) -> None:
        q = self._hits.setdefault(key, deque(maxlen=self._limit))
        q.append(self._clock())
        self._hits.move_to_end(key)
        while len(self._hits) > self._keys:
            self._hits.popitem(last=False)


class PublicApp:
    def __init__(self, link, path: Path, clock: Callable[[], float] = time.time, body_timeout: float = 3) -> None:
        self.link, self.clock, self.body_timeout = link, clock, body_timeout
        self.grants = Grants(path, clock)
        self._config: dict = {}
        self._config_at = self._tried_at = float("-inf")
        self._signins: dict[str, dict] = {}
        self._codes: dict[str, dict] = {}
        self._failures, self._registers, self._pages = Budget(30, clock), Budget(10, clock), Budget(10, clock)
        self._calls, self._tokens = Budget(120, clock), Budget(30, clock)
        self._all_registers, self._all_failures = Budget(60, clock), Budget(500, clock)
        self._warned = float("-inf")
        self._reading: dict[str, int] = {}
        self._mcp = self._build_mcp()

    # ---- MCP

    def _build_mcp(self):
        import mcp.types as t
        from mcp.server.lowlevel import Server
        from mcp.server.streamable_http_manager import StreamableHTTPSessionManager

        server: Server = Server("ccu")

        def grant() -> str:
            return server.request_context.request.scope["ccu_grant"]

        @server.list_tools()
        async def tools():
            return [t.Tool(**x) for x in await asyncio.to_thread(self.link.tools, grant())]

        @server.call_tool(validate_input=False)  # core checks the arguments
        async def call(name: str, args: dict):
            try:
                r = await asyncio.to_thread(self.link.call, grant(), name, args)
            except ConnectionError:
                raise Refused("ccu is not answering") from None
            return t.CallToolResult.model_validate(r)

        # The transport's own host check is off because ours has already run.
        return StreamableHTTPSessionManager(server, json_response=True, stateless=True,
                                            max_request_body_size=MAX_BODY)

    # ---- plumbing

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self._lifespan(receive, send)
        if scope["type"] != "http":
            return await send({"type": "websocket.close", "code": 1008})
        response = await self._handle(scope, receive, send)
        if response is not None:
            for k, v in _HEADERS.items():
                response.headers.setdefault(k, v)
            await response(scope, receive, send)

    async def _lifespan(self, receive, send):
        await receive()
        async with self._mcp.run():
            await send({"type": "lifespan.startup.complete"})
            await receive()
        await send({"type": "lifespan.shutdown.complete"})

    async def _open(self) -> bool:
        """Core says so, recently, and the deadline hasn't passed."""
        now = self.clock()
        if now - self._tried_at >= 2:
            self._tried_at = now
            try:
                self._config, self._config_at = await asyncio.to_thread(self.link.config), now
                epoch = self._config.get("epoch", 0)
                if epoch != self.grants.data["epoch"]:
                    self.grants.forget(epoch)
                    self._signins, self._codes = {}, {}
                self.grants.only(self._config.get("grant", ""))
            except (ConnectionError, ValueError, Refused):
                pass
        return now - self._config_at <= STALE_AFTER and now < (self._config.get("open_until") or 0)

    async def _fail(self, home: str) -> None:
        self._failures.hit(home)
        self._all_failures.hit("all")
        now = self.clock()
        if self._all_failures.full("all") and now - self._warned > 3600:
            self._warned = now
            try:
                await asyncio.to_thread(self.link.warn, "Many wrong requests are coming from the internet. Nothing "
                                        "got in. Turn remote access off if you don't need it now")
            except (ConnectionError, Refused):
                pass

    async def _read(self, receive, who: str, limit: int):
        """The body, or the answer to give instead. A few slow senders can't use up every connection."""
        if self._reading.get(who, 0) >= limit:
            return _error("slow down", 429, close=True)
        self._reading[who] = self._reading.get(who, 0) + 1
        try:
            got = await asyncio.wait_for(self._body(receive), self.body_timeout)
        except asyncio.TimeoutError:
            return _error("too slow", 408, close=True)
        finally:
            self._reading[who] -= 1
            if not self._reading[who]:
                del self._reading[who]
        return _error("too big", 413, close=True) if got is None else got

    @staticmethod
    async def _body(receive) -> Optional[bytes]:
        body = b""
        while True:
            m = await receive()
            if m["type"] != "http.request":
                return None
            body += m.get("body", b"")
            if len(body) > MAX_BODY:
                return None
            if not m.get("more_body"):
                return body

    async def _handle(self, scope, receive, send) -> Optional[Response]:
        r = Request(scope)
        if not await self._open():
            return _error("closed", 503)
        url = self._config["url"]
        if r.headers.get("host", "").lower() != urlsplit(url).netloc:
            return _error("wrong host", 421)
        if r.headers.get("origin", url) != url:
            return _error("forbidden", 403)
        routes = {
            ("GET", "/.well-known/oauth-authorization-server"): self._metadata,
            ("GET", "/.well-known/oauth-protected-resource"): self._resource,
            ("GET", "/.well-known/oauth-protected-resource/mcp"): self._resource,
            ("GET", "/authorize"): self._authorize, ("GET", "/authorize/wait"): self._wait,
            ("POST", "/register"): self._register, ("POST", "/token"): self._token,
            ("POST", "/revoke"): self._revoke, ("POST", "/mcp"): None,
        }
        path, key = scope["path"], (r.method, scope["path"])
        if key not in routes:
            return _error("not found", 405 if any(p == path for _, p in routes) else 404)

        grant = None
        if path == "/mcp":
            auth = r.headers.get("authorization", "")
            grant = self.grants.access(auth[7:]) if auth[:7].lower() == "bearer " else None
        # Behind Funnel every peer is loopback; Tailscale puts the real one last.
        peer = r.headers.get("x-forwarded-for", "").rpartition(",")[2].strip()[:64] or "direct"
        home = home_of(peer) or peer
        if grant is None and path == "/mcp":
            if self._failures.full(home):
                return _error("slow down", 429)
            await self._fail(home)
            return JSONResponse({"error": "invalid_token"}, status_code=401, headers={
                "WWW-Authenticate": f'Bearer resource_metadata="{url}/.well-known/oauth-protected-resource/mcp"'})
        if grant is not None:
            if self._calls.full(grant):
                return _error("slow down", 429)
            self._calls.hit(grant)

        body = b""
        if r.method == "POST":
            got = await self._read(receive, grant or home, 16 if grant else 4)
            if isinstance(got, Response):
                return got
            body = got
        if grant is not None:
            scope["ccu_grant"] = grant
            sent = False

            async def replay():
                nonlocal sent
                if sent:
                    return await receive()
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}

            await self._mcp.handle_request(scope, replay, send)
            return None

        response = await routes[key](r, body, peer)
        if response.status_code in (400, 401, 403):
            await self._fail(home)
        return response

    # ---- discovery

    async def _resource(self, r, body, peer):
        url = self._config["url"]
        return JSONResponse({"resource": f"{url}/mcp", "authorization_servers": [url],
                             "scopes_supported": [SCOPE], "bearer_methods_supported": ["header"]})

    async def _metadata(self, r, body, peer):
        url = self._config["url"]
        return JSONResponse({
            "issuer": url, "authorization_endpoint": f"{url}/authorize", "token_endpoint": f"{url}/token",
            "registration_endpoint": f"{url}/register", "revocation_endpoint": f"{url}/revoke",
            "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none"],
            "revocation_endpoint_auth_methods_supported": ["none"],
            "code_challenge_methods_supported": ["S256"], "scopes_supported": [SCOPE],
            "authorization_response_iss_parameter_supported": True})

    # ---- registering

    async def _register(self, r, body, peer):
        if self.clock() >= (self._config.get("pairing_until") or 0):
            return _error("access_denied", 403, "Connecting a new app is turned off")
        home = home_of(peer) or peer
        if self._registers.full(home) or self._all_registers.full("all") or self._failures.full(home):
            return _error("slow down", 429)
        try:
            m = json.loads(body)
            uris = m["redirect_uris"]
        except (ValueError, KeyError, TypeError):
            return _error("invalid_client_metadata")
        pinned = self.grants.data["callbacks"]
        if (not isinstance(uris, list) or not 0 < len(uris) <= 5 or not all(safe_callback(u) for u in uris)
                or (pinned and not all(u in pinned for u in uris))):
            return _error("invalid_redirect_uri")
        self._registers.hit(home)
        self._all_registers.hit("all")
        name = "".join(c for c in str(m.get("client_name") or "An app")[:60] if c.isprintable())
        busy = {v["client"] for v in [*self._signins.values(), *self._codes.values()] if v["until"] > self.clock()}
        cid = self.grants.register(name, uris, busy)
        return JSONResponse({"client_id": cid, "client_id_issued_at": int(self.clock()), "client_name": name,
                             "redirect_uris": uris, "token_endpoint_auth_method": "none", "scope": SCOPE,
                             "grant_types": ["authorization_code", "refresh_token"],
                             "response_types": ["code"]}, status_code=201)

    # ---- signing in

    @staticmethod
    def _page(title: str, text: str, code: str = "", status: int = 200) -> Response:
        e = html.escape
        show = f'<p id="code">{e(code)}</p>' if code else ""
        again = '<meta http-equiv="refresh" content="3;url=/authorize/wait">' if code else ""
        return Response(
            f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"{again}<title>{e(title)}</title><style>{_STYLE}</style><h1>{e(title)}</h1>{show}<p>{e(text)}</p></html>",
            media_type="text/html; charset=utf-8", status_code=status, headers={"Content-Security-Policy": _CSP})

    def _back(self, s: dict, **params) -> RedirectResponse:
        q = {**params, "iss": self._config["url"], **({"state": s["state"]} if s["state"] else {})}
        join = "&" if urlsplit(s["uri"]).query else "?"
        return RedirectResponse(s["uri"] + join + urlencode(q), status_code=302)

    async def _authorize(self, r, body, peer):
        q = r.query_params
        client = self.grants.data["clients"].get(q.get("client_id", ""))
        uri = q.get("redirect_uri")
        if client is None or uri not in client["uris"]:
            return self._page("This link is not valid", "Start again from Grok.", status=400)
        if self.clock() >= (self._config.get("pairing_until") or 0) and q["client_id"] not in self.grants.clients():
            return self._page("Connecting is turned off", "Open ccu, choose Access, and allow Grok to connect. "
                              "Then start again from Grok.", status=403)
        home = home_of(peer) or peer
        if self._pages.full(home):
            return self._page("Too many sign-ins", "Try again in a minute.", status=429)
        self._pages.hit(home)
        s = {"uri": uri, "state": q.get("state", "")[:1000], "client": q["client_id"], "home": home,
             "challenge": q.get("code_challenge", ""), "until": self.clock() + SIGN_IN_TTL}
        if q.get("response_type") != "code":
            return self._back(s, error="unsupported_response_type")
        if q.get("code_challenge_method") != "S256" or not re.fullmatch(r"[\w-]{43}", s["challenge"]):
            return self._back(s, error="invalid_request")
        if q.get("resource", f"{self._config['url']}/mcp") != f"{self._config['url']}/mcp":
            return self._back(s, error="invalid_target")
        if not set((q.get("scope") or SCOPE).split()) <= {SCOPE, "offline_access"}:
            return self._back(s, error="invalid_scope")
        self._signins = {k: v for k, v in self._signins.items() if v["until"] > self.clock()}
        mine = [k for k, v in self._signins.items() if v["home"] == home]
        for k in mine[:max(0, len(mine) - 9)]:  # one address can't crowd out the others
            del self._signins[k]
        if len(self._signins) >= 100:
            return self._page("Too many sign-ins at once", "Try again in five minutes.", status=429)
        code = "".join(secrets.choice(ALPHABET) for _ in range(8))
        try:
            s["core"] = await asyncio.to_thread(self.link.signin, code, client["name"], uri, peer)
        except (ConnectionError, Refused):
            return self._page("ccu is not answering", "Try again in a minute.", status=503)
        s["code"], sid = f"{code[:4]}-{code[4:]}", secrets.token_urlsafe(32)
        self._signins[_h(sid)] = s
        page = self._ask_page(s)
        page.set_cookie(COOKIE, sid, max_age=SIGN_IN_TTL, path="/", secure=True, httponly=True, samesite="lax")
        return page

    def _ask_page(self, s: dict) -> Response:
        return self._page("Type this code in the ccu app", "On your phone, open ccu, choose Enter Grok's code and "
                          "type it. This page moves on by itself once you approve. If you didn't start this, close "
                          "it.",
                          s["code"])

    async def _wait(self, r, body, peer):
        key = _h(r.cookies.get(COOKIE, ""))
        s = self._signins.get(key)
        if s is None or self.clock() >= s["until"]:
            self._signins.pop(key, None)
            return self._page("This sign-in has ended", "Start again from Grok.", status=400)
        try:
            got = await asyncio.to_thread(self.link.signin_status, s["core"])
        except (ConnectionError, Refused):
            return self._ask_page(s)
        if got["status"] == "waiting":
            return self._ask_page(s)
        if self._signins.pop(key, None) is None:
            return self._page("This sign-in has ended", "Start again from Grok.", status=400)
        if got["status"] != "approved":
            return self._back(s, error="access_denied")
        code = secrets.token_urlsafe(32)
        now = self.clock()
        self._codes = {k: v for k, v in self._codes.items() if v["until"] > now - 600}
        self._codes[_h(code)] = {**s, "until": now + CODE_TTL, "grant": got["grant"]}
        return self._back(s, code=code)

    # ---- tokens

    async def _form(self, body: bytes) -> dict:
        try:
            pairs = parse_qsl(body.decode("ascii"), keep_blank_values=True, max_num_fields=20)
        except ValueError:
            return {}
        return dict(pairs) if len({k for k, _ in pairs}) == len(pairs) else {}

    async def _token(self, r, body, peer):
        f = await self._form(body)
        cid = f.get("client_id", "")
        if cid not in self.grants.data["clients"]:
            return _error("slow down", 429) if self._failures.full(home_of(peer) or peer) else _error("invalid_client")
        if self._tokens.full(cid):
            return _error("slow down", 429)
        self._tokens.hit(cid)
        if f.get("resource", f"{self._config['url']}/mcp") != f"{self._config['url']}/mcp":
            return _error("invalid_target")
        if f.get("grant_type") == "authorization_code":
            return self._redeem(cid, f)
        if f.get("grant_type") == "refresh_token":
            tokens, replayed = self.grants.refresh(cid, f.get("refresh_token", ""))
            if replayed:
                await self._alarm("An old Grok sign-in token was used again")
            return JSONResponse(tokens) if tokens else _error("invalid_grant")
        return _error("unsupported_grant_type")

    def _redeem(self, cid: str, f: dict) -> Response:
        c = self._codes.get(_h(f.get("code", "")))
        if c is None:
            return _error("invalid_grant")
        if c.get("used"):
            self.grants.end(c["grant"])
            return _error("invalid_grant")
        c["used"] = True  # one try, right or wrong
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(f.get("code_verifier", "").encode()).digest()).rstrip(b"=").decode()
        if (c["client"] != cid or c["uri"] != f.get("redirect_uri") or self.clock() >= c["until"]
                or not hmac.compare_digest(challenge, c["challenge"])):
            return _error("invalid_grant")
        return JSONResponse(self.grants.create(c["grant"], cid, c["uri"]))

    async def _alarm(self, what: str) -> None:
        self._config = {**self._config, "open_until": 0}  # closed here at once, whatever core does
        try:
            await asyncio.to_thread(self.link.alarm, what)
        except (ConnectionError, Refused):
            pass

    async def _revoke(self, r, body, peer):
        f = await self._form(body)
        self.grants.revoke(f.get("client_id", ""), f.get("token", ""))
        return Response(status_code=200)


def build_app(link, path: Path, **kw) -> PublicApp:
    return PublicApp(link, path, **kw)

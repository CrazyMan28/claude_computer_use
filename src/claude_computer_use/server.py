"""Claude Computer Use (ccu) MCP server.

One local process that hosts:

  /mcp            MCP over streamable HTTP (Claude Code connects here)
  /ws/extension   WebSocket for the "CCU Bridge" Chrome extension
  /health         unauthenticated liveness check

Every /mcp request needs ``Authorization: Bearer <token>`` (no ``?token=`` on
HTTP: query strings end up in logs and browser history). The token decides the
*client* (``claude-code`` for the token in config.yaml, or a client made with
``ccu client add``), and every tool call goes through that client's policy:
allow, ask (approve on your phone), or deny. See SECURITY.md.

The extension WebSocket has its own token. The desktop app uses /v1 with a third.

Phones reach a separate TLS listener on this computer's Tailscale address (port
8834). It is supervised on its own, so Tailscale being off never stops this one.
"""

from __future__ import annotations

import sys

if sys.platform == "win32":
    # Must run before any engine import: getuid shim, Linux-only import stubs,
    # and rebinding the primitives to the Win32 backend.
    from claude_computer_use import platform_boot  # noqa: F401

import asyncio  # noqa: E402
import logging  # noqa: E402
import time  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI, Request, WebSocket  # noqa: E402
import ipaddress  # noqa: E402

from fastapi.responses import JSONResponse, Response  # noqa: E402
from mcp.server.fastmcp import FastMCP  # noqa: E402
from mcp.server.fastmcp.exceptions import ToolError  # noqa: E402
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from claude_computer_use import __version__, auth, proof, screen, session, tools_browser, tools_desktop, worker  # noqa: E402
from claude_computer_use.browser_bridge import bridge  # noqa: E402
from claude_computer_use.config import load_config, role_token  # noqa: E402
from claude_computer_use.hub import access, connect, service as hub, steps, together  # noqa: E402
from claude_computer_use.security import api, device_api, devices, listeners, policy  # noqa: E402
from claude_computer_use.setup_tools import Setup  # noqa: E402
from claude_computer_use.security.core import APPROVED, CoreError, ToolDenied, get_core  # noqa: E402

SERVER_NAME = "ccu"


def _bearer(headers) -> str | None:
    return auth._bearer_from_header(headers.get("Authorization"))


class SecureFastMCP(FastMCP):
    """FastMCP that checks the caller's policy before listing or running a tool."""

    def _client_name(self) -> str | None:
        try:
            req = self.get_context().request_context.request
        except (LookupError, ValueError, AttributeError):
            return None
        if req is None:
            return None
        peer = req.client.host if req.client else None
        c = policy.resolve_client(_bearer(req.headers), peer, req.headers)
        return c.name if c else None

    def _run(self):
        """The run that is calling, if it is an agent ccu started. It has a key for messages and nothing else."""
        try:
            req = self.get_context().request_context.request
        except (LookupError, ValueError, AttributeError):
            return None
        local = req is not None and policy.is_local(req.client.host if req.client else None, req.headers)
        return hub.get_broker().talk.run_of(_bearer(req.headers)) if local else None

    def _session_id(self) -> str:
        try:
            return self.get_context().request_context.request.headers.get("mcp-session-id") or ""
        except (LookupError, ValueError, AttributeError):
            return ""

    async def list_tools(self):
        tools = await super().list_tools()
        name = self._client_name()
        if not name:
            return [t for t in tools if t.name in hub.TALK] if self._run() else []
        pol = policy.load_policy()
        # Hide tools this client can never use, so the agent doesn't try them.
        show_hub, show_talk = hub.visible(name), hub.can_talk(name)
        return [t for t in tools if (show_hub if t.name in hub.TOOLS else show_talk if t.name in hub.TALK else
                policy.decide(name, t.name, pol)[0] != policy.DENY or pol.get("kill_switch"))]

    async def call_tool(self, name, arguments):
        if name in hub.ALL:  # the broker has its own rules: who may use which agent
            return await super().call_tool(name, arguments)
        client = self._client_name()
        try:
            asked = await get_core().authorize(client, name, arguments) == APPROVED
        except ToolDenied as exc:
            raise ToolError(str(exc)) from None

        def still() -> None:
            now, why = policy.decide(client, name)
            if now == policy.DENY or (now == policy.ASK and not asked):
                raise worker.Stopped(f"ccu: {name} is not allowed any more ({why})")

        worker.STILL.set(still)
        screen.CALLER.set(f"{client}/{self._session_id()}")
        return await super().call_tool(name, arguments)


def _allowed_hosts() -> list[str]:
    try:
        extra = [str(h) for h in (policy.load_policy().get("allowed_hosts") or [])]
    except Exception:  # noqa: BLE001 - our own names still work, or nobody could press stop
        extra = []
    return ["127.0.0.1:*", "localhost:*", "[::1]:*", *extra]


def build_mcp() -> FastMCP:
    hosts = _allowed_hosts()
    mcp = SecureFastMCP(
        SERVER_NAME,
        streamable_http_path="/mcp",
        # DNS-rebinding protection on: a web page can't reach the server through
        # a hostname it controls. Add your Tailscale name to policy.yaml
        # ``allowed_hosts`` (e.g. "mypc.tailnet.ts.net:*") if agents use it.
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
            allowed_origins=[f"http://{h}" for h in hosts] + [f"https://{h}" for h in hosts],
        ),
    )
    tools_desktop.register(mcp)
    tools_browser.register(mcp)
    hub.register(mcp, mcp._client_name, mcp._run)
    if sys.platform == "win32":
        from claude_computer_use.win import tools_windows

        # Also replaces desktop_calibrate/desktop_reset with Windows-safe versions.
        tools_windows.register(mcp)
    else:
        # The engine's desktop_reset closes windows on a nested agent desktop that
        # ccu does not run; on a real Linux session it would close the user's own
        # windows, so it is not exposed.
        mcp._tool_manager._tools.pop("desktop_reset", None)
    worker.offload(mcp, skip=hub.ALL)
    return mcp


mcp = build_mcp()
mcp_app = mcp.streamable_http_app()
# For the agents ccu started: nothing is kept between requests, so they can't use up everyone's sessions.
runs_app = StreamableHTTPSessionManager(mcp._mcp_server, stateless=True, security_settings=mcp.settings.transport_security)


async def mcp_door(scope, receive, send) -> None:
    if not scope.get("ccu.run"):
        await mcp_app(scope, receive, send)
    elif scope["method"] == "POST":
        await runs_app.handle_request(scope, receive, send)
    else:  # a stream that would stay open. Nothing is ever sent on it
        await Response(status_code=405, headers={"Allow": "POST"})(scope, receive, send)


@asynccontextmanager
async def lifespan(app: FastAPI):
    ping_task = asyncio.create_task(bridge.ping_loop())
    async with mcp.session_manager.run(), runs_app.run():
        try:
            yield
        finally:
            ping_task.cancel()
            try:
                await ping_task
            except asyncio.CancelledError:
                pass


class HostGuard:
    """Refuse requests for a host name that isn't ours (DNS rebinding), on every
    route and WebSocket, not only /mcp."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and not self._ok(scope):
            if scope["type"] == "websocket":
                await send({"type": "websocket.close", "code": 4401})
            else:
                await JSONResponse({"error": "wrong host"}, status_code=421)(scope, receive, send)
            return
        await self.app(scope, receive, send)

    @staticmethod
    def _ok(scope) -> bool:
        host = next((v.decode("latin-1") for k, v in scope["headers"] if k == b"host"), "")
        name, _port = api.split_host(host)
        return any(host == h or (h.endswith(":*") and name == h[:-2]) for h in _allowed_hosts())


app = FastAPI(title="Claude Computer Use", lifespan=lifespan)
api.install_errors(app)


def tool_names() -> list[str]:
    return [t.name for t in mcp._tool_manager.list_tools() if t.name not in hub.ALL]


# Added before the check of who is asking, so it runs after that. A patch can be 10 MB, and grows on the way.
app.add_middleware(api.BodyLimit, seconds=60, each=64,
                   paths={"/hub/": 256 * 1024, "/runner/": 32 * 1024 * 1024, "/v1/": api.MAX_BODY,
                          "/hook/": 4 * 1024 * 1024})


# The doors for ccu's own programs, and whose token opens them. "v1" is for the desktop app and the ccu command.
INNER = {"runner": "runner", "hub": "hub", "hook": "hook", "v1": "desktop"}


async def _between_us(request: Request, call_next, path: str, token: str):
    """Both sides prove that they have the token, and neither sends it. See proof.py."""
    query = request.scope.get("query_string") or b""
    asked = (request.scope.get("raw_path") or path.encode()) + (b"?" + query if query else b"")  # as it was sent
    nonce = proof.accept(token, request.method, asked.decode("latin-1"), request.headers) if policy.is_local(
        request.client.host if request.client else None, request.headers) else None
    if nonce is None:  # BodyLimit compares the body, once it knows that it isn't too big
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})
    status, raw, headers = 200, b"", {"content-type": "application/json"}
    if path.count("/") != 2 or not path.endswith("/hello"):
        try:
            r = await call_next(request)
            if r.headers.get("content-type", "").startswith("text/event-stream"):  # it never ends, so its start is signed
                r.headers[proof.PROOF] = proof.answer(token, nonce, r.status_code, b"")
                return r
            status, raw, headers = r.status_code, b"".join([c async for c in r.body_iterator]), dict(r.headers)
        except Exception:  # noqa: BLE001 - signed too, or it would look like a stranger's answer
            logging.getLogger("uvicorn.error").exception("ccu: %s failed", path)
            status, raw = 500, b'{"error": "ccu had a problem"}'
    return Response(raw, status, headers={**headers, proof.PROOF: proof.answer(token, nonce, status, raw)})


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    peer = request.client.host if request.client else None
    path = request.scope["path"]  # request.url is put together from the Host header, which the caller picks
    if not policy.peer_allowed(peer):
        return JSONResponse(status_code=403, content={"error": "Forbidden"})
    # A web page always sends Origin on these; our own programs never do. /mcp checks its own list.
    if "origin" in request.headers and not path.startswith("/mcp"):
        return JSONResponse(status_code=403, content={"error": "Forbidden"})
    if path == "/health":
        return await call_next(request)
    if (role := path.split("/")[1]) in INNER:
        return await _between_us(request, call_next, path, role_token(INNER[role]))
    if policy.resolve_client(_bearer(request.headers), peer, request.headers) is None:
        if not (path == "/mcp" and policy.is_local(peer, request.headers)
                and hub.get_broker().talk.run_of(_bearer(request.headers))):
            return JSONResponse(
                status_code=401,
                content={"error": "Unauthorized", "message": "Invalid or missing bearer token"},
            )
        request.scope["ccu.run"] = True
    return await call_next(request)


@app.get("/health")
async def health():
    try:
        platform = await asyncio.wait_for(asyncio.to_thread(session.compositor_hint), timeout=2.0)
    except asyncio.TimeoutError:
        platform = "detect-timeout"
    except Exception as exc:  # noqa: BLE001
        platform = f"detect-error: {exc}"
    return {
        "status": "ok",
        "service": "ccu",
        "version": __version__,
        "platform": platform,
        "extension_connected": bridge.connected,
    }


app.add_middleware(HostGuard)  # added last, so it looks at a request first


@app.websocket("/ws/extension")
async def ws_extension(websocket: WebSocket):
    await bridge.handle(websocket)


def _whole_core():
    """Core with the hub, remote access and screen attached. Made on first use, never on import."""
    hub.get_broker()
    access.get_remote()
    device_api.pairing(get_core()).check = access.check_pairing
    return get_core()


app.include_router(api.router(_whole_core, lambda _r: "desktop", tool_names))
hub.install(app)
app.include_router(access.hub_routes())
app.include_router(access.owner_routes(lambda _r: "desktop"))


@app.post("/v1/requests/{rid}/deny")
async def deny_request(rid: str):
    get_core().dismiss(rid, "desktop")
    return {"status": "denied"}


@app.post("/v1/pair/start")
async def pair_start():
    access.check_pairing()
    ip = await asyncio.to_thread(listeners.tailscale_ip)
    return {**device_api.pairing(_whole_core()).start(), "host": ip, "port": listeners.DEVICE_PORT,
            "fingerprint": listeners.certificate().fingerprint}


@app.post("/v1/devices/{device_id}/remove")
async def remove_phone(device_id: str):
    core = get_core()
    phones = core.registry.list()
    device = next((d for d in phones if d["id"] == device_id), None)
    if device is None:
        raise CoreError("no such phone")
    if len(phones) == 1:
        raise CoreError("This is your only phone. Pair another first, or run `ccu reset-phones` as administrator")

    def done(outcome: str) -> None:
        if outcome == "approved":
            if len(core.registry.list()) == 1:
                raise CoreError("This is your only phone now, so it was kept")
            core.registry.remove(device_id)

    added = time.strftime("%Y-%m-%d %H:%M", time.localtime(device["added"]))
    rid = core.request(kind="remove_phone", actor="desktop", target=device["name"], ttl=600, on_done=done,
                       message=f"Remove the phone {device['name']} (check code {devices.mark(device['approval_key'])}, "
                               f"added {added}). It can't approve anything after this.")
    return {"status": "awaiting_approval", "id": rid}


@app.post("/v1/connect")
async def connect_app(request: Request):
    body = await api.json_body(request)
    return connect.connect(_whole_core(), "desktop", body.get("name"), body.get("on", True))


@app.post("/v1/folder")
async def check_folder(request: Request):
    body = await api.json_body(request)
    return await asyncio.to_thread(steps.folder, body.get("path"))


@app.post("/v1/team")
async def first_agents(request: Request):
    body = await api.json_body(request)
    return await asyncio.to_thread(together.ask, _whole_core(), "desktop", body.get("kinds"), body.get("folder"),
                                   body.get("rule"), body.get("windows", False), body.get("check", False), body.get("run_as"))


_setup = Setup(lambda: bridge.connected, lambda: _whole_core().notify())


@app.get("/v1/setup")
async def setup_scan():
    return await asyncio.to_thread(_setup.scan)


@app.post("/v1/setup/{action}")
async def setup_start(action: str):
    try:
        await asyncio.to_thread(_setup.start, action)
    except (ValueError, OSError) as exc:
        raise CoreError(str(exc)) from None
    return {"status": "started"}


# Mounted last so /health and /ws/extension win routing.
app.mount("/", mcp_door)

_TAILSCALE = [ipaddress.ip_network("100.64.0.0/10"), ipaddress.ip_network("fd7a:115c:a1e0::/48")]


def check_bind(host: str, pol: dict | None = None) -> None:
    """Refuse 0.0.0.0, a LAN or a public address unless explicitly allowed."""
    pol = pol or policy.load_policy()
    if host == "localhost":
        return
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        raise SystemExit(f"ccu: refusing to bind {host!r}: use an IP address") from None
    if ip.is_loopback or any(ip in n for n in _TAILSCALE):
        return
    if pol.get("allow_public_bind"):
        print(f"ccu: WARNING binding {host}, which is not loopback or Tailscale", flush=True)
        return
    raise SystemExit(
        f"ccu: refusing to bind {host}: only 127.0.0.1 or a Tailscale address (100.x) is allowed. "
        "Set allow_public_bind: true in policy.yaml to override (not recommended)."
    )


async def _serve_all(host: str, port: int) -> None:
    import uvicorn

    check_bind(host)
    # access_log=False: keeps the extension's ?token= out of logs.
    main_server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning",
                                                access_log=False, proxy_headers=False))
    phone_app = device_api.build_app(_whole_core(), tool_names)
    hub.install_owner(phone_app)
    phone_app.include_router(access.owner_routes(lambda r: r.state.device))
    phone_app.include_router(access.phone_routes())
    remote = asyncio.create_task(access.supervise())
    runner = asyncio.create_task(hub.RunnerProcess(hub.get_broker(), port).supervise())
    phone = asyncio.create_task(listeners.supervise(
        listeners.tailscale_ip, lambda ip: listeners.serve_device(phone_app, ip)))
    print(f"ccu v{__version__} listening on http://{host}:{port}/mcp", flush=True)
    try:
        await main_server.serve()
    finally:
        for task in (remote, phone, runner):
            task.cancel()
        await asyncio.gather(remote, phone, runner, return_exceptions=True)


def main() -> None:
    cfg = load_config()
    asyncio.run(_serve_all(cfg["host"], int(cfg["port"])))


if __name__ == "__main__":
    main()

"""Claude Computer Use (ccu) MCP server.

One local process that hosts:

  /mcp            MCP over streamable HTTP (Claude Code connects here)
  /ws/extension   WebSocket for the "CCU Bridge" Chrome extension
  /health         unauthenticated liveness check

Everything except /health requires ``Authorization: Bearer <token>`` (or
``?token=`` for the extension WebSocket). The token lives in ~/.ccu/config.yaml.
Binds 127.0.0.1 only.
"""

from __future__ import annotations

import sys

if sys.platform == "win32":
    # Must run before any engine import: getuid shim, Linux-only import stubs,
    # and rebinding the primitives to the Win32 backend.
    from claude_computer_use import platform_boot  # noqa: F401

import asyncio  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

from fastapi import FastAPI, Request, WebSocket  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from mcp.server.fastmcp import FastMCP  # noqa: E402
from mcp.server.transport_security import TransportSecuritySettings  # noqa: E402

from claude_computer_use import __version__, auth, session, tools_browser, tools_desktop  # noqa: E402
from claude_computer_use.browser_bridge import bridge  # noqa: E402
from claude_computer_use.config import load_config  # noqa: E402

SERVER_NAME = "ccu"


def build_mcp() -> FastMCP:
    mcp = FastMCP(
        SERVER_NAME,
        streamable_http_path="/mcp",
        # Localhost-only + bearer token; Host-header checks would only get in the
        # way of 127.0.0.1 vs localhost spellings.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    tools_desktop.register(mcp)
    tools_browser.register(mcp)
    if sys.platform == "win32":
        from claude_computer_use.win import tools_windows

        # Also replaces desktop_calibrate/desktop_reset with Windows-safe versions.
        tools_windows.register(mcp)
    else:
        # The engine's desktop_reset closes windows on a nested agent desktop that
        # ccu does not run; on a real Linux session it would close the user's own
        # windows, so it is not exposed.
        mcp._tool_manager._tools.pop("desktop_reset", None)
    return mcp


mcp = build_mcp()
mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    ping_task = asyncio.create_task(bridge.ping_loop())
    async with mcp.session_manager.run():
        try:
            yield
        finally:
            ping_task.cancel()
            try:
                await ping_task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="Claude Computer Use", lifespan=lifespan)


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    if request.url.path == "/health" or request.method == "OPTIONS":
        return await call_next(request)
    if not auth.request_ok(request):
        return JSONResponse(
            status_code=401,
            content={"error": "Unauthorized", "message": "Invalid or missing bearer token"},
        )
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


@app.websocket("/ws/extension")
async def ws_extension(websocket: WebSocket):
    await bridge.handle(websocket)


# Mounted last so /health and /ws/extension win routing.
app.mount("/", mcp_app)


def main() -> None:
    import uvicorn

    cfg = load_config()
    host, port = cfg["host"], int(cfg["port"])
    print(f"ccu v{__version__} listening on http://{host}:{port}/mcp", flush=True)
    # access_log=False: the ?token= fallback would otherwise put the token in logs.
    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()

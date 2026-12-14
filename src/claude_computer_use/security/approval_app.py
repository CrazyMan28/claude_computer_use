"""The phone approval page and its API, served on its own port.

This app never serves /mcp, and the MCP app never serves these routes, so an
agent token can't approve its own requests and the approver token can't call
tools. Open ``/approve`` on your phone (over Tailscale), paste the pairing link
from ``ccu approver pair`` once, and add it to your home screen.

From the phone you can: approve or deny waiting calls (once or always), turn the
kill switch on or off, enable or disable a client, and set allow/ask/deny per
tier and per tool. You can't create clients or tokens from the phone; that
stays on the PC (``ccu client add``).
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from importlib import resources
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

from claude_computer_use.security import audit, policy
from claude_computer_use.security.approvals import hub
from claude_computer_use.security.tiers import tier_of

SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                               "script-src 'self'; connect-src 'self'; frame-ancestors 'none'",
}
_FAILS: dict[str, deque] = defaultdict(deque)
MAX_FAILS_PER_MINUTE = 5


def _asset(name: str) -> str:
    return resources.files("claude_computer_use.security").joinpath("web", name).read_text(encoding="utf-8")


def _locked_out(ip: str) -> bool:
    q = _FAILS[ip]
    now = time.time()
    while q and q[0] < now - 60:
        q.popleft()
    return len(q) >= MAX_FAILS_PER_MINUTE


def build_app(tool_names: Callable[[], list[str]]) -> FastAPI:
    app = FastAPI(title="ccu approvals", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        ip = request.client.host if request.client else ""
        if not policy.peer_allowed(ip):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        if request.url.path.startswith("/api/"):
            if _locked_out(ip):
                return JSONResponse({"error": "too many attempts"}, status_code=429)
            auth = request.headers.get("Authorization", "")
            token = auth[7:] if auth.lower().startswith("bearer ") else ""
            if not policy.approver_token_ok(token):
                _FAILS[ip].append(time.time())
                return JSONResponse({"error": "unauthorized"}, status_code=401)
        resp = await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            resp.headers[k] = v
        return resp

    @app.get("/approve")
    async def page():
        return Response(_asset("approve.html"), media_type="text/html; charset=utf-8")

    @app.get("/approve/app.js")
    async def js():
        return Response(_asset("approve.js"), media_type="text/javascript; charset=utf-8")

    @app.get("/approve/app.css")
    async def css():
        return Response(_asset("approve.css"), media_type="text/css; charset=utf-8")

    @app.get("/approve/manifest.webmanifest")
    async def manifest():
        return JSONResponse({
            "name": "ccu approvals", "short_name": "ccu", "start_url": "/approve",
            "display": "standalone", "background_color": "#111111", "theme_color": "#111111",
        }, media_type="application/manifest+json")

    @app.get("/api/state")
    async def state():
        pol = policy.load_policy()
        clients = {
            name: {
                "enabled": c.get("enabled", True),
                "expires_at": c.get("expires_at"),
                "loopback_only": bool(c.get("loopback_only")),
                "tiers": c.get("tiers") or {},
                "tools": c.get("tools") or {},
            }
            for name, c in pol["clients"].items()
        }
        return {
            "kill_switch": bool(pol.get("kill_switch")),
            "timeout": int(pol.get("approval_timeout_seconds", 60)),
            "pending": hub.pending(),
            "clients": clients,
            "tools": {t: tier_of(t) for t in sorted(tool_names())},
        }

    @app.post("/api/decide")
    async def decide(request: Request):
        body = await request.json()
        ok = hub.decide(str(body.get("id", "")), bool(body.get("approve")), bool(body.get("remember")))
        return JSONResponse({"ok": ok}, status_code=200 if ok else 404)

    @app.post("/api/kill")
    async def kill(request: Request):
        body = await request.json()
        on = bool(body.get("on"))
        policy.set_kill_switch(on)
        denied = hub.deny_all() if on else 0
        audit.record("phone", "kill_switch", "on" if on else "off", f"{denied} waiting calls denied")
        return {"kill_switch": on}

    @app.post("/api/client/{name}")
    async def set_client(name: str, request: Request):
        body = await request.json()
        try:
            c = policy.set_rules(
                name,
                tiers=body.get("tiers"),
                tools=body.get("tools"),
                enabled=body.get("enabled"),
            )
        except KeyError:
            return JSONResponse({"error": "no such client"}, status_code=404)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        audit.record("phone", "policy", "changed", f"client {name}", body)
        return {"tiers": c.get("tiers"), "tools": c.get("tools"), "enabled": c.get("enabled", True)}

    @app.get("/api/audit")
    async def audit_tail(limit: int = 50):
        return {"entries": list(reversed(audit.tail(max(1, min(limit, 500)))))}

    return app

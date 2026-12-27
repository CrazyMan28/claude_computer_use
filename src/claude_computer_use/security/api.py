"""The /v1 routes shared by the desktop app and the phone.

The desktop app calls them on loopback with the desktop token. It can read,
tighten, deny and *ask* for more access, never approve. The phone calls them
through ``device_api``, which adds signing in and approving.
"""

from __future__ import annotations

import asyncio
import base64
import ipaddress
import re
import time
from typing import Callable, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from claude_computer_use import __version__, proof
from claude_computer_use.security import audit, devices, policy
from claude_computer_use.security.core import Core, CoreError
from claude_computer_use.security.sockets import Uploads
from claude_computer_use.security.tiers import tier_of

MAX_BODY = 64 * 1024
_CLIENT_FIELDS = ("enabled", "expires_at", "loopback_only", "tiers", "tools")


def split_host(host: str) -> tuple[str, Optional[str]]:
    """A Host header's name and port. A port that isn't a plain number stays part of the name."""
    m = re.fullmatch(r"(.*):([0-9]{1,5})", host)
    return (m[1], m[2]) if m else (host, None)


def is_address(host: str) -> bool:
    try:
        ipaddress.ip_address(split_host(host)[0].removeprefix("[").removesuffix("]"))
        return True
    except ValueError:
        return False


class BodyLimit:
    """Refuse big and slow bodies before anything reads them. ``paths`` limits it to those, each with its own size."""

    def __init__(self, app, limit: int = MAX_BODY, seconds: float = 15, each: int = 8,
                 paths: Optional[dict[str, int]] = None) -> None:
        self.app, self.each, self.paths = app, each, paths or {"/": limit}
        self.uploads = Uploads(limit, seconds)

    async def __call__(self, scope, receive, send):
        part = next((p for p in self.paths if scope["type"] == "http" and scope["path"].startswith(p)), None)
        if part is None:
            return await self.app(scope, receive, send)
        who = f"{(scope.get('client') or [''])[0]} {part}"
        body = await self.uploads.read(receive, who, self.each, limit=self.paths[part])
        if isinstance(body, int):
            return await JSONResponse({"error": {413: "too big", 408: "too slow"}.get(body, "slow down")}, body,
                                      headers={"Connection": "close"})(scope, receive, send)
        signed = next((v for k, v in scope["headers"] if k == proof.BODY.encode()), None)
        if signed is not None and signed != proof.digest(body).encode():
            return await JSONResponse({"error": "Unauthorized"}, 401)(scope, receive, send)
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)


async def json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except (ValueError, UnicodeDecodeError):
        raise CoreError("expected JSON") from None
    if not isinstance(body, dict):
        raise CoreError("expected a JSON object")
    return body


def state(core: Core, me: str, tools: list[str]) -> dict:
    pol = policy.load_policy()
    out = {
        "me": me, "now": time.time(), "computer": {"id": core.computer_id, "version": __version__},
        "locked": bool(pol.get("kill_switch")), "revision": policy.revision(pol),
        "requests": [{**w, "raw": base64.b64encode(core.raw(w["id"])).decode()} for w in core.waiting()],
        "clients": {n: {k: c.get(k) for k in _CLIENT_FIELDS} for n, c in pol["clients"].items()},
        "tools": {t: tier_of(t) for t in sorted(tools)},
        "phones": [{**{k: d[k] for k in ("id", "name", "added")}, "mark": devices.mark(d["approval_key"])}
                   for d in core.registry.list()],
    }
    for name, fn in core.state_parts.items():
        out[name] = fn()
    return out


async def event_stream(core: Core, heartbeat: float = 25, look: float = 3):
    """Server-sent events. "changed" means: fetch /v1/state again."""
    loop, wake = asyncio.get_running_loop(), asyncio.Event()
    off = core.on_event(lambda: loop.call_soon_threadsafe(wake.set))

    def steps():  # `ccu isolate` is another program, so what it did has to be looked for
        return core.state_parts.get("steps", list)()

    try:
        yield "event: ready\ndata: {}\n\n"
        seen, said = steps(), time.monotonic()
        while True:
            try:
                await asyncio.wait_for(wake.wait(), look)
                wake.clear()
            except asyncio.TimeoutError:
                if steps() == seen:
                    if time.monotonic() - said >= heartbeat:
                        said = time.monotonic()
                        yield ": still here\n\n"
                    continue
            seen, said = steps(), time.monotonic()
            yield "event: changed\ndata: {}\n\n"
    finally:
        off()


def router(core_of: Callable[[], Core], who: Callable[[Request], str],
           tools: Callable[[], list[str]]) -> APIRouter:
    r = APIRouter(prefix="/v1")

    @r.get("/state")
    async def get_state(request: Request):
        return state(core_of(), who(request), tools())

    @r.get("/audit")
    async def get_audit(limit: int = 50):
        return {"entries": list(reversed(audit.tail(max(1, min(limit, 500)))))}

    @r.get("/events")
    async def events():
        return StreamingResponse(event_stream(core_of()), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store"})

    @r.post("/change")
    async def change(request: Request):
        return core_of().change(who(request), await json_body(request))

    @r.post("/stop")
    async def stop(request: Request):
        return core_of().stop_everything(who(request))

    @r.get("/requests/{rid}")
    async def outcome(rid: str):
        status = core_of().outcome(rid)
        if not status:
            return JSONResponse({"error": "unknown request"}, status_code=404)
        why = core_of().failure(rid)
        return {"status": status, **({"why": why} if why else {})}

    return r


def install_errors(app) -> None:
    @app.exception_handler(CoreError)
    async def refused(_request, exc):
        return JSONResponse({"error": str(exc)}, status_code=400)

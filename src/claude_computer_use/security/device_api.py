"""What a paired phone can reach, over TLS on this computer's Tailscale address.

Pairing needs a one-use code from the computer's own screen. Signing in proves
the session key. Approving needs the approval key, which the phone only unlocks
with a fingerprint.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from typing import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from claude_computer_use.security import api, audit, devices, policy
from claude_computer_use.security.api import event_stream  # noqa: F401 - part of this module's surface
from claude_computer_use.security.core import Core, CoreError
from claude_computer_use.security.devices import load_public_key
from claude_computer_use.security.signing import verify_b64

CODE_TTL = 300
MAX_GUESSES = 5
CHALLENGE_TTL = 60
SESSION_TTL = 3600
OPEN = {"/v1/pair", "/v1/pair/status", "/v1/login", "/v1/login/challenge"}


def login_input(computer: str, device: str, challenge: str) -> bytes:
    return f"ccu-login-v1\n{computer}\n{device}\n{challenge}".encode()


class Pairing:
    """One live code at a time, for five minutes, five guesses, one use."""

    def __init__(self, core: Core) -> None:
        self.core = core
        self._hash, self._expires, self._guesses = "", 0.0, 0
        self._pending: dict[str, dict] = {}
        self.check: Callable[[], None] = lambda: None  # raises while phones may not be paired

    def start(self) -> dict:
        code = secrets.token_urlsafe(24)
        self._hash, self._expires, self._guesses = _h(code), time.time() + CODE_TTL, 0
        audit.record("desktop", "pairing", "opened")
        return {"code": code, "expires": self._expires, "computer": self.core.computer_id}

    def cancel(self) -> None:
        self._hash = ""

    def _use(self, code: str) -> None:
        live = self._hash and time.time() < self._expires and self._guesses < MAX_GUESSES
        if not live or not hmac.compare_digest(self._hash, _h(code)):
            self._guesses += 1
            raise PermissionError
        self._hash = ""

    def finish(self, body: dict) -> tuple[int, dict]:
        self.check()
        self._use(str(body.get("code", "")))
        name = "".join(c for c in str(body.get("name")) if c.isprintable())[:60] if body.get("name") else "Phone"
        keys = str(body.get("approval_key", "")), str(body.get("session_key", ""))
        try:
            for k in keys:
                load_public_key(k)
        except ValueError as exc:
            raise CoreError(str(exc)) from None
        reg = self.core.registry
        if not reg.list():
            device = self._add(name, keys)
            audit.record(device, "pairing", "done", "first phone")
            self.core.notify()
            return 200, {"device": device, "computer": self.core.computer_id}
        poll = secrets.token_urlsafe(24)
        slot = {"device": None}

        def done(outcome: str) -> None:
            if outcome == "approved":
                self.check()
                slot["device"] = self._add(name, keys)

        mark = devices.mark(keys[0])
        rid = self.core.request(
            kind="pair_phone", actor="desktop", target=name, ttl=CODE_TTL, on_done=done,
            message=f"Add another phone, {name} (check code {mark}). It will be able to approve everything, like this one.")
        slot["request"] = rid
        self._pending = {**dict(list(self._pending.items())[-9:]), _h(poll): slot}
        return 202, {"request": rid, "poll": poll, "computer": self.core.computer_id, "mark": mark}

    def _add(self, name, keys) -> str:
        try:
            return self.core.registry.add(name, *keys)
        except ValueError as exc:
            raise CoreError(str(exc)) from None

    def status(self, poll: str) -> dict:
        slot = self._pending.get(_h(poll))
        if slot is None:
            raise PermissionError
        return {"status": self.core.outcome(slot["request"]), "device": slot["device"]}


class Sessions:
    def __init__(self, core: Core) -> None:
        self.core = core
        self._challenges: dict[str, tuple[str, float]] = {}
        self._sessions: dict[str, tuple[str, float]] = {}

    def challenge(self, device: str) -> dict:
        now = time.time()
        self._challenges = {c: v for c, v in list(self._challenges.items())[-99:] if v[1] > now}
        c = secrets.token_urlsafe(24)
        # The same answer for an unknown device, so this can't be used to find one.
        self._challenges[c] = (device, now + CHALLENGE_TTL)
        return {"challenge": c, "computer": self.core.computer_id}

    def login(self, device: str, challenge: str, signature: str) -> dict:
        who, until = self._challenges.pop(challenge, ("", 0))
        d = self.core.registry.get(device)
        if (d is None or who != device or time.time() >= until or not verify_b64(
                d["session_key"], signature, login_input(self.core.computer_id, device, challenge))):
            raise PermissionError
        now = time.time()
        self._sessions = {t: s for t, s in self._sessions.items() if s[1] > now}
        token = secrets.token_urlsafe(32)
        self._sessions[_h(token)] = (device, now + SESSION_TTL)
        return {"token": token, "expires": now + SESSION_TTL}

    def device(self, token: str) -> str | None:
        device, until = self._sessions.get(_h(token), ("", 0))
        return device if time.time() < until and self.core.registry.get(device) else None


def _h(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def pairing(core: Core) -> Pairing:
    if core.pairing is None:
        core.pairing = Pairing(core)
    return core.pairing


def build_app(core: Core, tools=lambda: []) -> FastAPI:
    app = FastAPI(title="ccu phone", docs_url=None, redoc_url=None, openapi_url=None)
    sessions = Sessions(core)
    api.install_errors(app)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        peer = request.client.host if request.client else None
        if not policy.peer_allowed(peer) or policy.proxied(request.headers) or "origin" in request.headers:
            return JSONResponse({"error": "forbidden"}, status_code=403)
        if not api.is_address(request.headers.get("host", "")):  # a name could be pointed here by someone else
            return JSONResponse({"error": "wrong host"}, status_code=421)
        if request.scope["path"] not in OPEN:
            auth = request.headers.get("Authorization", "")
            device = sessions.device(auth[7:]) if auth.startswith("Bearer ") else None
            if device is None:
                return JSONResponse({"error": "sign in"}, status_code=401)
            request.state.device = device
        return await call_next(request)

    app.add_middleware(api.BodyLimit)

    @app.post("/v1/pair")
    async def pair(request: Request):
        try:
            status, body = pairing(core).finish(await api.json_body(request))
        except PermissionError:
            return JSONResponse({"error": "That code is wrong, used or too old. Make a new one."}, status_code=403)
        return JSONResponse(body, status_code=status)

    @app.post("/v1/pair/status")
    async def pair_status(request: Request):
        try:
            return pairing(core).status(str((await api.json_body(request)).get("poll", "")))
        except PermissionError:
            return JSONResponse({"error": "unknown pairing"}, status_code=403)

    @app.post("/v1/login/challenge")
    async def challenge(request: Request):
        return sessions.challenge(str((await api.json_body(request)).get("device", "")))

    @app.post("/v1/login")
    async def login(request: Request):
        b = await api.json_body(request)
        try:
            return sessions.login(*(str(b.get(k, "")) for k in ("device", "challenge", "signature")))
        except PermissionError:
            return JSONResponse({"error": "sign-in failed"}, status_code=401)

    @app.post("/v1/requests/{rid}/resolve")
    async def resolve(rid: str, request: Request):
        b = await api.json_body(request)
        return core.resolve(rid, request.state.device, str(b.get("decision", "")), str(b.get("signature", "")))

    app.include_router(api.router(lambda: core, lambda r: r.state.device, tools))
    return app

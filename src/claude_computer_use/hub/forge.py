"""Forge as an agent, through the device API its phone app uses.

Forge runs as the owner, on the real folder, under its own permission settings.
Its device token therefore stays in core and never goes near the runner. What
Forge would ask on screen is also sent to the owner's phone.
"""

from __future__ import annotations

import json
import os
import queue
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from claude_computer_use import config as cfgmod
from claude_computer_use.hub.broker import HubError
from claude_computer_use.security.listeners import is_tailscale

MAX_REPLY = 32 * 1024 * 1024
DOWN = "Forge isn't answering. Open Forge and turn on phone access in its settings"


def allowed_host(host: str) -> bool:
    return is_tailscale(host)


def _file() -> Path:
    return cfgmod.config_dir() / "forge.json"


def paired() -> bool:
    return _file().exists()


def _post(host: str, port: int, path: str, body: dict, token: str = "") -> dict:
    if not allowed_host(host):
        raise HubError("Forge must be on your Tailscale network")
    at = f"[{host}]" if ":" in host else host
    req = urllib.request.Request(f"http://{at}:{port}{path}", data=json.dumps(body).encode(), headers={
        "Content-Type": "application/json", **({"Authorization": f"Bearer {token}"} if token else {})})

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a):
            return None

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    try:
        with opener.open(req, timeout=20) as r:
            got = json.loads(r.read(MAX_REPLY))
    except urllib.error.HTTPError as exc:
        try:
            why = str(json.loads(exc.read(10_000))["error"])[:200]
        except (ValueError, KeyError, TypeError):
            why = f"Forge answered {exc.code}"
        raise HubError(why) from None
    except (OSError, ValueError):
        raise HubError(DOWN) from None
    if not isinstance(got, dict):
        raise HubError(DOWN)
    return got


def pair(link: str) -> None:
    """``link`` is the forge://pair link Forge shows next to its QR code."""
    try:
        u = urlsplit(link.strip())
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        host, port, code = q["h"], int(q["p"]), q["c"]
        if (u.scheme, u.netloc) != ("forge", "pair") or not 0 < port < 65536:
            raise ValueError
    except (KeyError, ValueError):
        raise HubError("That isn't a Forge pairing link. In Forge, open Settings, Phone access, and copy it") from None
    token = _post(host, port, "/pair", {"code": code, "deviceName": "ccu hub"}).get("token")
    if not isinstance(token, str):
        raise HubError(DOWN)
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"host": host, "port": port, "token": token}, f)


def _rpc(method: str, *args):
    try:
        c = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise HubError("Forge isn't connected. Run: ccu pair-forge") from None
    got = _post(c["host"], c["port"], "/rpc", {"method": method, "args": list(args)}, c["token"])
    if not got.get("ok"):
        raise HubError(str(got.get("error") or "Forge refused")[:300])
    return got.get("result")


class _Stopped(Exception):
    pass


class _Job:
    def __init__(self) -> None:
        self.orders: queue.Queue = queue.Queue()
        self.stop = threading.Event()
        self.sid = None
        self.busy = False  # Forge may be doing something

    def rpc(self, method: str, *args):
        """Every call but the stop itself: nothing more goes out once the run was stopped."""
        if self.stop.is_set():
            raise _Stopped
        return _rpc(method, *args)

    def halt(self, tries: int = 1, wait: float = 1.0) -> bool:
        for i in range(tries):
            try:
                _rpc("agent:stop", self.sid)
                return True
            except HubError:
                if i + 1 < tries:
                    time.sleep(wait)
        return False


class Bridge:
    """Does for Forge runs what the runner does for the others."""

    def __init__(self, broker, every: float = 1.0) -> None:
        self.broker, self.every = broker, every
        self._runs: dict[str, _Job] = {}

    def handle(self, cmd: dict) -> None:
        """Never blocks: the broker calls this while holding its lock."""
        run = cmd["run"]
        if cmd["cmd"] == "start":
            job = self._runs[run] = _Job()
            threading.Thread(target=self._run, args=(run, cmd, job), daemon=True).start()
        elif job := self._runs.get(run):
            job.orders.put(cmd)
            if cmd["cmd"] == "stop":
                job.stop.set()
                if job.sid:  # at once, because the run's own thread may be waiting for a slow answer
                    threading.Thread(target=job.halt, daemon=True).start()

    def _run(self, run: str, start: dict, job: _Job) -> None:
        def emit(type_: str, **kw) -> None:
            self.broker.events([{"run": run, "type": type_, **kw}])

        try:
            job.sid = job.rpc("sessions:create", {"projectDir": start["path"]})["id"]
            emit("started")
            self._talk(job, start["message"], emit)
        except _Stopped:
            pass
        except (HubError, KeyError, TypeError, AttributeError) as exc:
            emit("exited", ok=False, why=str(exc) if isinstance(exc, HubError) else "Forge sent something unexpected")
        finally:
            self._runs.pop(run, None)
            if job.sid and not job.halt(3, self.every) and job.busy:
                emit("not_stopped", why="Forge did not confirm the stop, so it may still be running. Look in Forge")

    def _talk(self, job: _Job, message: str, emit) -> None:
        seen, asked, sid = 0, set(), job.sid
        ran, sent, job.busy = False, time.monotonic(), True
        job.rpc("agent:send", sid, message)
        while True:
            try:
                cmd = job.orders.get(timeout=self.every)
            except queue.Empty:
                cmd = None
            if cmd:
                if cmd["cmd"] == "send":
                    ran, sent, job.busy = False, time.monotonic(), True
                    job.rpc("agent:send", sid, cmd["message"])
                elif cmd["cmd"] == "answer":
                    job.rpc("agent:approval", cmd["ask"], "approve" if cmd["allow"] else "deny")
            if job.stop.is_set():
                raise _Stopped
            if not job.busy:
                continue
            for a in job.rpc("agent:pendingApprovals") or []:
                if a.get("sessionId") == sid and a["requestId"] not in asked:
                    asked.add(a["requestId"])
                    emit("ask", ask=a["requestId"], what=f"{a.get('tool')}: {a.get('summary')}")
            running = bool(job.rpc("agent:running", sid))
            ran = ran or running
            messages = job.rpc("sessions:get", sid)["messages"]
            if not running:
                seen = self._say(messages, seen, len(messages), emit)
            else:  # the last one may still be growing
                seen = self._say(messages, seen, len(messages) - 1, emit)
            if not running and (ran or time.monotonic() - sent > 3):
                job.busy = False
                emit("turn_done")

    @staticmethod
    def _say(messages: list, start: int, end: int, emit) -> int:
        for m in messages[start:max(start, end)]:
            if m.get("role") != "assistant":
                continue
            content = m.get("content")
            for b in [{"type": "text", "text": content}] if isinstance(content, str) else content or []:
                if b.get("type") == "text" and b.get("text"):
                    emit("output", kind="text", text=b["text"][:20_000])
                elif b.get("type") == "tool_use":
                    emit("output", kind="tool", text=str(b.get("name")))
        return max(start, end)

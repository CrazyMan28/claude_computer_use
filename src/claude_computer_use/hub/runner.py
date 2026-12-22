"""The process that actually runs agents. It takes orders only from core.

It asks core for work, reports back, and holds no permissions of its own. If
core goes quiet, every run is killed.
"""

from __future__ import annotations

import base64
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

from claude_computer_use.hub import agents
from claude_computer_use.hub.contain import Contained, clean_env
from claude_computer_use.hub.workspace import Workspace, WorkspaceError

MAX_LINE = 8 * 1024 * 1024
GRACE = 30  # core ends a run at its time limit; this is for when core's order never comes


class Session:
    def __init__(self, runner: "Runner", cmd: dict) -> None:
        self.runner, self.cmd, self.id = runner, cmd, cmd["run"]
        self.ws: Workspace | None = None
        self.proc: Contained | None = None
        self.adapter: agents.Adapter | None = None
        self._asks: dict[str, Callable[[bool], None]] = {}
        self._write_lock = threading.Lock()
        self._stopping = self._kept = False
        self.ends: float | None = None
        self._why = ""
        self.thread = threading.Thread(target=self._run, daemon=True)

    def emit(self, type_: str, **kw) -> None:
        self.runner.emit({"run": self.id, "type": type_, **kw})

    def _run(self) -> None:
        ok = False
        try:
            self._launch()
            ok = self._read() and not self._why
        except (WorkspaceError, OSError, KeyError) as exc:
            self._why = self._why or str(exc)
        except Exception as exc:  # noqa: BLE001 - a broken agent must not take the runner down
            self._why = self._why or f"unexpected {type(exc).__name__}"
        finally:
            if self.proc:
                self.proc.kill()
                self._diff(last=True)
            self.emit("exited", ok=ok, why=self._why)
            if self.ws and not self._kept:
                self.ws.remove()
            self.runner.forget(self.id)

    def _launch(self) -> None:
        kind = self.cmd["kind"]
        base, cls = agents.command(kind), agents.ADAPTERS.get(kind)
        if not base or cls is None:
            raise WorkspaceError(f"{kind} is not installed for this account")
        self.ws = Workspace.create(self.runner.root / self.id, self.runner.link.bundle(self.id))
        if self._stopping:
            raise WorkspaceError("stopped")
        env, key = cls.env(self.runner.homes / self.cmd["agent"]), self.cmd.get("talk")
        if key:
            env[agents.KEY] = key
        self.proc = Contained(cls.argv(base, self.runner.link.mcp if key else None), cwd=self.ws.work, env=clean_env(env))
        self.adapter = cls(self.ws.work, self.cmd["tests"], self._write,
                           lambda kind, text: self.emit("output", kind=kind, text=text[:20_000]),
                           self._ask, self._turn_done, self._fail, talks=bool(key))
        if self._stopping:  # stop() may have looked before there was a process
            self.proc.kill()
        self.ends = time.monotonic() + 60 * self.cmd["minutes"] + GRACE
        self.emit("started")
        self.adapter.begin(self.cmd["message"])

    def _read(self) -> bool:
        while line := self.proc.stdout.readline(MAX_LINE):
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if isinstance(m, dict):
                self.adapter.receive(m)
        code = self.proc.wait(5)
        if code and not self._why and not self._stopping:
            self._why = f"it ended with code {code}"
        return code == 0

    def _write(self, m: dict) -> None:
        with self._write_lock:
            try:
                self.proc.stdin.write(json.dumps(m) + "\n")
                self.proc.stdin.flush()
            except (OSError, ValueError):
                pass  # it's gone; _read will notice

    def _ask(self, what: str, answer: Callable[[bool], None]) -> None:
        key = secrets.token_hex(8)
        self._asks[key] = answer
        self.emit("ask", ask=key, what=what)

    def _diff(self, last: bool = False) -> None:
        try:
            self.emit("diff", b64=base64.b64encode(self.ws.diff()).decode())
        except (WorkspaceError, OSError) as exc:
            why = f"The changes could not be made into a patch ({exc})."
            if last:
                self.ws.keep()
                self._kept = True
                why += f" The files stay in {self.ws.work} for a week"
            self.emit("diff", error=why)

    def _turn_done(self) -> None:
        self._diff()
        self.emit("turn_done")

    def _fail(self, why: str) -> None:
        self._why = why
        self.proc.kill()

    def text(self, message: str) -> None:
        if self.adapter:
            self.adapter.text(message)

    def answer(self, key: str, allow: bool) -> None:
        fn = self._asks.pop(key, None)
        if fn:
            fn(allow)

    def stop(self, why: str = "") -> None:
        self._why = self._why or why
        self._stopping = True
        if self.proc:
            self.proc.kill()


class Runner:
    def __init__(self, link, root: Path, homes: Path, wait: float = 0.0, lost_after: float = 15.0) -> None:
        self.link, self.root, self.homes = link, Path(root), Path(homes)
        self._wait, self._lost_after = wait, lost_after
        self._sessions: dict[str, Session] = {}
        self._events: list[dict] = []
        self._lock = threading.Lock()
        self._closed = threading.Event()

    def emit(self, event: dict) -> None:
        with self._lock:
            self._events.append(event)

    def forget(self, run: str) -> None:
        self._sessions.pop(run, None)

    def _flush(self) -> None:
        with self._lock:
            batch, self._events = self._events, []
        if batch:
            try:
                self.link.events(batch)
            except Exception:
                with self._lock:
                    self._events = batch + self._events
                raise

    def handle(self, cmd: dict) -> None:
        run = str(cmd.get("run", ""))
        s = self._sessions.get(run)
        if cmd.get("cmd") == "start" and s is None and re.fullmatch(r"run_[\w-]{1,40}", run):
            s = self._sessions[run] = Session(self, cmd)
            s.thread.start()
        elif s is None:
            return
        elif cmd["cmd"] == "send":
            s.text(cmd["message"])
        elif cmd["cmd"] == "answer":
            s.answer(cmd["ask"], cmd["allow"] is True)
        elif cmd["cmd"] == "stop":
            s.stop()

    def loop(self) -> None:
        self._sweep()
        heard = time.monotonic()
        while not self._closed.is_set():
            for s in list(self._sessions.values()):
                if s.ends and time.monotonic() > s.ends:
                    s.stop("time limit reached")
            try:
                self._flush()
                for cmd in self.link.poll(list(self._sessions)):
                    self.handle(cmd)
                heard = time.monotonic()
            except ConnectionError:
                if time.monotonic() - heard > self._lost_after:
                    self.kill_all()
                self._closed.wait(min(self._lost_after / 5, 1.0))
            self._closed.wait(self._wait)
        self.kill_all()

    def _sweep(self) -> None:
        """Copies left behind by a crash."""
        for d in self.root.glob("run_*") if self.root.exists() else []:
            Workspace(d).sweep()

    def kill_all(self) -> None:
        for s in list(self._sessions.values()):
            s.stop()

    def start_thread(self) -> threading.Thread:
        t = threading.Thread(target=self.loop, daemon=True)
        t.start()
        return t

    def close(self) -> None:
        self._closed.set()
        self.kill_all()


class HttpLink:
    """Core's runner API on loopback."""

    def __init__(self, port: int, token: str) -> None:
        self._base, self._token, self._got = f"http://127.0.0.1:{port}/runner/v1", token, 0
        self.mcp = f"http://127.0.0.1:{port}/mcp"  # where a run that may message sends its messages
        # No proxy settings from the environment: this must stay on this computer.
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _call(self, path: str, body: dict | None, timeout: float) -> bytes:
        req = urllib.request.Request(self._base + path, method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {self._token}",
                                              "Content-Type": "application/json"})
        try:
            with self._open(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as exc:
            if path.startswith("/bundle/"):
                try:
                    raise WorkspaceError(json.loads(exc.read())["error"]) from None
                except (ValueError, KeyError):
                    pass
            raise ConnectionError(f"core answered {exc.code}") from None
        except (urllib.error.URLError, OSError) as exc:
            raise ConnectionError(str(exc)) from None

    def poll(self, alive: list[str]) -> list[dict]:
        r = json.loads(self._call("/poll", {"alive": alive, "got": self._got}, 10))
        self._got = r["n"]
        return r["commands"]

    def events(self, events: list[dict]) -> None:
        self._call("/events", {"events": events}, 30)

    def bundle(self, run: str) -> bytes:
        return self._call(f"/bundle/{run}", None, 330)


def main() -> None:
    """Settings arrive on stdin, or in the file a service names, so the token is never on a command line."""
    service = sys.argv[1:2] == ["--settings"]
    cfg = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8") if service else sys.stdin.readline())
    runner = Runner(HttpLink(int(cfg["port"]), cfg["token"]), Path(cfg["runs"]), Path(cfg["homes"]))

    def parent_gone() -> None:
        sys.stdin.read()
        runner.close()
        os._exit(0)

    if not service:
        threading.Thread(target=parent_gone, daemon=True).start()
    runner.loop()


if __name__ == "__main__":
    main()

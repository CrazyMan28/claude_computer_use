"""Runs the public server as its own process, away from core and its files.

Settings arrive as one line of JSON on stdin, or in the file named by --settings
when a service starts it: {port, token, data, listen?}.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

from claude_computer_use.hub.public import Refused, build_app
from claude_computer_use.security import sockets

LISTEN = 8832


class HttpLink:
    """Core's /hub/v1 on loopback. This is all the public process can ask for."""

    def __init__(self, port: int, token: str) -> None:
        self._base, self._token = f"http://127.0.0.1:{port}/hub/v1", token
        # No proxy settings from the environment: this must stay on this computer.
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _call(self, path: str, body: dict | None = None, timeout: float = 10) -> dict:
        req = urllib.request.Request(
            self._base + path, method="GET" if body is None else "POST",
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"})
        try:
            with self._open(req, timeout=timeout) as r:
                got = json.loads(r.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 400:
                try:
                    raise Refused(str(json.loads(exc.read())["error"])) from None
                except (ValueError, KeyError, TypeError):
                    pass
            raise ConnectionError(f"core answered {exc.code}") from None
        except (OSError, ValueError) as exc:
            raise ConnectionError(type(exc).__name__) from None
        if not isinstance(got, dict):
            raise ConnectionError("unexpected answer")
        return got

    def config(self) -> dict:
        return self._call("/config", timeout=3)

    def signin(self, code: str, client: str, callback: str, peer: str) -> str:
        return self._call("/signin", {"code": code, "client": client, "callback": callback, "peer": peer})["id"]

    def signin_status(self, sid: str) -> dict:
        return self._call("/signin/status", {"id": sid})

    def tools(self, grant: str) -> list[dict]:
        return self._call("/tools", {"grant": grant})["tools"]

    def call(self, grant: str, tool: str, args: dict) -> dict:
        return self._call("/call", {"grant": grant, "tool": tool, "args": args}, timeout=60)

    def warn(self, what: str) -> None:
        self._call("/warn", {"what": what})

    def signed_out(self, grant: str) -> None:
        self._call("/signed_out", {"grant": grant})

    def alarm(self, what: str) -> None:
        self._call("/alarm", {"what": what})


def main() -> None:
    import uvicorn

    if sys.argv[1:2] == ["--settings"]:
        cfg = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    else:
        cfg = json.loads(sys.stdin.readline())

        def parent_gone() -> None:
            sys.stdin.read()
            os._exit(0)

        threading.Thread(target=parent_gone, daemon=True).start()
    link = HttpLink(int(cfg["port"]), cfg["token"])

    def poll() -> None:  # core only opens the tunnel while it hears from us
        stop = threading.Event()
        while not stop.wait(5):
            try:
                link.config()
            except (ConnectionError, Refused):
                pass

    threading.Thread(target=poll, daemon=True).start()
    uvicorn.run(build_app(link, Path(cfg["data"]) / "grants.json"), host="127.0.0.1",
                port=int(cfg.get("listen") or LISTEN), log_level="warning", access_log=False, proxy_headers=False,
                server_header=False, **sockets.OPTIONS)


if __name__ == "__main__":
    main()

"""Runs the public server as its own process, away from core and its files.

Settings arrive as one line of JSON on stdin when ccu starts it, or in the file named
by --settings when the service of a separate user does: {port, token, data, listen?}.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

from claude_computer_use import proof
from claude_computer_use.hub.public import Refused, build_app
from claude_computer_use.security import sockets

LISTEN = 8832


class HttpLink:
    """Core's /hub/v1 on loopback. This is all the public process can ask for."""

    def __init__(self, port: int, token: str) -> None:
        self._port, self._token = port, token

    def _call(self, path: str, body: dict | None = None, timeout: float = 10) -> dict:
        status, raw = proof.ask(self._port, self._token, "GET" if body is None else "POST", f"/hub/v1{path}",
                                b"" if body is None else json.dumps(body).encode(), timeout)
        try:
            got = json.loads(raw)
            if status == 400:
                raise Refused(str(got["error"]))
        except (ValueError, KeyError, TypeError):
            got = None
        if status != 200 or not isinstance(got, dict):
            raise ConnectionError(f"core answered {status}")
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
    server = uvicorn.Server(uvicorn.Config(
        build_app(link, Path(cfg["data"]) / "grants.json"), host="127.0.0.1", port=int(cfg.get("listen") or LISTEN),
        log_level="warning", access_log=False, proxy_headers=False, server_header=False, **sockets.OPTIONS))

    def poll() -> None:
        """Core opens the tunnel only while it hears from us. So not a word before the port is really ours."""
        while not server.started:
            time.sleep(0.05)
        while True:
            try:
                link.config()
            except (ConnectionError, Refused):
                pass
            time.sleep(5)

    threading.Thread(target=poll, daemon=True).start()
    server.run()


if __name__ == "__main__":
    main()

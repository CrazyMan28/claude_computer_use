"""Connections and uploads that go nowhere must not keep anyone else out.

A server with a fixed number of places can be filled by anyone who just holds them.
So here nobody is refused for coming last: when it gets full, whoever has been
silent or slow the longest makes room.
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from uvicorn.protocols.http.auto import AutoHTTPProtocol

PATIENCE = 10  # seconds a connection may stay open without a whole request
ROOM = 64  # connections that may wait like that at once


class Protocol(AutoHTTPProtocol):  # type: ignore[misc,valid-type]
    _since, _timer = 0.0, None

    @property
    def quiet(self) -> bool:
        return not self.transport.is_closing() and (self.cycle is None or self.cycle.response_complete)

    def connection_made(self, transport) -> None:
        super().connection_made(transport)
        self._wait()
        waiting = [c for c in self.connections if getattr(c, "quiet", False)]
        if len(waiting) > ROOM:
            min(waiting, key=lambda c: c._since).transport.close()

    def _wait(self) -> None:
        self._since = self.loop.time()
        if self._timer is not None:
            self._timer.cancel()
        self._timer = self.loop.call_later(PATIENCE, self._hang_up)

    def _hang_up(self) -> None:
        if self.quiet:
            self.transport.close()

    def on_response_complete(self) -> None:
        super().on_response_complete()
        self._wait()

    def connection_lost(self, exc) -> None:
        if self._timer is not None:
            self._timer.cancel()
        super().connection_lost(exc)


# For the two doors that others can reach. The limit is only a last net.
OPTIONS: dict[str, Any] = {"http": Protocol, "ws": "none", "timeout_keep_alive": 5, "limit_concurrency": 1000}


class Uploads:
    """Reads request bodies. A slow one ends early when too many are open, and always after ``seconds``."""

    def __init__(self, limit: int, seconds: float, strangers: int = 24) -> None:
        self.limit, self.seconds, self.strangers = limit, seconds, strangers
        self._open: dict[asyncio.Future, tuple[str, bool]] = {}  # oldest first

    async def read(self, receive: Callable[[], Awaitable[dict]], who: str, each: int, stranger: bool = False,
                   limit: int = 0) -> bytes | int:
        """The body, or the status to refuse with: 429 pushed out, 408 too slow, 413 too big, 400 gone."""
        task = asyncio.ensure_future(self._body(receive, limit or self.limit))
        self._open[task] = who, stranger
        self._make_room([t for t, (w, _) in self._open.items() if w == who], each)
        if stranger:
            self._make_room([t for t, (_, s) in self._open.items() if s], self.strangers)
        try:
            done, _ = await asyncio.wait({task}, timeout=self.seconds)
            if not done:
                return 408
            return 429 if task.cancelled() else task.result()
        finally:
            task.cancel()
            self._open.pop(task, None)

    def _make_room(self, tasks: list, most: int) -> None:
        for t in tasks[:max(0, len(tasks) - most)]:
            del self._open[t]  # it no longer counts, even before it has noticed
            t.cancel()

    @staticmethod
    async def _body(receive, limit: int) -> bytes | int:
        body = bytearray()
        while True:
            m = await receive()
            if m["type"] != "http.request":
                return 400
            body += m.get("body", b"")
            if len(body) > limit:
                return 413
            if not m.get("more_body"):
                return bytes(body)

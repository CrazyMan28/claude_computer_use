"""One thread for everything that touches the screen, mouse, keyboard or clipboard.

The tools are plain functions that sleep and wait. Run on the server's own
thread they would hold up the emergency stop, the phone and every agent.
"""

from __future__ import annotations

import asyncio
import contextvars
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import partial, wraps
from typing import Any, Callable

from claude_computer_use.security import policy

_desktop = ThreadPoolExecutor(1, "ccu-desktop")
# Asked when a call's turn comes: it may have waited behind another one, and be forbidden by now.
STILL: contextvars.ContextVar = contextvars.ContextVar("still_allowed", default=None)


class Stopped(Exception):
    no_retry = True


def check_stopped(_what: str = "") -> None:
    if policy.locked():
        raise Stopped("ccu was locked, so this was stopped")


async def run(fn: Callable[[], Any]) -> Any:
    """``fn`` on the desktop thread, with this task's context. A guard set there stays in force."""
    def work() -> Any:
        (STILL.get() or check_stopped)()
        if sys.platform == "win32":
            from claude_computer_use.win import backend_windows

            if backend_windows.GUARD.get() is None:
                backend_windows.GUARD.set(check_stopped)
        return fn()

    return await asyncio.get_running_loop().run_in_executor(_desktop, contextvars.copy_context().run, work)


def offload(mcp, skip=()) -> None:
    """Move every plain tool of an MCP server onto the desktop thread."""
    def moved(fn):
        @wraps(fn)
        async def tool(**kw):
            return await run(partial(fn, **kw))

        return tool

    for t in mcp._tool_manager.list_tools():
        if not t.is_async and t.name not in skip:
            t.fn, t.is_async = moved(t.fn), True

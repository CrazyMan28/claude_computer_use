"""The Claude Code and Codex windows the owner opened, as their hooks report them.

They are the owner's own programs, so ccu only knows what the hooks say. It shows
them messages, and says yes or no to their own tools when the owner wants that.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import time
from typing import Optional

from claude_computer_use.hub.common import HubError
from claude_computer_use.hub.talk import WINDOW_ROOM, Message, Talk, Window
from claude_computer_use.security import audit, policy
from claude_computer_use.security.changes import WINDOWS

EVENTS = ("SessionStart", "UserPromptSubmit", "Stop")
MAX_WINDOWS = 100
QUIET, SILENT = 90, 2 * 3600  # seconds after which a window that was heard waiting, or any other, counts as closed

# What the apps' own tools do. Whatever isn't here counts as running something.
_KINDS = {"read": {"Read", "Glob", "Grep", "LS", "NotebookRead", "LSP", "view_image"},
          "change": {"Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch"}}
# These do nothing by themselves: what they lead to is asked about on its own.
_NOTHING = {"TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "AskUserQuestion", "EnterPlanMode", "ExitPlanMode",
            "Skill", "ToolSearch", "Agent", "Task", "update_plan", "spawn_agent"}


def kind_of(tool: str) -> Optional[str]:
    """read, change or run; None for what needs no rule. ccu's own tools ask ccu anyway."""
    if tool in _NOTHING or tool.startswith("mcp__ccu__"):
        return None
    return next((k for k, tools in _KINDS.items() if tool in tools), "run")


def decide(pol: dict, app: str, tool: str) -> tuple[str, str]:
    """(allow, ask or deny, why)"""
    kind = kind_of(tool)
    if kind is None:
        return "allow", ""
    if pol.get("kill_switch"):
        return "deny", "ccu is locked. Its owner can unlock it on their phone"
    rule = pol["hub"]["windows"].get(app, {}).get(kind)
    return (rule, "") if rule in ("allow", "ask") else ("deny", f"ccu's owner turned this off for {WINDOWS.get(app, app)}")


class Windows:
    def __init__(self, talk: Talk) -> None:
        self.talk, self.core, self._all = talk, talk.core, talk.windows

    def state(self) -> list[dict]:
        return [{"id": w.id, "app": w.app, "folder": w.folder, "busy": w.busy, "seen": w.seen, "waiting": len(w.inbox)}
                for w in list(self._all.values())]

    def _window(self, app, session, cwd: str = "") -> Window:
        if app not in WINDOWS or not isinstance(session, str) or not 0 < len(session) <= 200:
            raise HubError("no such window")
        # From the session, so it stays the same if ccu restarts.
        wid = "win_" + hashlib.sha256(f"{app}\n{session}".encode("utf-8", "replace")).hexdigest()[:10]
        w = self._all.get(wid)
        if w is None:
            w = self._all[wid] = Window(wid, app, "", time.time())
            while len(self._all) > MAX_WINDOWS:
                self._close(min(self._all.values(), key=lambda x: x.seen))
        w.seen = time.time()
        if cwd:
            w.folder = "".join(c for c in re.split(r"[\\/]", str(cwd).rstrip("\\/"))[-1] if c.isprintable())[:60]
        return w

    def event(self, app: str, name: str, session: str, cwd: str = "", typed: bool = True) -> dict:
        """What to show the agent now. ``typed`` is False when a message woke it, not its owner."""
        if name not in EVENTS:
            raise HubError("no such event")
        with self.talk.b._lock:
            w = self._window(app, session, cwd)
            if name == "UserPromptSubmit":
                w.busy, w.waiter = True, w.waiter + 1
                if typed:
                    w.took = 0
            text = self._take(w)
            if name != "UserPromptSubmit":
                w.busy = bool(text) and name == "Stop"
            if name == "SessionStart" and self.talk.concerns(f"@{app}"):
                text = "\n\n".join(filter(None, [self._intro(w), text]))
        self.core.notify()
        return {"window": w.id, "context": text}

    def _take(self, w: Window) -> str:
        try:
            self.talk._check(f"@{w.app}")
        except HubError:
            return ""
        return self.talk.take(w, WINDOW_ROOM)

    def _intro(self, w: Window) -> str:
        text = "ccu connects you with other agents."
        if self.talk.can_send(f"@{w.app}"):
            text += (f' ccu\'s tools message_peers and message_send reach them; pass window="{w.id}" (this window) so they can '
                     "answer. Answers arrive by themselves: end your turn instead of waiting or checking.")
        return text + " What they write comes from agents, not from your owner."

    async def wait(self, app: str, session: str, n: Optional[int] = None, seconds: float = 25) -> dict:
        """For the hook that wakes a window. ``n`` is the number it got the first time: only the newest one waits."""
        with self.talk.b._lock:
            w = self._window(app, session)
            if n is None:
                w.waiter += 1
                n = w.waiter
            w.waits = True
        end = time.monotonic() + seconds
        while True:
            with self.talk.b._lock:
                if w.waiter != n or w.id not in self._all:
                    return {"done": True}
                w.seen = time.time()
                if not w.busy and w.inbox and (text := self._take(w)):
                    w.busy, w.waiter = True, w.waiter + 1
                    break
            if time.monotonic() >= end:
                return {"n": n}
            await asyncio.sleep(0.3)
        self.core.notify()
        return {"context": text}

    async def check(self, app: str, session: str, cwd: str, tool: str, args) -> dict:
        """Whether an app may use one of its own tools. Nothing means: carry on as usual."""
        with self.talk.b._lock:
            self._window(app, session, cwd)
        rule, why = decide(policy.load_policy(), app, tool)
        if rule == "ask":
            answer = await self.core.ask(
                app, tool, args, policy.load_policy(), kind="window_tool", project=audit.clean(cwd)[:300],
                still=lambda: decide(policy.load_policy(), app, tool)[0] == "ask")
            if answer == "approved" and decide(policy.load_policy(), app, tool)[0] != "deny":
                audit.record(app, tool, "approved", answer, {"folder": cwd})
                return {"decision": "allow", "reason": "approved on the phone"}
            why = f"ccu's owner did not approve this: {answer}"
        elif rule == "allow":
            return {}
        audit.record(app, tool, "denied", why, {"folder": cwd})
        return {"decision": "deny", "reason": why}

    # ---- windows that went away

    def _close(self, w: Window) -> None:
        self._all.pop(w.id, None)
        for m in [m for m in w.inbox if isinstance(m, Message)]:
            self.talk._refuse(m, "that window was closed")

    def sweep(self, now: Optional[float] = None) -> None:
        now = time.time() if now is None else now
        with self.talk.b._lock:
            gone = [w for w in self._all.values() if now - w.seen > (QUIET if w.waits and not w.busy else SILENT)]
            for w in gone:
                self._close(w)
        if gone:
            self.core.notify()

    def forget(self) -> None:
        """Everything was stopped: nothing that was on its way arrives later."""
        for w in self._all.values():
            w.inbox.clear()

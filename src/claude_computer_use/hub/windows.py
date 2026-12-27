"""The Claude Code, Codex and Cursor windows the owner opened, as their hooks report them.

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
from claude_computer_use.security.tiers import CONTROL_TOOLS, DANGEROUS_TOOLS, HUB_TOOLS, READ_TOOLS

EVENTS = ("SessionStart", "UserPromptSubmit", "Stop")
MAX_WINDOWS = 100
ANSWERS = "Answers arrive by themselves: end your turn instead of waiting or checking."
# Nothing can wake a Cursor window that waits for its owner.
LATER = {"cursor": "An answer is shown to you when one of your turns ends, so later on only once your owner has written again."}
QUIET, SILENT = 90, 2 * 3600  # seconds after which a window that was heard waiting, or any other, counts as closed

# What the apps' own tools do. Whatever isn't here counts as running something.
_KINDS = {"read": {"Read", "Glob", "Grep", "LS", "NotebookRead", "LSP", "view_image"},
          "change": {"Edit", "Write", "MultiEdit", "NotebookEdit", "apply_patch", "Delete"}}
# These do nothing. Skills and agents aren't here: a skill can hold commands that run while it loads, which
# no check hears about, and an agent's file can name a program that starts with it.
_NOTHING = {"TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "AskUserQuestion", "EnterPlanMode", "ExitPlanMode",
            "ToolSearch", "update_plan"}
CCU = "mcp__ccu__"


def _of_ccu(pol: dict, app: str, tool: str) -> Optional[str]:
    """For a tool on the screen or in Chrome that ccu offers itself. Where ccu asks or refuses, it does so once."""
    if policy.decide(app, tool, pol)[0] != "allow":
        return None
    return "read" if tool in READ_TOOLS else "run"


def kind_of(pol: dict, app: str, tool: str, source: str = "") -> Optional[str]:
    """read, change or run; None for what needs no rule here.

    ``source`` is where the app's settings name the tool's server, if the app says so. ccu's is the user's own."""
    if tool in _NOTHING:
        return None
    if tool.startswith(CCU) and source in ("", "user"):  # or a project has its own server with that name
        name = tool.removeprefix(CCU)
        if name in HUB_TOOLS:
            return None
        if name in READ_TOOLS | CONTROL_TOOLS | DANGEROUS_TOOLS:
            return _of_ccu(pol, app, name)
    return next((k for k, tools in _KINDS.items() if tool in tools), "run")


def decide(pol: dict, app: str, tool: str, source: str = "") -> tuple[str, str]:
    """(allow, ask or deny, why)"""
    kind = kind_of(pol, app, tool, source)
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

    def event(self, app: str, name: str, session: str, cwd: str = "", typed: bool = True, hold: bool = False) -> dict:
        """What to show the agent now. ``typed`` is False when a message woke it, not its owner.
        With ``hold`` messages stay here, because the app can't show them at this moment."""
        if name not in EVENTS:
            raise HubError("no such event")
        with self.talk.b._lock:
            w = self._window(app, session, cwd)
            if name == "UserPromptSubmit":
                w.busy, w.waiter = True, w.waiter + 1
                if typed:
                    w.took = 0
            text = "" if hold else self._take(w)
            if name != "UserPromptSubmit":
                w.busy = bool(text) and name == "Stop"
            if name == "SessionStart" and self.talk.concerns(f"@{app}"):
                text = "\n\n".join(filter(None, [self._intro(w), text]))
        self.core.notify()
        return {"window": w.id, "context": text}

    def _take(self, w: Window) -> str:
        try:
            self.talk._check(f"@{w.app}", writes=False)
        except HubError:
            return ""
        return self.talk.take(w, WINDOW_ROOM)

    def _intro(self, w: Window) -> str:
        text = "ccu connects you with other agents."
        if self.talk.can_send(f"@{w.app}"):
            text += (f' ccu\'s tools message_peers and message_send reach them; pass window="{w.id}" (this window) so they can answer. '
                     + LATER.get(w.app, ANSWERS))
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

    async def check(self, app: str, session: str, cwd: str, tool: str, args, source: str = "") -> dict:
        """Whether an app may use one of its own tools. Nothing means: carry on as usual."""
        with self.talk.b._lock:
            self._window(app, session, cwd)
        rule, why = decide(policy.load_policy(), app, tool, source)
        # Any server can be called ccu, and the owner sees only the name.
        shown = f"{tool} (not ccu's own)" if source not in ("", "user") and re.match("mcp__.*ccu", tool, re.I) else tool
        if rule == "ask":
            asked: list[str] = []
            answer = await self.core.ask(
                app, shown, args, policy.load_policy(), kind="window_tool", project=audit.clean(cwd)[:300], asked=asked,
                still=lambda: decide(policy.load_policy(), app, tool, source)[0] == "ask")
            if answer == "approved" and decide(policy.load_policy(), app, tool, source)[0] != "deny":
                return {"decision": "allow", "reason": "approved on the phone"}
            why = f"ccu's owner did not approve this: {answer}"
            if asked and answer != "approved":  # that is in the log already
                return {"decision": "deny", "reason": why}
        elif rule == "allow":
            return {}
        audit.record(app, shown, "denied", why, {"folder": cwd})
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

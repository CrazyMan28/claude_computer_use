"""Grok on the real screen: only sometimes, only for minutes, only by signature.

"look" sees the screen. "control" also moves the mouse and types, except into
windows that could run commands, hold passwords or change ccu itself. That list
lowers the risk; it can't remove it, and the approval text says so.

Everything is checked before a tool starts, and the switch and the window again
right before each key and click (see ``_guard``), because both can change while
a tool runs.
"""

from __future__ import annotations

import math
from typing import Any, Awaitable, Callable, Optional

from claude_computer_use.security import audit
from claude_computer_use.security.core import CoreError

MAX_MINUTES = 15
MAX_TIMES, MAX_TEXT, MAX_WIDTH = 20, 2000, 2000
# tool -> the arguments Grok may pass. Anything else is refused.
LOOK = {
    "desktop_screenshot": {"output", "region_x", "region_y", "region_w", "region_h", "max_width"},
    "window_list": set(),
    "screen_find_text": {"text", "exact", "region_x", "region_y", "region_w", "region_h"},
}
CONTROL = {
    "mouse_move": {"x", "y"}, "mouse_click": {"x", "y", "button", "double"},
    "mouse_drag": {"x1", "y1", "x2", "y2", "button"}, "scroll": {"amount", "direction", "x", "y"},
    "key_press": {"combo", "repeat"}, "type_text": {"text"}, "window_activate": {"window_id"},
}
_POINTS = {"mouse_click": [("x", "y")], "mouse_drag": [("x1", "y1"), ("x2", "y2")], "mouse_move": [("x", "y")],
           "scroll": [("x", "y")]}
_REGION = ("region_x", "region_y", "region_w", "region_h")

_SENSITIVE = {
    # run commands
    "windowsterminal", "wt", "openconsole", "conhost", "cmd", "powershell", "powershell_ise", "pwsh", "wsl",
    "wslhost", "bash", "mintty", "git-bash", "alacritty", "wezterm-gui", "putty", "tabby", "hyper", "warp",
    "ubuntu", "explorer", "searchhost", "searchapp", "startmenuexperiencehost", "shellexperiencehost",
    "textinputhost", "powertoys.powerlauncher", "raycast", "code", "code - insiders", "cursor", "windsurf", "zed",
    "devenv", "idea64", "pycharm64", "studio64", "rider64", "webstorm64", "claude", "codex", "chatgpt", "forge",
    "python", "pythonw", "node", "java", "javaw", "wscript", "cscript", "mshta",
    # change the computer
    "regedit", "mmc", "taskmgr", "msiexec", "consent", "credentialuibroker", "logonui", "lockapp", "control",
    "systemsettings", "applicationframehost", "sechealthui", "msconfig", "services", "gpedit", "rundll32",
    "mstsc", "anydesk", "teamviewer",
    # hold secrets
    "1password", "keepass", "keepassxc", "bitwarden", "lastpass", "dashlane", "protonpass", "proton pass",
    "nordpass", "enpass", "authy desktop", "ledger live", "exodus",
    # are ccu or its way in
    "tailscale-ipn", "tailscale", "ccu", "ccu-desktop",
}
# Programs that show a console under another name still use one of these windows.
_CLASSES = {"#32770", "consolewindowclass", "cascadia_hosting_window_class", "virtualconsoleclass",
            "pseudoconsolewindow", "mintty", "putty"}

# Only these key combinations. A list of bad ones would always miss some.
_SAME = {"control": "ctrl", "rightctrl": "ctrl", "rightshift": "shift", "rightalt": "alt", "return": "enter",
         "esc": "escape", "del": "delete", "ins": "insert", "pgup": "pageup", "pgdn": "pagedown", "period": "dot"}
_MOVES = {"left", "right", "up", "down", "home", "end", "pageup", "pagedown"}
_CHARS = {*"abcdefghijklmnopqrstuvwxyz0123456789", "minus", "equal", "leftbrace", "rightbrace", "semicolon",
          "apostrophe", "grave", "backslash", "comma", "dot", "slash", "space", "enter", "tab", "backspace", "delete"}
_KEYS = {
    frozenset(): _CHARS | _MOVES | {"escape", "insert"} | {f"f{i}" for i in range(1, 12)}
    | {f"kp{i}" for i in range(10)} | {"kpenter", "kpplus", "kpminus", "kpasterisk", "kpslash", "kpdot"},
    frozenset({"shift"}): _CHARS | _MOVES,
    frozenset({"ctrl"}): _CHARS | _MOVES,
    frozenset({"ctrl", "shift"}): _MOVES | {"t", "z", "v", "n", "tab"},
    frozenset({"alt"}): {"left", "right"},
}

_OFF_LIMITS = "that window is off limits. Ask the owner to do this part"

Window = Optional[tuple[str, str]]  # (program file name, window class)


def sensitive(w: Window) -> bool:
    """Unknown counts as sensitive."""
    if not w or not w[0]:
        return True
    exe = w[0].lower().removesuffix(".exe")
    return exe in _SENSITIVE or exe.startswith(("1password", "bitwarden")) or w[1].lower() in _CLASSES


class Refused(CoreError):
    """The owner or the window changed while a tool ran. Trying again by itself would be wrong."""

    no_retry = True


def ordinary(combo: Any) -> bool:
    if not isinstance(combo, str):
        return False
    *mods, key = [_SAME.get(k, k) for k in (p.strip().lower() for p in combo.split("+"))]
    return len(set(mods)) == len(mods) and key in _KEYS.get(frozenset(mods), ())


def _whole(args: dict, name: str, low: int, high: int) -> None:
    if name in args and (type(args[name]) is not int or not low <= args[name] <= high):
        raise CoreError(f"{name} must be between {low} and {high}")


class Screen:
    def __init__(self, remote, run: Callable[[str, dict, Callable[[str], None]], Awaitable[dict]],
                 foreground: Callable[[], Window], window_at: Callable[[float, float], Window],
                 here: Callable[[], Window], bounds: Callable[[], tuple[int, int, int, int]],
                 banner: Callable[[bool, str], bool], release: Callable[[], Any] = lambda: None,
                 can_control: bool = True) -> None:
        self.remote, self.can_control = remote, can_control
        self._run, self._foreground, self._window_at, self._here = run, foreground, window_at, here
        self._bounds, self._banner, self._release = bounds, banner, release
        self._asked, self._turn = "", 0  # the turn goes up with every on and off, so a slow start can't undo a stop
        self._level: Optional[str] = None
        self._until, self._grant, self._text = 0.0, "", ""
        self.released, self.problem = False, ""

    @property
    def on(self) -> bool:
        return bool(self._level) and self.remote.on and self.remote.clock() < self._until

    def state(self) -> dict:
        on = self.on
        return {"on": on, "level": self._level if on else None, "until": self._until if on else None,
                "can_control": self.can_control, "blocked": self._blocked(), "problem": self.problem or None}

    def _blocked(self) -> Optional[str]:
        if not self.remote.on:
            return "Turn remote access on first"
        return None if self.remote.grant else "Connect Grok first"

    def turn_on(self, actor: str, level: Any, minutes: Any) -> dict:
        if type(minutes) is not int or not 1 <= minutes <= MAX_MINUTES:
            raise CoreError(f"Pick between 1 and {MAX_MINUTES} minutes")
        if level not in ("look", "control"):
            raise CoreError("Pick look or control")
        if level == "control" and not self.can_control:
            raise CoreError("On this computer Grok can only look, because ccu can't tell which window is in front")
        if why := self._blocked():
            raise CoreError(why)
        grant = self.remote.grant
        message = (f"Let Grok see your screen for {minutes} minutes. It sees everything on it, private messages and "
                   "passwords included." if level == "look" else
                   f"Give Grok full control of your mouse and keyboard for {minutes} minutes. It can act as you in "
                   "any app and website you are signed in to. ccu blocks terminals, password managers and settings, "
                   "but can't catch everything. Stay and watch.")
        self.remote.core.withdraw(self._asked)
        self._asked = rid = self.remote.core.request(
            kind="screen_on", actor=actor, target="grok", ttl=300, message=message,
            limits={"minutes": minutes, "level": level},
            on_done=lambda o: o == "approved" and self.remote._later(lambda: self._open(level, minutes, grant)))
        return {"status": "awaiting_approval", "id": rid}

    def _open(self, level: str, minutes: int, grant: str) -> None:
        self.off()
        turn = self._turn
        if not self.remote.on or not self.remote.signed_in(grant):
            return
        text = "Grok can control this computer" if level == "control" else "Grok can see this screen"
        shown = self._banner(True, text)
        if turn != self._turn or not self.remote.signed_in(grant):
            self._banner(False, "")
            return
        if not shown:
            self.problem = "The on-screen warning could not be shown, so the screen stayed off"
            self.remote.core.notify()
            return
        self._level, self._until, self._text = level, self.remote.clock() + minutes * 60, text
        self._grant, self.released, self.problem = grant, False, ""
        if self.remote.core.pairing is not None:
            self.remote.core.pairing.cancel()  # a pairing code on screen would be readable
        audit.record("ccu", "screen", "on", level)
        self.remote.core.notify()

    def off(self) -> None:
        self._turn += 1
        self.remote.core.withdraw(self._asked)
        was, self._level, self._until, self._grant = self._level, None, 0.0, ""
        if not was:
            return
        self._release()
        self.released = True
        self._banner(False, "")
        audit.record("ccu", "screen", "off")
        self.remote.core.notify()

    def tick(self) -> None:
        if self._level and (not self.on or not self._banner(True, self._text)):
            self.off()

    # ---- calls

    def allowed(self) -> dict[str, set]:
        return {**LOOK, **(CONTROL if self._level == "control" else {})} if self.on else {}

    def tools(self, grant: str) -> list[str]:
        return list(self.allowed()) if grant == self._grant else []

    async def call(self, grant: str, tool: str, args: dict) -> dict:
        try:
            args = self._check(grant, tool, dict(args))
        except CoreError as exc:
            audit.record("grok", tool, "denied", str(exc))
            raise
        audit.record("grok", tool, "allowed", f"screen: {self._level}")
        guard = self._guard(grant, tool)
        got = await self._run(tool, args, guard)
        guard("result")  # what it saw is not handed over after the owner turned this off
        return got

    def _guard(self, grant: str, tool: str) -> Callable[[str], None]:
        """Asked when a tool starts, right before every key, click and mouse move, and before its answer is given."""
        def check(kind: str) -> None:
            why = ""
            if not self.on or grant != self._grant or tool not in self.allowed():
                why = "screen access is off"
            elif kind in ("start", "result"):
                pass
            elif self._level != "control":
                why = "Grok may only look"
            elif kind != "move" and sensitive(self._foreground() if kind == "key" else self._here()):
                why = _OFF_LIMITS
            if why:
                audit.record("grok", "screen", "stopped", why)
                raise Refused(why)
        return check

    def _check(self, grant: str, tool: str, args: dict) -> dict:
        if not self.on:
            raise CoreError("screen access is off")
        if grant != self._grant:
            raise CoreError("screen access belongs to another sign-in")
        allowed = self.allowed()
        if tool not in allowed:
            raise CoreError(f"{tool} is not available")
        if not set(args) <= allowed[tool]:
            raise CoreError(f"{tool} only takes: {', '.join(sorted(allowed[tool])) or 'nothing'}")
        if tool == "key_press" and not ordinary(args.get("combo")):
            raise CoreError("that shortcut is blocked. Ordinary keys and the usual editing shortcuts work")
        _whole(args, "repeat", 1, MAX_TIMES)
        _whole(args, "amount", 1, MAX_TIMES)
        _whole(args, "max_width", 1, MAX_WIDTH)
        if "text" in args and (not isinstance(args["text"], str) or len(args["text"]) > MAX_TEXT):
            raise CoreError(f"text can be at most {MAX_TEXT} characters at a time")
        if tool in LOOK:
            return self._cut(args)
        points = [(args.get(a), args.get(b)) for a, b in _POINTS.get(tool, [])]
        if tool == "scroll" and points == [(None, None)]:
            points = []
        for x, y in points:
            if any(type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1e6 for v in (x, y)):
                raise CoreError(f"{tool} needs coordinates")
            if tool != "mouse_move" and sensitive(self._window_at(x, y)):
                raise CoreError(_OFF_LIMITS)
        if not points and tool != "window_activate" and \
                sensitive(self._here() if tool == "scroll" else self._foreground()):
            raise CoreError(_OFF_LIMITS)
        return args

    def _cut(self, args: dict) -> dict:
        """A region can't be larger than the screens, or one picture could use up all memory."""
        given = [args[k] for k in _REGION if args.get(k) is not None]
        if not given:
            return args
        if len(given) < 4 or any(type(v) is not int for v in given):
            raise CoreError("a region needs all four whole numbers")
        (x, y, w, h), (bx, by, bw, bh) = given, self._bounds()
        left, top, right, bottom = max(x, bx), max(y, by), min(x + w, bx + bw), min(y + h, by + bh)
        if right <= left or bottom <= top:
            raise CoreError("that region is not on the screen")
        return {**args, **dict(zip(_REGION, (left, top, right - left, bottom - top)))}

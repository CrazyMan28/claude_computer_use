"""Grok on the real screen: only sometimes, only for minutes, only by signature.

"look" sees the screen. "control" also moves the mouse and types, except into
windows that could run commands, hold passwords or change ccu itself. That list
lowers the risk; it can't remove it, and the approval text says so.
"""

from __future__ import annotations

import re
from typing import Any, Awaitable, Callable, Optional

from claude_computer_use.security import audit
from claude_computer_use.security.core import CoreError

MAX_MINUTES = 15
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
_POINTS = {"mouse_click": [("x", "y")], "mouse_drag": [("x1", "y1"), ("x2", "y2")]}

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
_WIN = {"win", "super", "super_l", "super_r", "meta", "meta_l", "meta_r", "lwin", "rwin", "cmd", "windows", "apps",
        "menu"}
_SAME = {"del": "delete", "esc": "escape", "control": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl", "alt_l": "alt",
         "alt_r": "alt", "lctrl": "ctrl", "rctrl": "ctrl", "lalt": "alt", "ralt": "alt", "altgr": "alt",
         "shift_l": "shift", "shift_r": "shift", "lshift": "shift", "rshift": "shift", "control_l": "ctrl",
         "control_r": "ctrl"}
_BAD_COMBOS = [{"ctrl", "alt", "delete"}, {"ctrl", "shift", "escape"}, {"ctrl", "escape"}, {"alt", "f4"},
               {"alt", "space"}, {"alt", "tab"}, {"ctrl", "shift", "i"}, {"ctrl", "shift", "j"},
               {"ctrl", "shift", "c"}, {"ctrl", "shift", "k"}, {"f12"}]

Window = Optional[tuple[str, str]]  # (program file name, window class)


def sensitive(w: Window) -> bool:
    """Unknown counts as sensitive."""
    if not w or not w[0]:
        return True
    exe = w[0].lower().removesuffix(".exe")
    return exe in _SENSITIVE or exe.startswith(("1password", "bitwarden")) or w[1] == "#32770"


def _strings(v: Any):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _strings(x)


def bad_shortcut(text: str) -> bool:
    keys = {_SAME.get(k, k) for k in re.split(r"[+\s,]+", text.lower()) if k}
    return bool(keys & _WIN) or any(bad <= keys for bad in _BAD_COMBOS)


class Screen:
    def __init__(self, remote, run: Callable[[str, dict], Awaitable[dict]], foreground: Callable[[], Window],
                 window_at: Callable[[float, float], Window], banner: Callable[[bool, str], bool],
                 release: Callable[[], Any] = lambda: None) -> None:
        self.remote = remote
        self._run, self._foreground, self._window_at = run, foreground, window_at
        self._banner, self._release = banner, release
        self._level: Optional[str] = None
        self._until, self._grant, self._text = 0.0, "", ""
        self.released, self.problem = False, ""

    @property
    def on(self) -> bool:
        return bool(self._level) and self.remote.on and self.remote.clock() < self._until

    def state(self) -> dict:
        on = self.on
        return {"on": on, "level": self._level if on else None, "until": self._until if on else None,
                "blocked": None if self.remote.on else "Turn remote access on first", "problem": self.problem or None}

    def turn_on(self, actor: str, level: Any, minutes: Any) -> dict:
        if type(minutes) is not int or not 1 <= minutes <= MAX_MINUTES:
            raise CoreError(f"Pick between 1 and {MAX_MINUTES} minutes")
        if level not in ("look", "control"):
            raise CoreError("Pick look or control")
        if not self.remote.on:
            raise CoreError("Turn remote access on first")
        message = (f"Let Grok see your screen for {minutes} minutes. It sees everything on it, private messages and "
                   "passwords included." if level == "look" else
                   f"Give Grok full control of your mouse and keyboard for {minutes} minutes. It can act as you in "
                   "any app and website you are signed in to. ccu blocks terminals, password managers and settings, "
                   "but can't catch everything. Stay and watch.")
        rid = self.remote.core.request(
            kind="screen_on", actor=actor, target="grok", ttl=300, message=message,
            limits={"minutes": minutes, "level": level},
            on_done=lambda o: o == "approved" and self._open(level, minutes))
        return {"status": "awaiting_approval", "id": rid}

    def _open(self, level: str, minutes: int) -> None:
        self.off()
        if not self.remote.on:
            return
        text = "Grok can control this computer" if level == "control" else "Grok can see this screen"
        if not self._banner(True, text):
            self.problem = "The on-screen warning could not be shown, so the screen stayed off"
            return
        self._level, self._until, self._text = level, self.remote.clock() + minutes * 60, text
        self.released, self.problem = False, ""
        if self.remote.core.pairing is not None:
            self.remote.core.pairing.cancel()  # a pairing code on screen would be readable
        audit.record("ccu", "screen", "on", level)

    def off(self) -> None:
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
        return [] if self._grant and grant != self._grant else list(self.allowed())

    async def call(self, grant: str, tool: str, args: dict) -> dict:
        try:
            self._check(grant, tool, args)
        except CoreError as exc:
            audit.record("grok", tool, "denied", str(exc))
            raise
        audit.record("grok", tool, "allowed", f"screen: {self._level}")
        return await self._run(tool, args)

    def _check(self, grant: str, tool: str, args: dict) -> None:
        if not self.on:
            raise CoreError("screen access is off")
        if self._grant and grant != self._grant:
            raise CoreError("screen access belongs to another sign-in")
        self._grant = grant
        if "key" in tool and any(bad_shortcut(s) for s in _strings(args)):
            raise CoreError("that shortcut is blocked")
        allowed = self.allowed()
        if tool not in allowed:
            raise CoreError(f"{tool} is not available")
        if not set(args) <= allowed[tool]:
            raise CoreError(f"{tool} only takes: {', '.join(sorted(allowed[tool])) or 'nothing'}")
        if tool in LOOK or tool in ("window_activate", "mouse_move"):
            return
        blocked = CoreError("that window is off limits. Ask the owner to do this part")
        points = [(args.get(a), args.get(b)) for a, b in _POINTS.get(tool, [])]
        for x, y in points:
            if any(type(v) not in (int, float) for v in (x, y)):
                raise CoreError(f"{tool} needs coordinates")
            if sensitive(self._window_at(x, y)):
                raise blocked
        if sensitive(self._foreground()) and not points:
            raise blocked

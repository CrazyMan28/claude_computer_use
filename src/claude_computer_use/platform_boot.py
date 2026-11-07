"""Platform boot for Windows.

Imported first by the server (and by tests). On Windows it:

1. installs an ``os.getuid`` shim (the engine's Linux modules call it at import),
2. installs a meta-path finder that stubs Linux-only packages (dbus_fast, evdev,
   pywayland, ...) so the shared engine modules import cleanly, and
3. rebinds the engine's input / screen / session / clipboard / windows / apps /
   workspaces primitives to the Win32 backend (``claude_computer_use.win``).

Every engine caller reads those primitives as MODULE ATTRIBUTES at call time
(``inp.move(...)``, ``screen.take_screenshot(...)``), so rebinding them routes
every tool to Win32. On Linux the patches still apply when imported explicitly
(the tests do this with Win32 mocked); the server only imports this module on
win32.
"""

from __future__ import annotations

import sys

if sys.platform == "win32":
    from claude_computer_use import winshim

    winshim.install()

from claude_computer_use import apps as _ap  # noqa: E402
from claude_computer_use import clipboard as _cb  # noqa: E402
from claude_computer_use import input as _i  # noqa: E402
from claude_computer_use import screen as _s  # noqa: E402
from claude_computer_use import session as _se  # noqa: E402
from claude_computer_use import windows as _wn  # noqa: E402
from claude_computer_use import workspaces as _ws  # noqa: E402

from claude_computer_use.win import backend_windows as bw  # noqa: E402
from claude_computer_use.win import win_platform as wp  # noqa: E402

# Primitive names patched onto each engine module (verified against the engine:
# every caller reads these as module attributes, and nothing does
# `from claude_computer_use.input import move`).
_INPUT_PRIMS = ("move", "click", "drag", "scroll", "key_press", "type_text")
_SCREEN_PRIMS = ("take_screenshot", "grab_jpeg_frame")
_SESSION_PRIMS = ("detect", "get_session", "compositor_hint")


# The engine's clipboard / windows / apps / workspaces modules are Linux-only
# (wl-copy, KWin JS, swaymsg, .desktop files): without these rebinds every
# clipboard_*, window_*, app_* and workspace_* tool failed on Windows.
_PLATFORM_MODULES = {"clipboard": _cb, "windows": _wn, "apps": _ap, "workspaces": _ws}


def _targets():
    """(module, attribute, Windows replacement) for every rebinding."""
    for n in _INPUT_PRIMS:
        yield _i, n, getattr(bw, n)
    for n in _SCREEN_PRIMS:
        yield _s, n, getattr(bw, n)
    for n in _SESSION_PRIMS:
        yield _se, n, getattr(bw, n)
    for mod_name, funcs in wp.PATCHES.items():
        for n, fn in funcs.items():
            yield _PLATFORM_MODULES[mod_name], n, fn


# The engine's own (Linux) functions, recorded before the first rebinding.
_ORIGINALS: dict[tuple[str, str], object] = {}


def apply_patches() -> None:
    """Rebind the engine's primitives to the Windows backend (idempotent)."""
    for mod, n, fn in _targets():
        _ORIGINALS.setdefault((mod.__name__, n), getattr(mod, n))
        setattr(mod, n, fn)


def undo_patches() -> None:
    """Restore the engine's own functions (tests use this to keep the Linux
    backend tests independent of the Windows rebinding)."""
    for mod, n, _fn in _targets():
        key = (mod.__name__, n)
        if key in _ORIGINALS:
            setattr(mod, n, _ORIGINALS[key])


# Apply at import so the engine is already Windows-routed once this module loads.
apply_patches()

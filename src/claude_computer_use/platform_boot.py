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

import os
import sys

# The engine's session.py / config.py call os.getuid() AT IMPORT TIME, which does
# not exist on Windows. We cannot edit the engine, so install a Windows-only shim
# BEFORE importing it. (No-op on Linux: the sys.platform guard skips it.)
if sys.platform == "win32" and not hasattr(os, "getuid"):
    os.getuid = lambda: 0  # type: ignore[attr-defined]

# The engine imports Linux-only modules at MODULE-LOAD time on the desktop-tools path
# (dbus_fast via kwin_bridge.py, evdev via input.py, pywayland, ...). They aren't
# installed on Windows and PyInstaller excludes them, so the import chain
# ModuleNotFoundErrors before our Win32 backend patches can take effect (observed:
# kwin_bridge.py -> `import dbus_fast`). Install a meta-path finder that fabricates a
# lazy stub for any of those roots and their submodules, so the imports succeed. The
# Win32 backend is monkeypatched over the primitives that actually run, so these stubs
# are import-satisfiers only — never edited under computer-use/.
if sys.platform == "win32":
    import importlib.abc as _ilabc
    import importlib.machinery as _ilmach
    import types as _types

    _LINUX_ONLY_ROOTS = {
        "dbus_fast", "evdev", "pywayland", "pydbus", "gi", "Xlib", "uinput",
        "dbus_next", "jeepney",
    }

    def _is_dunder(name):
        return name.startswith("__") and name.endswith("__")

    # A stub that works in every way the engine's Linux modules use these symbols:
    # as a class (used as a base, e.g. `class X(dbus_fast.service.ServiceInterface)`),
    # as a constructor (`MessageBus(...)`), as a decorator factory (`@method()`), and
    # as an attribute chain (`dbus_fast.aio.MessageBus`). The metaclass routes
    # attribute access to fresh stub classes and makes `Stub(callable)` a no-op
    # decorator passthrough; instances accept any __init__ args (for super().__init__).
    class _StubMeta(type):
        def __getattr__(cls, name):
            if _is_dunder(name):
                raise AttributeError(name)
            return _stub_class(f"{cls.__name__}.{name}")

        def __call__(cls, *a, **k):
            if len(a) == 1 and callable(a[0]) and not k:  # @decorator() -> fn
                return a[0]
            return super().__call__(*a, **k)

    def _inst_init(self, *a, **k):
        pass

    def _inst_getattr(self, name):
        if _is_dunder(name):
            raise AttributeError(name)
        return _stub_class(name)

    def _inst_call(self, *a, **k):
        if len(a) == 1 and callable(a[0]) and not k:
            return a[0]
        return _stub_class("stub")()

    def _stub_class(name):
        return _StubMeta(name, (), {
            "__init__": _inst_init,
            "__getattr__": _inst_getattr,
            "__call__": _inst_call,
        })

    class _StubModule(_types.ModuleType):
        __path__: list = []  # marks it as a package so submodule imports proceed

        def __getattr__(self, name):
            if _is_dunder(name):
                raise AttributeError(name)
            return _stub_class(f"{self.__name__}.{name}")

    class _StubFinder(_ilabc.MetaPathFinder, _ilabc.Loader):
        def find_spec(self, fullname, path=None, target=None):
            if fullname.split(".")[0] in _LINUX_ONLY_ROOTS:
                return _ilmach.ModuleSpec(fullname, self, is_package=True)
            return None

        def create_module(self, spec):
            return _StubModule(spec.name)

        def exec_module(self, module):
            pass

    sys.meta_path.insert(0, _StubFinder())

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


def apply_patches() -> None:
    """Rebind the engine's primitives to the Windows backend (idempotent)."""
    for n in _INPUT_PRIMS:
        setattr(_i, n, getattr(bw, n))
    for n in _SCREEN_PRIMS:
        setattr(_s, n, getattr(bw, n))
    for n in _SESSION_PRIMS:
        setattr(_se, n, getattr(bw, n))
    for mod_name, funcs in wp.PATCHES.items():
        for n, fn in funcs.items():
            setattr(_PLATFORM_MODULES[mod_name], n, fn)


# Apply at import so the engine is already Windows-routed once this module loads.
apply_patches()

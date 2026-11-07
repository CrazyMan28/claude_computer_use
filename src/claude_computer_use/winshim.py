"""Import-time compatibility for running the engine's shared modules on Windows.

* ``os.getuid`` shim: the Linux modules call it at import; Windows lacks it.
* Stub modules for Linux-only packages (dbus_fast, evdev, pywayland, ...), so the
  shared engine modules import cleanly. They are import-satisfiers only: on
  Windows the real work is done by the Win32 backend (see platform_boot).

``install()`` is idempotent. The server calls it through platform_boot; the test
suite calls it directly on Windows (without the Win32 rebinding).
"""

from __future__ import annotations

import importlib.abc as _ilabc
import importlib.machinery as _ilmach
import os
import sys
import types as _types

# The engine imports Linux-only modules at MODULE-LOAD time on the desktop-tools path
# (dbus_fast via kwin_bridge.py, evdev via input.py, pywayland, ...). They aren't
# installed on Windows, so the import chain would fail (e.g. kwin_bridge.py ->
# `import dbus_fast`). A meta-path finder fabricates a lazy stub for any of those
# roots and their submodules so the imports succeed.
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


_FINDER = _StubFinder()


def install() -> None:
    if not hasattr(os, "getuid"):
        os.getuid = lambda: 0  # type: ignore[attr-defined]
    if _FINDER not in sys.meta_path:
        sys.meta_path.insert(0, _FINDER)

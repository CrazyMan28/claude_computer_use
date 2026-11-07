"""The Windows backend tests normally run on LINUX with Win32 absent: mss/pywin32
are import-guarded in backend_windows, so this cross-checks the Windows-only
logic without a Windows box. They also run on real Windows (CI)."""

from __future__ import annotations

import os

if not hasattr(os, "getuid"):
    os.getuid = lambda: 0  # type: ignore[attr-defined]

"""Who else on this computer can open our files."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from claude_computer_use.config import config_dir

SYSTEM, ADMINS = "S-1-5-18", "S-1-5-32-544"
_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"


def _me() -> str:
    import win32api
    import win32security as w

    token = w.OpenProcessToken(win32api.GetCurrentProcess(), 0x8)
    return w.ConvertSidToStringSid(w.GetTokenInformation(token, w.TokenUser)[0])


SECRETS = ("config.yaml", "policy.yaml", "devices.json", "forge.json", "tls/key.pem")
_seen: tuple[float, str, Optional[str]] | None = None


def exposed() -> Optional[str]:
    """Why another account could read ccu's keys or change its rules, or None. Looked up every few seconds."""
    global _seen
    here = str(config_dir())
    if _seen is None or _seen[1] != here or time.monotonic() - _seen[0] > 5:
        try:
            open_ = [n for n in SECRETS if (Path(here) / n).exists() and others(Path(here) / n)]
            why = f"Other accounts on this computer can open ccu's {', '.join(open_)}. Run ccu setup" if open_ else None
        except Exception:  # noqa: BLE001 - not knowing is not safe
            why = "ccu could not check who can open its files"
        _seen = (time.monotonic(), here, why)
    return _seen[2]


def others(path: Path) -> list[str]:
    """Accounts besides the owner and the system that were given access."""
    if sys.platform != "win32":
        return ["other users"] if Path(path).stat().st_mode & 0o077 else []
    import win32security as w

    dacl = w.GetFileSecurity(str(path), w.DACL_SECURITY_INFORMATION).GetSecurityDescriptorDacl()
    if dacl is None:
        return ["S-1-1-0"]
    ok = {SYSTEM, ADMINS, _me(), "S-1-3-0", "S-1-3-4"}
    found = {w.ConvertSidToStringSid(dacl.GetAce(i)[-1]) for i in range(dacl.GetAceCount())}
    return sorted(found - ok)


def close(path: Path) -> None:
    """Take that access away, here and below."""
    path = Path(path)
    if sys.platform != "win32":
        for p in [path, *path.rglob("*")]:
            os.chmod(p, 0o700 if p.is_dir() else 0o600)
        return
    import win32security as w

    # Set in one go, not taken away one by one: icacls can't remove an account Windows no longer knows.
    below = 3 if path.is_dir() else 0  # files and folders inside inherit it
    dacl = w.ACL()
    for sid in (_me(), SYSTEM, ADMINS):
        dacl.AddAccessAllowedAceEx(w.ACL_REVISION_DS, below, 0x1F01FF, w.ConvertStringSidToSid(sid))
    try:
        w.SetNamedSecurityInfo(str(path), w.SE_FILE_OBJECT, w.DACL_SECURITY_INFORMATION
                               | w.PROTECTED_DACL_SECURITY_INFORMATION, None, None, dacl, None)
    except w.error as exc:
        raise OSError(f"could not change who may open {path}") from exc
    if path.is_dir() and any(path.iterdir()):
        icacls(path / "*", "/reset", "/T", "/C")


def icacls(path: Path, *args: str) -> None:
    r = subprocess.run([str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "icacls.exe"), str(path),
                        *args, "/Q"], capture_output=True, text=True, creationflags=0x08000000)
    if r.returncode:
        raise OSError(f"could not change who may open {path}")


def admin_owned(path: Path) -> bool:
    """Only an administrator can have put this file here."""
    try:
        if sys.platform != "win32":
            s = Path(path).stat()
            return s.st_uid == 0 and not s.st_mode & 0o022
        import win32security as w

        sid = w.GetFileSecurity(str(path), w.OWNER_SECURITY_INFORMATION).GetSecurityDescriptorOwner()
        return w.ConvertSidToStringSid(sid) in (SYSTEM, ADMINS, _INSTALLER)
    except Exception:  # noqa: BLE001 - unreadable means no
        return False

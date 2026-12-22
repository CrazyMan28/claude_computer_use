"""Start a process that can be killed together with everything it starts.

Windows: a job object that dies with us. The process starts suspended and joins
the job before its first instruction, so nothing can slip out in between.
Linux: its own process group, killed as a whole, and then whatever left the group,
found by a mark in its environment. A program that wipes its environment on purpose
gets away from that; only a separate account stops it.
"""

from __future__ import annotations

import os
import secrets
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Mapping, Optional, Sequence

_KEEP = {
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE",
    "HOMEDRIVE", "HOMEPATH", "USERNAME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES",
    "PROGRAMFILES(X86)", "PROGRAMW6432", "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)",
    "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS",
    "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "SHELL", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR",
}


def clean_env(extra: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    """Only what programs need to run. Keys, tokens and our own settings stay out."""
    return {**{k: v for k, v in os.environ.items() if k.upper() in _KEEP}, **(extra or {})}


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _nt = ctypes.WinDLL("ntdll")
    _SUSPENDED, _NO_WINDOW = 0x4, 0x08000000
    _KILL_ON_CLOSE, _EXTENDED = 0x2000, 9

    class _Basic(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class _Limits(ctypes.Structure):
        _fields_ = [("Basic", _Basic), ("Io", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t)]

    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _nt.NtResumeProcess.argtypes = [wintypes.HANDLE]

    def _new_job():
        job = _k32.CreateJobObjectW(None, None)
        limits = _Limits()
        limits.Basic.LimitFlags = _KILL_ON_CLOSE
        if not job or not _k32.SetInformationJobObject(job, _EXTENDED, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise OSError(ctypes.get_last_error(), "could not create a job object")
        return job


MARK = "AGENT_RUN_ID"


def marked(mark: str, proc: Path = Path("/proc")) -> list[int]:
    """Processes started, directly or not, by the one with this mark."""
    want, found = f"{MARK}={mark}".encode(), []
    for d in proc.iterdir():
        try:
            env = (d / "environ").read_bytes().split(b"\0") if d.name.isdigit() else []
        except OSError:
            continue
        if any(v == want or v.startswith(want + b"/") for v in env):
            found.append(int(d.name))
    return found


class Contained:
    def __init__(self, argv: Sequence[str], cwd: Path | str, env: Mapping[str, str],
                 stderr=subprocess.DEVNULL, binary: bool = False) -> None:
        kw: dict = dict(cwd=str(cwd), env=dict(env), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr)
        if not binary:
            kw |= dict(text=True, encoding="utf-8", errors="replace", bufsize=1)
        self._job = None
        if sys.platform == "win32":
            self._job = _new_job()
            try:
                self.proc = subprocess.Popen(argv, creationflags=_SUSPENDED | _NO_WINDOW, **kw)
            except BaseException:
                _k32.CloseHandle(self._job)
                raise
            handle = int(self.proc._handle)  # type: ignore[attr-defined]
            if not _k32.AssignProcessToJobObject(self._job, handle) or _nt.NtResumeProcess(handle):
                self.proc.kill()
                self.kill()
                raise OSError("could not contain the process")
        else:
            # Our own mark comes first, so killing the runner also finds the agents it started.
            self._mark = f"{os.environ.get(MARK, '')}/{secrets.token_hex(8)}"
            kw["env"][MARK] = self._mark
            self.proc = subprocess.Popen(argv, start_new_session=True, **kw)
        self.stdin, self.stdout = self.proc.stdin, self.proc.stdout

    def kill(self) -> None:
        if sys.platform == "win32":
            job, self._job = self._job, None
            if job:
                _k32.TerminateJobObject(job, 1)
                _k32.CloseHandle(job)
        else:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            for _ in range(5):  # one that was just being started shows up on the next look
                left = marked(self._mark)
                for pid in left:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                if not left:
                    break
                time.sleep(0.02)

    def wait(self, timeout: float) -> Optional[int]:
        try:
            return self.proc.wait(timeout)
        except subprocess.TimeoutExpired:
            return None

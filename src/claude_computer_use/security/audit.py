"""Append-only audit log of every tool call decision.

One JSON line per call in ``<data dir>/audit.jsonl``. Each line carries the
SHA-256 of the line before it, so an edited or deleted line breaks the chain
(``ccu audit --verify``). Arguments are summarized, never stored whole: long
values are cut and anything that looks like a secret is masked.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from claude_computer_use import config as cfgmod

MAX_ARGS, MAX_NAME, MAX_REASON = 30, 40, 500
_SECRET_KEY = re.compile(r"pass|secret|token|key|auth|cookie|credential", re.I)
_lock = threading.Lock()
GENESIS = "0" * 64


def audit_file() -> Path:
    return cfgmod.data_dir() / "audit.jsonl"


def summarize_args(args: dict[str, Any] | None, limit: int = 80) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in list((args or {}).items())[:MAX_ARGS]:
        name = str(k)[:MAX_NAME]
        if _SECRET_KEY.search(str(k)):
            out[name] = "***"
            continue
        s = v if isinstance(v, str) else json.dumps(v, default=str)
        out[name] = s if len(s) <= limit else s[:limit] + f"… ({len(s)} chars)"
    return out


def clean(text: Any) -> str:
    """Text that can be stored, signed and sent: half characters, which no encoding takes, become ?."""
    return str(text).encode("utf-8", "replace").decode("utf-8")


def _last_hash(path: Path) -> str:
    try:
        with open(path, "rb") as f:
            size = f.seek(0, 2)
            back, end = 8192, b""
            while b"\n" not in end:  # until the whole last line is in view
                f.seek(max(0, size - back))
                end = f.read().rstrip(b"\r\n")
                if back >= size:
                    break
                back *= 4
        last = end.rpartition(b"\n")[2]
        return hashlib.sha256(last).hexdigest() if last else GENESIS
    except FileNotFoundError:
        return GENESIS


def record(client: str, tool: str, outcome: str, reason: str = "",
           args: dict[str, Any] | None = None, **extra: Any) -> dict:
    entry = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "client": clean(client)[:100],
        "tool": clean(tool)[:100],
        "outcome": outcome,
        "reason": clean(reason)[:MAX_REASON],
        "args": {clean(k): clean(v) for k, v in summarize_args(args).items()},
        **extra,
    }
    path = audit_file()
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        entry["prev"] = _last_hash(path)
        line = json.dumps(entry, sort_keys=True, separators=(",", ":"))
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    return entry


def tail(n: int = 50) -> list[dict]:
    try:
        lines = audit_file().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    out = []
    for line in lines[-n:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def verify(lines: Iterable[str] | None = None) -> tuple[bool, int]:
    """Check the hash chain. Returns (ok, number of the first bad line or count)."""
    if lines is None:
        try:
            lines = audit_file().read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return True, 0
    prev = GENESIS
    n = 0
    for n, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
        except ValueError:
            return False, n
        if entry.get("prev") != prev:
            return False, n
        prev = hashlib.sha256(line.encode("utf-8")).hexdigest()
    return True, n

"""Let Codex or Forge use ccu's tools, and end that again.

Both get a token that works on this computer only and may use no desktop or
browser tool until the owner says so. For Codex ccu writes the entry in Codex's
own settings itself; Forge's owner pastes it.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import time
import tomllib
from pathlib import Path
from typing import Optional

from claude_computer_use import config as cfgmod
from claude_computer_use.hub import agents
from claude_computer_use.security import policy
from claude_computer_use.security.core import Core, CoreError

APPS = {"codex": "Codex", "forge": "Forge"}
_asked: dict[str, str] = {}  # app -> its request on the phone
_found: tuple[float, dict[str, bool]] = (0.0, {})


def _codex_file() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"


def _url() -> str:
    return f"http://127.0.0.1:{int(cfgmod.load_config()['port'])}/mcp"


# ------------------------------------------------------------------ Codex's settings

def _parts(text: str) -> tuple[Optional[dict], dict]:
    """Our entry, and everything else."""
    rest = tomllib.loads(text)
    servers = rest.get("mcp_servers", {})
    ours = servers.pop("ccu", None)
    if not servers:
        rest.pop("mcp_servers", None)
    return ours, rest


def edited(text: str, entry: Optional[dict]) -> str:
    """The settings with our entry replaced, or removed. ValueError if anything else would change."""
    nl, out, ours = "\r\n" if "\r\n" in text else "\n", [], False
    for line in text.splitlines(keepends=True):
        if header := re.match(r"\s*\[+([^\]]+)\]", line):
            ours = f"{re.sub(r'[\s\"\']', '', header[1])}.".startswith("mcp_servers.ccu.")
        if not ours or line.lstrip().startswith("#"):
            out.append(line)
    new = "".join(out)
    if entry:
        lines = ["[mcp_servers.ccu]", f'url = "{entry["url"]}"',
                 f'http_headers = {{ Authorization = "{entry["http_headers"]["Authorization"]}" }}']
        new = (new.rstrip("\r\n") + nl * 2 if new.strip() else "") + nl.join(lines) + nl
    if _parts(new) != (entry, _parts(text)[1]):
        raise ValueError("the entry can't be edited on its own")
    return new


def _edit_codex(entry: Optional[dict], save: bool = True) -> None:
    path = _codex_file().resolve()
    try:
        text = path.read_bytes().decode("utf-8") if path.exists() else ""
        new = edited(text, entry)
        if not save or new == text:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.ccu")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(new.encode("utf-8"))
        os.replace(tmp, path)
    except (OSError, ValueError) as exc:
        raise CoreError(f"Codex's settings were left alone, because {path} could not be edited safely: {exc}") from None


def _codex_token() -> str:
    try:
        ours = _parts(_codex_file().read_text(encoding="utf-8"))[0]
        return str(ours["http_headers"]["Authorization"]).removeprefix("Bearer ")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


# ------------------------------------------------------------------ connecting

def _look() -> dict[str, bool]:
    global _found
    if time.monotonic() - _found[0] > 15 or not _found[1]:
        forge = (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Forge").is_dir() \
            if sys.platform == "win32" else bool(shutil.which("forge"))
        _found = (time.monotonic(), {"codex": bool(agents.command("codex")), "forge": forge})
    return {**_found[1], "codex": _found[1]["codex"] or _codex_file().parent.is_dir()}


def _connected(name: str) -> bool:
    c = policy.load_policy()["clients"].get(name)
    return bool(c) and (name != "codex" or policy.hash_token(_codex_token()) == c.get("token_sha256"))


def state(core: Core) -> list[dict]:
    found = _look()
    return [{"name": n, "label": label, "found": found[n], "connected": _connected(n),
             "pending": core.outcome(_asked.get(n, "")) == "awaiting_approval"} for n, label in APPS.items()]


def connect(core: Core, actor: str, name, on=True) -> dict:
    if name not in ("codex", "forge") or not isinstance(on, bool):
        raise CoreError("name is codex or forge, and on is true or false")
    core.withdraw(_asked.pop(name, ""))
    if not on:
        if name in policy.load_policy()["clients"]:
            core.change(actor, {"op": "client_remove", "name": name})
        if name == "codex" and _codex_file().exists():
            _edit_codex(None)
        return {"status": "done"}
    token = policy.new_token()
    entry = {"url": _url(), "http_headers": {"Authorization": f"Bearer {token}"}}
    if name == "codex":
        _edit_codex(entry, save=False)  # find out now, not after the owner approved
    got = core.change(actor, {"op": "client_add", "name": name, "token_sha256": policy.hash_token(token),
                              "preset": "deny", "ttl_days": 0, "loopback_only": True, "reset": True},
                      first=lambda: _edit_codex(entry) if name == "codex" else None,
                      note="It may use no desktop or browser tool until you allow that, whatever it was allowed before."
                           + (f" ccu adds its entry to {_codex_file()}." if name == "codex" else ""))
    _asked[name] = got["id"]
    return got if name == "codex" else {**got, "url": entry["url"], "token": token}

"""Let Codex, Cursor or Forge use ccu's tools, and end that again.

Each gets a token that works on this computer only and may use no desktop or
browser tool until the owner says so. For Codex and Cursor ccu writes the entry in
their own settings itself; Forge's owner pastes it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import tomllib
from pathlib import Path
from typing import Optional

from claude_computer_use import config as cfgmod
from claude_computer_use.hub import agents, hooks
from claude_computer_use.hub.common import only_once, same_style
from claude_computer_use.security import policy
from claude_computer_use.security.core import Core, CoreError

APPS = {"codex": "Codex", "cursor": "Cursor", "forge": "Forge"}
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


# ------------------------------------------------------------------ Cursor's settings

def _servers(text: str) -> dict:
    data = json.loads(text, object_pairs_hook=only_once) if text.strip() else {}
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise ValueError("it is not a list of servers")
    return data


def edited_cursor(text: str, entry: Optional[dict]) -> str:
    data = _servers(text)
    rest = {k: v for k, v in data.get("mcpServers", {}).items() if k != "ccu"}
    new = {**data, "mcpServers": {**rest, **({"ccu": entry} if entry else {})}}
    return text if new == data else same_style(text, new)


# ------------------------------------------------------------------ either of them

def file_of(name: str) -> Path:
    return _codex_file() if name == "codex" else cfgmod.cursor_dir() / "mcp.json"


def entry_for(name: str, token: str) -> dict:
    return {"url": _url(), "http_headers" if name == "codex" else "headers": {"Authorization": f"Bearer {token}"}}


def write(name: str, entry: Optional[dict], save: bool = True) -> None:
    """Put our entry in the app's settings, or take it out. Without ``save`` it only finds out whether that works."""
    path = file_of(name).resolve()
    try:
        text = path.read_bytes().decode("utf-8") if path.exists() else ""
        new = (edited if name == "codex" else edited_cursor)(text, entry)
        if not save or new == text:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.ccu")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(new.encode("utf-8"))
        os.replace(tmp, path)
    except (OSError, ValueError, RecursionError) as exc:
        raise CoreError(f"{APPS[name]}'s settings were left alone, because {path} could not be edited safely: {exc}") from None


def _token(name: str) -> str:
    """The key that is in the app's settings now."""
    try:
        text = file_of(name).read_text(encoding="utf-8")
        ours = _parts(text)[0]["http_headers"] if name == "codex" else _servers(text)["mcpServers"]["ccu"]["headers"]
        return str(ours["Authorization"]).removeprefix("Bearer ")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return ""


# ------------------------------------------------------------------ connecting

def found() -> dict[str, bool]:
    """Which of them are on this computer."""
    global _found
    if time.monotonic() - _found[0] > 15 or not _found[1]:
        forge = (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Forge").is_dir() \
            if sys.platform == "win32" else bool(shutil.which("forge"))
        _found = (time.monotonic(), {"codex": bool(agents.command("codex")), "forge": forge})
    return {**_found[1], "codex": _found[1]["codex"] or _codex_file().parent.is_dir(), "cursor": cfgmod.cursor_dir().is_dir()}


def connected(name: str) -> bool:
    c = policy.load_policy()["clients"].get(name)
    return bool(c) and (name == "forge" or policy.hash_token(_token(name)) == c.get("token_sha256"))


def state(core: Core) -> list[dict]:
    here = found()
    return [{"name": n, "label": label, "found": here[n], "connected": connected(n),
             "pending": core.outcome(_asked.get(n, "")) == "awaiting_approval"} for n, label in APPS.items()]


def connect(core: Core, actor: str, name, on=True) -> dict:
    if not isinstance(name, str) or name not in APPS or not isinstance(on, bool):
        raise CoreError(f"name is one of {', '.join(APPS)}, and on is true or false")
    core.withdraw(_asked.pop(name, ""))
    if not on:
        if name in policy.load_policy()["clients"]:
            core.change(actor, {"op": "client_remove", "name": name})
        if name != "forge" and file_of(name).exists():
            write(name, None)
        return {"status": "done"}
    token = policy.new_token()
    entry = entry_for(name, token)
    if name != "forge":
        write(name, entry, save=False)  # find out now, not after the owner approved
    got = core.change(actor, add(name, token), first=lambda: hooks.put_all([(file_of(name).resolve(), lambda: write(name, entry))] if name != "forge" else []),
                      note="Whatever it was allowed on this computer before is taken away."
                           + (f" ccu adds its entry to {file_of(name)}." if name != "forge" else ""))
    _asked[name] = got["id"]
    return got if name != "forge" else {**got, "url": entry["url"], "token": token}


def add(name: str, token: str) -> dict:
    """The change that lets it in: with a key for this computer only, and no tool allowed yet."""
    return {"op": "client_add", "name": name, "token_sha256": policy.hash_token(token),
            "preset": "deny", "ttl_days": 0, "loopback_only": True, "reset": True}

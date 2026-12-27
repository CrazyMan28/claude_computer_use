"""What is still missing before Claude Code can message an agent, and the one change that sets up the first agents.

Worked out here once, for the app and for the ``ccu`` command. In the order the owner does them.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

from claude_computer_use.hub import agents, isolation, workspace
from claude_computer_use.security import changes, policy
from claude_computer_use.security.core import Core, CoreError


def steps(core: Core) -> list[dict]:
    from claude_computer_use.hub import service

    hub = policy.load_policy()["hub"]
    on = {n: a for n, a in hub["agents"].items() if a.get("enabled")}
    may = {t for pair, mode in hub["pairs"].items() if mode != "off" and (t := pair.partition(">")[2]) in on}
    folder = any(p.get("enabled") for p in hub["projects"].values())
    apart = service.isolated()
    talks = any(mode != "off" for mode in hub["talk"].values())  # between windows the owner opens, which need no account
    todo = [n for n in isolation.accounts(on) if n not in isolation.signed_in()] if apart else []
    return [
        {"id": "phone", "done": bool(core.registry.list())},
        {"id": "agent", "done": bool(hub["enabled"] and ((may and folder) or talks))},
        {"id": "account", "done": bool(hub["reduced_protection"] or apart or (talks and not isolation.accounts(on)))},
        {"id": "signin", "done": not todo, "agents": todo},
    ]


def local(path: str) -> str:
    """Refuses a share on another computer before anything looks at it. Even asking whether it exists sends its
    name there, and on Windows the owner's sign-in."""
    if path[:2].replace("\\", "/") == "//" or (sys.platform == "win32" and path.startswith(("\\", "/"))):
        raise CoreError("that is not a folder on this computer. Use its whole path" + (", like C:\\code\\shop" if sys.platform == "win32" else ""))
    return path


def folder(path) -> dict:
    """What a folder would be called here, and why agents couldn't work in it. Said when it is chosen."""
    if not isinstance(path, str) or not path or "\0" in path or not Path(local(path)).is_absolute():
        raise CoreError("path is the whole path of a folder")
    at, there = Path(path).resolve(), policy.load_policy()["hub"]["projects"]
    name = next((n for n, p in there.items() if Path(p["path"]) == at), None)
    if name is None:
        base = re.sub(r"[^a-z0-9]+", "-", at.name.lower()).strip("-")[:28] or "project"
        name = next(n for n in (base, *(f"{base}-{i}" for i in range(2, 999))) if n not in there)
    return {"path": str(at), "name": name, "problem": workspace.folder_problem(str(at))}


def projects(most: int = 4) -> list[str]:
    """Where agents could work: Git projects that Claude Code knows on this computer, the last used first."""
    own = os.environ.get("CLAUDE_CONFIG_DIR")
    home = Path(own) if own else Path.home() / ".claude"
    seen: list[tuple[float, Path]] = []
    try:
        known = json.loads(((home if own else Path.home()) / ".claude.json").read_text(encoding="utf-8"))["projects"]
        for name in known:
            at, notes = Path(name), home / "projects" / re.sub("[^a-zA-Z0-9]", "-", name)
            if name.isprintable() and ".claude" not in at.parts and at.is_dir() and notes.is_dir():
                seen.append((notes.stat().st_mtime, at))
    except (OSError, ValueError, KeyError, TypeError):  # no Claude Code yet, or a file we don't understand
        return []
    out: list[str] = []
    each = dict.fromkeys(at for _, at in sorted(seen, reverse=True))  # on Windows C:/shop and c:/shop are one folder
    for at in list(each)[:12]:  # Git is asked about each one, so not about hundreds
        if len(out) < most and not workspace.folder_problem(str(at)):
            out.append(str(at))
    return out


def team(kinds, path, rule: Optional[str] = None) -> list[dict]:
    """Everything it takes until Claude Code may message these agents in this folder. Empty if it may already.
    Without a ``rule`` one that exists stays as it is, and a new one asks."""
    from claude_computer_use.setup_tools import by_hand

    if not isinstance(kinds, list) or not kinds or not all(k in ("claude", "codex") for k in kinds):
        raise CoreError("name one or both of: claude, codex")
    for kind in kinds:
        if not agents.command(kind):
            raise CoreError(f"{changes.APPS[kind]} is not installed. Install it, then try again: {by_hand(kind)}")
    at = folder(path)
    if why := at["problem"]:
        raise CoreError(f"{at['path']}: {why}" + (". Agents work on a copy that Git makes, so it has to be a Git "
                                                  "project with a commit" if Path(at["path"]).is_dir() else ""))
    hub, ops = policy.load_policy()["hub"], []
    if not hub["enabled"]:
        ops.append({"op": "hub", "enabled": True})
    for kind in dict.fromkeys(kinds):
        mine = sorted((n for n, a in hub["agents"].items() if a.get("kind") == kind),
                      key=lambda n: not hub["agents"][n].get("enabled"))
        names = ([] if kind == "codex" else [kind]) + [f"{kind}-{i}" for i in range(1 if kind == "codex" else 2, 99)]
        name = mine[0] if mine else next(n for n in names if n not in hub["agents"])
        if not mine:
            ops.append({"op": "agent_set", "name": name, "kind": kind, "label": changes.APPS[kind], "enabled": True})
        elif not hub["agents"][name].get("enabled"):
            ops.append({"op": "agent_set", "name": name, "enabled": True})
        now = hub["pairs"].get(f"{changes.LOCAL_CLIENT}>{name}", "off")
        if now != (want := rule or ("ask" if now == "off" else now)):
            ops.append({"op": "pair_set", "caller": changes.LOCAL_CLIENT, "target": name, "mode": want})
    there = hub["projects"].get(at["name"])
    if not (there and there.get("enabled")):
        ops.append({"op": "project_set", "name": at["name"], "enabled": True, **({} if there else {"path": at["path"]})})
    return ops

"""What is still missing before Claude Code can message an agent, and the one change that sets up the first agents.

Worked out here once, for the app and for the ``ccu`` command. In the order the owner does them.
"""

from __future__ import annotations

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
    folder = hub["any_folder"] or any(p.get("enabled") for p in hub["projects"].values())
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
    at, there = workspace.project_of(Path(local(str(Path(path).resolve())))), policy.load_policy()["hub"]["projects"]
    name = next((n for n, p in there.items() if Path(p["path"]) == at), None)
    if name is None:
        base = re.sub(r"[^a-z0-9]+", "-", at.name.lower()).strip("-")[:28] or "project"
        name = next(n for n in (base, *(f"{base}-{i}" for i in range(2, 999))) if n not in there)
    return {"path": str(at), "name": name, "problem": workspace.folder_problem(str(at))}


def team(kinds, path=None, rule: Optional[str] = None, grok: bool = False) -> list[dict]:
    """Everything it takes until Claude Code may start and message these agents. Empty if it may already.
    Without a ``path`` whoever starts one names the folder. Without a ``rule`` one that exists stays as it is, and
    a new one asks. ``grok`` may message them too then, and always asks."""
    from claude_computer_use.setup_tools import by_hand

    if not isinstance(kinds, list) or not kinds or not all(k in ("claude", "codex") for k in kinds):
        raise CoreError("name one or both of: claude, codex")
    for kind in kinds:
        if not agents.command(kind):
            raise CoreError(f"{changes.APPS[kind]} is not installed. Install it, then try again: {by_hand(kind)}")
    at = folder(path) if path else None
    if at and (why := at["problem"]):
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
        if grok and f"grok>{name}" not in hub["pairs"]:
            ops.append({"op": "pair_set", "caller": "grok", "target": name, "mode": "ask"})
    if at is None:
        return ops if hub["any_folder"] else [*ops, {"op": "any_folder", "on": True}]
    there = hub["projects"].get(at["name"])
    if not (there and there.get("enabled")):
        ops.append({"op": "project_set", "name": at["name"], "enabled": True, **({} if there else {"path": at["path"]})})
    return ops

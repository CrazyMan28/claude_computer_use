"""ccu's own entries in the settings of Claude Code and Codex.

Both apps can run a small command at set moments. ccu adds its command there only
after the owner approved the exact text on their phone, and touches nothing else.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Optional

from claude_computer_use.security import policy
from claude_computer_use.security.changes import WINDOWS
from claude_computer_use.security.core import Core, CoreError

APPS = {"claude-code": "Claude Code", "codex": "Codex"}
EVENTS = {"check": ("PreToolUse",), "messages": ("SessionStart", "UserPromptSubmit", "Stop")}
LABELS = {"check": "Permission check", "messages": "Incoming messages"}
CHECK_SECONDS, SHOW_SECONDS, WAIT_SECONDS = 90, 15, 24 * 3600
_asked: dict[tuple[str, str], str] = {}
ran: dict[tuple[str, str], float] = {}  # when each last ran, since ccu started


def file_of(app: str) -> Path:
    if app == "codex":
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "hooks.json"
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"


def command() -> list[str]:
    exe = Path(sys.executable).with_name("ccu-hook.exe" if sys.platform == "win32" else "ccu-hook")
    # -P: or Python would take modules from the folder that is open in the app.
    return [str(exe)] if exe.is_file() else [sys.executable, "-P", "-m", "claude_computer_use.hook"]


def _line(argv: list[str]) -> str:
    """One line that cmd, PowerShell and sh all understand: a path with spaces needs its short name on Windows."""
    if sys.platform == "win32" and " " in argv[0]:
        import win32api

        argv = [win32api.GetShortPathName(argv[0]), *argv[1:]]
    return " ".join(f'"{a}"' if " " in a else a for a in argv)


def entries(app: str, hook: str) -> dict[str, list[dict]]:
    """What ccu puts under each event."""
    out = {}
    for event in EVENTS[hook]:
        seconds = CHECK_SECONDS if hook == "check" else SHOW_SECONDS
        if app == "codex":
            ours = [{"type": "command", "command": _line([*command(), app, event]), "timeout": seconds}]
        else:
            exe, *args = command()
            ours = [{"type": "command", "command": exe, "args": [*args, app, event], "timeout": seconds}]
            if hook == "check":  # or a check that crashed would let the tool run
                ours[0]["onFailure"] = "block"
            elif event != "UserPromptSubmit":  # waits in the background, and wakes the window when a message comes
                ours.append({"type": "command", "command": exe, "args": [*args, app, "wait"], "timeout": WAIT_SECONDS,
                             "asyncRewake": True})
        if hook == "check":
            ours[0]["statusMessage"] = "Checking with ccu"
        out[event] = [{**({"matcher": "*"} if hook == "check" else {}), "hooks": ours}]
    return out


# ------------------------------------------------------------------ the file

def _strict(pairs: list) -> dict:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise ValueError("a name is in it twice")
    return out


def _read(app: str) -> tuple[bytes, dict]:
    path = file_of(app)
    raw = path.read_bytes() if path.exists() else b""
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_strict) if raw.strip() else {}
    except RecursionError:
        raise ValueError("it has too many levels") from None
    if not isinstance(data, dict):
        raise ValueError("it is not a set of settings")
    groups = data.get("hooks", {})
    if not isinstance(groups, dict) or not all(
            isinstance(gs, list) and all(isinstance(g, dict) and isinstance(g.get("hooks"), list)
                                         and all(isinstance(h, dict) for h in g["hooks"]) for g in gs)
            for gs in groups.values()):
        raise ValueError("its hooks are not written as expected")
    return raw, data


def _words(h: dict) -> list[str]:
    """The program and what it is given, as far as that is text."""
    command, args = h.get("command"), h.get("args")
    if not isinstance(command, str):
        return []
    if isinstance(args, list):
        return [command, *(a for a in args if isinstance(a, str))]
    command = re.sub(r"""^(?:\s*\w+=(?:"[^"]*"|'[^']*'|\S*))+""", "", command)  # KEY=value before it
    return [a or b for a, b in re.findall(r'"([^"]+)"|(\S+)', command)]


def _is_ours(h: dict) -> bool:
    words = _words(h)
    name = re.split(r"[\\/]", words[0])[-1].lower() if words else ""
    return name in ("ccu-hook", "ccu-hook.exe") or (name.startswith("python") and "claude_computer_use.hook" in words[1:4])


def _without(data: dict, hook: Optional[str] = None) -> dict:
    """The settings without our entries: for one hook, or all of them."""
    out = dict(data)
    if "hooks" not in data:
        return out
    groups: dict[str, list] = {}
    for event, gs in data["hooks"].items():
        if hook and event not in EVENTS[hook]:
            groups[event] = gs
            continue
        kept = []
        for g in gs:
            theirs = [h for h in g["hooks"] if not _is_ours(h)]
            if theirs or not g["hooks"]:
                kept.append(g if len(theirs) == len(g["hooks"]) else {**g, "hooks": theirs})
        if kept or not gs:
            groups[event] = kept
    out["hooks"] = groups
    if not groups and data["hooks"]:
        del out["hooks"]
    return out


def _with(data: dict, app: str, hook: str) -> dict:
    out = _without(data, hook)
    groups = dict(out.get("hooks") or {})
    for event, ours in entries(app, hook).items():
        groups[event] = [*groups.get(event, []), *ours]
    return {**out, "hooks": groups}


def _write(app: str, hook: str, on: bool) -> None:
    path = file_of(app).resolve()
    try:
        raw, data = _read(app)
        new = _with(data, app, hook) if on else _without(data, hook)
        if new == data:
            return
        if _without(new) != _without(data):
            raise ValueError("something else would change")
        text = raw.decode("utf-8-sig")
        indent = re.search(r"\n([ \t]+)\"", text)
        body = json.dumps(new, indent=indent[1] if indent else 2, ensure_ascii=False, allow_nan=False) + "\n"
        if "\r\n" in text:
            body = body.replace("\n", "\r\n")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.ccu")
        _save(tmp, body.encode("utf-8"))
        if (path.read_bytes() if path.exists() else b"") != raw:
            tmp.unlink()
            raise ValueError("another program changed it just now. Try again")
        if raw:
            _keep(path, raw)
        os.replace(tmp, path)
    except (OSError, ValueError, RecursionError) as exc:
        raise CoreError(f"{APPS[app]}'s settings were left alone, because {path} could not be edited safely: {exc}") from None


def _save(path: Path, data: bytes, how: int = os.O_TRUNC) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | how | getattr(os, "O_BINARY", 0), 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def _keep(path: Path, raw: bytes) -> None:
    """A copy of the file as it was, which never takes the place of an earlier one."""
    name = f"{path.name}.ccu-backup-{time.strftime('%Y%m%d-%H%M%S')}"
    for n in range(1, 100):
        try:
            return _save(path.with_name(name if n == 1 else f"{name}-{n}"), raw, os.O_EXCL)
        except FileExistsError:
            pass
    raise ValueError("no copy of it could be saved")


# ------------------------------------------------------------------ for the apps

def _ours(data: dict, hook: str) -> dict[str, list[dict]]:
    return {e: [g for g in data.get("hooks", {}).get(e, []) if any(_is_ours(h) for h in g["hooks"])] for e in EVENTS[hook]}


def _label(h: dict) -> str:
    """The name of someone else's program. Never its arguments: they may hold a key."""
    names = [re.split(r"[\\/]", w)[-1] for w in _words(h)]
    script = next((n for n in names if re.fullmatch(r"[\w.-]+\.(?:[cm]?[jt]s|py|ps1|sh|rb|exe|cmd|bat)", n)
                   and not re.fullmatch(r"(?:node|python3?|pwsh|powershell|bash|cmd)\.exe", n, re.I)), None)
    program = names[0] if names and re.fullmatch(r"[\w. +-]+", names[0]) else ""
    return (script or program or _plain(h.get("type", "hook")))[:40]


def _plain(text) -> str:
    return re.sub(r"[^\w. :-]", "", str(text))[:40]


def state(core: Core) -> list[dict]:
    out = []
    for app, label in APPS.items():
        path, problem, data = file_of(app), None, {}
        try:
            data = _read(app)[1]
        except (OSError, ValueError) as exc:
            problem = f"ccu can't read this file: {exc}"
        if data.get("disableAllHooks"):
            problem = "This file switches all hooks off (disableAllHooks), so none of these run"
        ours = []
        for hook, events in EVENTS.items():
            have = _ours(data, hook)
            installed = any(have.values())
            ours.append({"id": hook, "events": list(events), "installed": installed,
                         "outdated": installed and have != entries(app, hook),
                         "pending": core.outcome(_asked.get((app, hook), "")) == "awaiting_approval",
                         "last_ran": ran.get((app, hook))})
        others: dict[str, list[str]] = {}
        for event, groups in data.get("hooks", {}).items():
            for h in [h for g in groups for h in g["hooks"] if not _is_ours(h)]:
                events_ = others.setdefault(_label(h), [])
                if _plain(event) not in events_:
                    events_.append(_plain(event))
        out.append({"app": app, "label": label, "found": path.parent.is_dir(), "file": str(path), "problem": problem,
                    "ours": ours, "others": [{"name": n, "events": e} for n, e in others.items()]})
    return out


def shows_messages(app: str) -> bool:
    try:
        return any(_ours(_read(app)[1], "messages").values())
    except (OSError, ValueError):
        return False


def _known(app, hook) -> None:
    if app not in APPS or hook not in EVENTS:
        raise CoreError(f"app is one of {', '.join(APPS)}, and hook one of {', '.join(EVENTS)}")


def preview(app: str, hook: str) -> dict:
    _known(app, hook)
    return {"file": str(file_of(app)), "entry": json.dumps(entries(app, hook), indent=2, ensure_ascii=False)}


def change(core: Core, actor: str, app, hook, on) -> dict:
    _known(app, hook)
    if not isinstance(on, bool):
        raise CoreError("on must be true or false")
    core.withdraw(_asked.pop((app, hook), ""))
    try:
        _read(app)  # find out now, not after the owner approved
    except (OSError, ValueError) as exc:
        raise CoreError(f"{APPS[app]}'s settings were left alone, because {file_of(app)} can't be edited safely: {exc}") from None

    def holding() -> dict:
        return {k: v for k, v in policy.load_policy()["hub"]["windows"][app].items() if v != "allow"}

    holds = holding()
    if not on and not (hook == "check" and holds and any(_ours(_read(app)[1], hook).values())):
        _write(app, hook, False)
        core.notify()
        return {"status": "done"}
    if not core.registry.list():
        raise CoreError("Pair your phone first: this change needs its approval")
    if on:
        p = preview(app, hook)
        text = (f"Add ccu's hook \"{LABELS[hook]}\" for {APPS[app]} to\n{p['file']}\n\nccu saves a copy of that file first, "
                f"adds this and changes nothing else:\n{p['entry']}")
    else:
        text = (f"Take ccu's hook \"{LABELS[hook]}\" for {APPS[app]} out of\n{file_of(app)}\n\nThis ends these rules for "
                f"{WINDOWS[app]}: {', '.join(f'{k} is {v}' for k, v in holds.items())}. They would do everything WITHOUT asking you.")

    def done(outcome: str) -> None:
        if outcome == "approved":
            if on and not policy.policy_file().exists():  # the hook goes by it while ccu isn't running
                policy.save_policy(policy.load_policy())
            _write(app, hook, on)

    rid = _asked[(app, hook)] = core.request(kind="hook_on" if on else "hook_off", actor=actor, target=f"{app}/{hook}",
                                             message=text, ttl=600, on_done=done, still=lambda: on or holding() == holds)
    return {"status": "awaiting_approval", "id": rid}


def remove_all() -> list[str]:
    """For uninstalling: an app that looks for a check that is gone refuses every tool.
    Returns what went wrong, for the owner to finish by hand."""
    problems = []
    for app in APPS:
        try:
            if file_of(app).exists():
                for hook in EVENTS:
                    _write(app, hook, False)
        except CoreError as exc:
            problems.append(str(exc))
    return problems

"""Everything the owner chose for their agents, in one approval: who may be started and messaged, which apps
use ccu, and whether their open windows get messages and ask first.

``ccu connect`` and the app's first steps both go through here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from claude_computer_use.hub import connect, hooks, isolation, steps
from claude_computer_use.security import policy
from claude_computer_use.security.changes import LOCAL_CLIENT, WINDOWS
from claude_computer_use.security.core import Core, CoreError

APPS = {"codex": "Codex", "claude": "another Claude Code", "cursor": "Cursor", "grok": "Grok bot"}
STARTED = ("claude", "codex")  # ccu can start these in the background
CONNECTED = ("codex", "cursor")  # and these get an entry for ccu in their own settings
_asked = ""  # the request that waits on the phone


def _chosen(kinds, rule, windows, check) -> list[str]:
    if not isinstance(kinds, list) or not kinds or not all(isinstance(k, str) and k in APPS for k in kinds):
        raise CoreError(f"name one or more of: {', '.join(APPS)}")
    if rule not in (None, "ask", "allow") or not isinstance(windows, bool) or not isinstance(check, bool):
        raise CoreError("messages is ask or allow, and windows and check are on or off")
    return list(dict.fromkeys(kinds))


def _run_as(who: Optional[str]) -> list[dict]:
    """How agents run, if the owner chose it now: as them, or as a separate user, which only ``ccu isolate`` can make."""
    if who not in (None, "me", "separate"):
        raise CoreError("run_as is me or separate")
    if who == "me" and isolation.made():
        raise CoreError("agents have a separate user already. If they should run as you instead, run `ccu isolate --undo` first")
    now = policy.load_policy()["hub"]["reduced_protection"]
    return [] if who is None or now == (who == "me") else [{"op": "reduced_protection", "on": who == "me"}]


def _rules(kinds: list[str], joined: list[str], rule: Optional[str], windows: bool, check: bool) -> list[dict]:
    """The rules for windows the owner opens."""
    hub, ops = policy.load_policy()["hub"], []
    if windows:
        for a in joined:
            for b in joined:
                now = hub["talk"].get(f"@{a}>@{b}", "off")
                want = rule or ("ask" if now == "off" else now)
                if (a != b or (a == LOCAL_CLIENT and "claude" in kinds)) and now != want:
                    ops.append({"op": "talk_set", "sender": f"@{a}", "receiver": f"@{b}", "mode": want})
        for b in joined if "grok" in kinds else []:
            if f"@grok>@{b}" not in hub["talk"]:
                ops.append({"op": "talk_set", "sender": "@grok", "receiver": f"@{b}", "mode": "ask"})
    if check:
        for app in joined:
            loose = [k for k in ("change", "run") if hub["windows"][app][k] == "allow"]
            if loose:
                ops.append({"op": "window_rules", "app": app, **{k: "ask" for k in loose}})
    return ops


def _stricter(ops: list[dict]) -> list[str]:
    """What asks from now on and did not before. It needs no approval, but the owner reads it with the rest."""
    hub, out = policy.load_policy()["hub"], []
    was = [hub["pairs"].get(f"{o['caller']}>{o['target']}") if o["op"] == "pair_set" else hub["talk"].get(f"{o['sender']}>{o['receiver']}")
           for o in ops if o["op"] in ("pair_set", "talk_set") and o["mode"] == "ask"]
    if "allow" in was:
        out.append("Messages between these agents ask you first from now on")
    if any(o["op"] == "any_folder" and not o["on"] for o in ops):
        out.append("Agents don't pick the folder themselves any more: they get only the folders on your list")
    if any(o["op"] == "reduced_protection" and not o["on"] for o in ops):
        out.append("Agents don't run as you any more. They can start again once they have a separate user")
    does = {"change": "changes files", "run": "runs commands"}
    return out + [f"In windows you open, {hooks.APPS[o['app']]} asks you before it {' or '.join(does[k] for k in does if k in o)}"
                  for o in ops if o["op"] == "window_rules"]


def afterwards(kinds: list[str], windows: bool, check: bool) -> list[str]:
    """What only the owner can still do, once it is approved."""
    out = []
    if "codex" in kinds and (windows or check):
        out.append("Codex: it runs ccu's hooks only once they are trusted. For Codex in the ChatGPT app, run `ccu codex-app` "
                   "and approve it on the phone. In a Codex terminal, type /hooks there and trust them instead.")
    if "cursor" in kinds:
        out.append("Cursor: under Settings, MCP, ccu has to be switched on. Cursor may ask the owner about it."
                   + (" A message shows up there when Cursor finishes what it is doing." if windows else ""))
    if windows or check or "codex" in kinds:
        out.append("Windows that are open now don't know any of this yet. It counts in every new window.")
    return out


def ask(core: Core, actor: str, kinds, folder=None, rule=None, windows=False, check=False, run_as=None) -> dict:
    """``rule`` is how messages go: ask or allow. Without it a rule that exists stays, and a new one asks. Without
    a ``folder`` the agent that starts another one picks it. Grok can't, because it comes in from the internet.
    ``run_as`` is me or separate. Without it that stays as it is."""
    global _asked
    kinds = _chosen(kinds, rule, windows, check)
    started = [k for k in kinds if k in STARTED]
    here = connect.found()
    if "cursor" in kinds and not here["cursor"]:
        raise CoreError("Cursor is not on this computer. Install it and open it once, then try again")
    ops = steps.team(started, folder, rule, "grok" in kinds) if started else []
    joined = [LOCAL_CLIENT, *(k for k in kinds if k in WINDOWS)]
    ops += _rules(kinds, joined, rule, windows, check)
    if windows and not policy.load_policy()["hub"]["enabled"] and not started:
        ops.insert(0, {"op": "hub", "enabled": True})
    ops += _run_as(run_as)

    edits: list[tuple[Path, Callable[[], None]]] = []
    files, notes, fresh = [], [], [k for k in kinds if k in CONNECTED and not connect.connected(k)]
    for name in fresh:
        token = policy.new_token()
        entry = connect.entry_for(name, token)
        connect.write(name, entry, save=False)  # find out now, not after the owner approved
        ops.append(connect.add(name, token))
        edits.append((connect.file_of(name), lambda name=name, entry=entry: connect.write(name, entry)))
        notes.append(f"ccu adds its entry for {connect.APPS[name]} to {connect.file_of(name)}")
        if name in policy.load_policy()["clients"]:
            notes.append(f"Whatever {connect.APPS[name]} was allowed on this computer before is taken away")
    add = [(app, hook) for app in joined for hook, on in (("messages", windows), ("check", check))
           if on and not hooks.current(app, hook)]
    for app, hook in add:
        edits.append((hooks.file_of(app).resolve(), lambda app=app, hook=hook: hooks._write(app, hook, True)))
        files.append(f'ccu adds its hook "{hooks.LABELS[hook]}" for {hooks.APPS[app]} to {hooks.file_of(app)}')
    if add:
        notes.append(f"Each hook runs {hooks.program()}. ccu saves a copy of the files with the hooks first, and changes nothing else in them")

    core.withdraw(_asked)
    if not ops and not edits:
        return {"status": "done", "nothing": True}
    for name in fresh:
        core.withdraw(connect._asked.pop(name, ""))
    for which in add:
        core.withdraw(hooks._asked.pop(which, ""))
    got = core.change(actor, {"changes": ops}, first=lambda: hooks.put_all(edits), files=files,
                      stricter=_stricter(ops), note="\n".join(notes))
    if _asked := got.get("id", ""):
        connect._asked.update(dict.fromkeys(fresh, _asked))
        hooks._asked.update(dict.fromkeys(add, _asked))
    return got

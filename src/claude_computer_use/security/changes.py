"""The only edits anyone can ask for, and which of them loosen security.

``apply`` turns a small, strictly checked operation into an edit of a policy
dict. ``loosenings`` compares two policies and lists, in plain words, everything
the new one allows that the old one didn't. A setting this module doesn't know
counts as loosening, so a new option can't slip past by being forgotten here.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from claude_computer_use.security.tiers import CONTROL, DANGEROUS, READ, TIERS, tier_of

ALLOW, ASK, DENY = "allow", "ask", "deny"
_RANK = {DENY: 0, ASK: 1, ALLOW: 2}
LOCAL_CLIENT = "claude-code"

PRESETS: dict[str, dict[str, str]] = {
    "ask": {READ: ASK, CONTROL: ASK, DANGEROUS: ASK},
    "watch": {READ: ALLOW, CONTROL: ASK, DANGEROUS: ASK},
    "readonly": {READ: ASK, CONTROL: DENY, DANGEROUS: DENY},
    "deny": {READ: DENY, CONTROL: DENY, DANGEROUS: DENY},
    "trusted": {READ: ALLOW, CONTROL: ALLOW, DANGEROUS: ASK},
}
NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")


# ------------------------------------------------------------------ operations

def _name(v) -> str:
    if not isinstance(v, str) or not NAME.fullmatch(v):
        raise ValueError("names use lowercase letters, digits, - and _, up to 32 characters")
    return v


def _rules(v, keys=None) -> dict:
    if not isinstance(v, dict):
        raise ValueError("rules must be a set of name: allow, ask or deny")
    for k, d in v.items():
        if not isinstance(k, str) or not k.isprintable() or (keys and k not in keys) or d not in (*_RANK, "default"):
            raise ValueError(f"bad rule {k}={d}")
    return v


def _lock(pol) -> None:
    pol["kill_switch"] = True


def _unlock(pol) -> None:
    pol["kill_switch"] = False


def _client_add(pol, name, token_sha256, preset="ask", ttl_days=30, loopback_only=False, reset=False) -> None:
    if _name(name) == LOCAL_CLIENT:
        raise ValueError("claude-code is built in")
    if not isinstance(token_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", token_sha256):
        raise ValueError("bad token hash")
    if preset not in PRESETS:
        raise ValueError(f"preset must be one of {', '.join(PRESETS)}")
    now = datetime.now(timezone.utc)
    old = None if _bool(reset) else pol["clients"].get(name)
    pol["clients"][name] = {
        "enabled": True, "token_sha256": token_sha256, "created_at": now.isoformat(),
        "expires_at": (now + timedelta(days=int(ttl_days))).isoformat() if int(ttl_days) > 0 else None,
        "loopback_only": bool(loopback_only),
        # A new token for an existing client keeps its rules.
        "tiers": dict(old["tiers"]) if old else dict(PRESETS[preset]),
        "tools": dict(old.get("tools") or {}) if old else {},
    }


def _drop_pairs(pol, name, side: int) -> None:
    """A new one with the same name must not inherit what the old one was allowed."""
    pairs = pol["hub"]["pairs"]
    pol["hub"]["pairs"] = {k: v for k, v in pairs.items() if k.split(">")[side] != name}


def _drop_talk(pol, who) -> None:
    pol["hub"]["talk"] = {k: v for k, v in pol["hub"]["talk"].items() if who not in k.split(">")}


def _client_remove(pol, name) -> None:
    if name == LOCAL_CLIENT:
        raise ValueError("claude-code is built in; turn it off instead")
    if pol["clients"].pop(name, None) is None:
        raise ValueError("no such client")
    _drop_pairs(pol, name, 0)
    _drop_talk(pol, f"@{name}")


def _client_rules(pol, name, tiers=None, tools=None, enabled=None) -> None:
    c = pol["clients"].get(name)
    if c is None:
        raise ValueError("no such client")
    tier_rules = _rules(tiers or {}, TIERS)
    if "default" in tier_rules.values():
        raise ValueError("a tier needs allow, ask or deny")
    c["tiers"] = {**(c.get("tiers") or {}), **tier_rules}
    c["tools"] = {k: v for k, v in {**(c.get("tools") or {}), **_rules(tools or {})}.items()
                  if v != "default"}
    if enabled is not None:
        c["enabled"] = bool(enabled)


# ---- the hub: which agents exist, on which projects, and who may start whom

KINDS = ("claude", "codex", "forge")
MODES = ("off", "ask", "allow")
MAX_RUNS, MAX_MINUTES, MAX_MESSAGES = 6, 120, 100
# Reached from the internet, so nothing it says ever runs without the phone.
ALWAYS_ASK = {"grok"}
# Messages: an agent that ccu started goes by its name, a window the owner opened by @ and its app.
TALKERS = ("claude", "codex")  # kinds of agent
WINDOWS = {"claude-code": "Claude Code windows", "codex": "Codex windows", "cursor": "Cursor windows"}
APPS = {"claude": "Claude Code", "claude-code": "Claude Code", "codex": "Codex", "cursor": "Cursor", "forge": "Forge", "grok": "Grok bot"}
OWN_TOOLS = {"read": "read files", "change": "change files", "run": "run commands and everything else"}


def _bool(v) -> bool:
    if not isinstance(v, bool):
        raise ValueError("expected on or off")
    return v


def _hub_on(pol, enabled) -> None:
    pol["hub"]["enabled"] = _bool(enabled)


def _reduced(pol, on) -> None:
    pol["hub"]["reduced_protection"] = _bool(on)


def _any_folder(pol, on) -> None:
    pol["hub"]["any_folder"] = _bool(on)


def _agent_set(pol, name, kind=None, label=None, enabled=None) -> None:
    a = pol["hub"]["agents"].setdefault(_name(name), {"enabled": False})
    if kind is not None:
        a["kind"] = kind
    if a.get("kind") not in KINDS:
        raise ValueError(f"an agent is one of {', '.join(KINDS)}")
    a["label"] = "".join(c for c in str(label or "") if c.isprintable())[:40] or a.get("label") or name
    if enabled is not None:
        a["enabled"] = _bool(enabled)


def _agent_remove(pol, name) -> None:
    if pol["hub"]["agents"].pop(name, None) is None:
        raise ValueError("no such agent")
    _drop_pairs(pol, name, 1)
    _drop_talk(pol, name)


def _project_set(pol, name, path=None, tests=None, enabled=None) -> None:
    p = pol["hub"]["projects"].setdefault(_name(name), {"enabled": False, "tests": []})
    if path is not None:
        # A drive or root path. No network shares: they can move under us.
        if not isinstance(path, str) or not path.isprintable() or not re.match(r"([A-Za-z]:[\\/]|/(?!/))", path):
            raise ValueError("use the full path of a folder on this computer")
        p["path"] = path
    if not p.get("path"):
        raise ValueError("a project needs a folder")
    if tests is not None:
        if (not isinstance(tests, list) or len(tests) > 10
                or not all(isinstance(t, str) and 0 < len(t) <= 200 and t.isprintable() for t in tests)):
            raise ValueError("tests are up to 10 one-line commands")
        p["tests"] = tests
    if enabled is not None:
        p["enabled"] = _bool(enabled)


def _project_remove(pol, name) -> None:
    if pol["hub"]["projects"].pop(name, None) is None:
        raise ValueError("no such project")


def _pair_set(pol, caller, target, mode) -> None:
    if mode not in MODES:
        raise ValueError(f"a pair is one of {', '.join(MODES)}")
    if mode == "allow" and caller in ALWAYS_ASK:
        raise ValueError(f"{caller} always has to ask")
    key = f"{_name(caller)}>{_name(target)}"
    pol["hub"]["pairs"].pop(key, None)
    if mode != "off":
        pol["hub"]["pairs"][key] = mode


def talk_modes(sender: str, receiver: str) -> tuple[str, ...]:
    """What can be chosen for these two. Nothing from outside or from an agent ccu started
    gets into the owner's own windows, where it could do anything, without the owner."""
    into_window = receiver.startswith("@")
    if sender == "@grok" or (into_window and not sender.startswith("@")):
        return ("off", "ask")
    return MODES


def _talk_set(pol, sender, receiver, mode) -> None:
    for who in (sender, receiver):
        if not isinstance(who, str):
            raise ValueError("say who sends and who receives")
        if not who.startswith("@") and pol["hub"]["agents"].get(_name(who), {}).get("kind") not in TALKERS:
            raise ValueError(f"{who} is not an agent that can send or get messages")
    if receiver.startswith("@") and receiver[1:] not in WINDOWS:
        raise ValueError("nobody can message Grok" if receiver == "@grok" else f"there is no {receiver}")
    if sender.startswith("@") and sender != "@grok" and sender[1:] not in WINDOWS:
        raise ValueError(f"there is no {sender}")
    if sender.startswith("@") and not receiver.startswith("@"):
        raise ValueError("who may start and text an agent is set with pair_set")
    if mode not in MODES:
        raise ValueError(f"mode is one of {', '.join(MODES)}")
    if mode not in talk_modes(sender, receiver):
        raise ValueError(f"{sender} always has to ask before it messages {receiver}")
    pol["hub"]["talk"].pop(key := f"{sender}>{receiver}", None)
    if mode != "off":
        pol["hub"]["talk"][key] = mode


def _window_rules(pol, app, read=None, change=None, run=None) -> None:
    if app not in WINDOWS:
        raise ValueError(f"app is one of {', '.join(WINDOWS)}")
    new = {k: v for k, v in (("read", read), ("change", change), ("run", run)) if v is not None}
    if any(v not in _RANK for v in new.values()):
        raise ValueError("each rule is allow, ask or deny")
    pol["hub"]["windows"][app] = {**pol["hub"]["windows"][app], **new}


def _limits(pol, runs=None, minutes=None, messages=None) -> None:
    for key, v, top in (("runs", runs, MAX_RUNS), ("minutes", minutes, MAX_MINUTES), ("messages", messages, MAX_MESSAGES)):
        if v is None:
            continue
        if type(v) is not int or not 1 <= v <= top:
            raise ValueError(f"{key} must be from 1 to {top}")
        pol["hub"]["limits"][key] = v


OPS = {"lock": _lock, "unlock": _unlock, "client_add": _client_add,
       "client_remove": _client_remove, "client_rules": _client_rules,
       "hub": _hub_on, "reduced_protection": _reduced, "any_folder": _any_folder, "agent_set": _agent_set,
       "agent_remove": _agent_remove, "project_set": _project_set, "project_remove": _project_remove,
       "pair_set": _pair_set, "talk_set": _talk_set, "window_rules": _window_rules, "limits": _limits}


def apply(pol: dict, op: dict) -> None:
    args = dict(op) if isinstance(op, dict) else {}
    fn = OPS.get(args.pop("op", None))
    if fn is None:
        raise ValueError("unknown operation")
    try:
        fn(pol, **args)
    except TypeError:
        raise ValueError("wrong fields for this operation") from None


# ------------------------------------------------------------------ comparison

def touched(old: dict, new: dict, path: tuple = ()) -> dict[tuple, object]:
    """What is there now, at every place where the new policy differs. A change that waits for the phone
    still means the same only while this stays the same."""
    out: dict[tuple, object] = {}
    for k in {*old, *new}:
        a, b = old.get(k), new.get(k)
        if isinstance(a, dict) and isinstance(b, dict):
            out |= touched(a, b, (*path, k))
        elif a != b:
            out[(*path, k)] = a
    return out


def _rule(client: dict, tool: str) -> str:
    r = (client.get("tools") or {}).get(tool) or (client.get("tiers") or {}).get(tier_of(tool))
    return r if r in _RANK else DENY


def _expiry(v) -> datetime:
    if not v:
        return datetime.max.replace(tzinfo=timezone.utc)
    try:
        d = datetime.fromisoformat(str(v))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.max.replace(tzinfo=timezone.utc)


# These sentences are what the owner signs, and the title of the request everywhere (ui/test/titles.json).
# The phone warns in red about each one that has "WITHOUT asking" in it, so every "allow" needs those words.

_DOES = {READ: "look at your screen, windows and pages", CONTROL: "click and type",
         DANGEROUS: "run programs, use the clipboard and write files"}


def _how(mode: str, each: str = "time") -> str:
    return " WITHOUT asking you" if mode == ALLOW else f", after you approve each {each}"


def label(hub: dict, agent: str) -> str:
    """An agent that ccu starts: the owner's name for it, and the exact one, because renaming needs no phone."""
    own = str((hub["agents"].get(agent) or {}).get("label") or agent)
    return agent if own == agent else f"{own.translate({91: '(', 93: ')'})} [{agent}]"


def labels(hub: dict, *agents: str) -> dict[str, str]:
    return {n: str(hub["agents"][n].get("label") or n) for n in agents if n in hub["agents"]}


_CLIENT_KEYS = {"enabled", "token_sha256", "created_at", "expires_at", "loopback_only", "tiers", "tools"}


def _client(who: str, old: dict | None, new: dict) -> list[str]:
    name = APPS.get(who, who)
    if old is None:
        where = "this computer only" if new.get("loopback_only") else "this computer and your Tailscale network"
        until = new.get("expires_at")
        may = [f"It may {what}{_how(d)}" for t, what in _DOES.items() if (d := (new.get("tiers") or {}).get(t, DENY)) != DENY]
        out = [". ".join([f"Let {name} connect to ccu, from {where}",
                          f"Its key works until {str(until)[:10]}" if until else "Its key never runs out",
                          *(may or ["It may use no tool of this computer until you allow it"])])]
        out += [f"Let {name} use the tool {t}{_how(d)}" for t, d in (new.get("tools") or {}).items() if d != DENY]
        return out
    out = []
    if new.get("enabled", True) and not old.get("enabled", True):
        out.append(f"Let {name} use ccu again")
    if new.get("token_sha256") != old.get("token_sha256"):
        out.append(f"Give {name} a new key")
    if _expiry(new.get("expires_at")) > _expiry(old.get("expires_at")):
        out.append(f"Let {name} connect until {new.get('expires_at') or 'you remove it'}")
    if old.get("loopback_only") and not new.get("loopback_only"):
        out.append(f"Let {name} connect from other computers on your Tailscale network")
    for t in TIERS:
        a, b = ((c.get("tiers") or {}).get(t, DENY) for c in (old, new))
        if _RANK.get(b, 2) > _RANK.get(a, 0):
            out.append(f"Let {name} {_DOES[t]}{_how(b)}")
    for tool in sorted({*(old.get("tools") or {}), *(new.get("tools") or {})}):
        a, b = _rule(old, tool), _rule(new, tool)
        if _RANK[b] > _RANK[a]:
            out.append(f"Let {name} use the tool {tool}{_how(b)}")
    out += [f"{name}: change setting {k}" for k in sorted({*old, *new} - _CLIENT_KEYS)
            if old.get(k) != new.get(k)]
    return out


def _pair(hub: dict, pair: str, mode: str) -> str:
    a, b = pair.split(">")
    return f"Let {APPS.get(a, a)} start and message {label(hub, b)}{_how(mode, 'message')}"


def _who(hub: dict, name: str) -> str:
    app = name[1:]
    return label(hub, name) if not name.startswith("@") else f"your {WINDOWS[app]}" if app in WINDOWS else APPS["grok"]


def _talk(hub: dict, key: str, mode: str) -> str:
    a, b = key.split(">")
    return f"Let {_who(hub, a)} message {_who(hub, b)}{_how(mode, 'message')}"


def _hub(old: dict, new: dict) -> list[str]:
    out = []
    if new.get("enabled") and not old.get("enabled"):
        out.append("Turn on messages between agents, following your rules under Permissions")
    if new.get("reduced_protection") and not old.get("reduced_protection"):
        # Every phone app warns in red about a line that begins like this.
        out.append("Reduced protection: agents run as you, and so does the part of ccu that Grok bot talks to. "
                   "They could read and change your files and ccu's own settings")
    if new.get("any_folder") and not old.get("any_folder"):
        free = any(mode == ALLOW and (new["agents"].get(pair.partition(">")[2]) or {}).get("kind") != "forge"
                   for pair, mode in new["pairs"].items())
        out.append("Let agents on this computer pick the folder when they start another agent: it works on a copy of any of your "
                   "Git projects" + (" WITHOUT asking you" if free else ""))
    if new.get("any_folder"):  # being on the list and off is what keeps agents out of a folder then
        listed = {Path(p.get("path") or "") for p in new["projects"].values()}
        out += [f"Let agents work on copies of {p['path']} again (project {n}, which you turned off)"
                for n, p in old["projects"].items() if not p.get("enabled") and p.get("path") and Path(p["path"]) not in listed]
    for n, a in new["agents"].items():
        b = old["agents"].get(n) or {}
        if a.get("enabled") and (not b.get("enabled") or a.get("kind") != b.get("kind")):
            out.append(f"Turn on the agent {label(new, n)} ({APPS.get(a.get('kind'), a.get('kind'))})")
    for n, p in new["projects"].items():
        b = old["projects"].get(n) or {}
        if p.get("enabled") and (not b.get("enabled") or p.get("path") != b.get("path")):
            out.append(f"Let agents work on copies of {p.get('path')} (project {n})")
        # Tests can be edited freely while a project is off, so turning it on shows all of them.
        known = b.get("tests") or [] if b.get("enabled") else []
        out += [f"{n}: let agents run this WITHOUT asking you: {t}" for t in p.get("tests") or []
                if t not in known and p.get("enabled")]
    for pair, mode in new["pairs"].items():
        if MODES.index(mode) > MODES.index(old["pairs"].get(pair, "off")):
            out.append(_pair(new, pair, mode))
    for key, mode in new["talk"].items():
        if MODES.index(mode) > MODES.index(old["talk"].get(key, "off")):
            out.append(_talk(new, key, mode))
    for app, windows in WINDOWS.items():
        for k, what in OWN_TOOLS.items():
            a, b = old["windows"][app].get(k), new["windows"][app].get(k)
            if _RANK.get(b, 0) > _RANK.get(a, 0):
                out.append(f"Let your {windows} {what}{_how(b)}")
    for k, what in (("runs", "Let {} agents work at the same time"), ("minutes", "Let each agent work for {} minutes"),
                    ("messages", "Let each agent send {0} messages, and let each of your windows take {0} before you type in it again")):
        if new["limits"][k] > old["limits"][k]:
            out.append(what.format(new["limits"][k]))
    known = {"enabled", "reduced_protection", "any_folder", "agents", "projects", "pairs", "talk", "windows", "limits"}
    out += [f"Change hub setting {k}" for k in sorted({*old, *new} - known) if old.get(k) != new.get(k)]
    return out


def loosenings(old: dict, new: dict) -> list[str]:
    out: list[str] = []
    if old.get("kill_switch") and not new.get("kill_switch"):
        out.append("Unlock ccu, so agents can work again")
    for name, c in (new.get("clients") or {}).items():
        before = (old.get("clients") or {}).get(name)
        out += _client(name, before, c)
        if before is None:  # pairs that were waiting for it
            out += [_pair(new["hub"], p, m) for p, m in new["hub"]["pairs"].items()
                    if p.startswith(f"{name}>") and old["hub"]["pairs"].get(p) == m]
            out += [_talk(new["hub"], k, m) for k, m in new["hub"]["talk"].items()
                    if k.startswith(f"@{name}>") and old["hub"]["talk"].get(k) == m]
    for key, what in (("allowed_networks", "Accept connections from"),
                      ("allowed_hosts", "Accept the host name")):
        out += [f"{what} {v}" for v in (new.get(key) or []) if v not in (old.get(key) or [])]
    for key, what in (("approval_timeout_seconds", "Keep requests waiting for up to {} seconds"),
                      ("max_pending_per_client", "Allow {} waiting requests per agent")):
        if (new.get(key) or 0) > (old.get(key) or 0):
            out.append(what.format(new[key]))
    out += _hub(old["hub"], new["hub"])
    known = {"kill_switch", "hub", "clients", "allowed_networks", "allowed_hosts",
             "approval_timeout_seconds", "max_pending_per_client"}
    out += [f"Change setting {k} to {new.get(k)}" for k in sorted({*old, *new} - known)
            if old.get(k) != new.get(k)]
    return out

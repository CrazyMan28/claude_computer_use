"""The only edits anyone can ask for, and which of them loosen security.

``apply`` turns a small, strictly checked operation into an edit of a policy
dict. ``loosenings`` compares two policies and lists, in plain words, everything
the new one allows that the old one didn't. A setting this module doesn't know
counts as loosening, so a new option can't slip past by being forgotten here.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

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
        if not isinstance(k, str) or (keys and k not in keys) or d not in (*_RANK, "default"):
            raise ValueError(f"bad rule {k}={d}")
    return v


def _lock(pol) -> None:
    pol["kill_switch"] = True


def _unlock(pol) -> None:
    pol["kill_switch"] = False


def _client_add(pol, name, token_sha256, preset="ask", ttl_days=30, loopback_only=False) -> None:
    if _name(name) == LOCAL_CLIENT:
        raise ValueError("claude-code is built in")
    if not isinstance(token_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", token_sha256):
        raise ValueError("bad token hash")
    if preset not in PRESETS:
        raise ValueError(f"preset must be one of {', '.join(PRESETS)}")
    now = datetime.now(timezone.utc)
    old = pol["clients"].get(name)
    pol["clients"][name] = {
        "enabled": True, "token_sha256": token_sha256, "created_at": now.isoformat(),
        "expires_at": (now + timedelta(days=int(ttl_days))).isoformat() if int(ttl_days) > 0 else None,
        "loopback_only": bool(loopback_only),
        # A new token for an existing client keeps its rules.
        "tiers": dict(old["tiers"]) if old else dict(PRESETS[preset]),
        "tools": dict(old.get("tools") or {}) if old else {},
    }


def _client_remove(pol, name) -> None:
    if name == LOCAL_CLIENT:
        raise ValueError("claude-code is built in; turn it off instead")
    if pol["clients"].pop(name, None) is None:
        raise ValueError("no such client")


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


OPS = {"lock": _lock, "unlock": _unlock, "client_add": _client_add,
       "client_remove": _client_remove, "client_rules": _client_rules}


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


_CLIENT_KEYS = {"enabled", "token_sha256", "created_at", "expires_at", "loopback_only", "tiers", "tools"}


def _client(name: str, old: dict | None, new: dict) -> list[str]:
    if old is None:
        rules = ", ".join(f"{t}: {(new.get('tiers') or {}).get(t, DENY)}" for t in TIERS)
        until = str(new.get("expires_at") or "never")[:10]
        where = "this computer only" if new.get("loopback_only") else "this computer and Tailscale"
        out = [f"Let a new agent, {name}, connect from {where}. Expires: {until}. Rules: {rules}"]
        out += [f"{name}: {t} is {d}" for t, d in (new.get("tools") or {}).items() if d != DENY]
        return out
    out = []
    if new.get("enabled", True) and not old.get("enabled", True):
        out.append(f"Turn {name} on")
    if new.get("token_sha256") != old.get("token_sha256"):
        out.append(f"Give {name} a new token")
    if _expiry(new.get("expires_at")) > _expiry(old.get("expires_at")):
        out.append(f"Let {name} connect until {new.get('expires_at') or 'you remove it'}")
    if old.get("loopback_only") and not new.get("loopback_only"):
        out.append(f"Let {name} connect from other computers on your Tailscale network")
    for t in TIERS:
        a, b = ((c.get("tiers") or {}).get(t, DENY) for c in (old, new))
        if _RANK.get(b, 2) > _RANK.get(a, 0):
            out.append(f"{name}: {t} tools change from {a} to {b}")
    for tool in sorted({*(old.get("tools") or {}), *(new.get("tools") or {})}):
        a, b = _rule(old, tool), _rule(new, tool)
        if _RANK[b] > _RANK[a]:
            out.append(f"{name}: {tool} changes from {a} to {b}")
    out += [f"{name}: change setting {k}" for k in sorted({*old, *new} - _CLIENT_KEYS)
            if old.get(k) != new.get(k)]
    return out


def loosenings(old: dict, new: dict) -> list[str]:
    out: list[str] = []
    if old.get("kill_switch") and not new.get("kill_switch"):
        out.append("Unlock: let agents work again")
    for name, c in (new.get("clients") or {}).items():
        out += _client(name, (old.get("clients") or {}).get(name), c)
    for key, what in (("allowed_networks", "Accept connections from"),
                      ("allowed_hosts", "Accept the host name")):
        out += [f"{what} {v}" for v in (new.get(key) or []) if v not in (old.get(key) or [])]
    for key, what in (("approval_timeout_seconds", "Keep requests waiting for up to {} seconds"),
                      ("max_pending_per_client", "Allow {} waiting requests per agent")):
        if (new.get(key) or 0) > (old.get(key) or 0):
            out.append(what.format(new[key]))
    known = {"kill_switch", "clients", "allowed_networks", "allowed_hosts",
             "approval_timeout_seconds", "max_pending_per_client"}
    out += [f"Change setting {k} to {new.get(k)}" for k in sorted({*old, *new} - known)
            if old.get(k) != new.get(k)]
    return out

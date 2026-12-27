"""Who may call which tool: clients, per-client tokens, per-tool permissions.

Stored in ``~/.ccu/policy.yaml`` (next to config.yaml, mode 0600). Only token
*hashes* are stored. The file is re-read when it changes, so ``ccu client ...``
and the apps take effect without a restart.

Decision order for a tool call, first match wins:

  1. kill switch on                      -> deny
  2. unknown, disabled or expired client -> deny
  3. per-tool rule for this client       -> allow | ask | deny
  4. the client's rule for the tool tier -> allow | ask | deny
  5. otherwise                           -> deny   (default deny)

``claude-code`` is the built-in client for the token in config.yaml (the one
``ccu setup`` gives Claude Code and the Chrome extension). It only works from
this machine (loopback, not through a proxy). Every other agent, such as a
Grok bot, gets its own client and token from ``ccu client add``.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

from claude_computer_use import config as cfgmod
from claude_computer_use.security import changes
from claude_computer_use.security.tiers import CONTROL, DANGEROUS, READ, TIERS, tier_of

ALLOW = "allow"
ASK = "ask"
DENY = "deny"
DECISIONS = (ALLOW, ASK, DENY)

LOCAL_CLIENT = "claude-code"

# Tailscale's address ranges plus loopback. Anything else is refused unless
# policy.yaml lists it in ``allowed_networks``.
DEFAULT_NETWORKS = ["127.0.0.0/8", "::1/128", "100.64.0.0/10", "fd7a:115c:a1e0::/48"]

# Headers that mean the request came through a proxy (Tailscale Serve/Funnel,
# a reverse proxy, a tunnel), so a 127.0.0.1 peer address is not "local".
PROXY_HEADERS = (
    "x-forwarded-for", "forwarded", "x-real-ip",
    "tailscale-funnel-request", "tailscale-user-login", "cf-connecting-ip",
)

DEFAULT_POLICY: dict = {
    "kill_switch": False,
    "approval_timeout_seconds": 60,
    "max_pending_per_client": 3,
    "allowed_networks": list(DEFAULT_NETWORKS),
    "clients": {},
    "hub": {"enabled": False, "reduced_protection": False, "any_folder": False, "agents": {}, "projects": {}, "pairs": {}, "talk": {},
            "windows": {app: {"read": ALLOW, "change": ALLOW, "run": ALLOW} for app in changes.WINDOWS},
            "limits": {"runs": 2, "minutes": 30, "messages": 20}},
}

LOCAL_CLIENT_DEFAULT = {
    "enabled": True,
    "loopback_only": True,
    # Claude Code already asks you before each MCP tool call on this PC.
    "tiers": {READ: ALLOW, CONTROL: ALLOW, DANGEROUS: ALLOW},
    "tools": {},
}


def policy_file() -> Path:
    return cfgmod.config_dir() / "policy.yaml"


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------ storage

_lock = threading.RLock()
_cache: tuple[str, float, dict] | None = None
SAVE_TRIES = 5
_forced = ""  # the policy file that is locked in memory, whatever the file itself says


def _merged(raw: dict) -> dict:
    pol = copy.deepcopy(DEFAULT_POLICY)
    for k, v in (raw or {}).items():
        if k != "approver":  # the old web approval page, gone
            pol[k] = v
    pol["clients"] = dict(pol.get("clients") or {})
    base, hub = copy.deepcopy(DEFAULT_POLICY["hub"]), pol.get("hub") or {}
    pol["hub"] = {**base, **hub, "limits": {**base["limits"], **(hub.get("limits") or {})},
                  "windows": {app: {**rules, **((hub.get("windows") or {}).get(app) or {})}
                              for app, rules in base["windows"].items()}}
    local = copy.deepcopy(LOCAL_CLIENT_DEFAULT)
    local.update(pol["clients"].get(LOCAL_CLIENT) or {})
    pol["clients"][LOCAL_CLIENT] = local
    return pol


def force_lock() -> None:
    """Locked from now on, before and even without saving it."""
    global _forced
    _forced = str(policy_file())


def forced() -> bool:
    return bool(_forced) and _forced == str(policy_file())


def locked() -> bool:
    return forced() or bool(load_policy().get("kill_switch"))


def load_policy() -> dict:
    if not forced():
        return _load()
    try:
        pol = _load()
    except Exception:  # noqa: BLE001 - locked either way, whatever is wrong with the file
        pol = _merged({})
    pol["kill_switch"] = True
    return pol


def _load() -> dict:
    global _cache
    path = policy_file()
    with _lock:
        try:
            mtime = path.stat().st_mtime
        except FileNotFoundError:
            return _merged({})
        if _cache and _cache[0] == str(path) and _cache[1] == mtime:
            return copy.deepcopy(_cache[2])
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        pol = _merged(raw)
        _cache = (str(path), mtime, pol)
        return copy.deepcopy(pol)


def _replace(tmp: Path, path: Path) -> None:
    """On Windows a program that is reading the file blocks this for a moment."""
    for left in reversed(range(SAVE_TRIES)):
        try:
            return os.replace(tmp, path)
        except PermissionError:
            if not left:
                raise
            time.sleep(0.05)


def save_lock() -> None:
    """Write a forced lock to the file. Raises if the file can't be read or written."""
    save_policy({**_load(), "kill_switch": True})


def save_policy(pol: dict) -> dict:
    global _cache, _forced
    path = policy_file()
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".yaml.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            yaml.safe_dump(pol, f, sort_keys=True)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        _replace(tmp, path)
        _cache, _forced = None, ""
    return load_policy()


def revision(pol: Optional[dict] = None) -> str:
    """Changes whenever the policy does, hand edits included."""
    data = json.dumps(pol or load_policy(), sort_keys=True, default=str)
    return hashlib.sha256(data.encode()).hexdigest()[:16]


class NeedsApproval(Exception):
    """This edit would loosen security, so it has to go through the phone."""


def update_policy(fn) -> dict:
    """Read-modify-write under the lock, for tightening only. Loosening goes
    through ``Core.change``, which needs a signature."""
    with _lock:
        pol = load_policy()
        fn(pol)
        validate(pol)
        loosens = changes.loosenings(load_policy(), pol)
        if loosens:
            raise NeedsApproval("; ".join(loosens))
        return save_policy(pol)


def validate(pol: dict) -> None:
    for name, c in pol.get("clients", {}).items():
        for tier, d in (c.get("tiers") or {}).items():
            if tier not in TIERS or d not in DECISIONS:
                raise ValueError(f"client {name}: bad tier rule {tier}={d}")
        for tool, d in (c.get("tools") or {}).items():
            if d not in DECISIONS:
                raise ValueError(f"client {name}: bad tool rule {tool}={d}")
    for net in pol.get("allowed_networks", []):
        ipaddress.ip_network(net, strict=False)


# ------------------------------------------------------------------ clients

def new_token() -> str:
    """An agent token. Only its hash is ever stored."""
    return "ccu_" + secrets.token_urlsafe(32)


# ------------------------------------------------------------------ requests

@dataclass(frozen=True)
class Client:
    name: str
    loopback_only: bool


def _is_loopback(host: Optional[str]) -> bool:
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def proxied(headers) -> bool:
    return any(h in headers for h in PROXY_HEADERS)


def is_local(host: Optional[str], headers) -> bool:
    """From this PC directly, not through a proxy or Funnel."""
    return (_is_loopback(host) or host == "testclient") and not proxied(headers)


def peer_allowed(host: Optional[str], pol: Optional[dict] = None) -> bool:
    try:
        pol = pol or load_policy()
    except Exception:  # noqa: BLE001 - this is only the first door, and the stop button is behind it
        pol = {"allowed_networks": DEFAULT_NETWORKS}
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        # Starlette's TestClient reports "testclient"; real sockets give an IP.
        return host == "testclient"
    return any(ip in ipaddress.ip_network(n, strict=False) for n in pol.get("allowed_networks", []))


def resolve_client(token: Optional[str], peer_host: Optional[str], headers) -> Optional[Client]:
    """Map a bearer token to a client, or None if it may not connect at all."""
    if not token:
        return None
    pol = load_policy()
    if not peer_allowed(peer_host, pol):
        return None
    local = _is_loopback(peer_host) or peer_host == "testclient"
    legacy = str(cfgmod.load_config().get("bearer_token") or "")
    if legacy and hmac.compare_digest(token, legacy):
        c = pol["clients"][LOCAL_CLIENT]
        if not c.get("enabled", True):
            return None
        if c.get("loopback_only", True) and (not local or proxied(headers)):
            return None
        return Client(LOCAL_CLIENT, True)
    digest = hash_token(token)
    for name, c in pol["clients"].items():
        want = c.get("token_sha256") or ""
        if want and hmac.compare_digest(digest, want):
            if c.get("loopback_only") and (not local or proxied(headers)):
                return None
            return Client(name, bool(c.get("loopback_only")))
    return None


def blocked(client_name: str, pol: Optional[dict] = None) -> Optional[str]:
    """Why this client may do nothing at all right now, or None."""
    pol = pol or load_policy()
    if pol.get("kill_switch"):
        return "kill switch is on"
    c = pol["clients"].get(client_name)
    if not c:
        return "unknown client"
    if not c.get("enabled", True):
        return "client disabled"
    exp = c.get("expires_at")
    if exp:
        try:
            if datetime.fromisoformat(str(exp)) <= _now():
                return "client token expired"
        except ValueError:
            return "client expiry unreadable"
    return None


def decide(client_name: str, tool: str, pol: Optional[dict] = None) -> tuple[str, str]:
    """Return (allow|ask|deny, reason)."""
    pol = pol or load_policy()
    why = blocked(client_name, pol)
    if why:
        return DENY, why
    c = pol["clients"][client_name]
    rule = (c.get("tools") or {}).get(tool)
    if rule in DECISIONS:
        return rule, f"tool rule {tool}={rule}"
    tier = tier_of(tool)
    rule = (c.get("tiers") or {}).get(tier)
    if rule in DECISIONS:
        return rule, f"tier rule {tier}={rule}"
    return DENY, "no rule (default deny)"

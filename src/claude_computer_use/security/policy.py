"""Who may call which tool: clients, per-client tokens, per-tool permissions.

Stored in ``~/.ccu/policy.yaml`` (next to config.yaml, mode 0600). Only token
*hashes* are stored. The file is re-read when it changes, so ``ccu client ...``
and the phone page take effect without a restart.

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
import os
import secrets
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import yaml

from claude_computer_use import config as cfgmod
from claude_computer_use.security.tiers import CONTROL, DANGEROUS, READ, TIERS, tier_of

ALLOW = "allow"
ASK = "ask"
DENY = "deny"
DECISIONS = (ALLOW, ASK, DENY)

LOCAL_CLIENT = "claude-code"

PRESETS: dict[str, dict[str, str]] = {
    # New clients default to "ask": nothing runs until you approve it.
    "ask": {READ: ASK, CONTROL: ASK, DANGEROUS: ASK},
    "watch": {READ: ALLOW, CONTROL: ASK, DANGEROUS: ASK},
    "readonly": {READ: ASK, CONTROL: DENY, DANGEROUS: DENY},
    "deny": {READ: DENY, CONTROL: DENY, DANGEROUS: DENY},
    "trusted": {READ: ALLOW, CONTROL: ALLOW, DANGEROUS: ASK},
}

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
    "approver": {
        "token_sha256": "",
        # Where the phone approval page listens. 127.0.0.1 = this PC only; set it
        # to this PC's Tailscale IP (100.x.y.z) to approve from your phone.
        "listen_host": "127.0.0.1",
        "listen_port": 8831,
        # Optional push: an ntfy topic URL (self-hosted is best). Only the client
        # and tool name are sent, never the arguments.
        "ntfy_url": "",
        # The address your phone opens, e.g. http://100.101.102.103:8831/approve
        "public_url": "",
    },
    "clients": {},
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


def _merged(raw: dict) -> dict:
    pol = copy.deepcopy(DEFAULT_POLICY)
    for k, v in (raw or {}).items():
        if k == "approver" and isinstance(v, dict):
            pol["approver"].update(v)
        else:
            pol[k] = v
    pol["clients"] = dict(pol.get("clients") or {})
    local = copy.deepcopy(LOCAL_CLIENT_DEFAULT)
    local.update(pol["clients"].get(LOCAL_CLIENT) or {})
    pol["clients"][LOCAL_CLIENT] = local
    return pol


def load_policy() -> dict:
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


def save_policy(pol: dict) -> dict:
    global _cache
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
        os.replace(tmp, path)
        _cache = None
    return load_policy()


def update_policy(fn) -> dict:
    """Read-modify-write under the lock. ``fn(pol)`` edits in place."""
    with _lock:
        pol = load_policy()
        fn(pol)
        validate(pol)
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

def add_client(name: str, preset: str = "ask", ttl_days: int = 30,
               loopback_only: bool = False) -> str:
    """Create (or replace) a client. Returns its token; only the hash is kept."""
    if not name or name == LOCAL_CLIENT or not name.replace("-", "").replace("_", "").isalnum():
        raise ValueError("client name must be letters, digits, - or _, and not 'claude-code'")
    if preset not in PRESETS:
        raise ValueError(f"preset must be one of {', '.join(PRESETS)}")
    token = "ccu_" + secrets.token_urlsafe(32)
    expires = (_now() + timedelta(days=ttl_days)).isoformat() if ttl_days > 0 else None

    def edit(pol):
        pol["clients"][name] = {
            "enabled": True,
            "token_sha256": hash_token(token),
            "created_at": _now().isoformat(),
            "expires_at": expires,
            "loopback_only": loopback_only,
            "tiers": dict(PRESETS[preset]),
            "tools": {},
        }

    update_policy(edit)
    return token


def remove_client(name: str) -> bool:
    if name == LOCAL_CLIENT:
        raise ValueError("claude-code is built in; disable it instead")
    found = {}

    def edit(pol):
        found["x"] = pol["clients"].pop(name, None)

    update_policy(edit)
    return found["x"] is not None


def set_rules(name: str, tiers: Optional[dict] = None, tools: Optional[dict] = None,
              enabled: Optional[bool] = None) -> dict:
    def edit(pol):
        if name not in pol["clients"]:
            raise KeyError(name)
        c = pol["clients"][name]
        c.setdefault("tiers", {}).update(tiers or {})
        tool_rules = c.setdefault("tools", {})
        for tool, d in (tools or {}).items():
            if d in ("", None, "default"):
                tool_rules.pop(tool, None)
            else:
                tool_rules[tool] = d
        if enabled is not None:
            c["enabled"] = bool(enabled)

    return update_policy(edit)["clients"][name]


def set_kill_switch(on: bool) -> None:
    update_policy(lambda pol: pol.__setitem__("kill_switch", bool(on)))


def new_approver_token() -> str:
    token = "ccua_" + secrets.token_urlsafe(32)
    update_policy(lambda pol: pol["approver"].__setitem__("token_sha256", hash_token(token)))
    return token


def approver_token_ok(token: Optional[str]) -> bool:
    want = load_policy()["approver"].get("token_sha256") or ""
    return bool(token and want) and hmac.compare_digest(hash_token(token), want)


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
    pol = pol or load_policy()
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


def decide(client_name: str, tool: str, pol: Optional[dict] = None) -> tuple[str, str]:
    """Return (allow|ask|deny, reason)."""
    pol = pol or load_policy()
    if pol.get("kill_switch"):
        return DENY, "kill switch is on"
    c = pol["clients"].get(client_name)
    if not c:
        return DENY, "unknown client"
    if not c.get("enabled", True):
        return DENY, "client disabled"
    exp = c.get("expires_at")
    if exp:
        try:
            if datetime.fromisoformat(str(exp)) <= _now():
                return DENY, "client token expired"
        except ValueError:
            return DENY, "client expiry unreadable"
    rule = (c.get("tools") or {}).get(tool)
    if rule in DECISIONS:
        return rule, f"tool rule {tool}={rule}"
    tier = tier_of(tool)
    rule = (c.get("tiers") or {}).get(tier)
    if rule in DECISIONS:
        return rule, f"tier rule {tier}={rule}"
    return DENY, "no rule (default deny)"

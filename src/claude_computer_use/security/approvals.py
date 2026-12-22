"""Human approval for tool calls whose rule is "ask".

A call waits here until you approve or deny it on the phone page, or until the
timeout passes, which counts as a deny. Nothing about the call leaves this PC
except an optional push (client + tool name only) to your ntfy topic.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Optional

from claude_computer_use.security import audit, policy
from claude_computer_use.security.tiers import tier_of

PREVIEW_LIMIT = 2000


class ToolDenied(Exception):
    """Raised to the MCP client; the message is what the agent sees."""


@dataclass
class Pending:
    id: str
    client: str
    tool: str
    tier: str
    args_preview: str
    created: float
    expires: float
    event: asyncio.Event = field(default_factory=asyncio.Event)
    approved: Optional[bool] = None
    remember: bool = False

    def public(self) -> dict:
        return {
            "id": self.id, "client": self.client, "tool": self.tool, "tier": self.tier,
            "args": self.args_preview,
            "seconds_left": max(0, int(self.expires - time.time())),
        }


def _preview(args: dict[str, Any] | None) -> str:
    s = json.dumps(args or {}, indent=1, default=str, ensure_ascii=False)
    return s if len(s) <= PREVIEW_LIMIT else s[:PREVIEW_LIMIT] + f"\n… ({len(s)} chars total)"


class ApprovalHub:
    def __init__(self) -> None:
        self._pending: dict[str, Pending] = {}

    def pending(self) -> list[dict]:
        now = time.time()
        return [p.public() for p in self._pending.values() if p.expires > now and p.approved is None]

    def decide(self, pid: str, approve: bool, remember: bool = False) -> bool:
        p = self._pending.get(pid)
        if p is None or p.approved is not None:
            return False
        p.approved = bool(approve)
        p.remember = bool(remember)
        p.event.set()
        return True

    def deny_all(self) -> int:
        n = 0
        for p in list(self._pending.values()):
            if p.approved is None:
                p.approved = False
                p.event.set()
                n += 1
        return n

    async def ask(self, client: str, tool: str, args: dict | None, pol: dict) -> tuple[bool, str]:
        waiting = sum(1 for p in self._pending.values() if p.client == client and p.approved is None)
        if waiting >= int(pol.get("max_pending_per_client", 3)):
            return False, "too many requests waiting for approval"
        timeout = max(5, int(pol.get("approval_timeout_seconds", 60)))
        now = time.time()
        p = Pending(
            id=secrets.token_urlsafe(9), client=client, tool=tool, tier=tier_of(tool),
            args_preview=_preview(args), created=now, expires=now + timeout,
        )
        self._pending[p.id] = p
        _notify(pol, client, tool)
        try:
            await asyncio.wait_for(p.event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            return False, f"no answer within {timeout}s (treated as deny)"
        finally:
            self._pending.pop(p.id, None)
        if p.approved and p.remember:
            policy.set_rules(client, tools={tool: policy.ALLOW})
        if p.approved is False and p.remember:
            policy.set_rules(client, tools={tool: policy.DENY})
        return bool(p.approved), ("approved on phone" if p.approved else "denied on phone")


hub = ApprovalHub()


def _notify(pol: dict, client: str, tool: str) -> None:
    ap = pol.get("approver") or {}
    url = (ap.get("ntfy_url") or "").strip()
    if not url.startswith(("https://", "http://")):
        return

    def send() -> None:
        req = urllib.request.Request(url, data=f"{client} wants to run {tool}".encode(), method="POST")
        req.add_header("Title", "Computer use approval")
        req.add_header("Priority", "high")
        req.add_header("Tags", "lock")
        if ap.get("public_url"):
            req.add_header("Click", ap["public_url"])
        try:
            urllib.request.urlopen(req, timeout=5).close()
        except Exception:  # noqa: BLE001 - push is best effort; the page still shows it
            pass

    threading.Thread(target=send, daemon=True).start()


async def authorize(client: Optional[str], tool: str, args: dict | None) -> str:
    """Allow, ask on the phone, or raise ToolDenied. Every outcome is audited."""
    if not client:
        audit.record("?", tool, "denied", "no authenticated client", args)
        raise ToolDenied("ccu: not authorized")
    pol = policy.load_policy()
    decision, reason = policy.decide(client, tool, pol)
    if decision == policy.ALLOW:
        audit.record(client, tool, "allowed", reason, args)
        return reason
    if decision == policy.DENY:
        audit.record(client, tool, "denied", reason, args)
        raise ToolDenied(f"ccu: {tool} is not allowed for {client} ({reason})")
    ok, why = await hub.ask(client, tool, args, pol)
    # The kill switch may have been flipped while we waited.
    if ok and policy.load_policy().get("kill_switch"):
        ok, why = False, "kill switch turned on while waiting"
    audit.record(client, tool, "approved" if ok else "rejected", why, args)
    if not ok:
        raise ToolDenied(f"ccu: {tool} was not approved ({why})")
    return why

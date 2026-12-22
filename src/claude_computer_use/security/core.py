"""The one place that changes permissions and lets waiting calls through.

Tightening applies at once. Loosening becomes a request that only a paired
phone's approval key can approve. Requests live in memory, so a restart voids
them.
"""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Any, Callable, Optional

from claude_computer_use import config as cfgmod
from claude_computer_use.security import audit, changes, policy
from claude_computer_use.security.devices import DeviceRegistry
from claude_computer_use.security.signing import APPROVE, ApprovalError, RequestStore

CHANGE_TTL = 600
KEEP_OUTCOMES = 200


class CoreError(Exception):
    """The operation was refused. The message is safe to show."""


class ToolDenied(Exception):
    """Raised to the MCP client; the message is what the agent sees."""


class Core:
    def __init__(self, registry: DeviceRegistry, computer_id: str) -> None:
        self.registry = registry
        self.computer_id = computer_id
        self._store = RequestStore(registry, computer_id)
        self.lock = threading.RLock()
        self._info: dict[str, dict] = {}
        self._outcomes: dict[str, str] = {}
        self._stop_hooks: list[Callable[[], Any]] = []
        self._listeners: list[Callable[[], Any]] = []
        self.state_parts: dict[str, Callable[[], Any]] = {}  # hub, remote and screen add theirs
        self.pairing: Any = None

    # ---- events

    def on_stop(self, fn: Callable[[], Any]) -> None:
        self._stop_hooks.append(fn)

    def on_event(self, fn: Callable[[], Any]) -> Callable[[], None]:
        """Call ``fn`` whenever something changed. Returns an unsubscribe function."""
        self._listeners.append(fn)
        return lambda: self._listeners.remove(fn) if fn in self._listeners else None

    def notify(self) -> None:
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:  # noqa: BLE001 - one dead listener must not block the rest
                pass

    # ---- requests

    def request(self, *, kind: str, actor: str, target: str, message: str, ttl: float,
                on_done: Callable[[str], None], project: str = "", limits: dict | None = None) -> str:
        """Ask the phone. ``on_done`` gets approved, denied, voided or expired, once.

        For "approved" it runs before the request counts as resolved, and may
        raise to refuse."""
        with self.lock:
            req = self._store.create(
                kind=kind, actor=actor, target=target, project=project, message=message,
                limits=limits or {}, policy_revision=policy.revision(), ttl=ttl)
            self._info[req.id] = {"id": req.id, "raw": req.raw, "expires": req.expires,
                                  "kind": kind, "actor": actor, "target": target, "on_done": on_done}
        self.notify()
        return req.id

    def _finish(self, rid: str, outcome: str) -> None:
        info = self._info.pop(rid, None)
        if info is None:
            return
        self._outcomes[rid] = outcome
        while len(self._outcomes) > KEEP_OUTCOMES:
            self._outcomes.pop(next(iter(self._outcomes)))
        audit.record(info["actor"], info["kind"], outcome, info["target"], request=rid)
        info["on_done"](outcome)

    def _sweep(self) -> None:
        live = {r.id for r in self._store.waiting()}
        for rid in [r for r in self._info if r not in live]:
            self._finish(rid, "expired")

    def waiting(self) -> list[dict]:
        with self.lock:
            self._sweep()
            return [{k: i[k] for k in ("id", "kind", "actor", "target", "expires")}
                    for i in self._info.values()]

    def raw(self, rid: str) -> bytes:
        with self.lock:
            self._sweep()
            if rid not in self._info:
                raise CoreError("unknown or already used request")
            return self._info[rid]["raw"]

    def outcome(self, rid: str) -> Optional[str]:
        with self.lock:
            self._sweep()
            return "awaiting_approval" if rid in self._info else self._outcomes.get(rid)

    def resolve(self, rid: str, device_id: str, decision: str, signature: str) -> dict:
        with self.lock:
            self._sweep()
            try:
                self._store.resolve(rid, device_id, decision, signature,
                                    policy_revision=policy.revision())
            except ApprovalError as exc:
                if rid in self._info and "permissions changed" in str(exc):
                    self._finish(rid, "voided")
                audit.record(device_id, "resolve", "refused", str(exc), request=rid)
                raise CoreError(str(exc)) from None
            outcome = "approved" if decision == APPROVE else "denied"
            self._finish(rid, outcome)
        self.notify()
        return {"status": outcome}

    def dismiss(self, rid: str, actor: str) -> None:
        """Deny without a signature. Saying no is always allowed."""
        with self.lock:
            if rid not in self._info:
                raise CoreError("unknown or already used request")
            self._store.discard(rid)
            self._finish(rid, "denied")
        self.notify()

    def withdraw(self, rid: str) -> None:
        """Take a request back. Nothing happens if it is already gone."""
        with self.lock:
            if rid not in self._info:
                return
            self._store.discard(rid)
            self._finish(rid, "voided")
        self.notify()

    def void_all(self) -> int:
        with self.lock:
            self._store.void_all()
            ids = list(self._info)
            for rid in ids:
                self._finish(rid, "voided")
        return len(ids)

    # ---- permission changes

    def change(self, actor: str, op: dict) -> dict:
        with self.lock:
            old = policy.load_policy()
            new = policy.load_policy()
            try:
                changes.apply(new, op)
                policy.validate(new)
            except ValueError as exc:
                raise CoreError(str(exc)) from None
            loosens = changes.loosenings(old, new)
            what = str(op["op"])
            if not loosens:
                policy.save_policy(new)
                self.void_all()
                audit.record(actor, "change", "done", what, op)
                self.notify()
                return {"status": "done"}
            if not self.registry.list():
                raise CoreError("Pair your phone first: this change needs its approval")

            def done(outcome: str) -> None:
                if outcome == "approved":
                    policy.save_policy(new)
                    self.void_all()

            rid = self.request(kind="change", actor=actor, target=what, ttl=CHANGE_TTL,
                               message="\n".join(loosens), on_done=done)
            return {"status": "awaiting_approval", "id": rid}

    def stop_everything(self, actor: str) -> dict:
        """Emergency stop. The lock is set first, and whatever a hook does."""
        with self.lock:
            pol = policy.load_policy()
            pol["kill_switch"] = True
            policy.save_policy(pol)
            failed = 0
            for fn in self._stop_hooks:
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    failed += 1
            self.void_all()
            audit.record(actor, "stop", "done", f"{failed} parts failed to stop" if failed else "")
        self.notify()
        return {"status": "done", "failed": failed}

    # ---- tool calls

    @staticmethod
    def tool_ttl(pol: dict) -> float:
        return max(5, min(60, int(pol.get("approval_timeout_seconds", 60))))

    async def authorize(self, client: Optional[str], tool: str, args: dict | None) -> str:
        """Allow, ask the phone, or raise ToolDenied. Every outcome is audited."""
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
        why = await self._ask(client, tool, args, pol)
        ok = why == "approved"
        if ok and policy.decide(client, tool)[0] == policy.DENY:
            ok, why = False, "permissions changed"
        audit.record(client, tool, "approved" if ok else "rejected", why, args)
        if not ok:
            raise ToolDenied(f"ccu: {tool} was not approved ({why})")
        return "approved on phone"

    async def _ask(self, client: str, tool: str, args: dict | None, pol: dict) -> str:
        if sum(w["actor"] == client for w in self.waiting()) >= int(pol.get("max_pending_per_client", 3)):
            return "too many requests waiting for approval"
        if not self.registry.list():
            return "no phone is paired to approve it"
        loop = asyncio.get_running_loop()
        answer: asyncio.Future = loop.create_future()

        def done(outcome: str) -> None:
            loop.call_soon_threadsafe(lambda: answer.done() or answer.set_result(outcome))

        ttl = self.tool_ttl(pol)
        try:
            rid = self.request(kind="tool", actor=client, target=tool, ttl=ttl, on_done=done,
                               message=json.dumps(args or {}, indent=1, default=str, ensure_ascii=False))
        except ApprovalError as exc:
            return str(exc)
        try:
            outcome = await asyncio.wait_for(answer, timeout=ttl)
        except asyncio.TimeoutError:
            outcome = "expired"
        finally:
            with self.lock:
                self._store.discard(rid)
                self._finish(rid, "expired")
        return {"denied": "denied on phone", "voided": "permissions changed or everything was stopped",
                "expired": f"no answer within {ttl:g}s"}.get(outcome, outcome)


_core: Core | None = None
_core_dir: str = ""


def get_core() -> Core:
    global _core, _core_dir
    here = str(cfgmod.config_dir())
    if _core is None or _core_dir != here:
        _core = Core(DeviceRegistry(cfgmod.config_dir() / "devices.json"), cfgmod.computer_id())
        _core_dir = here
    return _core

"""The one place that changes permissions and lets waiting calls through.

Tightening applies at once. Loosening becomes a request that only a paired
phone's approval key can approve. Requests live in memory, so a restart voids
them.
"""

from __future__ import annotations

import asyncio
import copy
import json
import threading
from typing import Any, Callable, Optional, Sequence

from claude_computer_use import config as cfgmod
from claude_computer_use.security import audit, changes, policy
from claude_computer_use.security.devices import DeviceRegistry
from claude_computer_use.security.signing import APPROVE, ApprovalError, RequestStore

CHANGE_TTL = 600
MAX_CHANGES = 40  # `ccu connect` with every choice makes about 25. The owner reads each one, and signing.MAX_MESSAGE limits that
KEEP_OUTCOMES = 200


class CoreError(Exception):
    """The operation was refused. The message is safe to show."""


APPROVED = "approved on phone"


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
        self._failures: dict[str, str] = {}  # why an approved one could not be done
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
                on_done: Callable[[str], None], project: str = "", limits: dict | None = None,
                still: Callable[[], bool] = lambda: False, shown: dict | None = None,
                ops: list | None = None) -> str:
        """Ask the phone. ``on_done`` gets approved, denied, voided or expired, once.

        For "approved" it runs before the request counts as resolved, and may
        raise to refuse. ``still`` says whether the request means the same after
        a permission change; without it, any change voids the request."""
        actor, target = audit.clean(actor), audit.clean(target)
        with self.lock:
            req = self._store.create(
                kind=kind, actor=actor, target=target, project=project, message=message,
                limits=limits or {}, policy_revision=policy.revision(), ttl=ttl)
            self._info[req.id] = {"id": req.id, "raw": req.raw, "expires": req.expires,
                                  "kind": kind, "actor": actor, "target": target, "on_done": on_done,
                                  "still": still, "shown": shown or {}, "project": project, "ops": ops}
        self.notify()
        return req.id

    def _finish(self, rid: str, outcome: str) -> None:
        info = self._info.pop(rid, None)
        if info is None:
            return
        failed = None
        try:
            info["on_done"](outcome)
        except Exception as exc:  # noqa: BLE001
            if outcome == "approved":  # but it could not be done
                failed, outcome = exc, "voided"
        self._outcomes[rid] = outcome
        while len(self._outcomes) > KEEP_OUTCOMES:
            self._failures.pop(old := next(iter(self._outcomes)), None)
            self._outcomes.pop(old)
        audit.record(info["actor"], info["kind"], outcome, info["target"],
                     {"folder": info["project"]} if info["kind"] == "window_tool" else None, request=rid, target=info["target"])
        if failed:
            if not isinstance(failed, CoreError):
                failed = CoreError(f"That was approved, but it could not be done ({type(failed).__name__}). Try again")
            self._failures[rid] = str(failed)
            raise failed

    def _sweep(self) -> None:
        live = {r.id for r in self._store.waiting()}
        gone = [r for r in self._info if r not in live]
        for rid in gone:
            self._finish(rid, "expired")
        if gone:
            self.notify()

    def sweep(self) -> None:
        """Call about once a second: ends what nobody answered, and saves a lock that could not be saved."""
        with self.lock:
            self._sweep()
            if policy.forced():
                try:
                    policy.save_lock()
                except Exception:  # noqa: BLE001 - still locked in memory
                    pass

    def waiting(self) -> list[dict]:
        with self.lock:
            self._sweep()
            return [{**{k: i[k] for k in ("id", "kind", "actor", "target", "expires")}, **i["shown"]}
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

    def failure(self, rid: str) -> Optional[str]:
        return self._failures.get(rid)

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
            try:
                self._finish(rid, outcome)
            finally:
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
        """Take back a request nobody needs answered any more. Fine if it is already gone."""
        with self.lock:
            if rid not in self._info:
                return
            self._store.discard(rid)
            self._finish(rid, "voided")
        self.notify()

    def _permissions_changed(self) -> None:
        """Keep only the waiting requests that still mean exactly what they say."""
        revision, locked = policy.revision(), policy.locked()
        for rid, info in list(self._info.items()):
            if not locked and info["still"]():
                self._store.renew(rid, revision)
            else:
                self._store.discard(rid)
                self._finish(rid, "voided")

    def void_all(self) -> int:
        with self.lock:
            self._store.void_all()
            ids = list(self._info)
            for rid in ids:
                self._finish(rid, "voided")
        return len(ids)

    # ---- permission changes

    def _planned(self, ops: list) -> tuple[dict, list[str], dict]:
        """The policy after these edits, what it allows that today's doesn't, and what is there now instead."""
        new, now = policy.load_policy(), policy.load_policy()
        for op in ops:
            changes.apply(new, op)
        policy.validate(new)
        return new, changes.loosenings(now, new), changes.touched(now, new)

    def _undone(self, asked: list, ops: list) -> bool:
        """Whether these edits take back a part of what a waiting change asks for, even if nothing changes today."""
        try:
            new, _, places = self._planned(asked)
            after = copy.deepcopy(new)
            for op in ops:
                changes.apply(after, op)
        except ValueError:
            return True
        return any(a[:len(b)] == b[:len(a)] for a in places for b in changes.touched(new, after))

    def change(self, actor: str, body: dict, first: Callable[[], Optional[Callable[[], None]]] = lambda: None, note: str = "",
               files: Sequence[str] = (), stricter: Sequence[str] = ()) -> dict:
        """One operation, or ``{"changes": [...]}``: all or nothing, with one approval.

        ``first`` runs once it is approved, just before it is saved, and may raise to refuse. It returns what takes
        it back, in case saving fails. ``files`` says what it edits, one sentence for each, and ``note`` what else
        there is to know. With either, it always asks. ``stricter`` is read with the rest, if it has to ask."""
        ops = body["changes"] if set(body) == {"changes"} else [body]
        always = bool(note or files)
        if not isinstance(ops, list) or not (0 if always else 1) <= len(ops) <= MAX_CHANGES:
            raise CoreError(f"changes is a list of 1 to {MAX_CHANGES} operations")
        with self.lock:
            if policy.forced():  # nothing may be built on a file that can't be read
                try:
                    policy.save_lock()
                except Exception:  # noqa: BLE001
                    raise CoreError(f"ccu is locked, and {policy.policy_file()} can't be read or saved. "
                                    "Fix that file first") from None
            try:
                new, loosens, before = self._planned(ops)
            except ValueError as exc:
                raise CoreError(str(exc)) from None
            what = str(ops[0]["op"]) if len(ops) == 1 else f"{len(ops)} changes"

            def save(make: Callable[[], dict]) -> None:
                back = first()
                try:
                    policy.save_policy(make())
                except Exception:
                    if back:
                        back()
                    raise

            if not loosens and not always:
                undone = [rid for rid, i in self._info.items() if i["ops"] and self._undone(i["ops"], ops)]
                save(lambda: new)
                for rid in undone:
                    self.withdraw(rid)
                self._permissions_changed()
                audit.record(actor, "change", "done", what, body)
                self.notify()
                return {"status": "done"}
            if not self.registry.list():
                raise CoreError("Pair your phone first: this change needs its approval")

            def still() -> bool:
                try:
                    return self._planned(ops)[1:] == (loosens, before)
                except ValueError:
                    return False

            def done(outcome: str) -> None:
                if outcome == "approved":
                    save(lambda: self._planned(ops)[0])  # added to what is there now, not to what was there when asked
                    self._permissions_changed()

            shown = {"changes": [{k: v for k, v in op.items() if k != "token_sha256"} for op in ops]}
            if len(ops) == 1:
                shown["op"] = what
            each, notes = [*loosens, *files, *stricter], note.splitlines()
            try:
                rid = self.request(kind="change", actor=actor, target=what, ttl=CHANGE_TTL, limits={"changes": len(each) or len(notes)},
                                   message="\n".join([*each, *notes]), on_done=done, still=still, shown=shown, ops=ops)
            except ApprovalError as exc:
                raise CoreError(str(exc)) from None
            return {"status": "awaiting_approval", "id": rid}

    def stop_everything(self, actor: str) -> dict:
        """Emergency stop. The lock is set first, and whatever a hook does."""
        policy.force_lock()  # in memory, so a busy or damaged file can't stop this
        with self.lock:
            policy.force_lock()  # again: a change that was just being saved would have undone it
            failed = 0
            for fn in self._stop_hooks:
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    failed += 1
            self.void_all()
            try:
                policy.save_lock()
            except Exception:  # noqa: BLE001 - sweep() keeps trying
                failed += 1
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
        why = await self.ask(client, tool, args, pol)
        ok = why == "approved"
        if ok and policy.decide(client, tool)[0] == policy.DENY:
            ok, why = False, "permissions changed"
        audit.record(client, tool, "approved" if ok else "rejected", why, args)
        if not ok:
            raise ToolDenied(f"ccu: {tool} was not approved ({why})")
        return APPROVED

    async def ask(self, client: str, tool: str, args: dict | None, pol: dict, kind: str = "tool", project: str = "",
                  still: Callable[[], bool] | None = None, asked: list | None = None) -> str:
        """Ask the phone about one use of a tool and wait. "approved", or why not.

        ``asked`` gets the request's id once there is one: from then on its outcome is in the log."""
        if sum(w["actor"] == client for w in self.waiting()) >= int(pol.get("max_pending_per_client", 3)):
            return "too many requests waiting for approval"
        if not self.registry.list():
            return "no phone is paired to approve it"
        loop = asyncio.get_running_loop()
        answer: asyncio.Future = loop.create_future()

        def done(outcome: str) -> None:
            loop.call_soon_threadsafe(lambda: answer.done() or answer.set_result(outcome))

        still = still or (lambda: policy.decide(client, tool)[0] == policy.ASK)
        ttl = self.tool_ttl(pol)
        try:
            rid = self.request(kind=kind, actor=client, target=tool, project=project, ttl=ttl, on_done=done, still=still,
                               message=json.dumps(args or {}, indent=1, default=str, ensure_ascii=False))
        except ApprovalError as exc:
            return str(exc)
        if asked is not None:
            asked.append(rid)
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

"""Requests that a paired phone must sign, byte for byte.

Core builds a request once, keeps the exact bytes and sends those bytes to the
phone. The phone signs ``signing_input(decision, bytes)``. Nothing is ever
re-serialised, so what was signed is always what core will act on.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import secrets
import threading
import time
from dataclasses import dataclass, replace

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from claude_computer_use.security.devices import DeviceRegistry, load_public_key

APPROVE = "approve"
DENY = "deny"
MAX_MESSAGE = 8000


class ApprovalError(Exception):
    """The request was not resolved. The message is safe to show."""


@dataclass(frozen=True)
class Request:
    id: str
    raw: bytes
    expires: float
    policy_revision: str


def signing_input(decision: str, raw: bytes) -> bytes:
    return b"ccu-approval-v1\n" + decision.encode("ascii") + b"\n" + hashlib.sha256(raw).digest()


def _verified(public_key: str, signature: bytes, message: bytes) -> bool:
    try:
        load_public_key(public_key).verify(signature, message, ec.ECDSA(hashes.SHA256()))
        return True
    except (InvalidSignature, ValueError):
        return False


def verify_b64(public_key: str, signature: str, message: bytes) -> bool:
    try:
        return _verified(public_key, base64.b64decode(signature, validate=True), message)
    except (binascii.Error, ValueError):
        return False


class RequestStore:
    def __init__(self, registry: DeviceRegistry, computer_id: str) -> None:
        self._registry = registry
        self._computer = computer_id
        self._waiting: dict[str, Request] = {}
        self._lock = threading.Lock()

    def create(self, *, kind: str, actor: str, target: str, project: str, message: str,
               limits: dict, policy_revision: str, ttl: float, now: float | None = None) -> Request:
        if len(message) > MAX_MESSAGE:
            raise ApprovalError(f"message is too long to show in full (limit {MAX_MESSAGE} characters)")
        now = time.time() if now is None else now
        rid = "req_" + secrets.token_urlsafe(12)
        raw = json.dumps({
            "v": 1, "computer": self._computer, "id": rid, "nonce": secrets.token_urlsafe(16),
            "policy_revision": policy_revision, "kind": kind, "actor": actor, "target": target,
            "project": project, "message": message, "limits": limits,
            "created": now, "expires": now + ttl,
        }, ensure_ascii=False).encode("utf-8", "backslashreplace")  # a half character is shown as its code
        req = Request(rid, raw, now + ttl, policy_revision)
        with self._lock:
            self._waiting[rid] = req
        return req

    def waiting(self, now: float | None = None) -> list[Request]:
        now = time.time() if now is None else now
        with self._lock:
            self._waiting = {k: r for k, r in self._waiting.items() if r.expires > now}
            return list(self._waiting.values())

    def renew(self, request_id: str, policy_revision: str) -> None:
        """Core has checked that this still means the same under the new permissions."""
        with self._lock:
            if request_id in self._waiting:
                self._waiting[request_id] = replace(self._waiting[request_id], policy_revision=policy_revision)

    def discard(self, request_id: str) -> None:
        with self._lock:
            self._waiting.pop(request_id, None)

    def void_all(self) -> int:
        with self._lock:
            n = len(self._waiting)
            self._waiting.clear()
            return n

    def resolve(self, request_id: str, device_id: str, decision: str, signature: str, *,
                policy_revision: str, now: float | None = None) -> str:
        """Check everything, then use the request up. All under one lock."""
        if decision not in (APPROVE, DENY):
            raise ApprovalError("unknown decision")
        now = time.time() if now is None else now
        with self._lock:
            req = self._waiting.get(request_id)
            if req is None:
                raise ApprovalError("unknown or already used request")
            if now >= req.expires:
                del self._waiting[request_id]
                raise ApprovalError("request expired")
            device = self._registry.get(device_id)
            if device is None:
                raise ApprovalError("unknown device")
            try:
                sig = base64.b64decode(signature, validate=True)
            except (binascii.Error, ValueError):
                raise ApprovalError("bad signature") from None
            key = device["approval_key"] if decision == APPROVE else device["session_key"]
            if not _verified(key, sig, signing_input(decision, req.raw)):
                raise ApprovalError("bad signature")
            if decision == APPROVE and policy_revision != req.policy_revision:
                del self._waiting[request_id]
                raise ApprovalError("permissions changed while this was waiting; ask again")
            del self._waiting[request_id]
            return decision

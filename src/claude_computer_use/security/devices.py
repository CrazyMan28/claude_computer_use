"""Paired phones. Only public keys are stored, so nothing here can approve.

Each phone has two P-256 keys: the *approval* key (fingerprint per use) and the
*session* key (login, deny and stop only).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


class RegistryDamaged(RuntimeError):
    """The device file can't be read. Nothing can be approved until it's fixed."""


def load_public_key(b64_der: str) -> ec.EllipticCurvePublicKey:
    try:
        key = serialization.load_der_public_key(base64.b64decode(b64_der, validate=True))
    except (binascii.Error, ValueError, TypeError) as exc:
        raise ValueError("not a valid public key") from exc
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
        raise ValueError("device keys must be P-256")
    return key


def mark(approval_key: str) -> str:
    """A short name for a phone's key, because two phones can have the same name."""
    return hashlib.sha256(approval_key.encode()).hexdigest()[:8]


class DeviceRegistry:
    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.RLock()

    def _load(self) -> list[dict]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, list) or not all(isinstance(d, dict) and "id" in d for d in data):
                raise ValueError("unexpected contents")
            return data
        except FileNotFoundError:
            return []
        except (ValueError, OSError) as exc:
            raise RegistryDamaged(f"cannot read paired devices: {exc}") from exc

    def _save(self, items: list[dict]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=1)
        os.replace(tmp, self._path)

    def list(self) -> list[dict]:
        with self._lock:
            return self._load()

    def get(self, device_id: str) -> dict | None:
        return next((d for d in self.list() if d["id"] == device_id), None)

    def add(self, name: str, approval_key: str, session_key: str) -> str:
        a, s = load_public_key(approval_key), load_public_key(session_key)
        if a.public_numbers() == s.public_numbers():
            raise ValueError("approval and session keys must be different")
        with self._lock:
            items = self._load()
            device_id = "dev_" + secrets.token_urlsafe(12)
            items.append({"id": device_id, "name": str(name)[:60], "approval_key": approval_key,
                          "session_key": session_key, "added": time.time()})
            self._save(items)
            return device_id

    def remove(self, device_id: str) -> bool:
        with self._lock:
            items = self._load()
            kept = [d for d in items if d["id"] != device_id]
            if len(kept) == len(items):
                return False
            self._save(kept)
            return True

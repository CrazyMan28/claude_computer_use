"""A stand-in for the Android app: two P-256 keys, signs exactly what it received."""

import base64

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from claude_computer_use.security import signing


class Phone:
    def __init__(self):
        self.approval = ec.generate_private_key(ec.SECP256R1())
        self.session = ec.generate_private_key(ec.SECP256R1())

    @staticmethod
    def public(key) -> str:
        der = key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return base64.b64encode(der).decode()

    @staticmethod
    def raw_sign(key, data: bytes) -> str:
        return base64.b64encode(key.sign(data, ec.ECDSA(hashes.SHA256()))).decode()

    @classmethod
    def sign(cls, key, decision: str, raw: bytes) -> str:
        return cls.raw_sign(key, signing.signing_input(decision, raw))

    def pair(self, registry, name="phone") -> str:
        self.id = registry.add(name, self.public(self.approval), self.public(self.session))
        return self.id

    def approve(self, core, rid):
        return core.resolve(rid, self.id, "approve", self.sign(self.approval, "approve", core.raw(rid)))

    def deny(self, core, rid):
        return core.resolve(rid, self.id, "deny", self.sign(self.session, "deny", core.raw(rid)))

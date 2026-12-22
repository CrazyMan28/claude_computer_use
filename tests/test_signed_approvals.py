"""Signed approvals: only a paired phone's approval key can approve one exact request."""

import base64
import json
import threading

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from claude_computer_use.security import devices, signing

NOW = 1_800_000_000.0


class Phone:
    """What the Android app does: two P-256 keys, signs what it received."""

    def __init__(self):
        self.approval = ec.generate_private_key(ec.SECP256R1())
        self.session = ec.generate_private_key(ec.SECP256R1())

    @staticmethod
    def public(key) -> str:
        der = key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return base64.b64encode(der).decode()

    @staticmethod
    def sign(key, decision: str, raw: bytes) -> str:
        sig = key.sign(signing.signing_input(decision, raw), ec.ECDSA(hashes.SHA256()))
        return base64.b64encode(sig).decode()


@pytest.fixture
def phone():
    return Phone()


@pytest.fixture
def registry(tmp_path, phone):
    reg = devices.DeviceRegistry(tmp_path / "devices.json")
    reg.add("phone", Phone.public(phone.approval), Phone.public(phone.session))
    return reg


@pytest.fixture
def device_id(registry):
    return registry.list()[0]["id"]


@pytest.fixture
def store(registry):
    return signing.RequestStore(registry, computer_id="pc-1")


def ask(store, **kw):
    args = dict(kind="agent_start", actor="grok", target="claude", project="music-app",
                message="Fix the login crash", limits={"minutes": 30}, policy_revision=7,
                ttl=600, now=NOW)
    args.update(kw)
    return store.create(**args)


def test_approval_key_approves_the_request(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "approve", req.raw)
    assert store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW + 5) == "approve"


def test_request_bytes_carry_everything_the_owner_must_see(store):
    body = json.loads(ask(store).raw)
    assert body["computer"] == "pc-1"
    assert body["message"] == "Fix the login crash"
    assert (body["actor"], body["target"], body["project"]) == ("grok", "claude", "music-app")
    assert body["policy_revision"] == 7
    assert body["expires"] == NOW + 600


def test_signature_for_one_request_does_not_approve_another(store, phone, device_id):
    first, second = ask(store), ask(store)
    sig = Phone.sign(phone.approval, "approve", first.raw)
    with pytest.raises(signing.ApprovalError, match="signature"):
        store.resolve(second.id, device_id, "approve", sig, policy_revision=7, now=NOW)


def test_deny_signature_cannot_be_used_to_approve(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "deny", req.raw)
    with pytest.raises(signing.ApprovalError, match="signature"):
        store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW)


def test_session_key_cannot_approve(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.session, "approve", req.raw)
    with pytest.raises(signing.ApprovalError, match="signature"):
        store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW)


def test_session_key_can_deny(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.session, "deny", req.raw)
    assert store.resolve(req.id, device_id, "deny", sig, policy_revision=7, now=NOW) == "deny"


def test_approval_works_once(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "approve", req.raw)
    store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW)
    with pytest.raises(signing.ApprovalError, match="unknown"):
        store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW)


def test_only_one_of_many_simultaneous_approvals_wins(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "approve", req.raw)
    wins, start = [], threading.Barrier(12)

    def go():
        start.wait()
        try:
            wins.append(store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW))
        except signing.ApprovalError:
            pass

    threads = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert wins == ["approve"]


def test_expired_request_is_refused(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "approve", req.raw)
    with pytest.raises(signing.ApprovalError, match="expired"):
        store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW + 600)


def test_policy_change_while_waiting_voids_the_request(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "approve", req.raw)
    with pytest.raises(signing.ApprovalError, match="permissions changed"):
        store.resolve(req.id, device_id, "approve", sig, policy_revision=8, now=NOW)


def test_removed_phone_cannot_approve(store, registry, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "approve", req.raw)
    registry.remove(device_id)
    with pytest.raises(signing.ApprovalError, match="device"):
        store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW)


def test_bad_signature_does_not_use_up_the_request(store, phone, device_id):
    req = ask(store)
    with pytest.raises(signing.ApprovalError):
        store.resolve(req.id, device_id, "approve", "not base64!", policy_revision=7, now=NOW)
    good = Phone.sign(phone.approval, "approve", req.raw)
    assert store.resolve(req.id, device_id, "approve", good, policy_revision=7, now=NOW) == "approve"


def test_message_too_long_to_show_is_refused(store):
    ask(store, message="x" * 8000)
    with pytest.raises(signing.ApprovalError, match="too long"):
        ask(store, message="x" * 8001)


def test_void_all_cancels_everything_waiting(store, phone, device_id):
    req = ask(store)
    assert store.void_all() == 1
    sig = Phone.sign(phone.approval, "approve", req.raw)
    with pytest.raises(signing.ApprovalError, match="unknown"):
        store.resolve(req.id, device_id, "approve", sig, policy_revision=7, now=NOW)


def test_unknown_decision_is_refused(store, phone, device_id):
    req = ask(store)
    sig = Phone.sign(phone.approval, "always", req.raw)
    with pytest.raises(signing.ApprovalError, match="decision"):
        store.resolve(req.id, device_id, "always", sig, policy_revision=7, now=NOW)


def test_registry_survives_a_restart(tmp_path, registry, device_id):
    again = devices.DeviceRegistry(tmp_path / "devices.json")
    assert [d["id"] for d in again.list()] == [device_id]


def test_registry_refuses_keys_that_are_not_p256(tmp_path, phone):
    reg = devices.DeviceRegistry(tmp_path / "d.json")
    wrong = Phone.public(ec.generate_private_key(ec.SECP384R1()))
    with pytest.raises(ValueError, match="P-256"):
        reg.add("phone", wrong, Phone.public(phone.session))


def test_registry_refuses_one_key_for_both_jobs(tmp_path, phone):
    reg = devices.DeviceRegistry(tmp_path / "d.json")
    key = Phone.public(phone.approval)
    with pytest.raises(ValueError, match="different"):
        reg.add("phone", key, key)


def test_damaged_registry_fails_closed(tmp_path):
    path = tmp_path / "devices.json"
    path.write_text("{broken", encoding="utf-8")
    with pytest.raises(devices.RegistryDamaged):
        devices.DeviceRegistry(path).list()

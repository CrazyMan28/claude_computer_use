"""Core: tightening is instant, loosening needs the phone's signature."""

import asyncio
import json

import pytest

from claude_computer_use.security import core as coremod
from claude_computer_use.security import audit, devices, policy
from claude_computer_use.security.changes import loosenings
from fakephone import Phone


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    yield tmp_path
    policy._cache = None


@pytest.fixture
def core(home):
    return coremod.Core(devices.DeviceRegistry(home / "devices.json"), "pc-1")


@pytest.fixture
def phone(core):
    p = Phone()
    p.pair(core.registry)
    return p


def add_grok(core, phone, preset="ask"):
    op = {"op": "client_add", "name": "grok", "preset": preset, "token_sha256": "a" * 64}
    r = core.change("cli", op)
    phone.approve(core, r["id"])


# ---- what counts as loosening

def pol_with(**client):
    p = policy._merged({})
    p["clients"]["grok"] = {"enabled": True, "token_sha256": "a" * 64, "loopback_only": True,
                            "expires_at": "2027-01-01T00:00:00+00:00",
                            "tiers": {"read": "ask", "control": "deny", "dangerous": "deny"},
                            "tools": {"ui_tree": "deny"}, **client}
    return p


@pytest.mark.parametrize("change", [
    {"enabled": True, "tiers": {"read": "allow", "control": "deny", "dangerous": "deny"}},
    {"tiers": {"read": "ask", "control": "ask", "dangerous": "deny"}},
    {"tools": {}},                                  # dropping a deny exposes the tier rule
    {"tools": {"ui_tree": "deny", "browser_eval": "ask"}},
    {"loopback_only": False},
    {"expires_at": "2028-01-01T00:00:00+00:00"},
    {"expires_at": None},
    {"expires_at": "garbage"},
    {"token_sha256": "b" * 64},
    {"something_new": 1},                           # unknown settings fail closed
])
def test_client_changes_that_loosen(change):
    assert loosenings(pol_with(), pol_with(**change))


@pytest.mark.parametrize("change", [
    {},
    {"enabled": False},
    {"tiers": {"read": "deny", "control": "deny", "dangerous": "deny"}},
    {"tools": {"ui_tree": "deny", "window_list": "deny"}},
    {"expires_at": "2026-12-25T00:00:00+00:00"},
])
def test_client_changes_that_tighten(change):
    assert loosenings(pol_with(), pol_with(**change)) == []


@pytest.mark.parametrize("key,value", [
    ("allowed_networks", ["0.0.0.0/0"]), ("allowed_hosts", ["evil.example"]),
    ("allow_public_bind", True), ("approval_timeout_seconds", 9999), ("brand_new", 1),
])
def test_global_changes_that_loosen(key, value):
    new = pol_with()
    new[key] = value
    assert loosenings(pol_with(), new)


def test_new_client_and_unlock_loosen_but_lock_and_remove_do_not():
    empty, one = policy._merged({}), pol_with()
    locked = pol_with()
    locked["kill_switch"] = True
    assert loosenings(empty, one) and loosenings(locked, one)
    assert loosenings(one, empty) == [] and loosenings(one, locked) == []


# ---- the write path

def test_policy_module_refuses_a_loosening_write(home):
    with pytest.raises(policy.NeedsApproval):
        policy.update_policy(lambda p: p.__setitem__("allow_public_bind", True))
    assert not policy.load_policy().get("allow_public_bind")


def test_tightening_applies_at_once_without_a_phone(core):
    assert core.change("desktop", {"op": "lock"}) == {"status": "done"}
    assert policy.load_policy()["kill_switch"] is True


def test_loosening_without_a_paired_phone_is_refused(core):
    core.change("cli", {"op": "lock"})
    with pytest.raises(coremod.CoreError, match="[Pp]air"):
        core.change("cli", {"op": "unlock"})


def test_loosening_waits_for_a_signature_and_says_exactly_what_changes(core, phone):
    core.change("cli", {"op": "lock"})
    r = core.change("cli", {"op": "unlock"})
    assert r["status"] == "awaiting_approval"
    assert policy.load_policy()["kill_switch"] is True
    shown = json.loads(core.raw(r["id"]))
    assert shown["kind"] == "change" and shown["actor"] == "cli" and "nlock" in shown["message"]
    assert phone.approve(core, r["id"])["status"] == "approved"
    assert policy.load_policy()["kill_switch"] is False


def test_denied_loosening_changes_nothing(core, phone):
    core.change("cli", {"op": "lock"})
    r = core.change("cli", {"op": "unlock"})
    phone.deny(core, r["id"])
    assert policy.load_policy()["kill_switch"] is True
    assert core.outcome(r["id"]) == "denied"


def test_any_policy_change_voids_waiting_requests(core, phone):
    add_grok(core, phone)
    r = core.change("cli", {"op": "client_rules", "name": "grok", "tiers": {"read": "allow"}})
    core.change("desktop", {"op": "client_rules", "name": "grok", "tiers": {"dangerous": "deny"}})
    assert core.waiting() == [] and core.outcome(r["id"]) == "voided"


def test_hand_edited_policy_file_makes_waiting_approvals_stale(core, phone):
    add_grok(core, phone)
    r = core.change("cli", {"op": "client_rules", "name": "grok", "tiers": {"read": "allow"}})
    path = policy.policy_file()
    path.write_text(path.read_text().replace("max_pending_per_client: 3", "max_pending_per_client: 1"))
    policy._cache = None
    with pytest.raises(Exception, match="changed"):
        phone.approve(core, r["id"])
    assert policy.load_policy()["clients"]["grok"]["tiers"]["read"] == "ask"


@pytest.mark.parametrize("op", [
    {"op": "nope"}, {}, {"op": "client_rules", "name": "ghost"},
    {"op": "client_rules", "name": "claude-code", "tiers": {"read": "maybe"}},
    {"op": "client_rules", "name": "claude-code", "extra": 1},
    {"op": "client_add", "name": "claude-code", "token_sha256": "a" * 64},
    {"op": "client_add", "name": "x", "token_sha256": "short"},
    {"op": "client_remove", "name": "claude-code"},
])
def test_bad_operations_are_refused(core, phone, op):
    with pytest.raises(coremod.CoreError):
        core.change("cli", op)


# ---- tool calls

def test_tool_call_runs_only_after_a_signature(core, phone):
    add_grok(core, phone)

    async def go(answer):
        task = asyncio.create_task(core.authorize("grok", "window_list", {"q": "x"}))
        await asyncio.sleep(0.01)
        (req,) = core.waiting()
        body = json.loads(core.raw(req["id"]))
        assert (body["kind"], body["actor"], body["target"]) == ("tool", "grok", "window_list")
        assert '"q": "x"' in body["message"]
        answer(core, req["id"])
        return await task

    assert "approved" in asyncio.run(go(phone.approve))
    with pytest.raises(coremod.ToolDenied, match="denied"):
        asyncio.run(go(phone.deny))


def test_lock_ends_a_waiting_tool_call(core, phone):
    add_grok(core, phone)

    async def go():
        task = asyncio.create_task(core.authorize("grok", "window_list", {}))
        await asyncio.sleep(0.01)
        core.stop_everything("phone")
        await asyncio.wait_for(task, 1)

    with pytest.raises(coremod.ToolDenied):
        asyncio.run(go())
    assert policy.load_policy()["kill_switch"] is True


def test_unanswered_tool_call_is_denied_and_leaves_nothing_waiting(core, phone, monkeypatch):
    add_grok(core, phone)
    monkeypatch.setattr(core, "tool_ttl", lambda pol: 0.05)
    with pytest.raises(coremod.ToolDenied, match="no answer"):
        asyncio.run(core.authorize("grok", "window_list", {}))
    assert core.waiting() == []


def test_too_long_arguments_are_refused_not_cut(core, phone):
    add_grok(core, phone)
    with pytest.raises(coremod.ToolDenied, match="too long"):
        asyncio.run(core.authorize("grok", "type_text", {"text": "x" * 9000}))


def test_waiting_calls_are_limited_per_client(core, phone):
    add_grok(core, phone)

    async def go():
        tasks = [asyncio.create_task(core.authorize("grok", "window_list", {})) for _ in range(3)]
        await asyncio.sleep(0.01)
        with pytest.raises(coremod.ToolDenied, match="too many"):
            await core.authorize("grok", "window_list", {})
        core.stop_everything("phone")
        await asyncio.gather(*tasks, return_exceptions=True)

    asyncio.run(go())


def test_everything_is_audited(core, phone):
    add_grok(core, phone)
    core.stop_everything("phone")
    seen = {(e["tool"], e["outcome"]) for e in audit.tail()}
    assert ("change", "approved") in seen and ("stop", "done") in seen
    assert audit.verify()[0]


def test_stop_runs_every_hook_even_if_one_breaks_and_locks_regardless(core):
    ran = []
    core.on_stop(lambda: 1 / 0)
    core.on_stop(lambda: ran.append(1))
    core.stop_everything("desktop")
    assert ran == [1] and policy.load_policy()["kill_switch"] is True

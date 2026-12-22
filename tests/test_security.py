"""Policy decisions, client tokens, and the audit chain."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from policyhelp import add_client, edit


@pytest.fixture
def sec(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    from claude_computer_use.security import audit, policy

    policy._cache = None
    return policy, audit


def test_new_clients_default_to_ask_and_unknown_is_denied(sec):
    policy, _ = sec
    add_client("grok")
    assert policy.decide("grok", "desktop_screenshot")[0] == "ask"
    assert policy.decide("grok", "browser_eval")[0] == "ask"
    assert policy.decide("nobody", "desktop_screenshot")[0] == "deny"


def test_tool_rule_beats_tier_rule_and_unknown_tools_are_dangerous(sec):
    policy, _ = sec
    add_client("grok", preset="trusted")
    assert policy.decide("grok", "type_text")[0] == "allow"
    edit("client_rules", "grok", tools={"type_text": "deny"})
    assert policy.decide("grok", "type_text") == ("deny", "tool rule type_text=deny")
    assert policy.decide("grok", "some_future_tool")[0] == "ask"  # dangerous tier
    edit("client_rules", "grok", tools={"type_text": "default"})
    assert policy.decide("grok", "type_text")[0] == "allow"


def test_kill_switch_disabled_and_expired_clients_are_denied(sec):
    policy, _ = sec
    add_client("grok", preset="trusted")
    edit("lock")
    assert policy.decide("grok", "session_info") == ("deny", "kill switch is on")
    edit("unlock")
    edit("client_rules", "grok", enabled=False)
    assert policy.decide("grok", "session_info")[0] == "deny"
    edit("client_rules", "grok", enabled=True)
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    policy.update_policy(lambda p: p["clients"]["grok"].__setitem__("expires_at", past))
    assert policy.decide("grok", "session_info") == ("deny", "client token expired")


def test_bad_rules_are_rejected(sec):
    policy, _ = sec
    add_client("grok")
    with pytest.raises(ValueError):
        edit("client_rules", "grok", tiers={"read": "yes"})
    with pytest.raises(ValueError):
        add_client("claude-code")
    with pytest.raises(ValueError):
        add_client("bad name!")


def test_tokens_are_stored_only_as_hashes(sec):
    policy, _ = sec
    token = add_client("grok")
    text = policy.policy_file().read_text()
    assert token not in text and policy.hash_token(token) in text


def test_resolve_client_and_the_local_token_only_works_locally(sec):
    policy, _ = sec
    from claude_computer_use import config

    legacy = config.get_bearer_token()
    token = add_client("grok")
    assert policy.resolve_client(legacy, "127.0.0.1", {}).name == "claude-code"
    # Same token from the tailnet, or through a proxy/funnel: refused.
    assert policy.resolve_client(legacy, "100.101.1.2", {}) is None
    assert policy.resolve_client(legacy, "127.0.0.1", {"tailscale-funnel-request": "?1"}) is None
    assert policy.resolve_client(token, "100.101.1.2", {}).name == "grok"
    # Not loopback or Tailscale: refused for everyone.
    assert policy.resolve_client(token, "203.0.113.9", {}) is None
    assert policy.resolve_client("ccu_wrong", "127.0.0.1", {}) is None


def test_audit_chain_detects_tampering(sec):
    _, audit = sec
    audit.record("grok", "type_text", "denied", "x", {"text": "a" * 500, "password": "hunter2"})
    audit.record("grok", "session_info", "allowed", "y")
    lines = audit.audit_file().read_text().splitlines()
    assert audit.verify() == (True, 2)
    assert "hunter2" not in lines[0] and "500 chars" in lines[0]
    lines[0] = lines[0].replace('"denied"', '"allowed"')
    assert audit.verify(lines)[0] is False


def test_check_bind_refuses_lan_and_public_addresses(sec):
    from claude_computer_use import server

    for ok in ("127.0.0.1", "localhost", "100.101.102.103", "::1"):
        server.check_bind(ok, {})
    for bad in ("0.0.0.0", "192.168.1.20", "203.0.113.9"):
        with pytest.raises(SystemExit):
            server.check_bind(bad, {})
    server.check_bind("0.0.0.0", {"allow_public_bind": True})


def test_a_huge_or_odd_entry_does_not_look_like_tampering(sec):
    _, audit = sec
    audit.record("c", "t", "denied", "r" * 50_000, {"k" * 9000: 1, "bad\ud800": "\ud800", **{f"a{i}": "x" * 99 for i in range(500)}})
    audit.record("c", "t", "allowed")
    assert audit.verify() == (True, 2)
    assert max(len(line) for line in audit.audit_file().read_text(encoding="utf-8").splitlines()) < 8000
    json.dumps(audit.tail(), ensure_ascii=False).encode("utf-8")


def test_the_chain_continues_after_a_line_longer_than_one_read(sec):
    _, audit = sec
    audit.record("c", "t", "allowed", note="y" * 30_000)  # as an older ccu could write
    audit.record("c", "t", "allowed")
    assert audit.verify() == (True, 2)

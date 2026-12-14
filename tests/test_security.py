"""Policy decisions, client tokens, the audit chain and the phone approval API."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient


@pytest.fixture
def sec(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    from claude_computer_use.security import approvals, audit, policy

    policy._cache = None
    return policy, audit, approvals


def test_new_clients_default_to_ask_and_unknown_is_denied(sec):
    policy, _, _ = sec
    policy.add_client("grok")
    assert policy.decide("grok", "desktop_screenshot")[0] == "ask"
    assert policy.decide("grok", "browser_eval")[0] == "ask"
    assert policy.decide("nobody", "desktop_screenshot")[0] == "deny"


def test_tool_rule_beats_tier_rule_and_unknown_tools_are_dangerous(sec):
    policy, _, _ = sec
    policy.add_client("grok", preset="trusted")
    assert policy.decide("grok", "type_text")[0] == "allow"
    policy.set_rules("grok", tools={"type_text": "deny"})
    assert policy.decide("grok", "type_text") == ("deny", "tool rule type_text=deny")
    assert policy.decide("grok", "some_future_tool")[0] == "ask"  # dangerous tier
    policy.set_rules("grok", tools={"type_text": "default"})
    assert policy.decide("grok", "type_text")[0] == "allow"


def test_kill_switch_disabled_and_expired_clients_are_denied(sec):
    policy, _, _ = sec
    policy.add_client("grok", preset="trusted")
    policy.set_kill_switch(True)
    assert policy.decide("grok", "session_info") == ("deny", "kill switch is on")
    policy.set_kill_switch(False)
    policy.set_rules("grok", enabled=False)
    assert policy.decide("grok", "session_info")[0] == "deny"
    policy.set_rules("grok", enabled=True)
    past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    policy.update_policy(lambda p: p["clients"]["grok"].__setitem__("expires_at", past))
    assert policy.decide("grok", "session_info") == ("deny", "client token expired")


def test_bad_rules_are_rejected(sec):
    policy, _, _ = sec
    policy.add_client("grok")
    with pytest.raises(ValueError):
        policy.set_rules("grok", tiers={"read": "yes"})
    with pytest.raises(ValueError):
        policy.add_client("claude-code")
    with pytest.raises(ValueError):
        policy.add_client("bad name!")


def test_tokens_are_stored_only_as_hashes(sec):
    policy, _, _ = sec
    token = policy.add_client("grok")
    text = policy.policy_file().read_text()
    assert token not in text and policy.hash_token(token) in text


def test_resolve_client_and_the_local_token_only_works_locally(sec):
    policy, _, _ = sec
    from claude_computer_use import config

    legacy = config.get_bearer_token()
    token = policy.add_client("grok")
    assert policy.resolve_client(legacy, "127.0.0.1", {}).name == "claude-code"
    # Same token from the tailnet, or through a proxy/funnel: refused.
    assert policy.resolve_client(legacy, "100.101.1.2", {}) is None
    assert policy.resolve_client(legacy, "127.0.0.1", {"tailscale-funnel-request": "?1"}) is None
    assert policy.resolve_client(token, "100.101.1.2", {}).name == "grok"
    # Not loopback or Tailscale: refused for everyone.
    assert policy.resolve_client(token, "203.0.113.9", {}) is None
    assert policy.resolve_client("ccu_wrong", "127.0.0.1", {}) is None


def test_audit_chain_detects_tampering(sec):
    _, audit, _ = sec
    audit.record("grok", "type_text", "denied", "x", {"text": "a" * 500, "password": "hunter2"})
    audit.record("grok", "session_info", "allowed", "y")
    lines = audit.audit_file().read_text().splitlines()
    assert audit.verify() == (True, 2)
    assert "hunter2" not in lines[0] and "500 chars" in lines[0]
    lines[0] = lines[0].replace('"denied"', '"allowed"')
    assert audit.verify(lines)[0] is False


def test_hub_approve_remember_and_timeout(sec):
    policy, _, approvals = sec
    policy.add_client("grok")
    pol = policy.load_policy()

    async def run():
        hub = approvals.ApprovalHub()
        task = asyncio.create_task(hub.ask("grok", "type_text", {"text": "hi"}, pol))
        await asyncio.sleep(0.05)
        [p] = hub.pending()
        assert p["tool"] == "type_text" and '"hi"' in p["args"]
        assert hub.decide(p["id"], approve=True, remember=True)
        assert await task == (True, "approved on phone")

        pol2 = dict(pol, approval_timeout_seconds=5)
        t2 = asyncio.create_task(hub.ask("grok", "browser_eval", {}, pol2))
        await asyncio.sleep(0.05)
        assert hub.deny_all() == 1
        return await t2

    assert asyncio.run(run()) == (False, "denied on phone")
    assert policy.decide("grok", "type_text")[0] == "allow"  # remembered


def test_hub_limits_waiting_requests_per_client(sec):
    policy, _, approvals = sec
    pol = dict(policy.load_policy(), max_pending_per_client=1)

    async def run():
        hub = approvals.ApprovalHub()
        t1 = asyncio.create_task(hub.ask("grok", "a", {}, pol))
        await asyncio.sleep(0.05)
        second = await hub.ask("grok", "b", {}, pol)
        hub.deny_all()
        await t1
        return second

    assert asyncio.run(run()) == (False, "too many requests waiting for approval")


def test_check_bind_refuses_lan_and_public_addresses(sec):
    from claude_computer_use import server

    for ok in ("127.0.0.1", "localhost", "100.101.102.103", "::1"):
        server.check_bind(ok, {})
    for bad in ("0.0.0.0", "192.168.1.20", "203.0.113.9"):
        with pytest.raises(SystemExit):
            server.check_bind(bad, {})
    server.check_bind("0.0.0.0", {"allow_public_bind": True})


def test_approval_api_needs_the_approver_token(sec):
    policy, _, _ = sec
    from claude_computer_use.security import approval_app

    approval_app._FAILS.clear()
    app = approval_app.build_app(lambda: ["type_text", "desktop_screenshot"])
    c = TestClient(app)
    assert c.get("/approve").status_code == 200  # the page itself is static
    assert "default-src 'self'" in c.get("/approve").headers["content-security-policy"]
    assert c.get("/api/state").status_code == 401
    token = policy.new_approver_token()
    h = {"Authorization": f"Bearer {token}"}
    # An agent's token is not an approver token.
    agent = policy.add_client("grok")
    assert c.get("/api/state", headers={"Authorization": f"Bearer {agent}"}).status_code == 401

    s = c.get("/api/state", headers=h).json()
    assert s["tools"] == {"desktop_screenshot": "read", "type_text": "control"}
    assert s["clients"]["grok"]["tiers"]["control"] == "ask"

    r = c.post("/api/client/grok", headers=h, json={"tools": {"type_text": "deny"}, "tiers": {"read": "allow"}})
    assert r.status_code == 200
    assert policy.decide("grok", "type_text")[0] == "deny"
    assert policy.decide("grok", "desktop_screenshot")[0] == "allow"
    assert c.post("/api/client/grok", headers=h, json={"tiers": {"read": "sure"}}).status_code == 400
    assert c.post("/api/client/nobody", headers=h, json={}).status_code == 404

    assert c.post("/api/kill", headers=h, json={"on": True}).json() == {"kill_switch": True}
    assert policy.decide("grok", "desktop_screenshot")[0] == "deny"
    c.post("/api/kill", headers=h, json={"on": False})


def test_approval_api_locks_out_after_repeated_bad_tokens(sec):
    from claude_computer_use.security import approval_app

    approval_app._FAILS.clear()
    c = TestClient(approval_app.build_app(lambda: []))
    for _ in range(5):
        assert c.get("/api/state", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert c.get("/api/state", headers={"Authorization": "Bearer nope"}).status_code == 429
    approval_app._FAILS.clear()

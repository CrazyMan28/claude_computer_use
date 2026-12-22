"""Letting Codex and Forge use ccu with one click and one approval."""

import tomllib

import pytest
from starlette.testclient import TestClient

from claude_computer_use import config as cfg
from claude_computer_use.hub import connect
from claude_computer_use.security import core as coremod
from claude_computer_use.security import device_api, policy
from fakephone import Phone

MINE = '''# my notes
model = "x"  # keep

[mcp_servers.other]
command = "a"

[profiles.work]
model = "y"
'''


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))  # never the real one
    policy._cache = None
    from claude_computer_use import server

    c = TestClient(server.app, base_url="http://127.0.0.1:8830",
                   headers={"Authorization": f"Bearer {cfg.role_token('desktop')}"})
    c.core, c.phone, c.file = coremod.get_core(), Phone(), tmp_path / "codex" / "config.toml"
    c.phone.pair(c.core.registry)
    c.file.parent.mkdir()
    c.file.write_bytes(MINE.encode())
    yield c
    policy._cache = None


def item(desk, name):
    return next(i for i in desk.get("/v1/state").json()["connect"] if i["name"] == name)


def ask(desk, name="codex", **more):
    return desk.post("/v1/connect", json={"name": name, **more})


def test_codex_is_connected_only_after_the_phone(desk):
    assert item(desk, "codex") == {"name": "codex", "label": "Codex", "found": True, "connected": False, "pending": False}
    r = ask(desk).json()
    assert set(r) == {"status", "id"} and r["status"] == "awaiting_approval"
    assert item(desk, "codex")["pending"] is True and desk.file.read_bytes() == MINE.encode()
    desk.phone.approve(desk.core, r["id"])
    assert item(desk, "codex") == {"name": "codex", "label": "Codex", "found": True, "connected": True, "pending": False}
    now, before = tomllib.loads(desk.file.read_text()), tomllib.loads(MINE)
    entry = now["mcp_servers"].pop("ccu")
    before["mcp_servers"].pop("ccu", None)
    assert now == before and desk.file.read_text().startswith(MINE.rstrip())
    assert entry["url"] == f"http://127.0.0.1:{cfg.load_config()['port']}/mcp"
    token = entry["http_headers"]["Authorization"].removeprefix("Bearer ")
    who = policy.resolve_client(token, "127.0.0.1", {})
    assert who.name == "codex" and policy.resolve_client(token, "100.64.0.9", {}) is None
    c = policy.load_policy()["clients"]["codex"]
    assert set(c["tiers"].values()) == {"deny"} and c["expires_at"] is None and c["loopback_only"]


def test_no_approval_changes_nothing(desk):
    desk.phone.deny(desk.core, ask(desk).json()["id"])
    assert desk.file.read_bytes() == MINE.encode() and not item(desk, "codex")["pending"]
    assert "codex" not in policy.load_policy()["clients"]


def test_disconnecting_is_instant_and_leaves_the_file_as_it_was(desk):
    desk.phone.approve(desk.core, ask(desk).json()["id"])
    assert ask(desk, on=False).json() == {"status": "done"}
    assert tomllib.loads(desk.file.read_text()) == tomllib.loads(MINE) and "# my notes" in desk.file.read_text()
    assert "codex" not in policy.load_policy()["clients"] and not item(desk, "codex")["connected"]
    assert ask(desk, on=False).json() == {"status": "done"}


def test_asking_again_replaces_the_first_request_and_the_old_token(desk):
    a, b = ask(desk).json()["id"], ask(desk).json()["id"]
    assert [w["id"] for w in desk.core.waiting()] == [b] and desk.core.outcome(a) == "voided"
    desk.phone.approve(desk.core, b)
    desk.phone.approve(desk.core, ask(desk).json()["id"])
    assert desk.file.read_text().count("[mcp_servers.ccu]") == 1 and item(desk, "codex")["connected"]
    ask(desk)
    ask(desk, on=False)
    assert desk.core.waiting() == []


@pytest.mark.parametrize("text", ["not toml [", 'mcp_servers = { ccu = { url = "x" } }\n',
                                  'x = """\n[mcp_servers.ccu]\n"""\n'])
def test_a_file_that_cannot_be_edited_safely_is_left_alone(desk, text):
    desk.file.write_text(text)
    r = ask(desk)
    assert r.status_code == 400 and "config.toml" in r.json()["error"]
    assert desk.file.read_text() == text and desk.core.waiting() == []


def test_a_file_that_broke_while_waiting_refuses_the_approval(desk):
    rid = ask(desk).json()["id"]
    desk.file.write_text("not toml [")
    with pytest.raises(coremod.CoreError, match="config.toml"):
        desk.phone.approve(desk.core, rid)
    assert "codex" not in policy.load_policy()["clients"] and desk.file.read_text() == "not toml ["


@pytest.mark.parametrize("before", [
    "", MINE, MINE.replace("\n", "\r\n"),
    MINE + '\n[mcp_servers."ccu"]\nurl = "old"\n# mine\n\n[mcp_servers.ccu.env]\nA = "1"\n\n[z]\nq = 1\n'])
def test_only_our_entry_ever_changes(before):
    entry = {"url": "http://127.0.0.1:1/mcp", "http_headers": {"Authorization": "Bearer t"}}
    after = connect.edited(before, entry)
    a, b = tomllib.loads(after), tomllib.loads(before)
    assert a["mcp_servers"].pop("ccu") == entry
    b.get("mcp_servers", {}).pop("ccu", None)
    assert {k: v for k, v in a.items() if v} == {k: v for k, v in b.items() if v}
    assert "\r\n" not in before or "\n" not in after.replace("\r\n", "")
    assert "ccu" not in tomllib.loads(connect.edited(after, None)).get("mcp_servers", {})
    assert "# mine" in after or "# mine" not in before


def test_forge_gets_an_address_and_a_token_once(desk):
    r = ask(desk, "forge").json()
    assert r["status"] == "awaiting_approval" and r["url"].endswith("/mcp")
    assert policy.resolve_client(r["token"], "127.0.0.1", {}) is None
    assert r["token"] not in desk.get("/v1/state").text
    desk.phone.approve(desk.core, r["id"])
    assert policy.resolve_client(r["token"], "127.0.0.1", {}).name == "forge"
    assert item(desk, "forge")["connected"] and r["token"] not in desk.get("/v1/state").text


def test_only_these_two_and_only_from_the_desktop(desk):
    for body in ({"name": "grok"}, {}, {"name": ["codex"]}, {"name": "codex", "on": "no"}):
        assert desk.post("/v1/connect", json=body).status_code == 400, body
    phone = device_api.build_app(desk.core).openapi()["paths"]
    assert "/v1/state" in phone and "/v1/connect" not in phone


def test_connecting_starts_from_nothing_allowed_and_the_phone_says_what_happens(desk):
    from policyhelp import add_client, edit

    add_client("codex", preset="trusted")
    edit("client_rules", "codex", tools={"app_launch": "allow"})
    rid = ask(desk).json()["id"]
    import json
    said = json.loads(desk.core.raw(rid))["message"]
    assert "config.toml" in said and "no desktop or browser tool" in said
    desk.phone.approve(desk.core, rid)
    c = policy.load_policy()["clients"]["codex"]
    assert set(c["tiers"].values()) == {"deny"} and not c["tools"]

"""The Chrome extension, Claude Code and the desktop app each have their own token."""

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    from claude_computer_use import config
    from claude_computer_use.security import policy

    policy._cache = None
    return config


@pytest.fixture
def web(cfg):
    from claude_computer_use import server

    # No lifespan: the MCP session manager can only start once per process.
    return TestClient(server.app, base_url="http://127.0.0.1:8830")


def closed_with(web, url, headers=None):
    # Never wait for a message: an accepted socket would block forever.
    try:
        with web.websocket_connect(url, headers={"host": "127.0.0.1:8830", **(headers or {})}):
            return "accepted"
    except WebSocketDisconnect as e:
        return e.code


def test_every_role_gets_a_different_token(cfg):
    tokens = {cfg.role_token(r) for r in ("claude", "extension", "desktop")}
    assert len(tokens) == 3 and all(len(t) >= 32 for t in tokens)
    assert cfg.role_token("claude") == cfg.get_bearer_token()


def test_existing_config_gains_the_new_tokens_and_keeps_claudes(cfg):
    cfg.config_dir().mkdir(parents=True)
    cfg.config_file().write_text("bearer_token: keep-me\nport: 8830\n", encoding="utf-8")
    extension = cfg.role_token("extension")
    assert cfg.get_bearer_token() == "keep-me"
    assert extension != "keep-me" and cfg.role_token("extension") == extension


def test_unknown_role_is_an_error(cfg):
    with pytest.raises(ValueError):
        cfg.role_token("grok")


def test_native_host_hands_out_only_the_extension_token(cfg):
    from claude_computer_use import native_host

    reply = native_host.handle({"op": "pair"})
    assert reply["token"] == cfg.role_token("extension")
    assert cfg.get_bearer_token() not in str(reply)


def test_extension_socket_accepts_its_own_token(web, cfg):
    assert closed_with(web, f"/ws/extension?token={cfg.role_token('extension')}") == "accepted"


def test_extension_socket_refuses_claudes_token(web, cfg):
    assert closed_with(web, f"/ws/extension?token={cfg.get_bearer_token()}") == 4401


def test_extension_socket_refuses_anything_that_came_through_a_proxy(web, cfg):
    url = f"/ws/extension?token={cfg.role_token('extension')}"
    assert closed_with(web, url, {"x-forwarded-for": "203.0.113.9"}) == 4401


def test_extension_socket_refuses_a_foreign_host_name(web, cfg):
    url = f"/ws/extension?token={cfg.role_token('extension')}"
    assert closed_with(web, url, {"host": "evil.example"}) == 4401


def test_extension_token_cannot_call_tools(cfg):
    from claude_computer_use.security import policy

    assert policy.resolve_client(cfg.role_token("extension"), "127.0.0.1", {}) is None


def test_foreign_host_name_is_refused_on_every_http_route(web, cfg):
    assert web.get("/health").status_code == 200
    assert web.get("/health", headers={"host": "evil.example"}).status_code == 421


def test_rotating_changes_every_role(cfg):
    before = {r: cfg.role_token(r) for r in ("claude", "extension", "desktop")}
    cfg.rotate_token()
    assert all(cfg.role_token(r) != t for r, t in before.items())


def test_core_never_picks_a_port_the_hub_needs():
    from claude_computer_use import cli

    assert {8831, 8832, 8833, 8834} <= set(cli.RESERVED_PORTS)

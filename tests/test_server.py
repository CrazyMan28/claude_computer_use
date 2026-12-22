"""The ccu server end to end over HTTP (in-process): health, bearer auth, and
the MCP tools/list a client like Claude Code sees."""

from __future__ import annotations

import json
import sys

import pytest
from starlette.testclient import TestClient

import signed

from claude_computer_use import config
from policyhelp import add_client, edit

DESKTOP_TOOLS = {
    "session_info", "desktop_screenshot", "mouse_move", "mouse_click", "mouse_drag",
    "scroll", "key_press", "type_text", "clipboard_get", "clipboard_set",
    "window_list", "window_activate", "window_close", "window_set",
    "app_list", "app_launch", "desktop_calibrate",
    "workspace_list", "workspace_switch", "workspace_create", "workspace_rename",
}
BROWSER_TOOLS = {
    "browser_status", "browser_tabs", "browser_tab_new", "browser_tab_activate",
    "browser_tab_close", "browser_navigate", "browser_snapshot", "browser_click",
    "browser_type", "browser_select", "browser_scroll", "browser_screenshot",
    "browser_eval", "browser_console", "browser_cdp",
    "browser_visual_inspect", "browser_click_xy", "browser_move_xy", "browser_drag_xy",
    "browser_scroll_xy", "browser_mouse_down", "browser_mouse_up",
    "browser_mouse_down_xy", "browser_mouse_move_xy", "browser_mouse_up_xy",
    "browser_key_press", "browser_type_trusted", "browser_input_release",
}
WINDOWS_TOOLS = {
    "mouse_drag_smooth", "mouse_click_ex", "mouse_down", "mouse_up", "key_down", "key_up",
    "input_release_all", "mouse_hover", "mouse_position", "scroll_smooth", "type_text_paced",
    "wait_for_screen_change", "wait_for_screen_idle", "clipboard_set_table",
    "clipboard_get_table", "clipboard_formats", "sheet_paste_table", "sheet_read_selection",
    "sheet_goto", "sheet_read_range", "sheet_set_cell", "sheet_active_cell", "sheet_shortcut",
    "screen_ocr", "screen_find_text", "click_text", "window_screenshot",
    "ui_tree", "ui_find", "ui_focused", "ui_element_at", "ui_click", "ui_set_value",
    "office_status", "excel_read_range", "word_read", "ppt_add_slide", "desktop_reset",
}

MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    # One client per module: the MCP session manager can only start once.
    tmp = tmp_path_factory.mktemp("ccu")
    mp = pytest.MonkeyPatch()
    mp.setenv("CCU_HOME", str(tmp / "home"))
    mp.setenv("CCU_DATA_DIR", str(tmp / "data"))
    from claude_computer_use import server

    with TestClient(server.app, base_url="http://127.0.0.1:8830") as c:
        yield c
    mp.undo()


def _token():
    return config.get_bearer_token()


def _rpc(client, method, params=None, rid=1, session=None, token=None):
    headers = dict(MCP_HEADERS, Authorization=f"Bearer {token or _token()}")
    if session:
        headers["mcp-session-id"] = session
    body = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if rid is not None:
        body["id"] = rid
    r = client.post("/mcp", headers=headers, content=json.dumps(body))
    return r


def _payload(r):
    if r.headers.get("content-type", "").startswith("text/event-stream"):
        for line in r.text.splitlines():
            if line.startswith("data:"):
                return json.loads(line[5:])
    return r.json()


def _list_tools(client) -> set[str]:
    r = _rpc(client, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"}})
    assert r.status_code == 200, r.text
    sid = r.headers["mcp-session-id"]
    _rpc(client, "notifications/initialized", rid=None, session=sid)
    r = _rpc(client, "tools/list", rid=2, session=sid)
    assert r.status_code == 200, r.text
    return {t["name"] for t in _payload(r)["result"]["tools"]}


def test_health_is_open_and_identifies_ccu(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["service"] == "ccu" and body["extension_connected"] is False


def test_mcp_requires_the_bearer_token(client):
    r = client.post("/mcp", headers=MCP_HEADERS, content="{}")
    assert r.status_code == 401
    r = _rpc(client, "initialize", token="wrong-token")
    assert r.status_code == 401


def test_extension_websocket_rejects_a_bad_token(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws/extension?token=nope") as ws:
            ws.receive_text()
    assert e.value.code == 4401


def test_tools_list_has_every_desktop_and_browser_tool(client):
    names = _list_tools(client)
    assert DESKTOP_TOOLS <= names, DESKTOP_TOOLS - names
    assert BROWSER_TOOLS <= names, BROWSER_TOOLS - names
    assert "ask_user" not in names
    if sys.platform == "win32":
        assert WINDOWS_TOOLS <= names, WINDOWS_TOOLS - names
    else:
        assert "desktop_reset" not in names


def test_windows_tool_set_is_complete():
    """Every Windows tool registers (checked on Linux with Win32 mocked)."""
    import asyncio

    from mcp.server.fastmcp import FastMCP

    from claude_computer_use import tools_desktop
    from claude_computer_use.win import tools_windows

    m = FastMCP("t")
    tools_desktop.register(m)
    tools_windows.register(m)
    names = {t.name for t in asyncio.run(m.list_tools())}
    assert WINDOWS_TOOLS <= names, WINDOWS_TOOLS - names


# ------------------------------------------------------------ policy gate

def _session(client, token):
    r = _rpc(client, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "agent", "version": "0"}}, token=token)
    assert r.status_code == 200, r.text
    sid = r.headers["mcp-session-id"]
    _rpc(client, "notifications/initialized", rid=None, session=sid, token=token)
    return sid


def _call(client, token, sid, tool, args=None):
    r = _rpc(client, "tools/call", {"name": tool, "arguments": args or {}}, rid=9, session=sid, token=token)
    assert r.status_code == 200, r.text
    return _payload(r)["result"]


def test_query_string_token_is_no_longer_accepted_on_http(client):
    r = client.post(f"/mcp?token={_token()}", headers=MCP_HEADERS, content="{}")
    assert r.status_code == 401


@pytest.mark.parametrize("path", ["/v1/state", "/hub/v1/config", "/mcp", "/health", "/runner/v1/poll"])
@pytest.mark.parametrize("host", ["127.0.0.1:/health?", "localhost:1/health#", "127.0.0.1:99999999", "127.0.0.1:"])
def test_a_host_header_is_a_name_and_a_number(client, path, host):
    assert client.get(path, headers={"Host": host}).status_code == 421


def test_a_run_cannot_fill_up_the_sessions_of_everyone_else(client, monkeypatch):
    from claude_computer_use import server
    from claude_computer_use.hub import service

    monkeypatch.setattr(service.get_broker().talk, "run_of", lambda key: object() if key == "ccur_x" else None)
    open_ = server.mcp.session_manager._server_instances
    before, key = len(open_), dict(MCP_HEADERS, Authorization="Bearer ccur_x")
    hello = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}}
    for _ in range(5):
        r = _rpc(client, "initialize", hello, token="ccur_x")
        assert r.status_code == 200 and "mcp-session-id" not in r.headers
    r = _rpc(client, "tools/list", token="ccur_x")
    assert {t["name"] for t in _payload(r)["result"]["tools"]} == {"message_peers", "message_send"}
    assert len(open_) == before
    assert client.get("/mcp", headers=key).status_code == 405  # a stream that would stay open


@pytest.mark.parametrize("path,role", [("/hub/v1/config", "hub"), ("/runner/v1/poll", "runner"), ("/v1/state", "desktop")])
def test_a_web_page_is_refused_even_with_the_right_token(client, path, role):
    for origin, status in (({}, 200), ({"Origin": "https://evil.example"}, 403)):
        if role == "desktop":
            r = client.get(path, headers={"Authorization": f"Bearer {config.role_token(role)}", **origin})
        else:
            r = signed.call(client, role, *(("POST", path, {}) if "poll" in path else ("GET", path)), headers=origin)
        assert r.status_code == status


def test_only_the_ccu_extension_may_open_its_websocket(client):
    from starlette.websockets import WebSocketDisconnect

    from claude_computer_use.native_host import ALLOWED_ORIGINS

    url = f"ws://127.0.0.1:8830/ws/extension?token={config.role_token('extension')}"
    for origin in ("https://evil.example", "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(url, headers={"Origin": origin}) as ws:
                ws.receive_text()
    with client.websocket_connect(url, headers={"Origin": ALLOWED_ORIGINS[0].rstrip("/")}):
        pass


def test_foreign_host_header_is_refused(client):
    """DNS-rebinding protection: a page on evil.example can't reach /mcp."""
    headers = dict(MCP_HEADERS, Authorization=f"Bearer {_token()}", Host="evil.example")
    r = client.post("/mcp", headers=headers, content=json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))
    assert r.status_code in (403, 421)


def test_new_client_with_deny_preset_sees_no_tools_and_cannot_call(client):
    token = add_client("grok-deny", preset="deny")
    sid = _session(client, token)
    r = _rpc(client, "tools/list", rid=2, session=sid, token=token)
    assert _payload(r)["result"]["tools"] == []
    res = _call(client, token, sid, "browser_status")
    assert res["isError"] is True
    assert "not allowed" in res["content"][0]["text"]


def test_per_tool_allow_runs_and_everything_else_stays_denied(client):
    from claude_computer_use.security import audit

    token = add_client("grok-one", preset="deny")
    edit("client_rules", "grok-one", tools={"browser_status": "allow"})
    sid = _session(client, token)
    r = _rpc(client, "tools/list", rid=2, session=sid, token=token)
    assert {t["name"] for t in _payload(r)["result"]["tools"]} == {"browser_status"}
    assert _call(client, token, sid, "browser_status").get("isError") is not True
    assert _call(client, token, sid, "type_text", {"text": "rm -rf"})["isError"] is True
    outcomes = [(e["client"], e["tool"], e["outcome"]) for e in audit.tail(5)]
    assert ("grok-one", "browser_status", "allowed") in outcomes
    assert ("grok-one", "type_text", "denied") in outcomes


def test_ask_rule_waits_for_approval_and_a_no_is_a_deny(client, monkeypatch):
    from claude_computer_use.security import core

    token = add_client("grok-ask", preset="ask")
    seen = []

    async def fake_ask(c, tool, args, pol, **_):
        seen.append((c, tool))
        return "denied on phone"

    monkeypatch.setattr(core.get_core(), "ask", fake_ask)
    sid = _session(client, token)
    res = _call(client, token, sid, "browser_status")
    assert res["isError"] is True and "not approved" in res["content"][0]["text"]
    assert seen == [("grok-ask", "browser_status")]


def test_kill_switch_denies_even_the_local_client(client):
    sid = _session(client, _token())
    edit("lock")
    try:
        res = _call(client, _token(), sid, "browser_status")
        assert res["isError"] is True and "kill switch" in res["content"][0]["text"]
    finally:
        edit("unlock")
    assert _call(client, _token(), sid, "browser_status").get("isError") is not True


def test_every_tool_has_an_explicit_tier():
    """A tool missing from tiers.py would silently land in 'dangerous'; make
    adding one a conscious choice."""
    import asyncio

    from mcp.server.fastmcp import FastMCP

    from claude_computer_use import tools_browser, tools_desktop
    from claude_computer_use.security import tiers
    from claude_computer_use.win import tools_windows

    m = FastMCP("t")
    tools_desktop.register(m)
    tools_browser.register(m)
    tools_windows.register(m)
    names = {t.name for t in asyncio.run(m.list_tools())}
    known = tiers.READ_TOOLS | tiers.CONTROL_TOOLS | tiers.DANGEROUS_TOOLS
    assert names <= known, sorted(names - known)


# ---- slow tools must not hold anything else up

def test_a_slow_desktop_tool_does_not_block_the_server():
    import asyncio
    import threading
    import time

    from mcp.server.fastmcp import FastMCP

    from claude_computer_use import worker

    m, go, where = FastMCP("t"), threading.Event(), []

    @m.tool()
    def slow(x: int) -> str:
        where.append(threading.current_thread().name)
        go.wait(5)
        return f"did {x}"

    worker.offload(m)

    async def main():
        t = asyncio.create_task(m.call_tool("slow", {"x": 1}))
        start = time.monotonic()
        await asyncio.sleep(0.05)
        waited = time.monotonic() - start
        go.set()
        return waited, await t

    waited, got = asyncio.run(main())
    assert waited < 1 and "did 1" in str(got) and where == ["ccu-desktop_0"]


def test_every_desktop_tool_is_off_the_main_thread():
    from claude_computer_use import server

    left = [t.name for t in server.mcp._tool_manager.list_tools() if not t.is_async and t.name not in server.hub.ALL]
    assert left == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows input")
def test_typing_and_waiting_end_when_ccu_is_locked(monkeypatch):
    import asyncio

    from claude_computer_use import worker
    from claude_computer_use.security import policy
    from claude_computer_use.win import backend_windows, tools_windows

    monkeypatch.setattr(policy, "locked", lambda: False)
    asyncio.run(worker.run(lambda: backend_windows.GUARD.get()("key")))
    monkeypatch.setattr(policy, "locked", lambda: True)
    with pytest.raises(worker.Stopped):
        asyncio.run(worker.run(lambda: backend_windows.GUARD.get()("key")))
    for wait, args in ((tools_windows.wait_change, (60, 0.01, None, "active")),
                       (tools_windows.wait_idle, (50, 60, 0.01, None, "active"))):
        with pytest.raises(worker.Stopped):
            wait(*args, thumb=lambda r, w: b"same")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows input")
def test_a_callers_own_guard_stays_in_force_on_the_desktop_thread():
    import asyncio

    from claude_computer_use import worker
    from claude_computer_use.win import backend_windows

    def mine(kind):
        raise worker.Stopped(kind)

    async def go():
        backend_windows.GUARD.set(mine)
        return await worker.run(backend_windows.GUARD.get)

    assert asyncio.run(go()) is mine
    assert asyncio.run(worker.run(backend_windows.GUARD.get)) is worker.check_stopped


def test_emergency_stop_lets_go_of_the_mouse_and_keys(monkeypatch, tmp_path):
    from claude_computer_use.hub import service
    from claude_computer_use.security import core as coremod
    from claude_computer_use.security import policy

    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache, let_go = None, []
    monkeypatch.setattr(service, "release_input", lambda: let_go.append(1))
    service.get_broker()
    coremod.get_core().stop_everything("phone")
    assert let_go == [1]
    policy._cache = None


@pytest.mark.parametrize("asked", [False, True])
@pytest.mark.parametrize("what", ["nothing", "stop", "deny", "ask"])
def test_a_call_that_waited_its_turn_is_checked_again(monkeypatch, tmp_path, what, asked):
    """The desktop thread does one thing at a time, so a call can still be in the queue when it is no longer allowed."""
    import asyncio
    import threading

    from claude_computer_use import server, worker
    from claude_computer_use.security import core as coremod
    from claude_computer_use.security import policy

    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    m, busy, go, did = server.SecureFastMCP("t"), threading.Event(), threading.Event(), []
    monkeypatch.setattr(m, "_client_name", lambda: "claude-code")

    async def approved(*_):
        return "approved on phone"

    @m.tool()
    def slow() -> str:
        busy.set()
        go.wait(5)
        return "ok"

    @m.tool()
    def writes() -> str:
        did.append(1)
        return "ok"

    worker.offload(m)

    async def main():
        first = asyncio.create_task(m.call_tool("slow", {}))
        while not busy.is_set():
            await asyncio.sleep(0.01)
        if asked:
            edit("client_rules", "claude-code", tools={"writes": "ask"})
            monkeypatch.setattr(coremod.get_core(), "authorize", approved)
        second = asyncio.create_task(m.call_tool("writes", {}))
        await asyncio.sleep(0.1)
        if what == "stop":
            coremod.get_core().stop_everything("phone")
        elif what != "nothing":
            edit("client_rules", "claude-code", tools={"writes": what})
        go.set()
        await first
        return (await asyncio.gather(second, return_exceptions=True))[0]

    got = asyncio.run(main())
    fine = what == "nothing" or (what == "ask" and asked)
    assert bool(did) is fine and isinstance(got, Exception) is not fine
    policy._cache = None

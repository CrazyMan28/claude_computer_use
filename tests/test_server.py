"""The ccu server end to end over HTTP (in-process): health, bearer auth, and
the MCP tools/list a client like Claude Code sees."""

from __future__ import annotations

import json
import sys

import pytest
from starlette.testclient import TestClient

from claude_computer_use import config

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


def test_foreign_host_header_is_refused(client):
    """DNS-rebinding protection: a page on evil.example can't reach /mcp."""
    headers = dict(MCP_HEADERS, Authorization=f"Bearer {_token()}", Host="evil.example")
    r = client.post("/mcp", headers=headers, content=json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}))
    assert r.status_code in (403, 421)


def test_new_client_with_deny_preset_sees_no_tools_and_cannot_call(client):
    from claude_computer_use.security import policy

    token = policy.add_client("grok-deny", preset="deny")
    sid = _session(client, token)
    r = _rpc(client, "tools/list", rid=2, session=sid, token=token)
    assert _payload(r)["result"]["tools"] == []
    res = _call(client, token, sid, "browser_status")
    assert res["isError"] is True
    assert "not allowed" in res["content"][0]["text"]


def test_per_tool_allow_runs_and_everything_else_stays_denied(client):
    from claude_computer_use.security import audit, policy

    token = policy.add_client("grok-one", preset="deny")
    policy.set_rules("grok-one", tools={"browser_status": "allow"})
    sid = _session(client, token)
    r = _rpc(client, "tools/list", rid=2, session=sid, token=token)
    assert {t["name"] for t in _payload(r)["result"]["tools"]} == {"browser_status"}
    assert _call(client, token, sid, "browser_status").get("isError") is not True
    assert _call(client, token, sid, "type_text", {"text": "rm -rf"})["isError"] is True
    outcomes = [(e["client"], e["tool"], e["outcome"]) for e in audit.tail(5)]
    assert ("grok-one", "browser_status", "allowed") in outcomes
    assert ("grok-one", "type_text", "denied") in outcomes


def test_ask_rule_waits_for_approval_and_a_no_is_a_deny(client, monkeypatch):
    from claude_computer_use.security import approvals, policy

    token = policy.add_client("grok-ask", preset="ask")
    seen = []

    async def fake_ask(c, tool, args, pol):
        seen.append((c, tool))
        return False, "denied on phone"

    monkeypatch.setattr(approvals.hub, "ask", fake_ask)
    sid = _session(client, token)
    res = _call(client, token, sid, "browser_status")
    assert res["isError"] is True and "not approved" in res["content"][0]["text"]
    assert seen == [("grok-ask", "browser_status")]


def test_kill_switch_denies_even_the_local_client(client):
    from claude_computer_use.security import policy

    sid = _session(client, _token())
    policy.set_kill_switch(True)
    try:
        res = _call(client, _token(), sid, "browser_status")
        assert res["isError"] is True and "kill switch" in res["content"][0]["text"]
    finally:
        policy.set_kill_switch(False)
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

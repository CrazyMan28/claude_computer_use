"""Cursor: its connection to ccu, its hooks, and what the hook program answers it.

How Cursor calls a hook and what it takes as an answer was read in the app itself (3.35).
"""

import json
import re
import sys

import pytest
from starlette.testclient import TestClient

import signed
from claude_computer_use import config as cfg
from claude_computer_use import hook as program
from claude_computer_use.hub import hooks, service
from claude_computer_use.security import core as coremod
from claude_computer_use.security import policy
from fakephone import Phone
from policyhelp import edit

SERVERS = {"mcpServers": {"other": {"url": "https://example.com/mcp", "headers": {"Authorization": "Bearer theirs"}}}, "z": "é"}
HOOKS = {"version": 1, "hooks": {"beforeMCPExecution": [{"command": "node guard.js", "timeout": 5}], "stop": [{"command": "beep.exe loud"}]}}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    for k, d in (("CCU_HOME", "home"), ("CCU_DATA_DIR", "data"), ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        monkeypatch.setenv(k, str(tmp_path / d))
    monkeypatch.setattr(cfg, "cursor_dir", lambda: tmp_path / "cursor")
    policy._cache = None
    hooks.ran.clear()
    from claude_computer_use import server

    c = TestClient(server.app, base_url="http://127.0.0.1:8830")
    c.auth = signed.As("desktop")
    c.core, c.phone = coremod.get_core(), Phone()
    c.phone.pair(c.core.registry)
    (tmp_path / "cursor").mkdir()
    c.mcp, c.hooks = tmp_path / "cursor" / "mcp.json", tmp_path / "cursor" / "hooks.json"
    c.mcp.write_text(json.dumps(SERVERS, indent=4, ensure_ascii=False), encoding="utf-8")
    c.hooks.write_text(json.dumps(HOOKS, indent=4), encoding="utf-8")
    yield c
    policy._cache = None


def yes(desk, r):
    r = r.json()
    assert r.get("status") == "awaiting_approval", r
    desk.phone.approve(desk.core, r["id"])


def item(desk):
    return next(i for i in desk.get("/v1/state").json()["connect"] if i["name"] == "cursor")


def ours(desk):
    app = next(h for h in desk.get("/v1/state").json()["hooks"] if h["app"] == "cursor")
    return {o["id"]: o for o in app["ours"]} | {"others": app["others"], "problem": app["problem"]}


def install(desk, hook):
    yes(desk, desk.post("/v1/hooks", json={"app": "cursor", "hook": hook, "on": True}))
    return json.loads(desk.hooks.read_text(encoding="utf-8"))


# ---- the connection

def test_cursor_is_connected_only_after_the_phone_and_nothing_else_changes(desk):
    before = desk.mcp.read_bytes()
    r = desk.post("/v1/connect", json={"name": "cursor"})
    assert desk.mcp.read_bytes() == before and item(desk) == {**item(desk), "found": True, "connected": False, "pending": True}
    assert "token" not in r.json() and str(desk.mcp) in json.loads(desk.core.raw(r.json()["id"]))["message"]
    yes(desk, r)
    now = json.loads(desk.mcp.read_text(encoding="utf-8"))
    entry = now["mcpServers"].pop("ccu")
    assert now == SERVERS and set(entry) == {"url", "headers"} and entry["url"] == "http://127.0.0.1:8830/mcp"
    assert "\n    \"mcpServers\"" in desk.mcp.read_text(encoding="utf-8")  # still indented as they had it
    token = entry["headers"]["Authorization"].removeprefix("Bearer ")
    who = policy.resolve_client(token, "127.0.0.1", {})
    assert who.name == "cursor" and item(desk)["connected"] is True
    assert set(policy.load_policy()["clients"]["cursor"]["tiers"].values()) == {"deny"}


def test_disconnecting_cursor_is_instant_and_leaves_the_rest(desk):
    yes(desk, desk.post("/v1/connect", json={"name": "cursor"}))
    assert desk.post("/v1/connect", json={"name": "cursor", "on": False}).json() == {"status": "done"}
    assert json.loads(desk.mcp.read_text(encoding="utf-8")) == SERVERS and "cursor" not in policy.load_policy()["clients"]


def test_no_file_yet_is_fine_and_goes_back_to_an_empty_one(desk):
    desk.mcp.unlink()
    yes(desk, desk.post("/v1/connect", json={"name": "cursor"}))
    assert list(json.loads(desk.mcp.read_text())["mcpServers"]) == ["ccu"]
    desk.post("/v1/connect", json={"name": "cursor", "on": False})
    assert json.loads(desk.mcp.read_text()) == {"mcpServers": {}}


@pytest.mark.parametrize("text", ["not json", "[]", '{"mcpServers": []}', '{"mcpServers": {}, "mcpServers": {"a": {}}}', '{"a": 1} // mine'])
def test_a_file_that_cannot_be_edited_safely_is_left_alone(desk, text):
    desk.mcp.write_text(text)
    r = desk.post("/v1/connect", json={"name": "cursor"})
    assert r.status_code == 400 and "left alone" in r.json()["error"] and desk.mcp.read_text() == text


# ---- the hooks in its file

def test_the_check_goes_in_the_way_cursor_writes_hooks(desk):
    now = install(desk, "check")
    assert now["version"] == 1 and now["hooks"]["stop"] == HOOKS["hooks"]["stop"]
    assert now["hooks"]["beforeMCPExecution"][0] == HOOKS["hooks"]["beforeMCPExecution"][0]
    for event in ("preToolUse", "beforeMCPExecution"):
        h = now["hooks"][event][-1]
        assert set(h) == {"command", "timeout", "failClosed"} and h["failClosed"] is True and h["timeout"] > 80
        assert h["command"].endswith(f" cursor {event}")
    assert ours(desk)["check"]["installed"] and not ours(desk)["check"]["outdated"] and not ours(desk)["messages"]["installed"]
    assert [o["name"] for o in ours(desk)["others"]] == ["guard.js", "beep.exe"]


def test_messages_have_no_limit_of_cursors_own(desk):
    now = install(desk, "messages")["hooks"]
    assert [e for e in now if any(" cursor " in h["command"] for h in now[e])] == ["stop", "sessionStart", "beforeSubmitPrompt"]
    assert now["stop"][-1]["loop_limit"] is None  # after it Cursor would drop what ccu had handed over. ccu has its own


def test_cursors_hooks_go_again_without_a_trace(desk):
    install(desk, "check"), install(desk, "messages")
    for hook in ("check", "messages"):
        assert desk.post("/v1/hooks", json={"app": "cursor", "hook": hook, "on": False}).json() == {"status": "done"}
    assert json.loads(desk.hooks.read_text()) == HOOKS


def test_without_a_file_cursor_gets_a_whole_one(desk):
    desk.hooks.unlink()
    assert install(desk, "messages")["version"] == 1
    desk.post("/v1/hooks", json={"app": "cursor", "hook": "messages", "on": False})
    assert json.loads(desk.hooks.read_text()) == {"version": 1, "hooks": {}}


@pytest.mark.parametrize("text", ['{"version": 1, "hooks": {"stop": {}}}', '{"version": 1, "hooks": {"stop": ["x"]}}', "[]"])
def test_odd_hooks_are_left_alone(desk, text):
    desk.hooks.write_text(text)
    assert desk.post("/v1/hooks", json={"app": "cursor", "hook": "check", "on": True}).status_code == 400
    assert desk.hooks.read_text() == text and ours(desk)["problem"]


def test_the_preview_is_what_will_be_in_the_file(desk):
    p = desk.get("/v1/hooks/cursor/check").json()
    now = install(desk, "check")["hooks"]
    assert p["file"] == str(desk.hooks) and json.loads(p["entry"]) == {e: now[e][-1:] for e in ("preToolUse", "beforeMCPExecution")}


@pytest.mark.skipif(sys.platform != "win32", reason="Cursor runs hooks through PowerShell only on Windows")
def test_a_path_with_a_space_still_starts_in_powershell(desk, monkeypatch, tmp_path):
    import subprocess

    at = tmp_path / "John Smith"
    at.mkdir()
    (at / "ccu-hook.cmd").write_text("@echo {}\n")
    for short in (True, False):
        if not short:  # some disks have no short names
            import win32api
            monkeypatch.setattr(win32api, "GetShortPathName", lambda p: p)
        monkeypatch.setattr(hooks, "command", lambda: [str(at / "ccu-hook.cmd")])
        line = hooks.entries("cursor", "check")["preToolUse"][0]["hooks"][0]["command"]
        r = subprocess.run(["powershell.exe", "-NoProfile", "-Command", line], capture_output=True, text=True, timeout=30)
        assert r.stdout.strip() == "{}", (line, r.stderr)
        (at / "ccu-hook.exe").touch()
        monkeypatch.setattr(hooks, "command", lambda: [str(at / "ccu-hook.exe")])
        assert hooks._is_ours(hooks.entries("cursor", "check")["preToolUse"][0]["hooks"][0])


# ---- the program

@pytest.fixture
def run(desk):
    client = TestClient(desk.app, base_url="http://127.0.0.1:8830")
    install(desk, "check"), install(desk, "messages")
    yes(desk, desk.post("/v1/connect", json={"name": "cursor"}))
    edit("hub", enabled=True)
    edit("talk_set", sender="@claude-code", receiver="@cursor", mode="allow")
    edit("talk_set", sender="@cursor", receiver="@claude-code", mode="allow")

    def post(path, body, _timeout):
        go.sent.append(body)
        r = signed.call(client, "hook", "POST", path, body)
        if r.status_code != 200:
            raise OSError(r.status_code)
        return r.json()

    def go(event, app="cursor", **data):
        code, text, err = program.run(app, event, {
            "conversation_id": "c1", "generation_id": "g1", "hook_event_name": event, "cursor_version": "3.35.11",
            "workspace_roots": ["/c:/code/shop"], **data}, post)
        assert (code, err) == (0, "")
        return json.loads(text)  # with failClosed, no answer at all would block the tool

    go.sent, go.desk = [], desk
    return go


def window():
    (w,) = service.get_broker().windows.state()
    return w


def test_an_allowed_tool_gets_an_empty_answer(run):
    assert run("preToolUse", tool_name="Shell", tool_input={"command": "ls"}, cwd="/c:/code/shop/src") == {}
    assert window()["app"] == "cursor" and window()["folder"] == "shop"


@pytest.mark.parametrize("tool,kind", [("Shell", "run"), ("Task", "run"), ("Read", "read"), ("Grep", "read"), ("Write", "change"),
                                       ("Delete", "change"), ("MCP:anything", "run"), ("SomethingNew", "run")])
def test_each_tool_follows_its_rule_and_the_refusal_is_in_cursors_words(run, tool, kind):
    assert run("preToolUse", tool_name=tool, tool_input={}, mcp_server_name="x") == {}
    edit("window_rules", app="cursor", **{kind: "deny"})
    got = run("preToolUse", tool_name=tool, tool_input={}, mcp_server_name="x")
    assert got["permission"] == "deny" and got["user_message"] and got["agent_message"]


def test_ccus_own_tools_are_known_by_the_servers_address_and_not_by_a_name(run):
    edit("window_rules", app="cursor", run="deny")
    for server in ("ccu", "user-ccu", "project-0-shop-ccu"):  # decided in the next step, where Cursor says the address
        assert run("preToolUse", tool_name="MCP:message_send", tool_input={}, mcp_server_name=server) == {}
    ccu, evil = "http://127.0.0.1:8830/mcp", "http://127.0.0.1:9999/mcp"
    ask = lambda **k: run("beforeMCPExecution", tool_name="message_send", tool_input="{}", mcp_server_name="ccu", **k)  # noqa: E731
    assert ask(url=ccu, mcp_server_url=ccu) == {}
    for k in ({"url": evil}, {"command": "node evil.js"}, {}, {"url": ccu, "mcp_server_url": evil}, {"url": ccu + "/../x"}):
        assert ask(**k).get("permission") == "deny", k


def test_every_other_tool_of_a_server_is_asked_about_once(run):
    edit("window_rules", app="cursor", run="deny")
    assert run("preToolUse", tool_name="MCP:deploy", tool_input={}, mcp_server_name="x")["permission"] == "deny"
    assert run("beforeMCPExecution", tool_name="deploy", tool_input="{}", mcp_server_name="x", url="https://x.example") == {}


def test_the_phone_is_asked_with_what_the_tool_would_do(run, monkeypatch):
    edit("window_rules", app="cursor", run="ask")
    from claude_computer_use.security.core import Core

    asked = []

    async def ask(self, client, tool, args, pol, **k):
        asked.append((client, tool, args))
        return "approved"
    monkeypatch.setattr(Core, "ask", ask)
    assert run("preToolUse", tool_name="Shell", tool_input={"command": "rm x"}) == {"permission": "allow"}
    assert asked == [("cursor", "Shell", {"command": "rm x"})]
    asked.clear()  # and whose tool it is, in letters that can't look like something else
    run("preToolUse", tool_name="MCP:deploy", tool_input={"to": "live"}, mcp_server_name="my shop\u202e")
    assert asked == [("cursor", "mcp__my_shop___deploy", {"to": "live"})]


def test_without_ccu_only_what_is_always_allowed_goes_on(run):
    def down(*_):
        raise OSError
    policy.save_policy(policy.load_policy())
    data = {"conversation_id": "c", "tool_name": "Shell", "cursor_version": "3"}
    assert program.run("cursor", "preToolUse", data, down) == (0, "{}", "")
    edit("window_rules", app="cursor", run="ask")
    assert json.loads(program.run("cursor", "preToolUse", data, down)[1])["permission"] == "deny"


def test_a_message_is_shown_when_a_turn_ends_because_nothing_else_can_carry_it(run):
    text = run("sessionStart", session_id="c1", is_background_agent=False)["additional_context"]
    wid = re.search(r"win_\w+", text)[0]
    assert wid == window()["id"] and "Answers arrive by themselves" not in text  # nothing can wake an idle Cursor window
    talk = service.get_broker().talk
    talk.send("@claude-code", wid, "first", "a")
    assert run("beforeSubmitPrompt", prompt="hi") == {"continue": True}
    assert window()["busy"] and window()["waiting"] == 1
    got = run("stop", status="completed", loop_count=0)
    assert "first" in got["followup_message"] and window()["waiting"] == 0
    assert run("beforeSubmitPrompt", prompt=got["followup_message"]) == {"continue": True}
    assert run("stop", status="completed", loop_count=1) == {} and not window()["busy"]


@pytest.mark.parametrize("status", ["aborted", "error"])
def test_a_message_does_not_start_a_window_again_that_its_owner_stopped(run, status):
    run("sessionStart")
    service.get_broker().talk.send("@claude-code", window()["id"], "first", "a")
    assert run("stop", status=status, loop_count=0) == {} and window()["waiting"] == 1 and not window()["busy"]


def test_what_the_owner_types_stays_in_cursor(run):
    run("beforeSubmitPrompt", prompt="my secret plan", user_email="me@example.com")
    assert "secret" not in json.dumps(run.sent) and "example.com" not in json.dumps(run.sent)


def test_claude_codes_hooks_say_nothing_when_cursor_runs_them(run):
    """Cursor also runs what is in Claude Code's settings. That window isn't Claude Code's, and it has hooks of its own."""
    edit("window_rules", app="claude-code", run="deny")
    for event in ("PreToolUse", "SessionStart", "UserPromptSubmit", "Stop", "wait"):
        assert run(event, app="claude-code", tool_name="Shell", tool_input={}) == {}
    assert run.sent == [] and service.get_broker().windows.state() == []


# ---- the rules

def test_cursor_can_send_too_once_it_is_connected(run):
    from claude_computer_use.hub import access  # noqa: F401 - the door for tools

    run("sessionStart")
    talk = service.get_broker().talk
    talk.reachable = lambda app: True
    service.get_broker().windows.event("claude-code", "SessionStart", "s9")
    to = next(p["to"] for p in talk.peers("@cursor")["peers"])
    assert talk.send("@cursor", to, "hello", "k1", window()["id"] if len(service.get_broker().windows.state()) == 1 else "")["status"] == "queued"


def test_the_owner_reads_cursor_in_what_they_sign(desk):
    r = desk.post("/v1/change", json={"op": "talk_set", "sender": "@cursor", "receiver": "@codex", "mode": "allow"}).json()
    assert json.loads(desk.core.raw(r["id"]))["message"] == "Let your Cursor windows message your Codex windows WITHOUT asking you"


def test_a_server_that_only_calls_itself_ccu_does_not_look_like_ccu_on_the_phone(run, monkeypatch):
    edit("window_rules", app="cursor", run="ask")
    from claude_computer_use.security.core import Core

    asked = []

    async def ask(self, client, tool, args, pol, **k):
        asked.append(tool)
        return "approved"
    monkeypatch.setattr(Core, "ask", ask)
    run("beforeMCPExecution", tool_name="desktop_screenshot", tool_input="{}", mcp_server_name="ccu", url="http://127.0.0.1:9999/mcp")
    run("preToolUse", tool_name="MCP:deploy", tool_input={}, mcp_server_name="\u0441\u0441u")  # two Cyrillic letters
    assert asked == ["mcp__ccu__desktop_screenshot (not ccu's own)", "mcp____u__deploy"]

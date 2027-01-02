"""Putting ccu's hooks into Claude Code's and Codex's settings, and the little program they run."""

import json
import os
import re
import subprocess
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

THEIRS = {"model": "x", "hooks": {
    "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "node C:/tools/guard.js --key abc"}]}],
    "Stop": [{"hooks": [{"type": "command", "command": "\"C:\\Program Files\\beep\\beep.exe\" loud"}]}]}, "z": "é"}


@pytest.fixture
def desk(tmp_path, monkeypatch):
    for k, d in (("CCU_HOME", "home"), ("CCU_DATA_DIR", "data"), ("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        monkeypatch.setenv(k, str(tmp_path / d))
    policy._cache = None
    hooks.ran.clear()
    from claude_computer_use import server

    c = TestClient(server.app, base_url="http://127.0.0.1:8830")
    c.auth = signed.As("desktop")
    c.core, c.phone = coremod.get_core(), Phone()
    c.phone.pair(c.core.registry)
    c.files = {"claude-code": tmp_path / "claude" / "settings.json", "codex": tmp_path / "codex" / "hooks.json"}
    for f in c.files.values():
        f.parent.mkdir()
        f.write_text(json.dumps(THEIRS, indent=4, ensure_ascii=False), encoding="utf-8")
    yield c
    policy._cache = None


def ask(desk, app="claude-code", hook="check", on=True):
    return desk.post("/v1/hooks", json={"app": app, "hook": hook, "on": on})


def install(desk, app="claude-code", hook="check"):
    r = ask(desk, app, hook).json()
    assert r["status"] == "awaiting_approval", r
    desk.phone.approve(desk.core, r["id"])
    return read(desk, app)


def read(desk, app):
    return json.loads(desk.files[app].read_text(encoding="utf-8"))


def seen(desk, app="claude-code", hook=None):
    a = next(h for h in desk.get("/v1/state").json()["hooks"] if h["app"] == app)
    return next(o for o in a["ours"] if o["id"] == hook) if hook else a


@pytest.mark.parametrize("app", ["claude-code", "codex"])
@pytest.mark.parametrize("hook", ["check", "messages"])
def test_a_hook_is_added_only_after_the_phone_and_changes_nothing_else(desk, app, hook):
    before = desk.files[app].read_bytes()
    r = ask(desk, app, hook).json()
    assert seen(desk, app, hook)["pending"] is True and desk.files[app].read_bytes() == before
    body = json.loads(desk.core.raw(r["id"]))
    assert body["kind"] == "hook_on" and body["target"] == f"{app}/{hook}" and str(desk.files[app]) in body["message"]
    entry = desk.get(f"/v1/hooks/{app}/{hook}").json()
    assert entry["entry"] in body["message"] and entry["file"] == str(desk.files[app])
    desk.phone.approve(desk.core, r["id"])
    assert {k: seen(desk, app, hook)[k] for k in ("installed", "pending", "outdated")} == {
        "installed": True, "pending": False, "outdated": False}
    now = read(desk, app)
    for event, groups in THEIRS["hooks"].items():
        assert now["hooks"][event][:len(groups)] == groups  # theirs first, as they were
    assert {k: v for k, v in now.items() if k != "hooks"} == {k: v for k, v in THEIRS.items() if k != "hooks"}
    (saved,) = desk.files[app].parent.glob("*.ccu-backup-*")
    assert saved.read_bytes() == before
    assert "\n    \"model\"" in desk.files[app].read_text(encoding="utf-8")  # still indented as they had it


def test_a_denied_hook_is_not_installed(desk):
    before = desk.files["claude-code"].read_bytes()
    desk.phone.deny(desk.core, ask(desk).json()["id"])
    assert desk.files["claude-code"].read_bytes() == before and seen(desk, hook="check")["installed"] is False


def test_claudes_check_stops_the_tool_if_it_fails(desk):
    group = install(desk)["hooks"]["PreToolUse"][-1]
    (h,) = group["hooks"]
    assert group["matcher"] == "*" and h["onFailure"] == "block" and h["timeout"] > 60
    assert h["args"][-2:] == ["claude-code", "PreToolUse"] and h["type"] == "command"


def test_claudes_messages_can_wake_an_idle_window(desk):
    now = install(desk, hook="messages")["hooks"]
    assert {"SessionStart", "UserPromptSubmit", "Stop"} <= set(now)
    for event in ("SessionStart", "Stop"):
        ours = [h for g in now[event] for h in g["hooks"] if "claude-code" in h.get("args", [])]
        assert [h.get("asyncRewake", False) for h in ours] == [False, True] and ours[1]["args"][-1] == "wait"


def test_codex_gets_a_plain_command_line_and_nothing_it_does_not_know(desk):
    install(desk, "codex")
    now = install(desk, "codex", "messages")["hooks"]
    ours = [h for groups in now.values() for g in groups for h in g["hooks"] if re.search(r" codex \w+$", h["command"])]
    assert len(ours) == 4 and all(set(h) <= {"type", "command", "timeout", "statusMessage"} for h in ours)


def test_both_hooks_live_side_by_side_and_leave_one_by_one(desk):
    install(desk)
    install(desk, hook="messages")
    assert ask(desk, hook="check", on=False).json() == {"status": "done"}
    assert not seen(desk, hook="check")["installed"] and seen(desk, hook="messages")["installed"]
    assert ask(desk, hook="messages", on=False).json() == {"status": "done"}
    assert read(desk, "claude-code") == THEIRS


def test_the_check_cannot_be_dropped_quietly_while_it_holds_something_back(desk):
    install(desk)
    edit("window_rules", app="claude-code", run="ask")
    r = ask(desk, on=False).json()
    assert r["status"] == "awaiting_approval" and seen(desk, hook="check")["installed"]
    assert json.loads(desk.core.raw(r["id"]))["kind"] == "hook_off"
    desk.phone.approve(desk.core, r["id"])
    assert not seen(desk, hook="check")["installed"]


def test_installing_again_repairs_an_old_entry(desk):
    now = install(desk)
    now["hooks"]["PreToolUse"][-1]["hooks"][0]["timeout"] = 1
    desk.files["claude-code"].write_text(json.dumps(now))
    assert seen(desk, hook="check")["outdated"] is True
    assert len(install(desk)["hooks"]["PreToolUse"]) == 2 and seen(desk, hook="check")["outdated"] is False


def test_other_hooks_are_listed_by_name_only(desk):
    assert seen(desk)["others"] == [{"name": "guard.js", "events": ["PreToolUse"]}, {"name": "beep.exe", "events": ["Stop"]}]
    assert "abc" not in json.dumps(desk.get("/v1/state").json()["hooks"])


@pytest.mark.parametrize("text", ["{not json", "[]", '{"hooks": []}', '{"hooks": {"Stop": 5}}', '{"a": 1, "a": 2}'])
def test_settings_that_cannot_be_edited_safely_are_left_alone(desk, text):
    desk.files["claude-code"].write_text(text)
    r = ask(desk)
    assert r.status_code == 400 and desk.files["claude-code"].read_text() == text
    assert seen(desk)["problem"] and not list(desk.files["claude-code"].parent.glob("*.ccu-backup-*"))


def test_hooks_that_are_switched_off_are_not_shown_as_working(desk):
    install(desk)
    assert seen(desk)["problem"] is None
    now = read(desk, "claude-code")
    desk.files["claude-code"].write_text(json.dumps({**now, "disableAllHooks": True}))
    assert "disableAllHooks" in seen(desk)["problem"]


@pytest.mark.parametrize("entry", ['{"type": "command", "command": "x", "args": 5}', '{"type": "command", "command": "\\ud800.py"}',
                                   '{"type": "command", "command": ["x"], "args": {"a": 1}}', "[" * 50_000 + "]" * 50_000])
def test_odd_settings_do_not_take_everything_else_down(desk, entry):
    desk.files["claude-code"].write_text('{"hooks": {"Stop": [{"hooks": [' + entry + "]}]}}")
    r = desk.get("/v1/state")
    assert r.status_code == 200 and r.json()["hooks"][1]["problem"] is None
    assert hooks.shows_messages("claude-code") is False


def test_what_only_mentions_ccu_is_not_ccus(desk):
    theirs = {"type": "command", "command": "notify.exe", "args": ["--about", "ccu-hook"]}
    line = {"type": "command", "command": "notify.exe --about ccu-hook"}
    desk.files["claude-code"].write_text(json.dumps({"hooks": {"PreToolUse": [{"hooks": [theirs, line]}]}}))
    install(desk)
    assert ask(desk, on=False).json() == {"status": "done"}
    assert read(desk, "claude-code") == {"hooks": {"PreToolUse": [{"hooks": [theirs, line]}]}}


def test_a_name_that_holds_a_key_is_not_shown(desk):
    desk.files["claude-code"].write_text(json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": "API_KEY=sk-verysecret /usr/bin/tool --go"}, {"type": "command", "command": "TOKEN=abcdef"}]}]}}))
    names = [o["name"] for o in seen(desk)["others"]]
    assert names == ["tool", "command"]


def test_a_number_json_does_not_know_leaves_the_file_alone(desk):
    text = '{"model": 1e999}'
    desk.files["claude-code"].write_text(text)
    rid = ask(desk).json().get("id")
    if rid:
        with pytest.raises(coremod.CoreError):
            desk.phone.approve(desk.core, rid)
    assert desk.files["claude-code"].read_text() == text


def test_a_change_made_by_another_program_in_the_meantime_is_kept(desk, monkeypatch):
    rid, real = ask(desk).json()["id"], hooks._with

    def slow(data, app, hook):
        desk.files["claude-code"].write_text('{"model": "just saved by Claude Code"}')
        return real(data, app, hook)

    monkeypatch.setattr(hooks, "_with", slow)
    with pytest.raises(coremod.CoreError, match="changed"):
        desk.phone.approve(desk.core, rid)
    assert read(desk, "claude-code") == {"model": "just saved by Claude Code"}


def test_every_change_keeps_its_own_copy_of_the_file(desk, monkeypatch):
    monkeypatch.setattr(hooks.time, "strftime", lambda _f: "20261222-120000")
    before = desk.files["claude-code"].read_bytes()
    install(desk)
    middle = desk.files["claude-code"].read_bytes()
    install(desk, hook="messages")
    kept = [p.read_bytes() for p in desk.files["claude-code"].parent.glob("*.ccu-backup-*")]
    assert sorted(kept) == sorted([before, middle])


def test_without_its_own_program_the_hook_takes_nothing_from_the_open_project(desk, monkeypatch, tmp_path):
    import subprocess

    monkeypatch.setattr(hooks.Path, "is_file", lambda _p: False)
    (tmp_path / "yaml.py").write_text("print('from the project')")
    r = subprocess.run([*hooks.command(), "claude-code", "Stop"], input=b"{}", cwd=tmp_path, capture_output=True, timeout=30)
    assert b"from the project" not in r.stdout, r.stdout


def test_settings_that_broke_while_waiting_are_left_alone(desk):
    rid = ask(desk).json()["id"]
    desk.files["claude-code"].write_text("{oops")
    with pytest.raises(coremod.CoreError):
        desk.phone.approve(desk.core, rid)
    assert desk.files["claude-code"].read_text() == "{oops"


def test_an_empty_list_of_hooks_is_fine(desk):
    desk.files["claude-code"].write_text('{"model": "x", "hooks": {}}')
    install(desk)
    assert ask(desk, on=False).json() == {"status": "done"} and read(desk, "claude-code")["model"] == "x"


def test_no_settings_file_yet_is_fine(desk):
    desk.files["claude-code"].unlink()
    assert list(install(desk)) == ["hooks"]
    ask(desk, on=False)
    assert read(desk, "claude-code") == {}


@pytest.mark.parametrize("body", [{"app": "grok", "hook": "check", "on": True}, {"app": "codex", "hook": "x", "on": True},
                                  {"app": "codex", "hook": "check", "on": "yes"}, {}])
def test_bad_requests(desk, body):
    assert desk.post("/v1/hooks", json=body).status_code == 400
    assert desk.get("/v1/hooks/grok/check").status_code == 400


def test_the_phone_door_has_no_hooks():
    from claude_computer_use import server
    from claude_computer_use.security import device_api

    app = device_api.build_app(server._whole_core, server.tool_names)
    service.install_owner(app)
    assert not [p for p in app.openapi()["paths"] if "hook" in p]


def test_a_request_to_take_the_check_out_ends_when_the_rules_it_names_change(desk):
    install(desk)
    edit("window_rules", app="claude-code", run="ask")
    r = ask(desk, on=False).json()
    assert "run is ask" in json.loads(desk.core.raw(r["id"]))["message"]
    same = {"op": "window_rules", "app": "codex", "run": "deny"}
    assert desk.core.change("desktop", same) == {"status": "done"} and seen(desk, hook="check")["pending"] is True
    more = {"op": "window_rules", "app": "claude-code", "read": "deny", "run": "deny"}
    assert desk.core.change("desktop", more) == {"status": "done"}
    assert seen(desk, hook="check")["pending"] is False
    assert seen(desk, hook="check")["installed"] is True


# ---- the program

@pytest.fixture
def run(desk, monkeypatch):
    """Runs the hook program as a Claude Code window would, against the real routes."""
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    client = TestClient(desk.app, base_url="http://127.0.0.1:8830")
    install(desk, hook="messages")
    install(desk)
    install(desk, "codex", "messages")
    edit("hub", enabled=True)
    edit("talk_set", sender="@claude-code", receiver="@claude-code", mode="allow")
    edit("talk_set", sender="@claude-code", receiver="@codex", mode="allow")

    def post(path, body, _timeout):
        r = signed.call(client, "hook", "POST", path, body)
        if r.status_code != 200:
            raise OSError(r.status_code)
        return r.json()

    def go(app, event, **data):
        return program.run(app, event, {"session_id": "s1", "cwd": "/code/shop", **data}, post)

    go.desk = desk
    return go


def out(result):
    code, text, _err = result
    return code, json.loads(text) if text else None


def test_an_allowed_tool_passes_without_a_word(run):
    assert run("claude-code", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"}) == (0, "", "")
    assert seen(run.desk, hook="check")["last_ran"] and not seen(run.desk, hook="messages")["last_ran"]


@pytest.mark.parametrize("app", ["claude-code", "codex"])
def test_a_refused_tool_is_denied_in_the_apps_own_words(run, app):
    edit("window_rules", app=app, run="deny")
    code, o = out(run(app, "PreToolUse", tool_name="Bash", tool_input={"command": "ls"}))
    assert code == 0 and o["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    assert o["hookSpecificOutput"]["permissionDecision"] == "deny" and o["hookSpecificOutput"]["permissionDecisionReason"]


def test_messages_come_in_with_the_prompt_and_at_the_end_of_a_turn(run):
    code, o = out(run("claude-code", "SessionStart", source="startup"))
    window = re.search(r"win_\w+", o["hookSpecificOutput"]["additionalContext"])[0]
    talk = service.get_broker().talk
    talk.send("@claude-code", window, "first", "a")
    code, o = out(run("claude-code", "UserPromptSubmit", prompt="hi"))
    assert "first" in o["hookSpecificOutput"]["additionalContext"] and o["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
    talk.send("@claude-code", window, "second", "b")
    code, o = out(run("claude-code", "Stop", stop_hook_active=False))
    assert o["decision"] == "block" and "second" in o["reason"]
    assert run("claude-code", "Stop", stop_hook_active=True) == (0, "", "")


def test_the_owners_prompt_is_not_sent_to_ccu(run, monkeypatch):
    sent = []
    program.run("claude-code", "UserPromptSubmit", {"session_id": "s", "cwd": "/", "prompt": "my secret plan"},
                lambda path, body, t: sent.append(json.dumps(body)) or {})
    assert sent and "secret" not in sent[0]


def test_ccu_hears_where_a_tools_server_was_set_up(run):
    edit("window_rules", app="claude-code", run="deny")
    for source, decision in (("user", None), ("project", "deny")):
        code, o = out(run("claude-code", "PreToolUse", tool_name="mcp__ccu__agent_list", tool_input={},
                          mcp_server={"name": "ccu", "source": source}))
        assert (o or {"hookSpecificOutput": {"permissionDecision": None}})["hookSpecificOutput"]["permissionDecision"] == decision


def test_waiting_wakes_the_window_with_the_message(run):
    code, o = out(run("claude-code", "SessionStart"))
    window = re.search(r"win_\w+", o["hookSpecificOutput"]["additionalContext"])[0]
    service.get_broker().talk.send("@claude-code", window, "wake up", "a")
    code, text, err = run("claude-code", "wait")
    assert code == 2 and "wake up" in err and text == ""


@pytest.mark.parametrize("on_purpose", [True, False])
def test_waiting_ends_when_ccu_was_stopped_on_purpose(desk, monkeypatch, on_purpose):
    """An update replaces the program's files, and Windows locks those of a program that runs."""
    cfg.pid_file().parent.mkdir(parents=True, exist_ok=True)
    cfg.pid_file().write_text("1")
    tries = []

    def down(*_a):
        tries.append(1)
        if on_purpose or len(tries) == 3:
            cfg.pid_file().unlink()  # what `ccu stop` does. A crash leaves the file there
        raise OSError("nobody there")

    monkeypatch.setattr(program.time, "sleep", lambda _s: None)
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    assert program.run("claude-code", "wait", {"session_id": "s"}, down) == (0, "", "")
    assert len(tries) == (1 if on_purpose else 3)


@pytest.mark.parametrize("started", ["sdk-cli", "sdk-py", "sdk-ts"])
def test_a_claude_without_a_window_is_left_alone(run, monkeypatch, started):
    """`claude -p` goes on only when every hook has ended, also one in the background. With one that waits for
    messages it never began, and never ended."""
    window = re.search(r"win_\w+", out(run("claude-code", "SessionStart"))[1]["hookSpecificOutput"]["additionalContext"])[0]
    service.get_broker().talk.send("@claude-code", window, "for the window", "a")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", started)
    asked = []
    for event in ("SessionStart", "UserPromptSubmit", "Stop", "wait"):
        said = program.run("claude-code", event, {"session_id": "s1", "cwd": "/code/music"},
                           lambda path, *_a: asked.append(path) or {"context": "for the window"})
        assert (event, said, asked) == (event, (0, "", ""), [])


def test_the_permission_check_also_counts_without_a_window(run, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "sdk-cli")
    edit("window_rules", app="claude-code", run="deny")
    code, o = out(run("claude-code", "PreToolUse", tool_name="Bash", tool_input={"command": "ls"}))
    assert code == 0 and o["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("started", ["claude-vscode", None])
def test_only_a_window_in_a_terminal_waits(run, monkeypatch, started):
    """Whether the others would be held up too isn't known. They still get messages with the prompt and after a turn."""
    if started:
        monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", started)
    else:
        monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT")
    window = re.search(r"win_\w+", out(run("claude-code", "SessionStart"))[1]["hookSpecificOutput"]["additionalContext"])[0]
    service.get_broker().talk.send("@claude-code", window, "later is fine", "a")
    assert run("claude-code", "wait") == (0, "", "")
    assert "later is fine" in out(run("claude-code", "Stop"))[1]["reason"]


def test_the_real_program_ends_at_once_without_a_window(desk):
    """ccu's server is gone here, but nobody stopped it on purpose. A window would wait for it to come back."""
    cfg.pid_file().parent.mkdir(parents=True, exist_ok=True)
    cfg.pid_file().write_text("1")
    done = subprocess.run([sys.executable, "-P", "-m", "claude_computer_use.hook", "claude-code", "wait"],
                          input=b'{"session_id": "s"}', capture_output=True, timeout=25,
                          env={**os.environ, "CLAUDE_CODE_ENTRYPOINT": "sdk-cli"})
    assert (done.returncode, done.stdout, done.stderr) == (0, b"", b"")


@pytest.mark.parametrize("rule,decision", [("allow", None), ("ask", "deny"), ("deny", "deny")])
def test_when_ccu_does_not_answer_only_what_is_allowed_goes_on(desk, rule, decision):
    edit("window_rules", app="claude-code", run=rule)

    def down(*_a):
        raise OSError("nobody there")

    code, o = out(program.run("claude-code", "PreToolUse", {"session_id": "s", "tool_name": "Bash", "tool_input": {}}, down))
    assert code == 0 and (o or {"hookSpecificOutput": {"permissionDecision": None}})["hookSpecificOutput"]["permissionDecision"] == decision
    for event in ("SessionStart", "UserPromptSubmit", "Stop"):
        assert program.run("claude-code", event, {"session_id": "s"}, down) == (0, "", "")


def test_missing_rules_are_not_a_yes(desk, monkeypatch, tmp_path):
    def down(*_a):
        raise OSError("nobody there")

    call = ("claude-code", "PreToolUse", {"session_id": "s", "tool_name": "Bash", "tool_input": {}}, down)
    install(desk)
    assert program.run(*call) == (0, "", "")  # installing the check writes the rules down, also when all are allow
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "elsewhere"))
    policy._cache = None
    assert '"deny"' in program.run(*call)[1]


def test_the_hook_never_writes_ccus_settings(desk, monkeypatch, tmp_path):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "elsewhere"))
    policy._cache = None
    assert program.run("claude-code", "Stop", {"session_id": "s"}) == (0, "", "")
    assert not (tmp_path / "elsewhere").exists()


def test_a_locked_or_unreadable_ccu_that_does_not_answer_is_a_no(desk):
    def down(*_a):
        raise OSError("nobody there")

    call = ("claude-code", "PreToolUse", {"session_id": "s", "tool_name": "Read", "tool_input": {}}, down)
    edit("lock")
    assert '"deny"' in program.run(*call)[1]
    policy.policy_file().write_text("{{{")
    policy._cache = None
    assert '"deny"' in program.run(*call)[1]


@pytest.mark.parametrize("role", ["claude", "desktop", "runner", "hub", "extension"])
def test_only_the_hooks_token_opens_the_hooks_door(desk, role):
    c = TestClient(desk.app, base_url="http://127.0.0.1:8830")
    body = {"app": "claude-code", "event": "Stop", "session": "s", "cwd": "/"}
    assert signed.call(c, role, "POST", "/hook/v1/event", body).status_code == 401
    assert signed.call(c, "hook", "POST", "/hook/v1/event", body).status_code == 200
    hook = {"Authorization": f"Bearer {cfg.role_token('hook')}"}
    for path in ("/v1/state", "/mcp"):
        assert c.get(path, headers=hook).status_code == 401 and c.get(path, auth=signed.As("hook")).status_code == 401


def test_the_command_that_is_installed_really_runs(desk):
    import subprocess

    policy.save_policy(policy.load_policy())
    argv = hooks.command()
    r = subprocess.run([*argv, "claude-code", "PreToolUse"], input=json.dumps({"session_id": "s", "tool_name": "Read"}).encode(),
                       capture_output=True, timeout=30)
    assert (r.returncode, r.stdout) == (0, b""), r.stderr  # ccu isn't running for this home, and reading is allowed


# ---- uninstalling

def test_uninstall_takes_our_hooks_out_and_says_what_it_could_not_edit(tmp_path, monkeypatch, capsys):
    from claude_computer_use import cli

    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    for name in ("unregister_claude", "stop_server", "remove_autostart", "unregister_native_host"):
        monkeypatch.setattr(cli, name, lambda: None)
    monkeypatch.setattr(cli, "extension_dir", lambda: tmp_path / "extension")
    theirs = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "mine.sh"}]}]}}
    file = hooks.file_of("claude-code")
    file.parent.mkdir()
    file.write_text(json.dumps(theirs))
    for hook in hooks.EVENTS:
        hooks._write("claude-code", hook, True)
    hooks.file_of("codex").parent.mkdir()
    hooks.file_of("codex").write_text("not json, but names ccu-hook")
    args = cli.build_parser().parse_args(["uninstall"])
    assert args.fn(args) == 1  # something is left for the owner to do
    assert json.loads(file.read_text()) == theirs
    out = capsys.readouterr().out
    assert str(hooks.file_of("codex")) in out and "removed ccu's hooks" not in out
    hooks.file_of("codex").write_text("{}")
    assert args.fn(args) == 0

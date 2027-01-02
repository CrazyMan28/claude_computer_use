"""Codex in the ChatGPT app runs ccu's hooks only once they are trusted. `ccu codex-app` has Codex itself trust
exactly ccu's own, after the phone said yes, and `ccu doctor` and `ccu connect` say how far that is."""

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from claude_computer_use import cli
from claude_computer_use.hub import agents, codex_app, connect, hooks, isolation, service, together
from claude_computer_use.security import listeners, policy
from claude_computer_use.setup_tools import codex_home
from fakephone import Phone
from policyhelp import edit
from test_cli_core import answer, core, run  # noqa: F401 - core is a fixture
from test_runner import alive

FAKE = Path(__file__).parent / "fakes" / "codex_app.py"
EVENTS = ("SessionStart", "UserPromptSubmit", "Stop", "PreToolUse")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """Codex's own folder, and the Codex of the ChatGPT app, which is the fake here."""
    at = tmp_path / "codex"
    at.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(at))
    monkeypatch.setattr(codex_app, "program", lambda: [sys.executable, str(FAKE)])
    monkeypatch.setattr(codex_app, "WINDOWS", True)
    codex_app.forget()
    yield at
    codex_app.forget()
    assert not any(alive(pid) for pid in started(at)), "a Codex was left running"


def started(at):
    f = at / "pids.txt"
    return [int(p) for p in f.read_text().split()] if f.exists() else []


def fake(at, modes=(), extra=(), off=()):
    (at / "fake.json").write_text(json.dumps({"modes": list(modes), "extra": list(extra), "off": list(off)}))


def writes(at):
    f = at / "writes.json"
    return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []


def trusted(at):
    return json.loads((at / "trust.json").read_text()) if (at / "trust.json").exists() else {}


def command(event):
    hook = "check" if event == "PreToolUse" else "messages"
    return hooks.entries("codex", hook)[event][0]["hooks"][0]["command"]


@pytest.fixture
def ready(core, home):  # noqa: F811
    """A paired phone, and ccu connected to Codex with both of its hooks, next to hooks of somebody else."""
    phone = Phone()
    phone.pair(core.registry)
    token = policy.new_token()
    edit(**connect.add("codex", token))
    connect.write("codex", connect.entry_for("codex", token))
    (home / "config.toml").write_text((home / "config.toml").read_text() + "# the owner's own note\n")
    (home / "hooks.json").write_text(json.dumps({"hooks": {
        "SessionStart": [{"hooks": [{"type": "command", "command": "ccu-hook-helper.exe codex SessionStart"}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "node notify.js"}]}]}}))
    hooks._write("codex", "messages", True)
    hooks._write("codex", "check", True)
    assert connect.connected("codex") and hooks.current("codex", "messages") and hooks.current("codex", "check")
    return phone


def owner(core, phone, decide, before=lambda: None):  # noqa: F811
    """The owner answers on the phone. Returns the thread, and what the phone showed them."""
    shown = []

    def look(c, rid):
        shown.append(json.loads(c.raw(rid))["message"])
        before()
        return decide(c, rid)
    return answer(core, phone, look), shown


def trust_all(core, phone):  # noqa: F811
    t, _ = owner(core, phone, phone.approve)
    assert run("codex-app") == 0
    t.join()


# ---- setting it up

def test_it_trusts_exactly_ccus_own_hooks_after_the_phone_said_yes(core, ready, home, capsys, tmp_path):  # noqa: F811
    fake(home, extra=[
        {"key": "project", "command": command("SessionStart"), "eventName": "SessionStart", "enabled": True,
         "sourcePath": str(tmp_path / "shop" / ".codex" / "hooks.json"), "currentHash": "sha256:p"},
        {"key": "lookalike", "command": command("Stop") + " --more", "eventName": "Stop", "enabled": True,
         "sourcePath": str(home / "hooks.json"), "currentHash": "sha256:l"}])
    config = (home / "config.toml").read_bytes()
    t, shown = owner(core, ready, ready.approve)
    assert run("codex-app") == 0
    t.join()
    out = capsys.readouterr().out
    [message] = shown
    for event in EVENTS:
        assert f"({event}):\n{command(event)}\n" in message + "\n"
    assert str(hooks.file_of("codex")) in message and "ChatGPT app" in message
    for theirs in ("ccu-hook-helper", "node notify.js", "--more"):
        assert theirs not in message
    [write] = writes(home)
    value = write["edits"][0]["value"]
    assert len(value) == 4 and all(k.startswith(f"{home / 'hooks.json'}:") for k in value)
    assert {k.split(":")[-3] for k in trusted(home)} == set(EVENTS)
    assert (home / "config.toml").read_bytes() == config  # ccu never writes it: Codex does
    assert "trusts ccu's hooks now" in out and "new chat" in out and "ccu's tools load in Codex" in out
    assert core.waiting() == []

    capsys.readouterr()
    assert run("codex-app") == 0  # again: nothing to ask, nothing to write
    assert "Nothing to do" in capsys.readouterr().out and len(writes(home)) == 1 and core.waiting() == []


def test_without_the_phone_nothing_is_written(core, ready, home, capsys):  # noqa: F811
    t, shown = owner(core, ready, ready.deny)
    assert run("codex-app") == 1
    t.join()
    assert shown and writes(home) == [] and "Nothing was changed" in capsys.readouterr().out


@pytest.mark.parametrize("what", ["timeout", "command"])
def test_a_hook_that_changed_after_the_approval_is_not_trusted(core, ready, home, what):  # noqa: F811
    def change():
        data = json.loads((home / "hooks.json").read_text())
        mine = data["hooks"]["Stop"][-1]["hooks"][0]
        mine[what] = 99 if what == "timeout" else mine["command"] + " x"
        (home / "hooks.json").write_text(json.dumps(data))
    t, shown = owner(core, ready, ready.approve, before=change)
    with pytest.raises(SystemExit, match="changed in Codex after you approved it"):
        run("codex-app")
    t.join()
    assert shown and writes(home) == [] and trusted(home) == {}


def test_an_entry_that_changes_while_codex_looks_is_never_offered(core, ready, home):  # noqa: F811
    fake(home, ["touch"])
    t, shown = owner(core, ready, ready.deny)  # if the phone were asked after all, it would say no at once
    with pytest.raises(SystemExit, match="changed while ccu looked"):
        run("codex-app")
    t.join()
    assert shown == [] and writes(home) == []


def test_an_entry_that_changed_after_the_approval_stops_it_even_if_codex_s_hash_misses_it(core, ready, home):  # noqa: F811
    fake(home, ["loose-hash"])

    def change():
        data = json.loads((home / "hooks.json").read_text())
        data["hooks"]["Stop"][-1]["hooks"][0]["statusMessage"] = "changed"
        (home / "hooks.json").write_text(json.dumps(data))
    t, shown = owner(core, ready, ready.approve, before=change)
    with pytest.raises(SystemExit, match="changed in Codex after you approved it"):
        run("codex-app")
    t.join()
    assert shown and writes(home) == [] and trusted(home) == {}


def test_an_approval_works_once_and_only_for_what_it_named(core, ready, home):  # noqa: F811
    with pytest.raises(SystemExit, match="Run `ccu codex-app` again"):
        cli._ask_core("POST", "/v1/codex-app", {"approved": "made-up"})
    got = cli._ask_core("POST", "/v1/codex-app", {})
    ready.approve(core, got["id"])
    cli._ask_core("POST", "/v1/codex-app", {"approved": got["id"]})
    with pytest.raises(SystemExit, match="Run `ccu codex-app` again"):
        cli._ask_core("POST", "/v1/codex-app", {"approved": got["id"]})
    assert len(writes(home)) == 1


def test_a_hook_that_is_trusted_already_is_not_offered_again(core, ready, home):  # noqa: F811
    trust_all(core, ready)
    every = trusted(home)
    stop = {k: v for k, v in every.items() if ":Stop:" in k}
    (home / "trust.json").write_text(json.dumps(stop))
    codex_app.forget()
    t, shown = owner(core, ready, ready.approve)
    assert run("codex-app") == 0
    t.join()
    [message] = shown
    assert "(Stop):" not in message and "(SessionStart):" in message
    assert set(writes(home)[-1]["edits"][0]["value"]) == set(every) - set(stop)


# ---- what comes first, and what can't work

def test_it_says_what_comes_first_when_ccu_is_not_connected_to_codex(core, home):  # noqa: F811
    Phone().pair(core.registry)
    with pytest.raises(SystemExit, match="ccu connect claude codex"):
        run("codex-app")
    assert started(home) == [] and core.waiting() == []


def test_hooks_of_an_older_ccu_are_renewed_first(core, ready, home):  # noqa: F811
    data = json.loads((home / "hooks.json").read_text())
    data["hooks"]["Stop"][-1]["hooks"][0]["timeout"] = 3
    (home / "hooks.json").write_text(json.dumps(data))
    with pytest.raises(SystemExit, match="older ccu"):
        run("codex-app")
    assert started(home) == []


@pytest.mark.parametrize("mode,says,asked", [
    ("old", "Update the ChatGPT app", False),
    ("hang", "didn't answer", False),
    ("refuse", "config is locked", True),
    ("ignore", "second look", True),
])
def test_what_goes_wrong_changes_nothing_and_leaves_no_codex_running(core, ready, home, monkeypatch, mode, says, asked):  # noqa: F811
    monkeypatch.setattr(codex_app, "SECONDS", 2)
    fake(home, [mode])
    config = (home / "config.toml").read_bytes()
    t, shown = owner(core, ready, ready.approve)
    began = time.monotonic()
    with pytest.raises(SystemExit, match=says) as got:
        run("codex-app")
    t.join()
    assert time.monotonic() - began < 15
    assert bool(shown) == asked and core.waiting() == []
    assert "/hooks" in str(got.value)  # and how to do it by hand
    assert trusted(home) == {} and (home / "config.toml").read_bytes() == config
    assert started(home) and not any(alive(p) for p in started(home))


def test_a_second_look_that_fails_does_not_say_nothing_changed(core, ready, home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(codex_app, "SECONDS", 2)
    fake(home, ["hang-later"])
    t, _ = owner(core, ready, ready.approve)
    with pytest.raises(SystemExit, match="Codex saved it, but ccu couldn't look again") as got:
        run("codex-app")
    t.join()
    assert "changed nothing" not in str(got.value) and len(trusted(home)) == 4
    assert not any(alive(p) for p in started(home))


@pytest.mark.parametrize("mode", ["die-on-write", "refuse-later"])
def test_once_codex_may_have_saved_it_ccu_never_says_it_changed_nothing(core, ready, home, mode):  # noqa: F811
    fake(home, [mode])
    t, _ = owner(core, ready, ready.approve)
    with pytest.raises(SystemExit, match="can't tell whether it saved it" if mode == "die-on-write" else "Codex saved it, but") as got:
        run("codex-app")
    t.join()
    assert "changed nothing" not in str(got.value) and len(trusted(home)) == 4


def test_without_the_app_it_says_the_way_by_hand(core, ready, home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(codex_app, "program", lambda: None)
    with pytest.raises(SystemExit, match="/hooks"):
        run("codex-app")
    monkeypatch.setattr(codex_app, "WINDOWS", False)
    with pytest.raises(SystemExit, match="ChatGPT app on Windows.*/hooks"):
        run("codex-app")


def test_the_app_is_found_by_its_package_and_never_on_path(monkeypatch, tmp_path):
    monkeypatch.setattr(codex_app, "program", codex_app.find)  # the real one, not the stand-in of conftest
    monkeypatch.setattr(codex_app, "WINDOWS", True)
    monkeypatch.setattr(codex_app, "time", SimpleNamespace(monotonic=lambda: 5.0))  # it started 5 seconds ago
    exe = "codex.exe"  # what the app's Codex is called, whichever computer runs the test
    wrapper = tmp_path / "bin" / exe
    wrapper.parent.mkdir()
    wrapper.write_text("")
    monkeypatch.setattr(agents.shutil, "which", lambda *a, **k: str(wrapper))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(codex_app, "_package", lambda: tmp_path / "OpenAI.Codex_1.0")
    codex_app.forget()
    assert codex_app.program() == [str(tmp_path / "OpenAI.Codex_1.0" / "app" / "resources" / "codex.exe")]
    monkeypatch.setattr(codex_app, "_package", lambda: None)
    codex_app.forget()
    assert codex_app.program() is None  # not the one on PATH: there it can be a wrapper for another computer
    installed = tmp_path / "local" / "OpenAI" / "Codex" / "bin" / "0.180" / exe
    installed.parent.mkdir(parents=True)
    installed.write_text("")
    codex_app.forget()
    assert codex_app.program() == [str(installed)]
    monkeypatch.setattr(codex_app, "WINDOWS", False)
    codex_app.forget()
    assert codex_app.program() is None
    codex_app.forget()


# ---- doctor and the list of connections

@pytest.fixture
def all_but_codex_app(core, ready, home, monkeypatch, tmp_path):  # noqa: F811
    """The rest of the setup is done, and agents run as the owner."""
    monkeypatch.setattr(isolation, "ROOT", tmp_path / "ccu")
    monkeypatch.setattr(isolation, "_admin_owned", lambda p: True)
    monkeypatch.setattr(agents, "command", lambda kind: [f"/bin/{kind}"] if kind in ("claude", "codex") else None)
    monkeypatch.setattr(listeners, "tailscale_exe", lambda: "tailscale")
    monkeypatch.setattr(listeners, "tailscale_ip", lambda: "100.64.0.9")
    isolation._cached = None
    service.get_broker()
    edit("hub", enabled=True)
    edit("any_folder", on=True)
    edit("agent_set", "codex-1", kind="codex", enabled=True)
    edit("pair_set", caller="claude-code", target="codex-1", mode="ask")
    edit("reduced_protection", on=True)
    yield core
    isolation._cached = None


def next_step(capsys):
    cli.print_next()
    return capsys.readouterr().out


def test_doctor_offers_it_only_while_codex_does_not_trust_the_hooks(all_but_codex_app, ready, home, capsys):
    out = next_step(capsys)
    assert "`ccu codex-app`" in out and "skip" in out and "`ccu sign-in`" in out  # and what comes after it
    looked = len(started(home))
    assert "`ccu codex-app`" in next_step(capsys) and len(started(home)) == looked  # it remembers
    codex_home("codex-1").mkdir(parents=True, exist_ok=True)
    (codex_home("codex-1") / "auth.json").write_text("{}")
    out = next_step(capsys)
    assert "`ccu codex-app`" in out and "everything else is set up" in out
    trust_all(all_but_codex_app, ready)
    out = next_step(capsys)
    assert "codex-app" not in out and "Everything is set up" in out


def test_doctor_does_not_wait_for_a_codex_that_does_not_answer(all_but_codex_app, home, capsys, monkeypatch):
    monkeypatch.setattr(codex_app, "SECONDS", 1)
    fake(home, ["hang"])
    began = time.monotonic()
    out = next_step(capsys)
    assert time.monotonic() - began < 8 and "codex-app" not in out and "Next:" in out
    began = time.monotonic()
    next_step(capsys)
    assert time.monotonic() - began < 0.5  # it doesn't try again at once


def test_doctor_looks_again_when_codex_s_files_change(all_but_codex_app, home, capsys):
    next_step(capsys)
    looked = len(started(home))
    (home / "config.toml").write_text((home / "config.toml").read_text() + "# changed\n")
    next_step(capsys)
    assert len(started(home)) == looked + 1


def codex_line(capsys):
    assert run("connect") == 0
    return next(x for x in capsys.readouterr().out.splitlines() if x.startswith("Codex"))


def test_the_list_of_connections_says_whether_codex_runs_the_hooks(core, ready, home, capsys):  # noqa: F811
    service.get_broker()
    line = codex_line(capsys)
    assert "get no messages yet" in line and "ccu codex-app" in line and "ask ccu first" not in line
    trust_all(core, ready)
    capsys.readouterr()
    line = codex_line(capsys)
    assert "its windows get messages" in line and "its windows ask ccu first" in line and "codex-app" not in line


def test_the_list_does_not_claim_messages_when_it_can_not_tell(core, ready, home, capsys, monkeypatch):  # noqa: F811
    service.get_broker()
    monkeypatch.setattr(codex_app, "program", lambda: None)  # a Codex terminal, or Linux: trusted with /hooks, or not
    line = codex_line(capsys)
    assert line.endswith("connected, its windows get messages and ask ccu first if Codex trusts ccu's hooks")


def test_the_list_says_when_codex_has_ccus_hooks_switched_off(core, ready, home, capsys):  # noqa: F811
    service.get_broker()
    trust_all(core, ready)
    fake(home, off=["Stop"])
    codex_app.forget()
    capsys.readouterr()
    line = codex_line(capsys)
    assert "get messages" not in line and "its windows ask ccu first" in line and "switched off" in line and "Stop" in line


# ---- what setup says

def test_connect_no_longer_sends_the_owner_to_hooks_in_a_window_they_do_not_have():
    said = " ".join(together.afterwards(["claude", "codex"], True, False))
    assert "`ccu codex-app`" in said and "ChatGPT app" in said


def test_the_skill_may_run_it_and_asks_the_owner_first():
    skill = cli.skill_source().read_text(encoding="utf-8")
    head = skill.split("---")[1]
    assert "Bash(ccu codex-app)" in head and "PowerShell(ccu codex-app)" in head
    assert "`ccu codex-app`" in skill and "themselves" in skill
    assert "background" in skill and "same ChatGPT account" in skill and "skip" in skill
    assert "| They say no, or a step can't work |" not in skill  # a no to something optional doesn't end setup
    assert "also on the phone" in skill

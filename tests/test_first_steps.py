"""From a fresh install to the first message: what is still missing, and the few commands that do it."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from claude_computer_use import cli
from claude_computer_use.hub import agents, connect, isolation, service, steps, workspace
from claude_computer_use.security import listeners, policy
from claude_computer_use.setup_tools import codex_home
from fakephone import Phone
from policyhelp import edit
from test_cli_core import answer, core, run  # noqa: F401 - core is a fixture


@pytest.fixture(autouse=True)
def here(tmp_path, monkeypatch):
    monkeypatch.setattr(isolation, "ROOT", tmp_path / "ccu")
    monkeypatch.setattr(isolation, "_admin_owned", lambda p: True)
    monkeypatch.setattr(agents, "command", lambda kind: [f"/bin/{kind}"] if kind in ("claude", "codex") else None)
    monkeypatch.setattr(listeners, "tailscale_exe", lambda: "tailscale")
    monkeypatch.setattr(listeners, "tailscale_ip", lambda: "100.64.0.9")
    isolation._cached = None
    yield
    isolation._cached = None


def project(at, name="My Site", commit=True):
    folder = at / name
    folder.mkdir()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    if commit:
        subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "commit", "-q", "--allow-empty", "-m", "one"], check=True)
    return folder


def apart(version=None):
    isolation.ROOT.mkdir(exist_ok=True)
    (isolation.ROOT / "isolated.json").write_text(json.dumps({"version": version or cli.__version__}))
    isolation._cached = None


def missing(core):  # noqa: F811
    return [s["id"] for s in steps.steps(core) if not s["done"]]


# ---- what is missing

def test_the_steps_are_done_one_after_the_other(core, tmp_path):  # noqa: F811
    assert missing(core) == ["phone", "agent", "account"]
    Phone().pair(core.registry)
    assert missing(core) == ["agent", "account"]
    edit("hub", enabled=True)
    edit("agent_set", "codex-1", kind="codex", enabled=True)
    edit("project_set", "site", path=str(tmp_path), enabled=True)
    assert missing(core) == ["agent", "account"]  # nobody may message it yet
    edit("pair_set", caller="claude-code", target="codex-1", mode="ask")
    assert missing(core) == ["account"]
    edit("project_remove", "site")
    assert missing(core) == ["agent", "account"]
    edit("any_folder", on=True)  # whoever starts an agent names the folder
    assert missing(core) == ["account"]
    apart()
    assert steps.steps(core)[-1] == {"id": "signin", "done": False, "agents": ["codex-1"]}
    isolation.note_signed_in("codex-1", "codex")
    assert missing(core) == []
    apart("0.0.1")
    assert missing(core) == ["account"]


def test_every_claude_code_shares_one_sign_in_and_forge_needs_none(core):  # noqa: F811
    for name, kind in (("claude", "claude"), ("claude-2", "claude"), ("forge", "forge"), ("codex-1", "codex")):
        edit("agent_set", name, kind=kind, enabled=True)
        edit("pair_set", caller="claude-code", target=name, mode="ask")
    apart()
    assert steps.steps(core)[-1]["agents"] == ["claude", "codex-1"]
    isolation.note_signed_in("claude-2", "claude")
    assert steps.steps(core)[-1]["agents"] == ["codex-1"]
    edit("agent_set", "codex-1", enabled=False)
    assert steps.steps(core)[-1]["done"] is True


def test_with_reduced_protection_agents_need_no_account(core):  # noqa: F811
    edit("reduced_protection", on=True)
    assert "account" not in missing(core) and "signin" not in missing(core)


@pytest.fixture
def as_owner(core):  # noqa: F811
    """Everything is set up, and agents run as the owner."""
    Phone().pair(core.registry)
    edit("hub", enabled=True)
    edit("any_folder", on=True)
    for name, kind in (("claude", "claude"), ("codex-1", "codex")):
        edit("agent_set", name, kind=kind, enabled=True)
        edit("pair_set", caller="claude-code", target=name, mode="ask")
    edit("reduced_protection", on=True)
    return core


def test_an_agent_that_runs_as_the_owner_has_their_sign_in_and_only_codex_needs_one(as_owner, monkeypatch, capsys):
    assert steps.steps(as_owner)[-2:] == [{"id": "account", "done": True}, {"id": "signin", "done": False, "agents": ["codex-1"]}]
    out = next_step(capsys)
    assert "`ccu sign-in`" in out and "isolate" not in out
    home, ran = codex_home("codex-1"), []

    def login(argv, env, **_):
        ran.append((argv, env["CODEX_HOME"]))
        (home / "auth.json").write_text("{}")
        return 0
    monkeypatch.setattr(cli.subprocess, "call", login)
    assert run("sign-in") == 0 and ran == [(["/bin/codex", "login"], str(home))]
    assert missing(as_owner) == []
    assert run("sign-in") == 0 and len(ran) == 1  # nobody is left
    assert run("sign-in", "codex-1") == 0 and len(ran) == 2  # unless the owner names one


def test_the_sign_in_says_what_it_is_for_and_that_it_can_be_skipped(as_owner, capsys):
    out = next_step(capsys)
    assert "in the background" in out and "same ChatGPT account" in out and "skip" in out and "`ccu sign-in`" in out


def test_a_sign_in_that_did_not_work_is_said(as_owner, monkeypatch, capsys):
    monkeypatch.setattr(cli.subprocess, "call", lambda *a, **k: 1)
    assert run("sign-in") == 1 and "codex-1 is not signed in" in capsys.readouterr().out
    assert missing(as_owner) == ["signin"]
    with pytest.raises(SystemExit, match="claude"):  # it has the owner's own
        run("sign-in", "claude")


def test_with_a_separate_user_the_sign_in_is_there(as_owner):
    apart()
    with pytest.raises(SystemExit, match="ccu isolate --sign-in codex-1"):
        run("sign-in", "codex-1")


def test_the_sign_in_finds_the_screen_on_linux(as_owner, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":7")
    seen = {}
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env, **_: seen.update(env) or 1)
    run("sign-in")
    assert seen["DISPLAY"] == ":7"


def test_after_an_update_agents_do_not_fall_back_to_the_owner(as_owner, capsys):
    """Somebody can have both from before. They never said that agents run as them from now on."""
    runner = service.RunnerProcess(service.get_broker(), port=1)
    assert runner.wanted()
    apart("0.0.1")
    assert not runner.wanted() and "account" in missing(as_owner)
    hub = cli._core("GET", "/v1/state")["hub"]
    assert hub["renew"] and not hub["isolated"]
    out = next_step(capsys)
    assert "updated" in out and "`ccu isolate`" in out and "sign-in" not in out
    with pytest.raises(service.HubError, match="ccu was updated"):
        service.get_broker()._may("claude-code", "codex-1")
    apart()
    assert not cli._core("GET", "/v1/state")["hub"]["renew"]


def test_a_renewal_that_fails_does_not_bring_it_back_either(as_owner, monkeypatch):
    def fails(port, copy=True):
        (isolation.ROOT / "isolated.json").unlink(missing_ok=True)  # as the real one does first
        raise RuntimeError("no")
    isolates(monkeypatch)
    monkeypatch.setattr(isolation, "isolate", fails)
    with pytest.raises(RuntimeError):
        run("isolate")
    assert policy.load_policy()["hub"]["reduced_protection"]  # there was no separate user, so all is as before
    apart("0.0.1")
    with pytest.raises(RuntimeError):
        run("isolate")
    assert not policy.load_policy()["hub"]["reduced_protection"]


def test_without_the_separate_user_agents_run_as_the_owner_only_if_they_say_so_again(as_owner, monkeypatch, capsys):
    isolates(monkeypatch)
    monkeypatch.setattr(isolation, "undo", lambda: (isolation.ROOT / "isolated.json").unlink(missing_ok=True))
    assert run("isolate", "--undo") == 0 and policy.load_policy()["hub"]["reduced_protection"]  # there was none to remove
    apart()
    assert run("isolate", "--undo") == 0 and not policy.load_policy()["hub"]["reduced_protection"]
    assert "ccu connect --run-as me" in capsys.readouterr().out and "account" in missing(as_owner)


def test_grok_is_shut_out_before_the_separate_user_is_made(as_owner, monkeypatch):
    """The server that runs as the owner has the port which the one of the separate user needs."""
    did, fetch = isolates(monkeypatch), cli._fetch
    monkeypatch.setattr(cli, "_fetch", lambda *a: did.append(a[1:3]) or fetch(*a))
    assert run("isolate") == 0
    assert did.index(("/v1/remote", {"on": False})) < did.index("accounts")


def test_a_separate_user_ends_that_agents_run_as_the_owner(as_owner, monkeypatch, capsys):
    """Or the next update of ccu, after which the separate user has to be renewed, would quietly bring that back."""
    isolates(monkeypatch)
    assert run("isolate") == 0
    assert not policy.load_policy()["hub"]["reduced_protection"]


def test_the_app_gets_the_steps_with_everything_else(core):  # noqa: F811
    service.get_broker()
    assert cli._core("GET", "/v1/state")["steps"] == steps.steps(core)


def next_step(capsys):
    cli.print_next()
    out = capsys.readouterr().out
    assert out.count("Next:") == 1
    return out


def test_doctor_ends_with_the_one_thing_to_do_next(core, capsys, monkeypatch, tmp_path):  # noqa: F811
    service.get_broker()
    monkeypatch.setattr(listeners, "tailscale_exe", lambda: None)
    out = next_step(capsys)
    assert "Tailscale" in out and "\\" not in out  # a path with backslashes does not survive Bash
    monkeypatch.setattr(listeners, "tailscale_exe", lambda: "tailscale")
    monkeypatch.setattr(listeners, "tailscale_ip", lambda: None)
    out = next_step(capsys)
    assert "Tailscale" in out and "pair-phone" not in out
    monkeypatch.setattr(listeners, "tailscale_ip", lambda: "100.64.0.9")
    out = next_step(capsys)
    assert "ccu pair-phone" in out and "/releases/latest/download/ccu.apk" in out
    Phone().pair(core.registry)
    monkeypatch.setattr(connect, "found", lambda: {"codex": True, "cursor": True, "forge": False})
    out = next_step(capsys)
    assert "Claude Code, Codex, Cursor." in out and "`ccu connect claude codex cursor --messages ask`" in out
    assert "older" not in out  # nobody has to choose one
    monkeypatch.setattr(connect, "found", lambda: {"codex": False, "cursor": False, "forge": False})
    assert "`ccu connect claude --messages ask`" in next_step(capsys)
    edit("hub", enabled=True)
    edit("agent_set", "codex-1", kind="codex", enabled=True)
    edit("project_set", "site", path=str(tmp_path), enabled=True)
    edit("pair_set", caller="claude-code", target="codex-1", mode="ask")
    out = next_step(capsys)
    assert "`ccu isolate`" in out and "`ccu connect --run-as me`" in out  # both, because it is the owner's choice
    apart("0.0.1")
    out = next_step(capsys)
    assert "ccu isolate" in out and "updated" in out
    apart()
    out = next_step(capsys)
    assert "ccu isolate" in out and "codex-1" in out
    isolation.note_signed_in("codex-1", "codex")
    cli.print_next()
    out = capsys.readouterr().out
    assert "Next:" not in out and "new Claude Code window" in out


def test_doctor_says_nothing_about_next_steps_when_the_server_is_down(monkeypatch, capsys):
    def down(*a, **k):
        raise ConnectionError
    monkeypatch.setattr(cli, "_core", down)
    cli.print_next()
    assert "Next:" in (out := capsys.readouterr().out) and "ccu setup" in out


# ---- who may be messaged, and where, in one approval

def test_one_approval_sets_up_everything_for_the_first_agents(core, tmp_path, capsys):  # noqa: F811
    phone, folder = Phone(), project(tmp_path)
    phone.pair(core.registry)
    t = answer(core, phone, phone.approve)
    assert run("agent", "add", "codex", "claude", "--folder", str(folder)) == 0
    t.join()
    hub = policy.load_policy()["hub"]
    assert hub["enabled"] is True and core.waiting() == []
    assert {n: (a["kind"], a["enabled"]) for n, a in hub["agents"].items()} == {
        "codex-1": ("codex", True), "claude": ("claude", True)}
    assert hub["pairs"] == {"claude-code>codex-1": "ask", "claude-code>claude": "ask"}
    assert hub["projects"] == {"my-site": {"enabled": True, "tests": [], "path": str(folder.resolve())}}


def test_asking_again_changes_nothing_and_never_makes_a_choice_stricter(core, tmp_path, capsys):  # noqa: F811
    phone, folder = Phone(), project(tmp_path)
    phone.pair(core.registry)
    t = answer(core, phone, phone.approve)
    run("agent", "add", "codex", "--folder", str(folder))
    t.join()
    edit("pair_set", caller="claude-code", target="codex-1", mode="allow")
    before = policy.load_policy()["hub"]
    capsys.readouterr()
    assert run("agent", "add", "codex", "--folder", str(folder)) == 0
    assert "already" in capsys.readouterr().out and policy.load_policy()["hub"] == before
    t = answer(core, phone, phone.approve)
    assert run("agent", "add", "claude", "--folder", str(project(tmp_path, "my site!"))) == 0
    t.join()
    hub = policy.load_policy()["hub"]
    assert set(hub["projects"]) == {"my-site", "my-site-2"} and hub["pairs"]["claude-code>codex-1"] == "allow"


def test_an_agent_that_was_turned_off_is_turned_on_again_under_its_own_name(core, tmp_path):  # noqa: F811
    phone, folder = Phone(), project(tmp_path)
    phone.pair(core.registry)
    edit("agent_set", "work", kind="codex", label="Work", enabled=False)
    t = answer(core, phone, phone.approve)
    assert run("agent", "add", "codex", "--folder", str(folder)) == 0
    t.join()
    agents_now = policy.load_policy()["hub"]["agents"]
    assert agents_now == {"work": {"kind": "codex", "label": "Work", "enabled": True}}


def test_a_folder_that_would_fail_later_is_refused_at_once(core, tmp_path):  # noqa: F811
    Phone().pair(core.registry)
    (tmp_path / "plain").mkdir()
    for folder, why in ((tmp_path / "gone", "no folder"), (tmp_path / "plain", "not a Git project"),
                        (project(tmp_path, "empty", commit=False), "no commits")):
        with pytest.raises(SystemExit, match=why):
            run("agent", "add", "codex", "--folder", str(folder))
    assert core.waiting() == [] and policy.load_policy()["hub"]["agents"] == {}


def test_the_same_check_answers_the_app(tmp_path):
    assert workspace.folder_problem(str(project(tmp_path))) is None
    assert "no folder" in workspace.folder_problem(str(tmp_path / "gone"))
    assert "not a Git project" in workspace.folder_problem(str(tmp_path))


def test_looking_at_a_folder_starts_no_program_that_its_own_settings_name(tmp_path):
    """Git fetches what a partial copy is missing, and the project says with which program."""
    folder, ran = project(tmp_path), tmp_path / "ran"
    for k, v in (("core.repositoryformatversion", "1"), ("extensions.partialClone", "origin"), ("remote.origin.promisor", "true"),
                 ("remote.origin.url", "ssh://files.example/x"), ("core.sshCommand", f"echo ran > '{ran.as_posix()}' #")):
        subprocess.run(["git", "-C", str(folder), "config", k, v], check=True)
    (folder / ".git" / "HEAD").write_text("1" * 40 + "\n")
    assert "no commits" in workspace.folder_problem(str(folder)) and not ran.exists()


@pytest.mark.parametrize("share", ["\\\\files.example\\team\\x", "//files.example/team/x", "\\/files.example/team/x", "\\\\?\\UNC\\files.example\\team\\x"])
def test_a_share_on_another_computer_is_refused_before_anything_looks_for_it(core, desk, monkeypatch, share):  # noqa: F811
    """Looking for it sends its name there, and on Windows the owner's sign-in too."""
    Phone().pair(core.registry)
    looked, real = [], Path.resolve

    def resolve(self, *a, **k):
        if "files.example" not in str(self):
            return real(self, *a, **k)
        looked.append(str(self))
        return self
    monkeypatch.setattr(Path, "resolve", resolve)
    with pytest.raises(SystemExit, match="on this computer"):
        run("connect", "codex", "--folder", share)
    assert desk.post("/v1/folder", json={"path": share}).status_code == 400
    assert desk.post("/v1/team", json={"kinds": ["codex"], "folder": share}).status_code == 400
    assert looked == [] and core.waiting() == []


def test_an_agent_that_is_not_installed_is_named_with_its_install_command(core, tmp_path, monkeypatch):  # noqa: F811
    Phone().pair(core.registry)
    monkeypatch.setattr(agents, "command", lambda kind: None)
    with pytest.raises(SystemExit, match="Codex is not installed") as said:
        run("agent", "add", "codex", "--folder", str(project(tmp_path)))
    assert ("winget install " if sys.platform == "win32" else "npm install ") in str(said.value) and "\\" not in str(said.value)


def test_only_agents_ccu_knows_can_be_added_with_a_folder(core, tmp_path):  # noqa: F811
    with pytest.raises(SystemExit, match="codex, claude, cursor"):
        run("agent", "add", "gemini", "--folder", str(project(tmp_path)))


# ---- the same, asked for in the app

@pytest.fixture
def desk(core):  # noqa: F811
    from starlette.testclient import TestClient

    import signed
    from claude_computer_use import server

    web = TestClient(server.app, headers={"host": "127.0.0.1:8830"})
    web.auth = signed.As("desktop")
    return web


def test_the_app_can_check_a_folder_when_it_is_chosen(desk, tmp_path):
    folder = project(tmp_path)
    assert desk.post("/v1/folder", json={"path": str(folder)}).json() == {
        "path": str(folder.resolve()), "name": "my-site", "problem": None}
    edit("project_set", "my-site", path=str(tmp_path), enabled=True)
    assert desk.post("/v1/folder", json={"path": str(folder)}).json()["name"] == "my-site-2"  # that name is taken
    assert desk.post("/v1/folder", json={"path": str(tmp_path)}).json()["name"] == "my-site"  # it has one already
    gone = desk.post("/v1/folder", json={"path": str(tmp_path / "gone")}).json()
    assert gone["problem"] == "There is no folder there"
    for bad in ({}, {"path": 5}, {"path": ""}, {"path": "music"}, {"path": "a\0b"}):
        assert desk.post("/v1/folder", json=bad).status_code == 400, bad


def test_the_app_asks_for_the_first_agents_in_one_approval(core, desk, tmp_path):  # noqa: F811
    phone, folder = Phone(), project(tmp_path)
    phone.pair(core.registry)
    body = {"kinds": ["codex"], "folder": str(folder)}
    asked = desk.post("/v1/team", json=body).json()
    assert asked["status"] == "awaiting_approval" and [w["id"] for w in core.waiting()] == [asked["id"]]
    phone.approve(core, asked["id"])
    hub = policy.load_policy()["hub"]
    assert hub["pairs"] == {"claude-code>codex-1": "ask"} and list(hub["projects"]) == ["my-site"]
    assert desk.post("/v1/team", json=body).json() == {"status": "done", "nothing": True} and core.waiting() == []


def test_what_can_not_work_is_refused_in_the_app_too(core, desk, tmp_path, monkeypatch):  # noqa: F811
    Phone().pair(core.registry)
    (tmp_path / "plain").mkdir()
    ask = lambda kinds, folder: desk.post("/v1/team", json={"kinds": kinds, "folder": str(folder)})  # noqa: E731
    assert "not a Git project" in ask(["codex"], tmp_path / "plain").json()["error"]
    for kinds in ([], ["cursor"], "codex", [["codex"]], None):
        assert ask(kinds, project(tmp_path, f"p{kinds}".replace("'", ""))).status_code == 400, kinds
    monkeypatch.setattr(agents, "command", lambda kind: None)
    r = ask(["codex"], project(tmp_path))
    assert r.status_code == 400 and "Codex is not installed" in r.json()["error"]
    assert core.waiting() == []


# ---- the phone

def test_the_code_is_shown_in_the_app_and_never_in_the_terminal(core, monkeypatch, capsys):  # noqa: F811
    opened = []
    monkeypatch.setattr(cli, "_app", lambda: ["the-app"])
    monkeypatch.setattr(cli, "open_app", lambda page: opened.append(page) or Phone().pair(core.registry))
    monkeypatch.setattr(cli, "_ask_core", lambda method, path, body=None: cli._core(method, path, body)
                        if path != "/v1/pair/start" else pytest.fail("made a code"))
    assert run("pair-phone") == 0
    out = capsys.readouterr().out
    assert opened == ["phones"] and "Paired with" in out and "ccu://" not in out and "█" not in out


def test_pairing_says_first_that_tailscale_is_off(core, monkeypatch):  # noqa: F811
    monkeypatch.setattr(listeners, "tailscale_ip", lambda: None)
    monkeypatch.setattr(cli, "_app", lambda: ["the-app"])
    monkeypatch.setattr(cli, "open_app", lambda page: pytest.fail("opened"))
    with pytest.raises(SystemExit, match="Tailscale"):
        run("pair-phone")


def test_the_code_can_still_be_shown_here(core, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(cli, "_app", lambda: ["the-app"])
    assert run("pair-phone", "--here", "--no-wait") == 0
    assert "ccu://pair?" in capsys.readouterr().out


def test_without_the_app_the_code_is_not_given_to_a_program_that_reads_along(core, monkeypatch, capsys):  # noqa: F811
    """Whoever has it first is the owner's first phone."""
    monkeypatch.setattr(cli, "_app", lambda: None)
    monkeypatch.setattr(cli, "_ask_core", lambda method, path, body=None: cli._core(method, path, body)
                        if path != "/v1/pair/start" else pytest.fail("made a code"))
    with pytest.raises(SystemExit, match="opens a terminal"):
        run("pair-phone")
    assert "ccu://" not in capsys.readouterr().out


# ---- the agents' own account

@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    cli.cfgmod.load_config()
    yield
    policy._cache = None


def test_isolate_asks_windows_itself_and_waits(home, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr(cli, "_elevated", lambda: False)
    monkeypatch.setattr(cli, "_as_admin", lambda argv: asked.append(argv) or 0)
    assert run("isolate") == 0 and run("isolate", "--sign-in", "claude") == 0 and run("isolate", "--undo") == 0
    assert asked == [["isolate"], ["isolate", "--sign-in", "claude"], ["isolate", "--undo"]]
    monkeypatch.setattr(cli, "_as_admin", lambda argv: 1)
    assert run("isolate") == 1


def test_saying_no_to_windows_changes_nothing(home, monkeypatch):
    monkeypatch.setattr(cli, "IS_WIN", True)
    monkeypatch.setattr(cli, "_elevated", lambda: False)
    monkeypatch.setattr(cli, "_runas", lambda *a: None)
    with pytest.raises(SystemExit, match="Nothing was changed"):
        run("isolate")


def isolates(monkeypatch, signs_in=lambda name: None):
    did = []

    def sign_in(passwords, name, kind):
        did.append(name)
        signs_in(name)

    monkeypatch.setattr(cli, "_elevated", lambda: True)
    monkeypatch.setattr(isolation, "isolate", lambda port, copy=True: apart() or did.append("accounts") or {"ccu-agents": "pw"})
    monkeypatch.setattr(isolation, "sign_in", sign_in)
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True, raising=False)
    return did


def down(*_):
    raise ConnectionError("no server here")


def test_one_window_makes_the_account_and_signs_in_to_every_agent(home, monkeypatch, capsys):
    did = isolates(monkeypatch)
    monkeypatch.setattr(cli, "_fetch", down)
    edit("agent_set", "codex-1", kind="codex", enabled=True)
    edit("agent_set", "claude", kind="claude", enabled=True)
    edit("agent_set", "claude-2", kind="claude", enabled=True)
    edit("agent_set", "old", kind="codex", enabled=False)
    assert run("isolate") == 0
    assert did == ["accounts", "claude", "codex-1"]  # Claude's code is typed, so nothing else may listen before it
    assert isolation.signed_in() == ["claude", "codex-1"]
    did.clear()
    assert run("isolate") == 0 and did == ["accounts"]  # an update of ccu needs no new sign-in
    assert run("isolate", "--sign-in", "codex-1") == 0 and did[-1] == "codex-1"


def test_a_sign_in_that_fails_does_not_stop_the_others(home, monkeypatch, capsys):
    def fails(name):
        if name == "claude":
            raise OSError("claude was not signed in. Run the same command to try again")

    did = isolates(monkeypatch, fails)
    monkeypatch.setattr(cli, "_fetch", down)
    edit("agent_set", "claude", kind="claude", enabled=True)
    edit("agent_set", "codex-1", kind="codex", enabled=True)
    assert run("isolate") == 1
    assert did == ["accounts", "claude", "codex-1"] and isolation.signed_in() == ["codex-1"]
    assert "claude was not signed in" in capsys.readouterr().out


# ---- the skill, so that "set up ccu" is enough in any Claude

def test_setup_leaves_a_skill_behind_and_uninstall_takes_it_away(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    skill = tmp_path / "claude" / "skills" / "ccu" / "SKILL.md"
    cli.install_skill()
    text = skill.read_text(encoding="utf-8")
    assert text.startswith("---\nname: ccu\n") and "description: Use when" in text and "ccu doctor" in text
    skill.write_text(text + "an older one", encoding="utf-8")
    cli.install_skill()
    assert skill.read_text(encoding="utf-8") == text
    cli.remove_skill()
    assert not skill.parent.exists()


def test_a_skill_of_the_owner_with_that_name_is_left_alone(home, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    skill = tmp_path / "claude" / "skills" / "ccu" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("mine")
    cli.install_skill()
    cli.remove_skill()
    assert skill.read_text() == "mine" and "your own" in capsys.readouterr().out


def test_ccu_is_added_with_the_real_claude_and_not_with_a_wrapper_on_path(home, tmp_path, monkeypatch):
    exe = "claude.exe" if sys.platform == "win32" else "claude"
    wrapper, real = tmp_path / "bin" / exe, tmp_path / "real" / exe
    for f in (wrapper, real):
        f.parent.mkdir()
        f.write_text("")
        f.chmod(0o755)
    monkeypatch.setenv("PATH", str(wrapper.parent))
    monkeypatch.setattr(agents, "command", lambda kind: [str(real)] if kind == "claude" else None)
    assert cli._claude() == str(real)  # a wrapper can send the command to another computer
    monkeypatch.setattr(agents, "command", lambda kind: None)
    assert Path(cli._claude()) == wrapper  # installed in a way we don't know


def test_every_command_the_skill_and_the_readme_block_name_exists():

    parser = cli.build_parser()
    known = next(a for a in parser._actions if a.dest == "cmd").choices
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    for text in (cli.skill_source().read_text(encoding="utf-8"), readme):
        named = set(re.findall(r"`ccu ([a-z-]+)", text))
        assert named and named <= set(known), named - set(known)

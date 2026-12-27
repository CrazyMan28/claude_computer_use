"""Finding agents on this computer, and the fixed list of things setup may run."""

import json
import os
import sys
import threading
from pathlib import Path

import pytest

from claude_computer_use import setup_tools as st
from claude_computer_use.security import policy
from policyhelp import edit


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A pretend computer: which programs exist and what they answer."""
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    ran, answers = [], {}

    def run(argv, env=None):
        ran.append((argv, env or {}))
        for key, value in answers.items():
            if key in " ".join(argv):
                return value(env or {}) if callable(value) else value
        return None

    found = {"claude": ["C:\\c\\claude.exe"], "codex": ["C:\\x\\codex.exe"]}
    monkeypatch.setattr(st, "_run", run)
    monkeypatch.setattr(st, "agent_command", lambda kind: found.get(kind))
    monkeypatch.setattr(st, "_which", lambda name: f"C:\\{name}.exe" if name in found else None)
    monkeypatch.setattr(st, "_apps", lambda: found.get("apps", {}))
    s = st.Setup(extension_connected=lambda: True)
    s.found, s.answers, s.ran = found, answers, ran
    yield s
    policy._cache = None


def item(setup, id_):
    return next(i for i in setup.scan()["items"] if i["id"] == id_)


def test_finds_cli_and_app_separately(box):
    box.found["apps"] = {"claude_app": "1.2", "forge_app": None}
    box.answers["claude.exe --version"] = "2.1.354 (Claude Code)"
    box.answers["auth status"] = json.dumps({"loggedIn": True, "email": "me@x.y"})
    cli, app = item(box, "claude"), item(box, "claude_app")
    assert (cli["type"], cli["found"], cli["version"], cli["signed_in"]) == ("cli", True, "2.1.354", True)
    assert (app["type"], app["found"]) == ("app", True)
    assert "me@x.y" not in json.dumps(box.scan())


def test_missing_tool_offers_only_its_install(box):
    del box.found["claude"]
    i = item(box, "claude")
    assert i["found"] is False and [a["id"] for a in i["actions"]] == ["install_claude"]
    assert i["actions"][0]["command"]  # shown to the owner before they click


def test_each_codex_account_has_its_own_sign_in(box):
    edit("agent_set", "codex-work", kind="codex", label="Codex (work)")
    edit("agent_set", "codex-home", kind="codex", label="Codex (home)")
    box.answers["login status"] = lambda env: "Logged in using ChatGPT" if "codex-work" in env["CODEX_HOME"] else None
    assert item(box, "codex:codex-work")["signed_in"] is True
    home = item(box, "codex:codex-home")
    assert home["signed_in"] is False and home["actions"][0]["id"] == "signin_codex:codex-home"


def test_broken_tools_do_not_break_the_scan(box):
    box.answers["auth status"] = "not json"
    box.answers["claude.exe --version"] = ""
    i = item(box, "claude")
    assert i["found"] is True and i["signed_in"] is None


@pytest.mark.parametrize("bad", ["", "nope", "install_claude; calc", "signin_codex:../../x", "signin_codex:ghost"])
def test_only_listed_actions_can_run(box, monkeypatch, bad):
    monkeypatch.setattr(st, "_open", lambda *a, **k: pytest.fail("ran something"))
    with pytest.raises(ValueError):
        box.start(bad)


def test_an_action_runs_once_at_a_time_and_reports_back(box, monkeypatch):
    class P:
        code = None

        def poll(self):
            return self.code

    p, calls = P(), []
    monkeypatch.setattr(st, "_open", lambda argv, env, cwd: calls.append((argv, env)) or p)
    del box.found["claude"]
    box.start("install_claude")
    with pytest.raises(ValueError, match="already"):
        box.start("install_claude")
    assert item(box, "claude")["busy"] is True
    p.code = 1
    i = item(box, "claude")
    assert i["busy"] is False and "failed" in i["last_result"].lower()
    assert len(calls) == 1 and isinstance(calls[0][0], list)


def test_claude_code_is_opened_with_the_skill_and_nothing_else(box, monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cc"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-for-a-window")
    opened, over = [], [None]
    window = type("Window", (), {"poll": lambda self: over[0]})()
    monkeypatch.setattr(st, "_open", lambda *a: opened.append(a) or window)
    box.start("setup_claude")
    (argv, env, at), = opened
    assert argv == ["C:\\c\\claude.exe", "/ccu"]
    assert at == tmp_path / "data" / "claude" and list(at.iterdir()) == []  # no project of theirs, and nothing in it
    path = env["PATH"].split(os.pathsep)
    assert set(env) == {"CLAUDE_CONFIG_DIR", "PATH"} and path[-1] == str(Path(sys.executable).parent)
    assert str(Path(argv[0]).parent) in path  # or ccu doctor, which it runs, says that Claude Code is missing
    assert "`ccu doctor`" in (tmp_path / "cc/skills/ccu/SKILL.md").read_text(encoding="utf-8")
    assert box.scan()["open"] is True
    with pytest.raises(ValueError, match="open already"):
        box.start("setup_claude")
    over[0] = 0
    assert box.scan()["open"] is False
    (at / ".mcp.json").write_text("{}")
    box.start("setup_claude")
    assert len(opened) == 2 and opened[1][2] != at and list(opened[1][2].iterdir()) == []  # the page says it is empty


def test_another_skill_with_that_name_is_not_started_as_if_it_were_ours(box, monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cc"))
    monkeypatch.setattr(st, "_open", lambda *a: pytest.fail("opened something"))
    skill = tmp_path / "cc" / "skills" / "ccu" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("mine")
    with pytest.raises(ValueError, match="another skill"):
        box.start("setup_claude")
    assert skill.read_text() == "mine"


def test_the_page_hears_about_it_when_a_window_closes(box, monkeypatch):
    closed, heard = threading.Event(), threading.Event()
    window = type("Window", (), {"poll": lambda self: 0 if closed.is_set() else None, "wait": lambda self: closed.wait(5)})()
    monkeypatch.setattr(st, "_open", lambda *a: window)
    del box.found["claude"]
    st.Setup(changed=heard.set).start("install_claude")
    assert not heard.wait(0.2)
    closed.set()
    assert heard.wait(5)


def test_without_claude_code_there_is_nothing_to_open(box, monkeypatch):
    monkeypatch.setattr(st, "_open", lambda *a: pytest.fail("opened something"))
    del box.found["claude"]
    with pytest.raises(ValueError, match="Claude Code is not installed"):
        box.start("setup_claude")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows package list")
def test_windows_installs_pin_the_exact_package(box):
    for argv in st.INSTALLS.values():
        assert argv[1] == "install" and "--exact" in argv and "--source" in argv


def test_forge_says_whether_it_is_connected(box, monkeypatch):
    box.found["apps"] = {"forge_app": None}
    monkeypatch.setattr(st.forge, "paired", lambda: False)
    assert item(box, "forge_app")["signed_in"] is False
    box._cache = (0.0, [])
    monkeypatch.setattr(st.forge, "paired", lambda: True)
    assert item(box, "forge_app")["signed_in"] is True
    box._cache = (0.0, [])
    box.found["apps"] = {}
    assert item(box, "forge_app")["signed_in"] is None

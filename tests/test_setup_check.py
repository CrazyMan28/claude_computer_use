"""`ccu setup` must prove the new server works, or say it failed."""

import argparse
import threading
import time

import pytest
import uvicorn

from claude_computer_use import __version__, cli
from claude_computer_use import config as cfg
from claude_computer_use.security import policy


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    yield tmp_path
    policy._cache = None


def setup(monkeypatch, problem=None, started=True, no_claude=True):
    monkeypatch.setattr(cli, "stop_server", lambda: False)
    monkeypatch.setattr(cli, "choose_port", lambda p: p)
    monkeypatch.setattr(cli, "close_files", lambda: False)
    monkeypatch.setattr(cli, "start_server", lambda port: started)
    monkeypatch.setattr(cli, "server_problem", lambda port, token: problem)
    return cli.cmd_setup(argparse.Namespace(port=None, rotate_token=False, no_autostart=True, no_claude=no_claude,
                                            no_chrome=True, no_open=True))


def test_setup_succeeds_only_when_a_tool_call_worked(home, monkeypatch, capsys):
    assert setup(monkeypatch) == 0
    assert setup(monkeypatch, problem="an older ccu is still running") == 1
    out = capsys.readouterr().out
    assert "an older ccu is still running" in out
    assert out.count("Done.") == 1


def test_setup_says_that_claude_code_has_ccu_only_when_it_does(home, monkeypatch, capsys):
    monkeypatch.setattr(cli, "install_skill", lambda: True)
    monkeypatch.setattr(cli, "register_claude", lambda port, token: True)
    assert setup(monkeypatch, no_claude=False) == 0
    assert "from now on have ccu" in capsys.readouterr().out
    monkeypatch.setattr(cli, "register_claude", lambda port, token: False)
    assert setup(monkeypatch, no_claude=False) == 0  # ccu itself works, and the installer must not take it back
    out = capsys.readouterr().out
    assert "from now on have ccu" not in out and "Claude Code doesn't have ccu yet" in out


def test_setup_fails_when_the_server_does_not_start(home, monkeypatch):
    assert setup(monkeypatch, started=False) == 1


def test_an_old_server_on_the_port_is_a_problem(monkeypatch):
    monkeypatch.setattr(cli, "health", lambda port, timeout=2.0: {"service": "ccu", "version": "0.0.1"})
    assert "0.0.1" in cli.server_problem(1, "t")


def test_a_real_server_answers_a_real_tool_call(home, monkeypatch):
    from claude_computer_use import server
    from test_public_process import free_port

    port = free_port()
    cfg.save_config({"port": port})
    for sessions in (server.mcp.session_manager, server.runs_app):
        monkeypatch.setattr(sessions, "_has_started", False)  # another test may have run it
    s = uvicorn.Server(uvicorn.Config(server.app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=s.run, daemon=True)
    t.start()
    end = time.time() + 10
    while not cli.health(port) and time.time() < end:
        time.sleep(0.1)
    assert cli.health(port)["version"] == __version__
    assert cli.server_problem(port, cfg.get_bearer_token()) is None
    assert cli.server_problem(port, "wrong") is not None
    s.should_exit = True
    t.join(10)


def test_linux_starts_ccu_at_login(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(cli, "IS_WIN", False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_script", lambda n: f"/home/a b/bin/{n}")
    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli, "_run", lambda cmd, **k: ran.append(cmd) or argparse.Namespace(returncode=0, stderr=""))
    cli.install_autostart()
    unit = tmp_path / "systemd/user/ccu.service"
    text = unit.read_text()
    assert 'ExecStart="/home/a b/bin/ccu" serve' in text
    assert "WantedBy=default.target" in text
    assert ran == [["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "ccu.service"]]
    cli.remove_autostart()
    assert not unit.exists()

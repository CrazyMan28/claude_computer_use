"""The command line goes through core like everything else."""

import sys
import threading
import time

import pytest
from starlette.testclient import TestClient

from claude_computer_use import cli, config as cfg
from claude_computer_use.security import core as coremod
from claude_computer_use.security import policy
import signed
from fakephone import Phone


@pytest.fixture
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    from claude_computer_use import server

    web = TestClient(server.app, headers={"host": "127.0.0.1:8830"})
    web.auth = signed.As("desktop")

    def fetch(method, path, body=None, timeout=10):
        r = web.request(method, path, json=body)
        if r.status_code >= 400:
            raise SystemExit(f"ccu: {r.json()['error']}")
        return r.content

    monkeypatch.setattr(cli, "_fetch", fetch)
    monkeypatch.setattr(cli, "POLL_SECONDS", 0.02)
    yield coremod.get_core()
    policy._cache = None


def run(*argv):
    args = cli.build_parser().parse_args(list(argv))
    return args.fn(args)


def answer(core, phone, how):
    """Act as the owner: answer the first request that shows up."""
    def go():
        for _ in range(200):
            w = core.waiting()
            if w:
                return how(core, w[0]["id"])
            time.sleep(0.01)
    t = threading.Thread(target=go)
    t.start()
    return t


def test_lock_is_instant_and_works_with_the_server_down(core, monkeypatch, capsys):
    def down(*a, **k):
        raise ConnectionError
    monkeypatch.setattr(cli, "_core", down)
    assert run("lock") == 0
    assert policy.load_policy()["kill_switch"] is True
    with pytest.raises(SystemExit, match="ccu start"):
        run("unlock")
    assert policy.load_policy()["kill_switch"] is True


def test_unlock_waits_for_the_phone(core, capsys):
    phone = Phone()
    phone.pair(core.registry)
    run("lock")
    t = answer(core, phone, phone.approve)
    assert run("unlock") == 0
    t.join()
    assert policy.load_policy()["kill_switch"] is False
    assert "phone" in capsys.readouterr().out


def test_client_token_is_shown_only_once_approved(core, capsys):
    phone = Phone()
    phone.pair(core.registry)
    t = answer(core, phone, phone.deny)
    assert run("client", "add", "grok") == 1
    t.join()
    assert "ccu_" not in capsys.readouterr().out
    t = answer(core, phone, phone.approve)
    assert run("client", "add", "grok") == 0
    t.join()
    token = next(w for w in capsys.readouterr().out.split() if w.startswith("ccu_"))
    assert policy.resolve_client(token, "127.0.0.1", {}).name == "grok"


def test_turning_a_client_off_needs_no_phone(core):
    assert run("client", "set", "claude-code", "--disable") == 0
    assert policy.load_policy()["clients"]["claude-code"]["enabled"] is False


def test_pair_phone_prints_a_scannable_code(core, monkeypatch, capsys):
    from claude_computer_use.security import listeners
    monkeypatch.setattr(listeners, "tailscale_ip", lambda: "100.64.0.9")
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    assert run("pair-phone", "--no-wait") == 0
    out = capsys.readouterr().out
    assert "ccu://pair?" in out and "100.64.0.9" in out and "█" in out


def test_pair_phone_explains_when_tailscale_is_off(core, monkeypatch):
    from claude_computer_use.security import listeners
    monkeypatch.setattr(listeners, "tailscale_ip", lambda: None)
    with pytest.raises(SystemExit, match="Tailscale"):
        run("pair-phone", "--no-wait")


def test_reset_phones_needs_an_administrator(core, monkeypatch):
    Phone().pair(core.registry)
    monkeypatch.setattr(cli, "_elevated", lambda: False)
    with pytest.raises(SystemExit, match="administrator"):
        run("reset-phones")
    monkeypatch.setattr(cli, "_elevated", lambda: True)
    assert run("reset-phones") == 0
    assert core.registry.list() == [] and policy.load_policy()["kill_switch"] is True


def test_remote_on_waits_for_the_phone_and_prints_the_address(core, capsys):
    from claude_computer_use.hub import access
    from policyhelp import edit
    from test_remote import Tail

    phone = Phone()
    phone.pair(core.registry)
    edit("hub", enabled=True)
    r, tail = access.get_remote(), Tail()
    assert run("remote", "status") == 0 and "separate user" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="separate user"):
        run("remote", "on")
    r.isolated, r._tailscale, r._spawn, r._settle = lambda: True, tail.run, tail.spawn, 0
    r.config()
    answer(core, phone, phone.approve)
    assert run("remote", "on", "--for", "30") == 0
    assert "https://pc.tail.ts.net/mcp" in capsys.readouterr().out
    assert run("remote", "off") == 0 and not r.on
    answer(core, phone, phone.deny)
    assert run("remote", "on") == 1 and not r.on


@pytest.mark.parametrize("new,polls", [("", 45), ("Tailscale is off", 5)])
def test_remote_on_waits_as_long_as_the_start_may_take_and_no_longer(core, monkeypatch, capsys, new, polls):
    """The server that Grok talks to can take half a minute, and the tunnel another ten seconds."""
    asked = []

    def ask(method, *_):
        if method == "POST":
            return {}
        asked.append(1)
        late = len(asked) > polls
        return {"remote": {"on": late and not new, "url": "https://pc.tail.ts.net/mcp",
                           "problem": new if late and new else "The tunnel closed by itself"}}  # that one is old
    monkeypatch.setattr(cli, "_ask_core", ask)
    monkeypatch.setattr(cli, "_settle", lambda _got: True)
    if new:
        with pytest.raises(SystemExit, match=new):
            run("remote", "on")
        assert len(asked) == polls + 1
    else:
        assert run("remote", "on") == 0 and "https://pc.tail.ts.net/mcp" in capsys.readouterr().out


# ---- a stop that always stops

@pytest.mark.parametrize("problem", [SystemExit("ccu: the server answered 502"), ConnectionError(), TimeoutError(), ValueError()])
def test_lock_works_whatever_the_server_says(core, monkeypatch, capsys, problem):
    stopped = []

    def broken(*a, **k):
        raise problem

    monkeypatch.setattr(cli, "_core", broken)
    monkeypatch.setattr(cli, "stop_server", lambda: stopped.append(1) or True)
    assert run("lock") == 0 and stopped == [1]
    said = capsys.readouterr().out
    assert policy.load_policy()["kill_switch"] is True and "Locked" in said
    assert "Forge" in said  # it runs by itself, so stopping our server doesn't stop it


def test_lock_admits_what_it_could_not_do(core, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_core", lambda *a, **k: {"status": "done", "failed": 2})
    assert run("lock") == 1 and "2 parts" in capsys.readouterr().out

    def down(*a, **k):
        raise ConnectionError

    monkeypatch.setattr(cli, "_core", down)
    monkeypatch.setattr(cli, "stop_server", lambda: False)
    policy.policy_file().parent.mkdir(parents=True, exist_ok=True)
    policy.policy_file().write_text("clients: [unclosed")
    assert run("lock") == 1 and "could not be saved" in capsys.readouterr().out
    policy._forced = ""


def test_a_system_proxy_never_sees_our_token(monkeypatch, tmp_path):
    import http.server

    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            self.send_response(502)
            self.end_headers()

        do_POST = do_GET

        def log_message(self, *a):
            pass

    monkeypatch.setenv("CCU_HOME", str(tmp_path))
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    for v in ("http_proxy", "HTTP_PROXY", "all_proxy"):
        monkeypatch.setenv(v, f"http://127.0.0.1:{srv.server_port}")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    cfg.save_config({"port": 1})
    with pytest.raises(ConnectionError):
        cli._core("GET", "/v1/state")
    assert cli.health(1) is None
    monkeypatch.setattr(cli, "health", lambda port: {"version": cli.__version__})
    assert cli.server_problem(1, "secret")
    srv.shutdown()
    assert seen == []


def test_stop_never_ends_a_program_that_only_has_our_old_number(monkeypatch, tmp_path):
    import os
    import subprocess

    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path))
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    cli.pid_file().parent.mkdir(parents=True, exist_ok=True)
    cli.pid_file().write_text(str(p.pid))
    old = time.time() - 3600
    os.utime(cli.pid_file(), (old, old))
    assert cli.stop_server() is False and p.poll() is None and not cli.pid_file().exists()
    time.sleep(1.1)
    cli.pid_file().write_text(str(p.pid))  # written by the program itself, after it started
    assert cli.stop_server() is True
    assert p.wait(10) is not None


def test_stopping_ccu_leaves_the_windows_it_opened(monkeypatch, tmp_path):
    """The app opens Claude Code, and that runs `ccu setup`, which would end itself."""
    import os
    import signal
    import subprocess

    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path))
    server = subprocess.Popen([sys.executable, "-c", "import os, subprocess, sys, time\n"
                               "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
                               "print(os.getpid(), c.pid, flush=True)\ntime.sleep(60)"], stdout=subprocess.PIPE, text=True)
    pid, window = map(int, server.stdout.readline().split())
    try:
        time.sleep(1.1)
        cli.pid_file().write_text(str(pid))
        assert cli.stop_server() is True and server.wait(10) is not None
        time.sleep(0.5)
        assert cli._started(window) is not None
    finally:
        try:
            os.kill(window, signal.SIGTERM)
        except OSError:
            pass


# ---- agents and their changes

def test_agents_can_be_added_listed_and_removed(core, capsys):
    phone = Phone()
    phone.pair(core.registry)
    t = answer(core, phone, phone.approve)
    assert run("agent", "add", "claude", "--kind", "claude", "--label", "Claude Code") == 0
    t.join()
    assert run("agent", "list") == 0 and "Claude Code" in capsys.readouterr().out
    assert run("agent", "remove", "claude") == 0
    assert policy.load_policy()["hub"]["agents"] == {}
    with pytest.raises(SystemExit, match="kind"):
        run("agent", "add", "x")


def test_patch_saves_the_exact_bytes(core, monkeypatch, tmp_path, capsys):
    raw = b"diff --git a/x b/x\n+caf\xe9\r\n"
    monkeypatch.setattr(cli, "_fetch", lambda method, path, *a, **k: raw if path == "/v1/runs/run_1/patch" else None)
    assert run("patch", "run_1", "-o", str(tmp_path / "p.diff")) == 0
    assert (tmp_path / "p.diff").read_bytes() == raw and "git apply" in capsys.readouterr().out


def test_programs_that_wait_for_ccu_can_tell_it_was_stopped_on_purpose(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path))
    cli.pid_file().write_text("12345")
    there = []
    monkeypatch.setattr(cli, "_started", lambda pid: 0.0)
    monkeypatch.setattr(cli, "_run", lambda argv: there.append(cli.pid_file().exists()))
    monkeypatch.setattr(cli.os, "kill", lambda *a: there.append(cli.pid_file().exists()))
    assert cli.stop_server() is True and there == [False]  # gone before the server was

"""The command line goes through core like everything else."""

import threading
import time

import pytest
from starlette.testclient import TestClient

from claude_computer_use import cli, config as cfg
from claude_computer_use.security import core as coremod
from claude_computer_use.security import policy
from fakephone import Phone


@pytest.fixture
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    from claude_computer_use import server

    web = TestClient(server.app, headers={"host": "127.0.0.1:8830"})

    def call(method, path, body=None, timeout=10):
        r = web.request(method, path, json=body,
                        headers={"Authorization": f"Bearer {cfg.role_token('desktop')}"})
        if r.status_code >= 400:
            raise SystemExit(f"ccu: {r.json()['error']}")
        return r.json()

    monkeypatch.setattr(cli, "_core", call)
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
    assert run("remote", "status") == 0 and "separate account" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="separate account"):
        run("remote", "on")
    r.isolated, r._tailscale, r._spawn, r._settle = lambda: True, tail.run, tail.spawn, 0
    r.config()
    answer(core, phone, phone.approve)
    assert run("remote", "on", "--for", "30") == 0
    assert "https://pc.tail.ts.net/mcp" in capsys.readouterr().out
    assert run("remote", "off") == 0 and not r.on
    answer(core, phone, phone.deny)
    assert run("remote", "on") == 1 and not r.on

"""Separate accounts: what can be proven without administrator rights."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from claude_computer_use import __version__, cli
from claude_computer_use import config as cfg
from claude_computer_use.hub import agents, isolation, service
from claude_computer_use.security import files, policy

WIN = sys.platform == "win32"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(isolation, "ROOT", tmp_path / "ccu")
    isolation._cached = None
    policy._cache = None
    yield
    isolation._cached = None


def marker(**kw):
    isolation.ROOT.mkdir(exist_ok=True)
    (isolation.ROOT / "isolated.json").write_text(json.dumps({"version": __version__, **kw}))
    isolation._cached = None


def test_not_isolated_by_default():
    assert isolation.isolated() is False and "ccu isolate" in isolation.problem()


def test_a_marker_anyone_could_write_does_not_count():
    marker()
    assert isolation.isolated() is False and "administrator" in isolation.problem()


def test_an_admin_marker_counts_only_for_this_version(monkeypatch):
    monkeypatch.setattr(isolation, "_admin_owned", lambda p: True)
    marker()
    assert isolation.isolated() is True and isolation.problem() is None
    marker(version="0.0.1")
    assert isolation.isolated() is False and "again" in isolation.problem()


def test_admin_ownership_is_read_from_the_real_file(tmp_path):
    f = tmp_path / "mine"
    f.write_text("x")
    assert isolation._admin_owned(f) is False
    system = Path(os.environ["SYSTEMROOT"]) / "System32" / "kernel32.dll" if WIN else Path("/etc/passwd")
    assert isolation._admin_owned(system) is True


def test_isolate_needs_administrator(monkeypatch):
    monkeypatch.setattr(cli, "_elevated", lambda: False)
    with pytest.raises(SystemExit, match="administrator"):
        cli.main(["isolate"])


def test_each_account_gets_only_its_own_token(tmp_path):
    s = isolation.settings(8830)
    assert s["hub"]["token"] == cfg.role_token("hub") and s["agents"]["token"] == cfg.role_token("runner")
    for name, other in (("hub", "agents"), ("agents", "hub")):
        text = json.dumps(s[name])
        for role in ("claude", "extension", "desktop", "runner" if name == "hub" else "hub"):
            assert cfg.role_token(role) not in text
        assert str(isolation.ROOT / "state" / name) in s[name].values().__repr__().replace("\\\\", "\\")
        assert f"state{os.sep}{other}" not in s[name].values().__repr__().replace("\\\\", "\\")


def test_the_copy_runs_on_its_own(tmp_path):
    """The real thing: copy the runtime, then run the public server from the copy with nothing else."""
    isolation.copy_runtime()
    py = isolation.python()
    r = subprocess.run([str(py), "-I", "-c", "import claude_computer_use as c, sys, uvicorn, mcp; "
                        "from claude_computer_use.hub import public_main, runner; print(c.__file__); print(sys.prefix)"],
                       capture_output=True, text=True, timeout=60, cwd=tmp_path,
                       env={k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "PATH", "USERPROFILE", "HOME")})
    assert r.returncode == 0, r.stderr
    for line in r.stdout.splitlines():
        assert Path(line).is_relative_to(isolation.ROOT), line


def test_agents_come_from_the_copy_when_isolated(monkeypatch):
    exe = isolation.ROOT / "agents" / "claude" / ("claude.exe" if WIN else "claude")
    exe.parent.mkdir(parents=True)
    exe.write_text("x")
    monkeypatch.setattr(isolation, "in_copy", lambda: True)
    assert agents.command("claude") == [str(exe)]


@pytest.mark.skipif(not WIN, reason="PowerShell")
def test_the_windows_script_parses():
    script = isolation.SCRIPT
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        f"$e=$null; [void][Management.Automation.Language.Parser]::ParseFile('{script}',[ref]$null,[ref]$e); $e.Count"],
                       capture_output=True, text=True, timeout=30)
    assert r.stdout.strip() == "0", r.stdout + r.stderr


def test_steps_run_in_order_and_passwords_are_not_kept(monkeypatch):
    seen = []
    monkeypatch.setattr(isolation, "_powershell", lambda step, data: seen.append((step, data)))
    monkeypatch.setattr(isolation, "_grant_logon", lambda name: seen.append(("rights", name)))
    monkeypatch.setattr(isolation, "copy_runtime", lambda: seen.append(("copy", None)))
    monkeypatch.setattr(isolation, "_protect", lambda: seen.append(("protect", None)))
    monkeypatch.setattr(isolation, "copy_agents", lambda: None)
    monkeypatch.setattr(isolation, "_own", lambda *a: None)
    if WIN:
        isolation.isolate(8830)
        steps = [s for s, _ in seen]
        assert steps == ["accounts", "rights", "rights", "copy", "protect", "services"]
        pw = seen[0][1]["passwords"]
        assert len(set(pw.values())) == 2 and all(len(p) >= 40 for p in pw.values())
        m = json.loads((isolation.ROOT / "isolated.json").read_text())
        assert m["version"] == __version__ and not any(p in json.dumps(m) for p in pw.values())


def test_a_failed_step_leaves_no_marker(monkeypatch):
    marker()
    monkeypatch.setattr(isolation, "_powershell", lambda step, data: 1 / 0)
    monkeypatch.setattr(isolation, "_linux", lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        isolation.isolate(8830)
    assert not (isolation.ROOT / "isolated.json").exists()


def test_linux_units_are_locked_down():
    units = isolation.linux_units()
    hub, ag = units["ccu-hub.service"], units["ccu-agents.service"]
    for u in (hub, ag):
        for line in ("NoNewPrivileges=yes", "ProtectHome=yes", "PrivateTmp=yes", "ProtectSystem=strict"):
            assert line in u
    assert "User=ccu-hub" in hub and "IPAddressDeny=any" in hub and "IPAddressAllow=localhost" in hub
    assert "User=ccu-agents" in ag and "state/agents" in ag.replace(os.sep, "/") and "state/hub" not in ag.replace(os.sep, "/")


# ---- our own files

@pytest.mark.skipif(not WIN, reason="Windows permissions")
def test_other_accounts_lose_access_to_our_files_and_tokens_change():
    cfg.load_config()
    d = cfg.config_dir()
    before = cfg.role_token("desktop")
    subprocess.run(["icacls", str(d), "/grant", "*S-1-5-32-545:(OI)(CI)RX"], check=True, capture_output=True)
    assert files.others(d)
    assert cli.close_files() is True
    assert not files.others(d) and not files.others(cfg.config_file())
    assert cfg.role_token("desktop") != before
    after = cfg.role_token("desktop")
    assert cli.close_files() is False and cfg.role_token("desktop") == after  # nothing to do the second time


# ---- signing in when agents have their own account

def test_setup_says_how_to_sign_in_when_isolated(monkeypatch):
    from claude_computer_use import setup_tools
    from policyhelp import edit

    monkeypatch.setattr(service, "isolated", lambda: True)
    monkeypatch.setattr(setup_tools, "agent_command", lambda k: ["C:\\x\\agent.exe"])
    monkeypatch.setattr(setup_tools, "_run", lambda *a, **k: "1.2.3")
    edit("agent_set", "codex-1", kind="codex", enabled=True)
    items = setup_tools.Setup()._claude() + setup_tools.Setup()._codex()
    mine = [i for i in items if i["id"] in ("claude", "codex:codex-1")]
    assert len(mine) == 2
    for i in mine:
        assert i["signed_in"] is None and not i["actions"] and "ccu isolate --sign-in" in i["detail"]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows permissions")
def test_accounts_windows_no_longer_knows_are_shut_out_too(tmp_path):
    import win32security as w

    gone = w.ConvertStringSidToSid("S-1-5-21-1111111111-2222222222-3333333333-1001")

    def let_in(path):
        dacl = w.GetFileSecurity(str(path), w.DACL_SECURITY_INFORMATION).GetSecurityDescriptorDacl()
        dacl.AddAccessAllowedAceEx(w.ACL_REVISION_DS, 3 if path.is_dir() else 0, 0x1301BF, gone)
        w.SetNamedSecurityInfo(str(path), w.SE_FILE_OBJECT, w.DACL_SECURITY_INFORMATION, None, None, dacl, None)

    home = tmp_path / "home"
    (home / "sub").mkdir(parents=True)
    nested = home / "sub" / "key.pem"
    nested.write_text("secret")
    let_in(home)
    let_in(nested)  # given access directly, not by its folder
    files.close(home)
    for p in (home, home / "sub", nested):
        assert files.others(p) == []
    assert nested.read_text() == "secret"
    (home / "later.txt").write_text("x")
    assert files.others(home / "later.txt") == []
    empty = tmp_path / "empty"
    empty.mkdir()
    let_in(empty)
    files.close(empty)
    assert files.others(empty) == []

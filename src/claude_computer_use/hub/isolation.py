"""Separate accounts for the internet-facing server and for the agents.

ccu-hub answers the internet and can reach nothing but this computer's loopback.
ccu-agents runs the agents. Both run a copy of ccu that only administrators can
change, and each can read only its own token. Core trusts none of this by word:
it looks for a marker that only an administrator can have written.

Each account can write only inside its own folder under ``state``. Nothing here
that runs as administrator opens, changes or follows anything in there, because
the account could have put a link in its place. Its token is in ``settings``,
where it can only read it.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

from claude_computer_use import __version__
from claude_computer_use import config as cfgmod
from claude_computer_use.security import files

WIN = sys.platform == "win32"
ROOT = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "ccu" if WIN else Path("/opt/ccu")
SCRIPT = Path(__file__).with_name("isolate.ps1")
HUB, AGENTS = "ccu-hub", "ccu-agents"
USERS = "S-1-5-32-545"
FULL = [f"*{s}:(OI)(CI)F" for s in (files.SYSTEM, files.ADMINS)]
# Where agents and what they run may not connect to: this home network and Tailscale.
PRIVATE = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "100.64.0.0/10",
           "fc00::/7", "fe80::/10", "ff00::/8")
_cached: tuple[float, Optional[str]] | None = None
_admin_owned = files.admin_owned


CHOOSE = ("Choose first how agents run: as you, or as a separate user of this computer. "
          "It's in ccu's Settings, under Protection")


def problem() -> Optional[str]:
    """Why the separate accounts don't count right now, or None."""
    global _cached
    if _cached is None or time.monotonic() - _cached[0] > 5:
        _cached = (time.monotonic(), _look())
    return _cached[1]


def _look() -> Optional[str]:
    mark = ROOT / "isolated.json"
    if not mark.exists():
        return CHOOSE
    if not _admin_owned(mark):
        return "The separate account setup wasn't made by an administrator. Run ccu isolate again"
    try:
        version = json.loads(mark.read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError, TypeError):
        version = None
    return None if version == __version__ else "ccu was updated. Run ccu isolate again"


def made() -> bool:
    """Whether there is a separate user, also one that doesn't count until it is renewed."""
    return (ROOT / "isolated.json").exists()


def runs(hub: dict, apart: bool) -> bool:
    """Whether agents and Grok's server may run at all: as a separate user, or as the owner, who said so on the phone.
    A separate user that has to be renewed never means the owner instead: its services are still there, too."""
    return apart or (bool(hub["reduced_protection"]) and not made())


def isolated() -> bool:
    return problem() is None


def in_copy() -> bool:
    return Path(sys.prefix).is_relative_to(ROOT)


def python() -> Path:
    return ROOT / "python" / ("python.exe" if WIN else "bin/python3")


# ------------------------------------------------------------------ files

def copy_runtime() -> None:
    """Python, our dependencies and ccu itself, under ROOT."""
    import mcp

    import claude_computer_use

    target, base = ROOT / "python", Path(sys.base_prefix)
    if target.exists():
        shutil.rmtree(target)
    ROOT.mkdir(parents=True, exist_ok=True)
    if WIN or base not in (Path("/usr"), Path("/usr/local")):
        skip = shutil.ignore_patterns("site-packages", "__pycache__", "Doc", "Scripts", "tcl", "test", "idlelib",
                                      "tkinter", "include", "libs", "*.pdb")
        shutil.copytree(base, target, ignore=skip, symlinks=not WIN)
    else:
        subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(target)], check=True)
    lib = target / "Lib" if WIN else target / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}"
    site = lib / "site-packages"
    # An editable install would point back at files the owner's account can change.
    skip = shutil.ignore_patterns("__pycache__", "*claude_computer_use*", "__editable__*", "pytest*", "_pytest", "pip")
    shutil.copytree(Path(mcp.__file__).parents[1], site, ignore=skip, dirs_exist_ok=True)
    shutil.copytree(Path(claude_computer_use.__file__).parent, site / "claude_computer_use",
                    ignore=shutil.ignore_patterns("__pycache__"))


def copy_agents() -> list[str]:
    """The agent programs, because the new account can't see the owner's."""
    from claude_computer_use.hub.agents import command

    done = []
    for kind in ("claude", "codex"):
        cmd = command(kind)
        if not cmd:
            continue
        src, dst = Path(cmd[0]).resolve(), ROOT / "agents" / kind
        if dst.exists():
            shutil.rmtree(dst)
        dst.mkdir(parents=True)
        name = kind + (".exe" if WIN else "")
        if kind == "codex" and WIN:  # it has helpers next to it
            shutil.copytree(src.parent, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(src, dst / name)
        done.append(kind)
    return done


def settings(port: int) -> dict[str, dict]:
    hub, ag = ROOT / "state" / "hub", ROOT / "state" / "agents"
    return {"hub": {"port": port, "token": cfgmod.role_token("hub"), "data": str(hub)},
            "agents": {"port": port, "token": cfgmod.role_token("runner"), "runs": str(ag / "runs"),
                       "homes": str(ag / "homes")}}


def _own(path: Path, *flags: str) -> None:
    files.icacls(path, "/setowner", f"*{files.ADMINS}", *flags)


def _folders() -> None:
    """Closed before anything is put in them. Only the folders themselves are changed, never what is inside."""
    state = ROOT / "state"
    # Each account may add things to its folder and do anything to those, but not delete or replace the folder.
    grants = {ROOT: [f"*{USERS}:(OI)(CI)RX"], ROOT / "settings": [f"*{USERS}:RX"], state: [f"*{USERS}:RX"],
              state / "hub": [f"{HUB}:(RX,WD,AD)"], state / "agents": [f"{AGENTS}:(RX,WD,AD)"]}
    for path, who in grants.items():
        if path.is_symlink() or path.is_junction():
            raise OSError(f"{path} was replaced by a link. Find out why, delete the link and run ccu isolate again")
        path.mkdir(parents=True, exist_ok=True)
        inside = path.parent == state
        if WIN:
            _own(path, "/L")
            files.icacls(path, "/L", "/inheritance:r", "/grant:r", *FULL, *who)
            if inside:
                files.icacls(path, "/L", "/grant", f"{who[0].partition(':')[0]}:(OI)(CI)(IO)M")
        else:
            account = {"hub": HUB, "agents": AGENTS}[path.name] if inside else "root"
            _sh("chown", "-h", f"{account}:{account}", str(path))
            _sh("chmod", "700" if inside else "755", str(path))


def _write_settings(port: int) -> None:
    for name, s in settings(port).items():
        path, who = ROOT / "settings" / f"{name}.json", {"hub": HUB, "agents": AGENTS}[name]
        path.unlink(missing_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(s, f)
        if WIN:
            _own(path)
            files.icacls(path, "/grant:r", f"{who}:R")
        else:
            _sh("chown", f"root:{who}", str(path))
            _sh("chmod", "640", str(path))


def _protect() -> None:
    """Everyone may run the copies, and only administrators may change them."""
    for path in (ROOT / "python", ROOT / "agents"):
        if not path.exists():
            continue
        if WIN:
            _own(path, "/T", "/C")
        else:
            _sh("chown", "-R", "root:root", str(path))
            _sh("chmod", "-R", "u=rwX,go=rX", str(path))


# ------------------------------------------------------------------ Windows

def ps_env() -> dict[str, str]:
    """Started from PowerShell 7, Windows PowerShell would look for its modules in the wrong place and find none."""
    return {k: v for k, v in os.environ.items() if k.lower() != "psmodulepath"}


def _powershell(step: str, data: dict) -> None:
    ps = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    # Passwords go through stdin, so they never show up in a process list.
    r = subprocess.run([str(ps), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-Step", step],
                       input=json.dumps(data), text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ps_env())
    if r.returncode:
        raise OSError(f"{step}: {r.stdout.strip()[-600:]}")


def _grant_logon(name: str) -> None:
    import win32security as w

    sid = w.LookupAccountName(None, name)[0]
    policy = w.LsaOpenPolicy(None, w.POLICY_ALL_ACCESS)
    try:
        w.LsaAddAccountRights(policy, sid, ("SeBatchLogonRight", "SeDenyNetworkLogonRight",
                                            "SeDenyRemoteInteractiveLogonRight"))
    finally:
        w.LsaClose(policy)


def _script_data(passwords: dict[str, str]) -> dict:
    return {"root": str(ROOT), "python": str(python()), "passwords": passwords}


# ------------------------------------------------------------------ Linux

def linux_units() -> dict[str, str]:
    def unit(name: str, module: str, state: str, extra: str) -> str:
        d = f"{ROOT.as_posix()}/state/{state}"
        return f"""[Unit]
Description=ccu {state}
After=network.target

[Service]
User={name}
ExecStart={python().as_posix()} -I -m claude_computer_use.hub.{module} --settings {ROOT.as_posix()}/settings/{state}.json
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
ReadWritePaths={d}
{extra}
[Install]
WantedBy=multi-user.target
"""
    return {f"{HUB}.service": unit(HUB, "public_main", "hub", "IPAddressDeny=any\nIPAddressAllow=localhost\n"),
            f"{AGENTS}.service": unit(AGENTS, "runner", "agents",
                                      f"IPAddressDeny={' '.join(PRIVATE)}\nEnvironment=HOME={ROOT.as_posix()}/state/agents/home\n")}


def _sh(*argv: str, check: bool = True) -> None:
    subprocess.run(argv, check=check)


def _linux(port: int, copy: bool) -> None:
    for n in (HUB, AGENTS):
        if subprocess.run(["id", n], capture_output=True).returncode:
            _sh("useradd", "--system", "--no-create-home", "--shell", "/usr/sbin/nologin", n)
        _sh("systemctl", "stop", n, check=False)
    _folders()
    if copy:
        copy_runtime()
        copy_agents()
    _write_settings(port)
    _protect()
    home = ROOT / "state" / "agents" / "home"
    if not home.exists() and not home.is_symlink():
        home.mkdir()
        _sh("chown", "-h", f"{AGENTS}:{AGENTS}", str(home))
    for name, text in linux_units().items():
        Path("/etc/systemd/system", name).write_text(text, encoding="utf-8")
    _sh("systemctl", "daemon-reload")
    _sh("systemctl", "enable", "--now", HUB, AGENTS)


# ------------------------------------------------------------------ the whole thing

def isolate(port: int, copy: bool = True) -> dict[str, str]:
    """Safe to run again. Returns the new passwords, which are kept nowhere."""
    global _cached
    _cached = None
    mark = ROOT / "isolated.json"
    mark.unlink(missing_ok=True)  # nothing counts until every step has worked
    passwords = {n: secrets.token_urlsafe(36) + "aA1!" for n in (HUB, AGENTS)}
    if WIN:
        _powershell("accounts", _script_data(passwords))
        for n in passwords:
            _grant_logon(n)
        _folders()
        if copy:
            copy_runtime()
            copy_agents()
        _write_settings(port)
        _protect()
        _powershell("services", _script_data(passwords))
    else:
        _linux(port, copy)
    mark.write_text(json.dumps({"version": __version__}), encoding="utf-8")
    if WIN:
        _own(mark)
    _cached = None
    return passwords


def sign_in_command(agent: str, kind: str) -> tuple[list[str], dict[str, str]]:
    """What signs an agent in. Only ccu-agents itself calls this, so it makes its own folder."""
    from claude_computer_use.hub.agents import Codex

    exe = str(ROOT / "agents" / kind / (kind + (".exe" if WIN else "")))
    if kind == "claude":
        return [exe, "auth", "login"], {}
    return [exe, "login"], Codex.env(ROOT / "state" / "agents" / "homes" / agent)


def _start_sign_in(password: str, args: list[str]) -> None:
    """In the background, as ccu-agents. It gets no window here and no terminal of ours."""
    if WIN:
        _powershell("signin", {**_script_data({AGENTS: password}), "args": subprocess.list2cmdline(args)})
        return
    home = ROOT / "state" / "agents" / "home"
    subprocess.Popen(["runuser", "-u", AGENTS, "--", "env", f"HOME={home.as_posix()}", str(python()), *args],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     cwd="/", start_new_session=True)


def sign_in(passwords: dict[str, str], agent: str, kind: str) -> None:
    from claude_computer_use.hub import signin

    token = secrets.token_hex(24)
    with socket.create_server(("127.0.0.1", 0)) as door:
        try:
            _start_sign_in(passwords[AGENTS], ["-I", "-m", "claude_computer_use.hub.signin",
                                               str(door.getsockname()[1]), token, agent, kind])
            code = signin.host(door, token, lambda text: print(text, end="", flush=True),
                               lambda: os.read(sys.stdin.fileno(), 4096))
        finally:
            if WIN:
                _powershell("signed", _script_data({AGENTS: ""}))
    if code:
        raise OSError(f"{agent} was not signed in. Run the same command to try again")


def accounts(agents: dict[str, dict]) -> list[str]:
    """The agents that sign in here, one for each account. Every Claude Code shares one, and Forge has its own.

    Claude comes first: its code is typed, and a sign-in that is over may still be listening for one line."""
    kinds = {n: a.get("kind") for n, a in agents.items()}
    return ["claude"] * ("claude" in kinds.values()) + [n for n, k in kinds.items() if k == "codex"]


def signed_in() -> list[str]:
    """Who signed in under the agents' account. Only that account can look, so this is what was written down."""
    try:
        got = json.loads((ROOT / "signed-in.json").read_text(encoding="utf-8"))
        return [n for n in got if isinstance(n, str)]
    except (OSError, ValueError, TypeError):
        return []


def note_signed_in(agent: str, kind: str) -> None:
    names = sorted({*signed_in(), "claude" if kind == "claude" else agent})
    (ROOT / "signed-in.json").write_text(json.dumps(names), encoding="utf-8")


def undo() -> None:
    global _cached
    (ROOT / "isolated.json").unlink(missing_ok=True)
    (ROOT / "signed-in.json").unlink(missing_ok=True)
    if WIN:
        _powershell("undo", _script_data({HUB: "", AGENTS: ""}))
    else:
        for n in (HUB, AGENTS):
            _sh("systemctl", "disable", "--now", n, check=False)
            Path("/etc/systemd/system", f"{n}.service").unlink(missing_ok=True)
            _sh("userdel", n, check=False)
        _sh("systemctl", "daemon-reload")
    for part in ("python", "agents", "settings", "state"):
        shutil.rmtree(ROOT / part, ignore_errors=True)
    _cached = None

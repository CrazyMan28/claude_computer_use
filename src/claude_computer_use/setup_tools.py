"""Finds the agents and tools on this computer, and installs or signs in to them.

Everything it may run is listed here. Callers pick an action by id; they can't
supply a command, a path or an argument.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

from claude_computer_use import config as cfgmod
from claude_computer_use.hub.agents import Codex
from claude_computer_use.hub.agents import command as agent_command
from claude_computer_use.hub import forge, isolation, service
from claude_computer_use.hub.contain import clean_env
from claude_computer_use.security import policy
from claude_computer_use.security.listeners import tailscale_exe

WIN = sys.platform == "win32"
CACHE_SECONDS = 15


def _winget(package: str) -> list[str]:
    exe = str(Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WindowsApps" / "winget.exe")
    return [exe, "install", "--id", package, "--exact", "--source", "winget"]


INSTALLS: dict[str, list[str]] = {
    "claude": _winget("Anthropic.ClaudeCode"), "codex": _winget("OpenAI.Codex"),
    "tailscale": _winget("Tailscale.Tailscale"), "git": _winget("Git.Git"),
} if WIN else {
    "claude": ["npm", "install", "-g", "@anthropic-ai/claude-code"],
    "codex": ["npm", "install", "-g", "@openai/codex"],
}


def by_hand(tool: str) -> str:
    """The install command as a person types it. A path with backslashes would not survive Bash."""
    return subprocess.list2cmdline([Path(INSTALLS[tool][0]).stem, *INSTALLS[tool][1:]])


_LINUX_HELP = {"tailscale": "Install it from tailscale.com/download/linux",
               "git": "Install it with your package manager, for example: sudo apt install git"}
_APP_NAMES = {"claude_app": "Claude app", "codex_app": "Codex app", "forge_app": "Forge", "grok_app": "Grok"}


def _own_account(name: str) -> dict:
    """Whether an agent signed in under the account that ccu made for them. Only `ccu isolate` can do that."""
    done = name in isolation.signed_in()
    return {"signed_in": done, "detail": "Runs under an account of its own" if done
            else f"Not signed in. To sign in, run: ccu isolate --sign-in {name}"}


def _run(argv: list[str], env: Optional[dict] = None) -> Optional[str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
                           stdin=subprocess.DEVNULL, env=clean_env(env),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (r.stdout or r.stderr) if r.returncode == 0 else None


def with_screen(env: dict[str, str]) -> dict[str, str]:
    """What a program that opens the owner's browser gets to know. On Linux that includes where the screen is."""
    return clean_env({**{k: v for k, v in os.environ.items() if k in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")}, **env})


def _open(argv: list[str], env: dict, cwd: Optional[Path] = None) -> subprocess.Popen:
    """In its own window, because installs and sign-ins talk to the owner."""
    if WIN:
        return subprocess.Popen(argv, env=clean_env(env), cwd=cwd, creationflags=subprocess.CREATE_NEW_CONSOLE)
    term = next((t for t in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm") if shutil.which(t)), None)
    lead = {"gnome-terminal": ["--wait", "--"]}.get(term or "", ["-e"])
    return subprocess.Popen([term, *lead, *argv] if term else argv, env=with_screen(env), cwd=cwd)


def _which(name: str) -> Optional[str]:
    if name == "tailscale":
        return tailscale_exe()
    p = shutil.which(name)
    return p if p and os.path.isabs(p) else None


def _apps() -> dict[str, Optional[str]]:
    """Desktop apps that are installed, with a version where there is one."""
    out: dict[str, Optional[str]] = {}
    if WIN:
        programs = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs"
        for id_, folder in (("forge_app", "Forge"), ("grok_app", "Grok Bot")):
            if (programs / folder).is_dir():
                out[id_] = None
        ps = str(Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0"
                 / "powershell.exe")
        listing = _run([ps, "-NoProfile", "-Command", "Get-AppxPackage | Where-Object { $_.Name -in "
                        "'Claude','OpenAI.Codex' } | ForEach-Object { $_.Name + ' ' + $_.Version }"]) or ""
        for line in listing.splitlines():
            name, _, version = line.strip().partition(" ")
            if name in ("Claude", "OpenAI.Codex"):
                out["claude_app" if name == "Claude" else "codex_app"] = version
    else:
        for id_, exe in (("claude_app", "claude-desktop"), ("forge_app", "forge")):
            if shutil.which(exe):
                out[id_] = None
    return out


def _version(text: Optional[str]) -> Optional[str]:
    m = re.search(r"\d+\.\d+[\w.\-]*", text or "")
    return m[0] if m else None


def codex_home(agent: str) -> Path:
    return cfgmod.config_dir() / "agents" / agent


def codex_signed_in(agent: str) -> bool:
    """Whether it has a sign-in at all. Only Codex can say whether that still works, and it takes seconds."""
    return (codex_home(agent) / "auth.json").exists()


def _claude_with_the_skill() -> tuple[list[str], dict, Path]:
    """The owner's own Claude Code, which goes through the setup with them. It asks them before anything else it runs."""
    from claude_computer_use import cli

    cmd = agent_command("claude")
    if not cmd:
        raise ValueError("Claude Code is not installed")
    if not cli.install_skill():
        raise ValueError("Claude Code has another skill called ccu already. Rename that one, then try again")
    at = cfgmod.data_dir() / "claude"  # an empty folder, so no project's rules get mixed in
    at.mkdir(parents=True, exist_ok=True)
    if any(at.iterdir()):
        at = Path(tempfile.mkdtemp(prefix="claude-", dir=at.parent))
    path = [os.environ.get("PATH", ""), str(Path(cmd[0]).parent), str(Path.home() / ".local" / "bin"), str(Path(sys.executable).parent)]
    keep = {k: v for k, v in os.environ.items() if k == "CLAUDE_CONFIG_DIR"}
    return [*cmd, "/ccu"], {**keep, "PATH": os.pathsep.join(path)}, at


class Setup:
    def __init__(self, extension_connected: Callable[[], bool] = lambda: False,
                 changed: Optional[Callable[[], None]] = None) -> None:
        self._extension, self._changed = extension_connected, changed
        self._jobs: dict[str, tuple[str, subprocess.Popen]] = {}
        self._results: dict[str, str] = {}
        self._cache: tuple[float, list[dict]] = (0.0, [])

    # ---- looking

    def scan(self) -> dict:
        if time.time() - self._cache[0] > CACHE_SECONDS:
            with ThreadPoolExecutor(6) as pool:
                parts = [pool.submit(f) for f in (self._claude, self._codex, self._apps, self._tools)]
                self._cache = (time.time(), [i for p in parts for i in p.result()])
        return {"items": [{**i, **self._job(i["id"])} for i in self._cache[1]], "open": self._job("setup")["busy"]}

    def _job(self, item: str) -> dict:
        job = self._jobs.get(item)
        if job and job[1].poll() is not None:
            del self._jobs[item]
            code = job[1].poll()
            self._results[item] = "Finished" if code == 0 else f"It failed (code {code}). Try again"
            self._cache = (0.0, self._cache[1])
        return {"busy": item in self._jobs, "last_result": self._results.get(item)}

    @staticmethod
    def _item(id_, name, type_, found, version=None, signed_in=None, detail="", actions=()) -> dict:
        return {"id": id_, "name": name, "type": type_, "found": bool(found), "version": version,
                "signed_in": signed_in, "detail": detail,
                "actions": [{"id": a, "label": label, "command": subprocess.list2cmdline(cmd)}
                            for a, label, cmd in actions]}

    @staticmethod
    def _install(tool: str) -> list[tuple]:
        return [(f"install_{tool}", "Install", INSTALLS[tool])] if tool in INSTALLS else []

    def _claude(self) -> list[dict]:
        cmd = agent_command("claude")
        if not cmd:
            return [self._item("claude", "Claude Code", "cli", False, actions=self._install("claude"))]
        if service.isolated():
            return [self._item("claude", "Claude Code", "cli", True, _version(_run([*cmd, "--version"])),
                               **_own_account("claude"))]
        signed = None
        try:
            signed = bool(json.loads(_run([*cmd, "auth", "status", "--json"]) or "")["loggedIn"])
        except (ValueError, KeyError, TypeError):
            pass
        actions = [("signin_claude", "Sign in", [*cmd, "auth", "login"])] if signed is not True else []
        return [self._item("claude", "Claude Code", "cli", True, _version(_run([*cmd, "--version"])), signed,
                           cmd[0], actions)]

    def _codex(self) -> list[dict]:
        cmd = agent_command("codex")
        out = [self._item("codex", "Codex", "cli", cmd, _version(_run([*cmd, "--version"])) if cmd else None,
                          detail=cmd[0] if cmd else "", actions=[] if cmd else self._install("codex"))]
        agents = policy.load_policy()["hub"]["agents"] if cmd else {}
        for name, a in agents.items():
            if a.get("kind") != "codex":
                continue
            if service.isolated():
                out.append(self._item(f"codex:{name}", a.get("label", name), "cli", True,
                                      **_own_account(name)))
                continue
            signed = "logged in" in (_run([*cmd, "login", "status"], Codex.env(codex_home(name))) or "").lower()
            out.append(self._item(
                f"codex:{name}", a.get("label", name), "cli", True, signed_in=signed, detail="Its own account and settings",
                actions=[] if signed else [(f"signin_codex:{name}", "Sign in", [*cmd, "login"])]))
        return out

    def _apps(self) -> list[dict]:
        found, paired = _apps(), forge.paired()
        about = {"forge_app": "Connected to ccu" if paired else
                 "Not connected. In Forge, open Settings, Phone access, copy the link, then run: ccu pair-forge <link>"}
        return [self._item(i, n, "app", i in found, found.get(i), paired if i in found and i == "forge_app" else None,
                           about.get(i, "") if i in found else "")
                for i, n in _APP_NAMES.items()]

    def _tools(self) -> list[dict]:
        out = []
        for id_, name in (("tailscale", "Tailscale"), ("git", "Git")):
            exe = _which(id_)
            detail, signed = exe or ("" if id_ in INSTALLS else _LINUX_HELP.get(id_, "")), None
            if exe and id_ == "tailscale":
                try:
                    signed = json.loads(_run([exe, "status", "--json"]) or "")["BackendState"] == "Running"
                    detail = "Connected" if signed else "Not connected"
                except (ValueError, KeyError, TypeError):
                    pass
            out.append(self._item(id_, name, "app" if id_ == "tailscale" else "cli", exe,
                                  _version(_run([exe, "--version"])) if exe else None, signed, detail,
                                  [] if exe else self._install(id_)))
        on = self._extension()
        out.append(self._item("extension", "Chrome extension", "app", on,
                              detail="Connected" if on else "Not connected. Open Chrome, or run: ccu pair"))
        return out

    # ---- doing

    def start(self, action: str) -> None:
        verb, _, target = str(action).partition("_")
        env: dict[str, str] = {}
        cwd = None
        if action == "setup_claude":
            if self._job("setup")["busy"]:
                raise ValueError("Claude Code is open already. Look for its window")
            item, (argv, env, cwd) = "setup", _claude_with_the_skill()
        elif verb == "install" and target in INSTALLS:
            item, argv = target, INSTALLS[target]
        elif action == "signin_claude" and agent_command("claude"):
            item, argv = "claude", [*agent_command("claude"), "auth", "login"]
        elif verb == "signin" and target.startswith("codex:") and agent_command("codex"):
            name = target[6:]
            if (policy.load_policy()["hub"]["agents"].get(name) or {}).get("kind") != "codex":
                raise ValueError("no such Codex account")
            item, argv, env = target, [*agent_command("codex"), "login"], Codex.env(codex_home(name))
        else:
            raise ValueError("unknown action")
        if self._job(item)["busy"]:
            raise ValueError("that is already running")
        self._results.pop(item, None)
        window = _open(argv, env, cwd)
        self._jobs[item] = (action, window)
        if self._changed:  # the page says something else once the window is closed
            threading.Thread(target=lambda: (window.wait(), self._changed()), daemon=True).start()

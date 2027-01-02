"""``ccu``: install, run and check Claude Computer Use.

    ccu setup        one-time setup (token, autostart, Claude Code, Chrome pairing)
    ccu doctor       check everything is wired up, and say what to do next
    ccu serve        run the server in the foreground
    ccu start/stop   start/stop the background server
    ccu pair         Chrome pairing help (--show prints port + token)
    ccu uninstall    undo `ccu setup` (--purge also deletes the config/token)

  Security (see SECURITY.md):
    ccu client add NAME     give another agent (e.g. a Grok bot) its own token
    ccu client list|set|rotate|remove
    ccu pair-phone          show a QR code for the ccu app on your phone
    ccu lock / ccu unlock   kill switch: deny every agent call
    ccu isolate             run agents as a separate user, and sign in to them there (optional)
    ccu sign-in             sign in to each Codex that ccu starts, if agents run as you
    ccu codex-app           let Codex in the ChatGPT app run ccu's hooks (approve on your phone)
    ccu agent add|list|remove, ccu patch RUN
                            coding agents, and the changes they made
    ccu audit               show recent tool calls and decisions

Everything uses ccu-only names so it can run next to other computer-use
servers (for example another one on port 8794) without touching them.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from claude_computer_use import __version__
from claude_computer_use import config as cfgmod
from claude_computer_use import native_host, proof

MCP_NAME = "ccu"
SKILL_MARK = "Put here by `ccu setup`"  # only a skill that says this is ever replaced or removed
USER = "Windows user" if sys.platform == "win32" else "user"
APK = "https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.apk"
# HKCU\...\Run value: per-user autostart, no admin, no task time limits.
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "CCU Server"
# Ports other local agents are known to use; ccu never takes them.
# 8831-8834: approvals, hub (public, local) and the phone listener.
RESERVED_PORTS = {8790, 8791, 8792, 8793, 8794, 8831, 8832, 8833, 8834}
PORT_RANGE = range(cfgmod.DEFAULT_PORT, cfgmod.DEFAULT_PORT + 20)

# Native messaging registration locations (per user, no admin needed).
_WIN_NM_KEYS = [
    r"Software\Google\Chrome\NativeMessagingHosts",
    r"Software\Chromium\NativeMessagingHosts",
    r"Software\Microsoft\Edge\NativeMessagingHosts",
    r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts",
]
_LINUX_NM_DIRS = [
    "~/.config/google-chrome/NativeMessagingHosts",
    "~/.config/chromium/NativeMessagingHosts",
    "~/.config/microsoft-edge/NativeMessagingHosts",
    "~/.config/BraveSoftware/Brave-Browser/NativeMessagingHosts",
]

IS_WIN = sys.platform == "win32"


# ----------------------------------------------------------------- output

def _ok(msg: str) -> None:
    print(f"  [ok]   {msg}")


def _warn(msg: str) -> None:
    print(f"  [warn] {msg}")


def _fail(msg: str) -> None:
    print(f"  [FAIL] {msg}")


def _info(msg: str) -> None:
    print(f"         {msg}")


# ----------------------------------------------------------------- helpers

# Always straight to this computer: a system proxy must never see the owner's token.
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def health(port: int, timeout: float = 2.0) -> dict | None:
    try:
        with _direct(f"http://127.0.0.1:{port}/health", timeout=timeout) as r:
            return json.loads(r.read().decode())
    except (urllib.error.URLError, OSError, ValueError):
        return None


POLL_SECONDS = 1.0


def _core(method: str, path: str, body: dict | None = None, timeout: float = 10) -> dict:
    return json.loads(_fetch(method, path, body, timeout))


def _fetch(method: str, path: str, body: dict | None = None, timeout: float = 10) -> bytes:
    """Call the running server as this computer's owner. ConnectionError if it's down."""
    port = int(cfgmod.load_config()["port"])
    status, raw = proof.ask(port, cfgmod.role_token("desktop"), method, path,
                            b"" if body is None else json.dumps(body).encode(), timeout)
    if status == 200:
        return raw
    try:
        why = json.loads(raw)["error"]
    except (ValueError, KeyError, TypeError):
        why = f"the server answered {status}"
    raise SystemExit(f"ccu: {why}")


def _ask_core(method: str, path: str, body: dict | None = None, timeout: float = 10) -> dict:
    try:
        return _core(method, path, body, timeout)
    except proof.Stranger:
        raise SystemExit("ccu: another program answers on ccu's port, or ccu was started with other keys. "
                         "Nothing was sent to it. Restart ccu, then try again") from None
    except ConnectionError:
        raise SystemExit("ccu: the server isn't running. Start it with `ccu start`, then try again") from None


def _settle(answer: dict) -> bool:
    """True once done. Loosening waits here for the phone."""
    if answer["status"] == "done":
        return True
    print("Approve this on your phone. Waiting (Ctrl+C to stop waiting)…", flush=True)
    while True:
        got = _ask_core("GET", f"/v1/requests/{answer['id']}")
        status = got["status"]
        if status != "awaiting_approval":
            print({"approved": "Approved on your phone."}.get(status, f"Not changed: {got.get('why') or status}."))
            return status == "approved"
        time.sleep(POLL_SECONDS)


def _change(op: str, **fields) -> bool:
    return _settle(_ask_core("POST", "/v1/change", {"op": op, **fields}))


def _elevated() -> bool:
    if IS_WIN:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


def close_files() -> bool:
    """Shut other accounts out of our files. If one could read the tokens, replace them."""
    from claude_computer_use.security import files

    here = cfgmod.config_dir()
    if not here.exists():
        return False
    exposed = bool(files.others(here) or (cfgmod.config_file().exists() and files.others(cfgmod.config_file())))
    for d in (here, cfgmod.data_dir()):
        if d.exists() and files.others(d):
            files.close(d)
    if exposed:
        if files.others(cfgmod.config_file()):
            files.close(cfgmod.config_file())
        cfgmod.rotate_token()
    return exposed


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if not IS_WIN:
            # Same as uvicorn: a port in TIME_WAIT is still usable.
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def choose_port(preferred: int) -> int:
    """`preferred` if it is free or already ours, else the next usable port."""
    candidates = [preferred, *[p for p in PORT_RANGE if p != preferred]]
    for port in candidates:
        if port in RESERVED_PORTS:
            continue
        h = health(port, timeout=0.5)
        if h and h.get("service") == "ccu":
            return port
        if _port_free(port):
            return port
    raise SystemExit(f"no free port in {PORT_RANGE.start}-{PORT_RANGE.stop - 1}; pass --port")


def wait_healthy(port: int, seconds: float = 25.0) -> dict | None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        h = health(port, timeout=1.0)
        if h and h.get("service") == "ccu":
            return h
        time.sleep(0.5)
    return None


def server_problem(port: int, token: str) -> str | None:
    """Why the server isn't usable, or None. Makes one real, harmless tool call."""
    h = health(port) or {}
    if h.get("version") != __version__:
        return f"ccu {h.get('version', '(unknown)')} is answering on port {port}, not {__version__}"
    import asyncio

    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    def direct(headers=None, timeout=None, auth=None) -> httpx.AsyncClient:
        return httpx.AsyncClient(headers=headers, timeout=timeout, auth=auth, trust_env=False)

    async def call() -> bool:
        async with streamablehttp_client(f"http://127.0.0.1:{port}/mcp", httpx_client_factory=direct,
                                         headers={"Authorization": f"Bearer {token}"}) as (read, write, _):
            async with ClientSession(read, write) as s:
                await s.initialize()
                return not (await s.call_tool("session_info", {})).isError

    try:
        ok = asyncio.run(asyncio.wait_for(call(), 20))
    except Exception:  # noqa: BLE001 - any failure means the same to the owner
        ok = False
    return None if ok else "the server is up, but a test call failed"


def _script(name: str) -> str:
    """Path of one of our installed entry-point executables."""
    exe = name + (".exe" if IS_WIN else "")
    sibling = Path(sys.executable).parent / exe
    if sibling.exists():
        return str(sibling)
    found = shutil.which(name)
    if found:
        return found
    raise SystemExit(f"could not find the `{name}` executable (is ccu installed with `uv tool install`?)")


def _run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def extension_source() -> Path:
    """The bundled extension (wheel) or the repo copy (editable/dev install)."""
    pkg = Path(__file__).resolve().parent
    for cand in (pkg / "extension", pkg.parents[1] / "extension"):
        if (cand / "manifest.json").exists():
            return cand
    raise SystemExit("bundled Chrome extension not found")


def extension_dir() -> Path:
    return cfgmod.data_dir() / "extension"


def host_manifest_path() -> Path:
    return cfgmod.data_dir() / f"{native_host.HOST_NAME}.json"


def _claude() -> str | None:
    """The real one if we know where it is: a wrapper on PATH can send the command to another computer."""
    from claude_computer_use.hub import agents

    return (agents.command("claude") or [shutil.which("claude")])[0]


# ----------------------------------------------------------------- autostart + process

pid_file = cfgmod.pid_file


def _app() -> list[str] | None:
    """How to start the desktop app, or None if it isn't installed or there is no screen for it."""
    if IS_WIN:
        places = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "ccu-desktop" / "ccu.exe"]
    elif os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        places = [Path("/opt/ccu/ccu-desktop"), cfgmod.data_dir() / "ccu.AppImage"]
    else:
        return None
    return next(([str(p)] for p in places if p.is_file()), None)


def open_app(page: str) -> None:
    """Open the desktop app at one of its pages. If it runs already, its window comes to the front."""
    kw = {"creationflags": 0x00000008 | 0x00000200} if IS_WIN else {"start_new_session": True}
    subprocess.Popen([*_app(), f"--page={page}"], close_fds=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def _user_unit() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "systemd" / "user" / "ccu.service"


def install_autostart() -> None:
    if not IS_WIN:
        if not shutil.which("systemctl"):
            _warn("no systemd here, so ccu can't start at login; run `ccu serve` yourself")
            return
        unit = _user_unit()
        unit.parent.mkdir(parents=True, exist_ok=True)
        unit.write_text("[Unit]\nDescription=ccu server\nAfter=graphical-session.target\n\n"
                        f"[Service]\nExecStart=\"{_script('ccu')}\" serve\nRestart=on-failure\nRestartSec=5\n\n"
                        "[Install]\nWantedBy=default.target\n", encoding="utf-8")
        _run(["systemctl", "--user", "daemon-reload"])
        r = _run(["systemctl", "--user", "enable", "ccu.service"])
        if r.returncode:
            _warn(f"couldn't turn on start at login: {r.stderr.strip()}")
        else:
            _ok("autostart at login (systemd user service ccu)")
        return
    import winreg

    exe = _script("ccu-serve-w")
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY)
    winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, f'"{exe}"')
    winreg.CloseKey(key)
    _ok(f'autostart at logon (HKCU Run "{RUN_VALUE}")')


def remove_autostart() -> None:
    if not IS_WIN:
        if _user_unit().exists():
            _run(["systemctl", "--user", "disable", "ccu.service"])
            _user_unit().unlink()
        return
    import winreg

    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE)
        winreg.DeleteValue(key, RUN_VALUE)
        winreg.CloseKey(key)
    except OSError:
        pass


def start_server(port: int) -> bool:
    if health(port, timeout=0.5):
        return True
    d = cfgmod.data_dir()
    d.mkdir(parents=True, exist_ok=True)
    if IS_WIN:
        # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: no console, and never in
        # this terminal's Ctrl-C group.
        subprocess.Popen([_script("ccu-serve-w")], close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=0x00000008 | 0x00000200)
    else:
        log = open(d / "server.log", "ab")
        subprocess.Popen([_script("ccu"), "serve"], stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    return wait_healthy(port) is not None


def _started(pid: int) -> float | None:
    """When a process started, or None if there is no such process."""
    try:
        if IS_WIN:
            import win32api
            import win32process

            h = win32api.OpenProcess(0x1000, False, pid)  # may only ask about it
            return win32process.GetProcessTimes(h)["CreationTime"].timestamp()
        ticks = int(Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[19])
        boot = next(line for line in Path("/proc/stat").read_text().splitlines() if line.startswith("btime"))
        return int(boot.split()[1]) + ticks / os.sysconf("SC_CLK_TCK")
    except Exception:  # noqa: BLE001 - gone, or not ours
        return None


def stop_server() -> bool:
    """Stop the server recorded in the pid file (only ever OUR server)."""
    try:
        pid, written = int(pid_file().read_text().strip()), pid_file().stat().st_mtime
    except (OSError, ValueError):
        return False
    began = _started(pid)
    if began is None or began > written + 1:  # the number now belongs to a program that started later
        pid_file().unlink(missing_ok=True)
        return False
    pid_file().unlink(missing_ok=True)  # first, so the hooks that wait see it is on purpose, and end
    try:
        if IS_WIN:
            _run(["taskkill", "/PID", str(pid), "/F"])  # not the windows it opened: Claude Code in one may have run this
        else:
            import signal

            os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    return True


# ----------------------------------------------------------------- Claude Code

def register_claude(port: int, token: str) -> bool:
    claude = _claude()
    if not claude:
        _fail("`claude` not found on PATH — install Claude Code, then re-run `ccu setup`")
        return False
    _run([claude, "mcp", "remove", MCP_NAME, "-s", "user"])
    r = _run([claude, "mcp", "add", "--transport", "http", "--scope", "user", MCP_NAME,
              f"http://127.0.0.1:{port}/mcp", "--header", f"Authorization: Bearer {token}"])
    if r.returncode != 0:
        _fail(f"`claude mcp add` failed: {r.stderr.strip() or r.stdout.strip()}")
        return False
    _ok(f'Claude Code MCP server "{MCP_NAME}" -> http://127.0.0.1:{port}/mcp (user scope)')
    return True


def unregister_claude() -> None:
    claude = _claude()
    if claude:
        _run([claude, "mcp", "remove", MCP_NAME, "-s", "user"])


def skill_source() -> Path:
    return Path(__file__).with_name("skill") / "SKILL.md"


def _skill() -> Path:
    from claude_computer_use.hub import hooks

    return hooks.file_of("claude-code").parent / "skills" / "ccu" / "SKILL.md"


def _skill_is_ours() -> bool:
    try:
        return SKILL_MARK in _skill().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def install_skill() -> bool:
    """So that "set up ccu" is enough in any Claude on this computer. False if the owner has one with that name."""
    if _skill().parent.exists() and not _skill_is_ours():
        _warn(f"{_skill().parent} is a skill of your own, so ccu's was not added")
        return False
    _skill().parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(skill_source(), _skill())
    _ok('Claude Code knows what to do when you say "set up ccu"')
    return True


def remove_skill() -> None:
    if _skill_is_ours():
        shutil.rmtree(_skill().parent)


# ----------------------------------------------------------------- Chrome

def install_extension_files() -> Path:
    dst = extension_dir()
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(extension_source(), dst)
    return dst


def register_native_host() -> list[str]:
    """Write the host manifest and register it for Chrome/Chromium/Edge/Brave."""
    exe = _script("ccu-native-host")
    manifest = native_host.host_manifest(exe)
    done = []
    if IS_WIN:
        path = host_manifest_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        import winreg

        for base in _WIN_NM_KEYS:
            key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, f"{base}\\{native_host.HOST_NAME}")
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(path))
            winreg.CloseKey(key)
            done.append(base.split("\\")[1])
    else:
        for d in _LINUX_NM_DIRS:
            p = Path(d).expanduser()
            p.mkdir(parents=True, exist_ok=True)
            (p / f"{native_host.HOST_NAME}.json").write_text(json.dumps(manifest, indent=2))
            done.append(p.parent.name)
    return done


def unregister_native_host() -> None:
    if IS_WIN:
        import winreg

        for base in _WIN_NM_KEYS:
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, f"{base}\\{native_host.HOST_NAME}")
            except OSError:
                pass
    else:
        for d in _LINUX_NM_DIRS:
            (Path(d).expanduser() / f"{native_host.HOST_NAME}.json").unlink(missing_ok=True)
    host_manifest_path().unlink(missing_ok=True)


def native_host_registered() -> bool:
    if IS_WIN:
        import winreg

        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 f"{_WIN_NM_KEYS[0]}\\{native_host.HOST_NAME}")
            val, _ = winreg.QueryValueEx(key, "")
            winreg.CloseKey(key)
            return Path(val).exists()
        except OSError:
            return False
    return (Path(_LINUX_NM_DIRS[0]).expanduser() / f"{native_host.HOST_NAME}.json").exists()


def _find_chrome() -> str | None:
    if IS_WIN:
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                     os.environ.get("LOCALAPPDATA")):
            if base:
                p = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
                if p.exists():
                    return str(p)
        return None
    return shutil.which("google-chrome") or shutil.which("chromium")


def print_extension_steps(open_browser: bool, clip: bool = True) -> None:
    path = str(extension_dir())
    print()
    print("  Chrome extension (one time):")
    _info("1. Open chrome://extensions")
    _info("2. Turn on 'Developer mode' (top right)")
    _info("3. Click 'Load unpacked' and pick this folder:")
    _info(f"     {path}")
    _info("It pairs itself (no token to paste). Its toolbar badge shows ON when connected.")
    if IS_WIN and clip:
        try:
            if _run(["clip"], input=path).returncode == 0:  # not while the screen is locked
                _info("(The folder path is on your clipboard.)")
        except OSError:
            pass
    if open_browser:
        chrome = _find_chrome()
        if chrome:
            try:
                subprocess.Popen([chrome, "chrome://extensions"], close_fds=True)
            except OSError:
                pass


# ----------------------------------------------------------------- commands

def cmd_setup(args) -> int:
    print(f"Claude Computer Use v{__version__} — setup")
    cfg = cfgmod.load_config()
    if close_files():
        cfg = cfgmod.load_config()
        _ok("other accounts could read ccu's tokens: access removed and every token replaced")
    port = args.port or choose_port(int(cfg["port"]))
    if port in RESERVED_PORTS:
        raise SystemExit(f"port {port} is reserved for other local agents; pick another")
    cfg = cfgmod.save_config({"port": port, "host": "127.0.0.1"})
    token = cfgmod.rotate_token() if args.rotate_token else cfg["bearer_token"]
    _ok(f"config {cfgmod.config_file()} (port {port})")

    if not args.no_autostart:
        install_autostart()
    # Always restart: picks up a new port and new code after an upgrade.
    if stop_server():
        time.sleep(1.0)
    if start_server(port):
        problem = server_problem(port, token)
    else:
        problem = f"server did not come up. See {cfgmod.data_dir() / 'server.log'}"
    if problem:
        _fail(problem)
    else:
        _ok(f"server running on http://127.0.0.1:{port}, and a test call worked")

    has_claude = not args.no_claude and register_claude(port, token)
    if has_claude:
        install_skill()

    if not args.no_chrome:
        dst = install_extension_files()
        _ok(f"extension files at {dst}")
        try:
            browsers = register_native_host()
            _ok(f"native pairing host registered ({', '.join(browsers)})")
        except Exception as exc:  # noqa: BLE001
            _fail(f"native host registration failed: {exc}")
        print_extension_steps(open_browser=not args.no_open, clip=not args.no_open)

    print()
    if problem:
        print("Setup did not finish. Fix the [FAIL] line above, then run `ccu setup` again.")
        return 1
    if args.no_claude:
        done = "Done."
    elif has_claude:
        done = "Done. Claude Code windows you open from now on have ccu."
    else:
        done = "Claude Code doesn't have ccu yet: see the [FAIL] line above. Everything else is done."
    print(f"{done} `ccu doctor` says what comes next.")
    return 0


def cmd_doctor(args) -> int:
    print(f"Claude Computer Use v{__version__} — doctor")
    cfg = cfgmod.load_config()
    port = int(cfg["port"])
    bad = 0
    if port in RESERVED_PORTS:
        _fail(f"port {port} collides with another local agent; run `ccu setup --port {cfgmod.DEFAULT_PORT}`")
        bad += 1
    else:
        _ok(f"config {cfgmod.config_file()} (port {port}, host {cfg['host']})")
    h = health(port)
    if h and h.get("service") == "ccu":
        _ok(f"server up (v{h.get('version')}, platform {h.get('platform')})")
        if h.get("extension_connected"):
            _ok("Chrome extension connected")
        else:
            _warn("Chrome extension not connected (load it from chrome://extensions; see `ccu pair`)")
    elif h:
        _fail(f"something else answers on port {port}: {h}")
        bad += 1
    else:
        _fail(f"server not reachable on 127.0.0.1:{port} — run `ccu start`")
        bad += 1
    claude = _claude()
    if not claude:
        _fail("`claude` not on PATH")
        bad += 1
    else:
        r = _run([claude, "mcp", "get", MCP_NAME])
        if r.returncode == 0 and f":{port}/mcp" in r.stdout:
            _ok(f'Claude Code has MCP server "{MCP_NAME}"')
        else:
            _fail(f'Claude Code is missing "{MCP_NAME}" (or it points at another port) — run `ccu setup`')
            bad += 1
    if native_host_registered():
        _ok(f"native pairing host {native_host.HOST_NAME} registered")
    else:
        _warn("native pairing host not registered — run `ccu setup`")
    if (extension_dir() / "manifest.json").exists():
        _ok(f"extension files at {extension_dir()}")
    else:
        _warn("extension files missing — run `ccu setup`")
    from claude_computer_use.hub import isolation
    from claude_computer_use.security import files

    if files.others(cfgmod.config_dir()):
        _fail("another account on this computer can read ccu's tokens — run `ccu setup`")
        bad += 1
    if not isolation.problem():
        _ok("agents and Grok's server run as a separate user, who can't read your files")
    elif _was_isolated():
        _info(isolation.problem())
    elif _as_owner():
        _info("agents and Grok's server run as you, as you chose. `ccu isolate` gives them a separate user")
    if say := _unchecked():
        _info(say)
    print()
    if bad:
        print(f"{bad} problem(s) found.\nNext: run `ccu setup --no-open`. It repairs what it can.")
        return 1
    print_next()
    return 0


def _unchecked() -> str:
    """Cursor runs Claude Code's hooks too, so it may look as if one check were enough for both."""
    from claude_computer_use.hub import connect, hooks
    from claude_computer_use.security.core import CoreError

    try:
        if connect.found()["cursor"] and hooks.current("claude-code", "check") and not hooks.current("cursor", "check"):
            return ("Claude Code asks ccu before it uses its tools, but Cursor doesn't. "
                    "If the owner wants that too: `ccu connect cursor --windows --check`")
    except CoreError:  # one of the files can't be read, which the app says
        pass
    return ""


def print_next() -> None:
    """The one thing to do next. Claude's skill goes by it, so it names the command."""
    from claude_computer_use.hub import connect
    from claude_computer_use.security import listeners, policy
    from claude_computer_use.setup_tools import INSTALLS, by_hand

    try:
        steps = {s["id"]: s for s in _core("GET", "/v1/state")["steps"]}
    except (Exception, SystemExit):  # noqa: BLE001 - whatever is wrong, setup starts a new server
        return print("Next: ccu's server gives no answer. Run `ccu setup --no-open`.")
    todo = next((k for k, s in steps.items() if not s["done"]), None)
    if todo == "phone":
        if not listeners.tailscale_exe():
            how = f"Run: {by_hand('tailscale')}" if "tailscale" in INSTALLS else \
                "See https://tailscale.com/download/linux"
            say = ("install Tailscale. It connects the phone to this computer, and nobody else gets in. "
                   f"{how}\nThen the owner signs in to it, here and on the phone, with the same account.")
        elif not listeners.tailscale_ip():
            say = "turn on Tailscale on this computer. The owner opens it and signs in."
        else:
            say = ("ask the owner to get their phone ready, and wait until they say it is:\n"
                   "  1. Install Tailscale on the phone, sign in with the same account as here, and turn it on.\n"
                   f"  2. Install the ccu app: {APK}\n"
                   "Then run `ccu pair-phone`. It opens ccu's window with a code. They press Pair in the app and scan it.")
    elif todo == "agent":
        here = connect.found()
        names = [label for name, label in connect.APPS.items() if here[name]]
        run = " ".join(["claude", *(n for n in ("codex", "cursor") if here[n])])
        say = (f"ask the owner which agents should work together. On this computer: {', '.join(['Claude Code', *names])}. "
               "Ask too whether they want to approve each message, and whether agents that get started run as them or as a "
               f"separate {USER}. Then run `ccu connect {run} --messages ask`, with `--run-as me` or `--run-as separate`. "
               "The owner approves all of it once on the phone.")
    elif todo == "account":
        apart = ("Tell the owner: Windows asks you now, and then a window opens where you sign in to each agent. Then run `ccu isolate`."
                 if IS_WIN else "The owner runs `ccu isolate` in a terminal. It asks for their password.")
        if _was_isolated():
            say = f"ccu was updated, so the agents' separate user needs renewing. {apart}"
        else:
            say = (("messages between open windows work already. " if policy.load_policy()["hub"]["talk"] else "")
                   + "Before new agents can be started, the owner chooses how they run. Ask, if they haven't said yet:\n"
                   "  As them: the simplest. Agents could read and change their files. Run `ccu connect --run-as me`. The phone asks once.\n"
                   f"  As a separate {USER}: agents can't open their files. {apart}")
    elif todo in ("signin", None) and _codex_app_waits():
        after = _sign_in_next(steps) if todo else "everything else is set up."
        say = ("Codex in the ChatGPT app doesn't run ccu's hooks yet, so its chats get no messages from the other agents. "
               "Ask the owner whether you should set that up now, or whether they want to do it themselves. You: run "
               "`ccu codex-app`. Themselves: they type `ccu codex-app` in a terminal. Either way their phone asks once and "
               f"names the exact commands. They can skip it. After it, or if they skip it: {after}")
    elif todo == "signin":
        say = _sign_in_next(steps)
    else:
        return print("Everything is set up. Open a new Claude Code window and type: ask Codex to say hello"
                     if _has_codex() else "Everything is set up. Open a new Claude Code window to use it.")
    print(f"Next: {say}")


def _sign_in_next(steps: dict) -> str:
    if _apart():
        return f"sign in to {' and '.join(steps['signin']['agents'])} in the window that `ccu isolate` opens. Run it."
    return ("one more Codex sign-in, only for the Codex that other agents start in the background. The ChatGPT app and "
            "its chats don't need it, and the same ChatGPT account is fine. The owner can skip it: everything else works "
            "without it. If they want it, tell them: Your browser opens now. Sign in to Codex there. Then run `ccu sign-in`.")


def _codex_app() -> dict:
    """Whether Codex in the ChatGPT app runs ccu's hooks, as far as ccu's server knows. It never waits long for that."""
    try:
        return _core("GET", "/v1/codex-app")
    except (Exception, SystemExit):  # noqa: BLE001 - then it can't tell
        return {"trusted": None}


def _codex_app_waits() -> bool:
    return _codex_app().get("trusted") is False


def _as_owner() -> bool:
    """The owner chose that agents run as them."""
    from claude_computer_use.security import policy

    return bool(policy.load_policy()["hub"]["reduced_protection"])


def _was_isolated() -> bool:
    from claude_computer_use.hub import isolation

    return isolation.made()


def _has_codex() -> bool:
    from claude_computer_use.security import policy

    return any(a.get("kind") == "codex" and a.get("enabled") for a in policy.load_policy()["hub"]["agents"].values())


def cmd_serve(args) -> int:
    _serve_with_pidfile()
    return 0


def _serve_with_pidfile() -> None:
    from claude_computer_use import server

    port = int(cfgmod.load_config()["port"])
    h = health(port, timeout=0.5)
    if h and h.get("service") == "ccu":
        print(f"ccu already running on port {port}", flush=True)
        return
    pid_file().parent.mkdir(parents=True, exist_ok=True)
    pid_file().write_text(str(os.getpid()))
    try:
        server.main()
    finally:
        try:
            if pid_file().read_text().strip() == str(os.getpid()):
                pid_file().unlink()
        except OSError:
            pass


def serve_background() -> None:
    """Entry point for the console-less `ccu-serve-w` (autostart at logon)."""
    d = cfgmod.data_dir()
    d.mkdir(parents=True, exist_ok=True)
    log = open(d / "server.log", "a", buffering=1, encoding="utf-8")
    sys.stdout = sys.stderr = log
    _serve_with_pidfile()


def cmd_start(args) -> int:
    port = int(cfgmod.load_config()["port"])
    if start_server(port):
        print(f"ccu server running on http://127.0.0.1:{port}")
        return 0
    print(f"ccu server did not start — see {cfgmod.data_dir() / 'server.log'}")
    return 1


def cmd_stop(args) -> int:
    print("stopped" if stop_server() else "no running ccu server recorded")
    return 0


def cmd_pair(args) -> int:
    cfg = cfgmod.load_config()
    if args.show:
        print(f"port:  {cfg['port']}")
        print(f"token: {cfgmod.role_token('extension')}  (Chrome extension only)")
        return 0
    print("The CCU Bridge extension pairs itself through the native host "
          f"{native_host.HOST_NAME} (registered: {'yes' if native_host_registered() else 'no'}).")
    print("Click 'Pair' in the extension popup to refresh it.")
    print_extension_steps(open_browser=False)
    return 0


def cmd_uninstall(args) -> int:
    print("Removing Claude Computer Use…")
    unregister_claude()
    remove_skill()
    _ok(f'removed Claude Code MCP server "{MCP_NAME}" and the skill')
    stop_server()
    remove_autostart()
    _ok("stopped the server and removed autostart")
    unregister_native_host()
    _ok("removed native pairing host")
    shutil.rmtree(extension_dir(), ignore_errors=True)
    _ok("removed extension files (also click 'Remove' on CCU Bridge in chrome://extensions)")
    from claude_computer_use.hub import hooks

    problems = hooks.remove_all()
    for p in problems:
        _fail(f"{p}. If that file names ccu-hook, delete those entries yourself, or the app may refuse every tool")
    if not problems:
        _ok("removed ccu's hooks from Claude Code and Codex")
    if args.purge:
        shutil.rmtree(cfgmod.config_dir(), ignore_errors=True)
        shutil.rmtree(cfgmod.data_dir(), ignore_errors=True)
        _ok("deleted config, token and logs")
    if _app():
        _info("the desktop app is still there: remove \"ccu\" where this computer lists its apps")
    return 1 if problems else 0


# ----------------------------------------------------------------- security

def _rule_pairs(items: list[str] | None) -> dict[str, str]:
    out = {}
    for item in items or []:
        k, sep, v = item.partition("=")
        if not sep:
            raise SystemExit(f"expected NAME=allow|ask|deny|default, got {item!r}")
        out[k.strip()] = v.strip()
    return out


def cmd_client(args) -> int:
    from claude_computer_use.security import policy

    if args.action == "list":
        pol = policy.load_policy()
        for name, c in pol["clients"].items():
            state = "on" if c.get("enabled", True) else "OFF"
            where = "this PC only" if c.get("loopback_only") else "this PC + Tailscale"
            print(f"{name:16} {state:3}  {where:20} expires {c.get('expires_at') or 'never'}")
            print(f"{'':16} tiers {c.get('tiers')}  tools {c.get('tools') or {}}")
        print(f"kill switch: {'ON' if pol.get('kill_switch') else 'off'}")
        return 0
    if not args.name:
        raise SystemExit("client name required")
    if args.action in ("add", "rotate"):
        known = args.name in policy.load_policy()["clients"]
        if args.action == "rotate" and (not known or args.name == policy.LOCAL_CLIENT):
            raise SystemExit("no such client (rotate claude-code with `ccu setup --rotate-token`)")
        token = policy.new_token()
        if not _change("client_add", name=args.name, token_sha256=policy.hash_token(token), preset=args.preset,
                       ttl_days=args.ttl_days, loopback_only=args.local_only):
            return 1
        print(f"Token for {args.name!r}. It is shown once; give it only to that agent:")
        print(f"  {token}")
        port = int(cfgmod.load_config()["port"])
        print(f"MCP URL: http://127.0.0.1:{port}/mcp  (header Authorization: Bearer <token>)")
        return 0
    if args.action == "remove":
        return 0 if _change("client_remove", name=args.name) else 1
    fields = {"tiers": _rule_pairs(args.tier), "tools": _rule_pairs(args.tool)}
    if args.enable or args.disable:
        fields["enabled"] = bool(args.enable)
    return 0 if _change("client_rules", name=args.name, **fields) else 1


def _wait_for_phone(before: set[str], until: float) -> int:
    while time.time() < until:
        new = [d for d in _ask_core("GET", "/v1/state")["phones"] if d["id"] not in before]
        if new:
            print(f"Paired with {new[0]['name']}.")
            return 0
        time.sleep(POLL_SECONDS)
    print("No phone paired in time. Run this again for a new code.")
    return 1


def cmd_pair_phone(args) -> int:
    from urllib.parse import urlencode

    import segno

    from claude_computer_use.security import listeners

    before = {p["id"] for p in _ask_core("GET", "/v1/state")["phones"]}
    if not listeners.tailscale_ip():
        raise SystemExit("ccu: Tailscale is off on this computer. Turn it on, then try again")
    if not args.here:  # what a terminal shows, the agent that runs it can read, and the first phone needs no other approval
        if _app():
            open_app("phones")
            print("ccu's window shows a code. In the ccu app on the phone, press Pair and scan it.", flush=True)
            return 0 if args.no_wait else _wait_for_phone(before, time.time() + 540)
        if not sys.stdout.isatty():
            raise SystemExit("ccu: the ccu app isn't here to show the code, and whoever reads it can pair a phone. "
                             "So the owner opens a terminal and runs there: ccu pair-phone")
    p = _ask_core("POST", "/v1/pair/start")
    link = "ccu://pair?" + urlencode({"h": p["host"], "p": p["port"], "f": p["fingerprint"],
                                      "c": p["code"], "i": p["computer"]})
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the QR blocks need it on Windows
    print("In the ccu app on your phone, tap Pair and scan this. It works once, for 5 minutes.\n")
    segno.make(link, error="m").terminal(sys.stdout, compact=True)
    print(f"\n{link}")
    if args.no_wait:
        return 0
    return _wait_for_phone(before, p["expires"])


def cmd_reset_phones(args) -> int:
    """For a lost phone. Leaves everything locked until a new phone is paired."""
    from claude_computer_use.security import audit, policy
    from claude_computer_use.security.core import get_core

    if not _elevated():
        raise SystemExit("ccu: run this from a terminal opened as administrator")
    policy.update_policy(lambda pol: pol.__setitem__("kill_switch", True))
    reg = get_core().registry
    n = sum(reg.remove(d["id"]) for d in reg.list())
    audit.record("cli", "reset_phones", "done", f"{n} removed")
    print(f"Removed {n} phone(s) and locked ccu. Run `ccu pair-phone`, then `ccu unlock`.")
    return 0


def cmd_pair_forge(args) -> int:
    from claude_computer_use.hub import forge
    from claude_computer_use.hub.broker import HubError

    try:
        forge.pair(args.link)
    except HubError as exc:
        raise SystemExit(f"ccu: {exc}") from None
    print("Connected to Forge. Add it as an agent in the ccu app to use it.")
    return 0


def cmd_remote(args) -> int:
    if args.action == "status":
        r = _ask_core("GET", "/v1/state")["remote"]
        print(f"On until {time.strftime('%H:%M', time.localtime(r['until']))}: {r['url']}" if r["on"] else
              f"Off. {r['blocked'] or r['problem'] or 'Ready to turn on'}")
        return 0
    if args.action == "off":
        _ask_core("POST", "/v1/remote", {"on": False})
        print("Off. Grok can't reach this computer.")
        return 0
    if args.action == "disconnect":
        _ask_core("POST", "/v1/remote/disconnect")
        print("Grok is signed out and has to sign in again.")
        return 0
    before = _ask_core("GET", "/v1/state")["remote"]["problem"]
    if not _settle(_ask_core("POST", "/v1/remote", {"on": True, "minutes": args.minutes})):
        return 1
    for _ in range(60):  # the server and then the tunnel start just after the approval
        r = _ask_core("GET", "/v1/state")["remote"]
        if r["on"]:
            print(f"On for {args.minutes} minutes. In Grok, add this MCP server: {r['url']}")
            return 0
        if r["problem"] and r["problem"] != before:
            break
        time.sleep(POLL_SECONDS)
    raise SystemExit(f"ccu: it did not open. {r['problem'] or ''}".strip())


def _runas(exe: str, argv: list[str]) -> int | None:
    """Windows asks the owner, then it runs in a window of its own. None if they said no."""
    import pywintypes
    import win32event
    import win32process
    from win32com.shell import shell

    try:
        got = shell.ShellExecuteEx(fMask=0x40, lpVerb="runas", lpFile=exe,  # 0x40: tell us its process
                                   lpParameters=subprocess.list2cmdline(argv), nShow=1)
    except pywintypes.error as exc:
        if exc.winerror == 1223:
            return None
        raise SystemExit(f"ccu: Windows couldn't start it. {exc.strerror}") from None
    while win32event.WaitForSingleObject(got["hProcess"], 500) == win32event.WAIT_TIMEOUT:
        pass  # in steps, so Ctrl+C still works
    return win32process.GetExitCodeProcess(got["hProcess"])


def _as_admin(argv: list[str]) -> int:
    """Run this command again as administrator, wait for it, and give back its exit code."""
    if IS_WIN:
        print("Windows asks for permission now. If you don't see that, look at the taskbar. "
              "Then a window opens. This can take a few minutes…", flush=True)
        code = _runas(_script("ccu"), [*argv, "--window"])
        if code is None:
            raise SystemExit("ccu: you said no to Windows. Nothing was changed")
        return code
    if not sys.stdin.isatty():
        raise SystemExit(f"ccu: this needs your password. Open a terminal and run: ccu {' '.join(argv)}")
    keep = {"HOME": Path.home(), "PATH": os.environ.get("PATH", ""), "CCU_HOME": cfgmod.config_dir(),
            "CCU_DATA_DIR": cfgmod.data_dir()}
    return subprocess.call(["sudo", "env", *(f"{k}={v}" for k, v in keep.items()), _script("ccu"), *argv])


def cmd_isolate(args) -> int:
    if not _elevated():
        code = _as_admin(["isolate", *(["--sign-in", args.sign_in] if args.sign_in else []),
                          *(["--undo"] if args.undo else [])])
        print("Done." if code == 0 else "It did not finish. The window said why. Run it again.")
        return code
    if not args.window:
        return _isolate(args)
    try:
        code = _isolate(args)
    except (Exception, SystemExit) as exc:  # noqa: BLE001 - the window would close with the reason in it
        print(exc)
        code = 1
    if code:
        input("\nPress Enter to close this window.")
    return code


def _isolate(args) -> int:
    from claude_computer_use.hub import isolation
    from claude_computer_use.security import policy

    if not cfgmod.config_file().exists():
        raise SystemExit("ccu: no ccu setup found for this account. Open the administrator terminal as yourself")
    if args.undo:
        if isolation.made():
            _never_as_owner()
        isolation.undo()
        print("The separate user is gone. If agents should run as you from now on: ccu connect --run-as me")
        return 0
    all_agents = policy.load_policy()["hub"]["agents"]
    agents = {n: a["kind"] for n, a in all_agents.items() if a.get("kind") in ("claude", "codex")}
    if args.sign_in and args.sign_in != "claude" and args.sign_in not in agents:
        raise SystemExit(f"ccu: no agent named {args.sign_in}. You have: {', '.join(agents) or 'none yet'}")
    print("Setting up the separate accounts. This copies ccu, so it can take a few minutes…", flush=True)
    try:
        _ask_core("POST", "/v1/remote", {"on": False})  # the server that runs as the owner has the port that ccu-hub needs
    except SystemExit:
        pass  # then Grok isn't in either
    if isolation.made():  # before the first step, because one that fails leaves nothing that says there was one
        _never_as_owner()
    passwords = isolation.isolate(int(cfgmod.load_config()["port"]), copy=not args.sign_in or not isolation.python().exists())
    _ok("ccu-hub answers the internet and can't reach your files or network")
    _ok("ccu-agents runs the agents and can't reach your files or home network")
    _never_as_owner()
    todo = [args.sign_in] if args.sign_in else [
        n for n in isolation.accounts({n: a for n, a in all_agents.items() if a.get("enabled")})
        if n not in isolation.signed_in()]
    if todo and not args.sign_in and not sys.stdin.isatty():
        for n in todo:
            _info(f"next, sign in: ccu isolate --sign-in {n}")
        return 0
    if todo:
        print("\nNow sign in. Open the link in your browser. If the page gives you a code, paste it here and press "
              "Enter. ccu shows only links to Claude's and OpenAI's own pages.", flush=True)
    failed = 0
    for n in todo:
        kind = agents.get(n, "claude")
        print(f"\n{(all_agents.get(n) or {}).get('label') or n}:", flush=True)
        try:
            isolation.sign_in(passwords, n, kind)
        except OSError as exc:
            _fail(str(exc))
            failed += 1
            continue
        isolation.note_signed_in(n, kind)
        _ok(f"{n} is signed in")
    return 1 if failed else 0


def _never_as_owner() -> None:
    """With a separate user the owner's earlier choice is over. Undoing the separate user must not bring it back."""
    if _as_owner():
        try:
            _change("reduced_protection", on=False)
        except SystemExit as exc:
            _info(f"{exc}. Then switch off \"Run agents as me\" in ccu's Settings, under Protection")


def cmd_sign_in(args) -> int:
    """Each Codex that ccu starts has a sign-in of its own. When agents run as the owner, the browser is all it takes."""
    from claude_computer_use.hub import agents
    from claude_computer_use.security import policy
    from claude_computer_use.setup_tools import codex_home, codex_signed_in, with_screen

    if _apart():
        raise SystemExit(f"ccu: agents have a separate user, so run: ccu isolate{f' --sign-in {args.agent}' if args.agent else ''}")
    mine = {n: a for n, a in policy.load_policy()["hub"]["agents"].items() if a.get("kind") == "codex"}
    if args.agent and args.agent not in mine:
        raise SystemExit(f"ccu: no Codex is called {args.agent}. You have: {', '.join(mine) or 'none yet'}. Claude Code uses your own sign-in")
    todo = [args.agent] if args.agent else [n for n, a in mine.items() if a.get("enabled") and not codex_signed_in(n)]
    exe, failed = agents.command("codex"), 0
    if todo and not exe:
        raise SystemExit("ccu: Codex is not installed")
    for n in todo:
        name = mine[n].get("label") or n
        print(f"{name}: your browser opens now. Sign in there.", flush=True)
        code = subprocess.call([*exe, "login"], env=with_screen(agents.Codex.env(codex_home(n))), stdin=subprocess.DEVNULL)
        if code == 0 and codex_signed_in(n):
            _ok(f"{name} is signed in")
        else:
            _fail(f"{name} is not signed in. Run the same command to try again")
            failed += 1
    if not todo:
        print("Every Codex is signed in already.")
    return 1 if failed else 0


def cmd_codex_app(args) -> int:
    """Codex in the ChatGPT app runs ccu's hooks only once they are trusted. The phone decides, and Codex saves it."""
    got = _ask_core("POST", "/v1/codex-app", {}, 60)
    if got["status"] != "done":
        if not _settle(got):
            print("Nothing was changed.")
            return 1
        got = _ask_core("POST", "/v1/codex-app", {"approved": got["id"]}, 60)
    for line in got["said"]:
        print(line)
    return 0


def cmd_lock(args) -> int:
    from claude_computer_use.security import audit, policy

    if not args.on:
        return 0 if _change("unlock") else 1
    try:
        failed = int(_core("POST", "/v1/stop").get("failed") or 0)
    except (Exception, SystemExit):  # noqa: BLE001 - whatever is wrong with it, it has to end
        failed = 0
        stopped = stop_server()  # and the agents with it
        try:
            policy.save_lock()
        except Exception as exc:  # noqa: BLE001
            print(f"The lock could not be saved in {policy.policy_file()} ({type(exc).__name__}). "
                  + ("The server was stopped; fix that file before you start it again." if stopped else
                     "No server was found to stop. Fix that file, then run ccu lock again."))
            return 1
        audit.record("cli", "stop", "done", "the server was stopped" if stopped else "the server was not running")
        print("Locked. The server was stopped, and the agents it ran. If Forge was working on something, stop it in Forge."
              if stopped else "Locked. No server was running. If Forge is working on something, stop it in Forge.")
        return 0
    print("Locked. Every agent is stopped and every call is refused until you unlock on your phone.")
    if failed:
        print(f"{failed} parts reported a problem while stopping. Run ccu stop to end everything.")
    return 1 if failed else 0


def _team(kinds: list[str], folder: str | None, **more) -> int:
    """Everything the owner chose for these agents, in one approval."""
    from claude_computer_use.hub import steps
    from claude_computer_use.security.core import CoreError

    try:
        body = {"kinds": kinds, **({"folder": str(Path(steps.local(folder)).resolve())} if folder else {}), **more}
    except CoreError as exc:
        raise SystemExit(f"ccu: {exc}") from None
    got = _ask_core("POST", "/v1/team", body, 60)
    if got.get("nothing"):
        print("That is already set up.")
        return 0
    return 0 if _settle(got) else 1


def cmd_connect(args) -> int:
    from claude_computer_use.hub import together

    if not args.names:
        return _run_as(args.run_as) if args.run_as else _connections()
    names, forge, grok = [n for n in args.names if n != "forge"], "forge" in args.names, "grok" in args.names
    if names:
        rule = {**({"rule": args.messages} if args.messages else {}), **({"run_as": args.run_as} if args.run_as else {})}
        if _team(names, args.folder, windows=args.windows, check=args.check, **rule):
            return 1
        for line in together.afterwards(names, args.windows, args.check):
            print(line)
    if forge:
        try:
            open_app("forge")
            print("Forge: ccu's window is open at Forge. The owner presses Connect there, approves it on the phone, and pastes "
                  "what it shows into Forge. It has a key, so it is shown only there.")
        except (OSError, TypeError):  # the app isn't installed, or there is no screen
            print("Forge: open the ccu app at Agents, Forge, and press Connect. It shows what to paste into Forge.")
    if grok and not _apart() and _was_isolated():
        print("Grok bot: ccu was updated, so the separate user needs renewing first. Run `ccu isolate`, then `ccu connect grok`.")
    elif grok and not _apart() and not _as_owner():
        print("Grok bot: first the owner chooses how agents and the part that Grok talks to run. As them: `ccu connect --run-as me`. "
              f"As a separate {USER}: `ccu isolate`. Then `ccu connect grok`.")
    elif grok:
        say = 'switches on "Let Grok bot in", approves it on the phone, and gives Grok what "Sign in" shows: an address and a code'
        try:
            open_app("grok")
            print(f"Grok bot: ccu's window is open at Grok bot. The owner {say}. The code is shown only there. Grok can message then. "
                  "To let it start agents too, the owner adds a folder in ccu's Settings, because Grok can't pick one.")
        except (OSError, TypeError):
            print(f"Grok bot: the owner opens the ccu app at Agents, Grok bot, {say}.")
    return 0


def _run_as(who: str) -> int:
    """Only this choice, for whoever changes their mind."""
    if who == "me" and _was_isolated():
        raise SystemExit("ccu: agents have a separate user already. If they should run as you instead, run `ccu isolate --undo` first")
    if not _change("reduced_protection", on=who == "me"):
        return 1
    print("Agents run as you." if who == "me" else "Agents don't run as you. To make their separate user, run `ccu isolate`.")
    return 0


def _apart() -> bool:
    from claude_computer_use.hub import isolation

    return not isolation.problem()


def _connections() -> int:
    """What is on this computer, and how far each one is connected."""
    from claude_computer_use.hub.hooks import EVENTS
    from claude_computer_use.security import policy

    state, hub = _ask_core("GET", "/v1/state"), policy.load_policy()["hub"]
    apps = [{"name": "claude-code", "label": "Claude Code", "found": True, "connected": True}, *state["connect"]]
    for a in apps:
        hooks = {o["id"]: o["installed"] for h in state["hooks"] if h["app"] == a["name"] for o in h["ours"]}
        say = ["not on this computer" if not a["found"] else "connected" if a["connected"] else "not connected"]
        codex = _codex_app() if a["name"] == "codex" and any(hooks.values()) else {"trusted": True}
        off = codex.get("off") or []
        does = [words for hook, words in (("messages", "get messages"), ("check", "ask ccu first"))
                if hooks.get(hook) and not set(EVENTS[hook]) & set(off)]
        if codex.get("trusted") is False:
            say.append("its windows get no messages yet, because Codex doesn't trust ccu's hooks. Run `ccu codex-app`")
        elif codex.get("trusted") is None:  # a Codex terminal, where the owner may have trusted them with /hooks
            say.append(f"its windows {' and '.join(does)} if Codex trusts ccu's hooks")
        else:
            say += [f"its windows {words}" for words in does]
        if off:
            say.append(f"Codex has switched off ccu's hooks for {', '.join(off)}")
        print(f"{a['label']:12} {', '.join(say)}")
    for name, a in hub["agents"].items():
        mode = hub["pairs"].get(f"claude-code>{name}", "off")
        how = {"ask": "after you approve each message", "allow": "without asking you"}.get(mode, "not yet")
        print(f"{a.get('label', name)} in the background ({name}): {'on' if a.get('enabled') else 'off'}. Claude Code may message it: {how}")
    if hub["any_folder"]:
        print("Folders: any Git project on this computer. Whoever starts an agent names it")
    for name, p in hub["projects"].items():
        print(f"Folder {p['path']} ({name}): {'on' if p.get('enabled') else 'off'}")
    return 0


def cmd_agent(args) -> int:
    from claude_computer_use.security import policy

    if args.action == "list":
        for name, a in policy.load_policy()["hub"]["agents"].items():
            print(f"{name:16} {a.get('kind'):7} {'on ' if a.get('enabled') else 'off'}  {a.get('label', name)}")
        return 0
    if args.action == "add" and args.folder:
        return _team(args.names, args.folder)
    if len(args.names) != 1:
        raise SystemExit("one agent name required")
    args.name = args.names[0]
    if args.action == "remove":
        return 0 if _change("agent_remove", name=args.name) else 1
    if not args.kind:
        raise SystemExit("--kind is claude, codex or forge. Or say --folder FOLDER, and Claude Code may message it there")
    label = {"label": args.label} if args.label else {}
    return 0 if _change("agent_set", name=args.name, kind=args.kind, enabled=True, **label) else 1


def cmd_patch(args) -> int:
    try:
        data = _fetch("GET", f"/v1/runs/{urllib.parse.quote(args.run, safe='')}/patch")
    except ConnectionError:
        raise SystemExit("ccu: the server isn't running, and it keeps changes only while it runs") from None
    out = Path(args.output or f"{args.run}.diff")
    out.write_bytes(data)
    print(f"Saved {out}. Read it, then in the project's folder run: git apply \"{out.resolve()}\"")
    return 0


def cmd_audit(args) -> int:
    from claude_computer_use.security import audit

    if args.verify:
        ok, n = audit.verify()
        print(f"audit log OK ({n} entries)" if ok else f"audit log TAMPERED at line {n}")
        return 0 if ok else 1
    for e in audit.tail(args.n):
        print(f"{e['ts'][:19]}  {e['client']:12} {e['tool']:22} {e['outcome']:9} {e.get('reason', '')}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ccu", description="Claude Computer Use: desktop + Chrome control for Claude Code")
    p.add_argument("--version", action="version", version=f"ccu {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("setup", help="one-time setup (safe to re-run)")
    s.add_argument("--port", type=int, help=f"server port (default {cfgmod.DEFAULT_PORT}, or next free)")
    s.add_argument("--rotate-token", action="store_true", help="generate a new bearer token")
    s.add_argument("--no-autostart", action="store_true", help="don't start the server at logon")
    s.add_argument("--no-claude", action="store_true", help="don't register with Claude Code")
    s.add_argument("--no-chrome", action="store_true", help="skip the Chrome extension + pairing")
    s.add_argument("--no-open", action="store_true", help="don't open chrome://extensions")
    s.set_defaults(fn=cmd_setup)

    sub.add_parser("doctor", help="check the install, and say what to do next").set_defaults(fn=cmd_doctor)
    sub.add_parser("serve", help="run the server in the foreground").set_defaults(fn=cmd_serve)
    sub.add_parser("start", help="start the background server").set_defaults(fn=cmd_start)
    sub.add_parser("stop", help="stop the background server").set_defaults(fn=cmd_stop)

    pr = sub.add_parser("pair", help="Chrome extension pairing help")
    pr.add_argument("--show", action="store_true", help="print port and token (manual fallback)")
    pr.set_defaults(fn=cmd_pair)

    u = sub.add_parser("uninstall", help="undo `ccu setup`")
    u.add_argument("--purge", action="store_true", help="also delete config, token and logs")
    u.set_defaults(fn=cmd_uninstall)

    c = sub.add_parser("client", help="tokens and permissions for agents (e.g. a Grok bot)")
    c.add_argument("action", choices=["add", "list", "set", "rotate", "remove"])
    c.add_argument("name", nargs="?")
    c.add_argument("--preset", default="ask", choices=["ask", "watch", "readonly", "trusted", "deny"],
                   help="starting rules (default ask: every call needs your approval)")
    c.add_argument("--ttl-days", type=int, default=30, help="token lifetime in days, 0 = never (default 30)")
    c.add_argument("--local-only", action="store_true", help="only accept this client from this PC")
    c.add_argument("--tier", action="append", metavar="TIER=RULE", help="read|control|dangerous=allow|ask|deny")
    c.add_argument("--tool", action="append", metavar="TOOL=RULE", help="e.g. browser_eval=deny, or =default")
    g = c.add_mutually_exclusive_group()
    g.add_argument("--enable", action="store_true")
    g.add_argument("--disable", action="store_true")
    c.set_defaults(fn=cmd_client)

    pp = sub.add_parser("pair-phone", help="show a QR code for the ccu app on your phone")
    pp.add_argument("--no-wait", action="store_true", help="show the code and exit")
    pp.add_argument("--here", action="store_true", help="show the code in this terminal, not in the ccu app")
    pp.set_defaults(fn=cmd_pair_phone)
    sub.add_parser("reset-phones", help="lost phone: remove every phone (needs administrator)").set_defaults(
        fn=cmd_reset_phones)

    pf = sub.add_parser("pair-forge", help="let the hub use the Forge app")
    pf.add_argument("link", help="the forge://pair link from Forge's phone access settings")
    pf.set_defaults(fn=cmd_pair_forge)

    rem = sub.add_parser("remote", help="let Grok reach this computer over the internet, for a while")
    rem.add_argument("action", choices=["on", "off", "status", "disconnect"])
    rem.add_argument("--for", dest="minutes", type=int, default=60, metavar="MINUTES", help="1 to 480 (default 60)")
    rem.set_defaults(fn=cmd_remote)

    si = sub.add_parser("sign-in", help="sign in to each Codex that ccu starts, if agents run as you")
    si.add_argument("agent", nargs="?", metavar="AGENT", help="only this one, also if it is signed in already")
    si.set_defaults(fn=cmd_sign_in)
    sub.add_parser("codex-app", help="let Codex in the ChatGPT app run ccu's hooks (approve on your phone)").set_defaults(
        fn=cmd_codex_app)

    iso = sub.add_parser("isolate", help="run agents and Grok's server as a separate user, who can't read your files (optional)")
    iso.add_argument("--sign-in", metavar="AGENT", help="sign an agent in under its new account")
    iso.add_argument("--undo", action="store_true", help="remove the accounts again")
    iso.add_argument("--window", action="store_true", help=argparse.SUPPRESS)  # it has one that closes with it
    iso.set_defaults(fn=cmd_isolate)

    ag = sub.add_parser("agent", help="coding agents ccu may start")
    ag.add_argument("action", choices=["add", "list", "remove"])
    ag.add_argument("names", nargs="*", metavar="name")
    ag.add_argument("--folder", help="with add: let Claude Code message claude, codex or both there (one approval)")
    ag.add_argument("--kind", choices=["claude", "codex", "forge"])
    ag.add_argument("--label", help="the name people see")
    ag.set_defaults(fn=cmd_agent)
    co = sub.add_parser("connect", help="connect your agents with each other (one approval on your phone)", formatter_class=argparse.RawDescriptionHelpFormatter,
                        description="""Connect your agents, all of them with one approval on the phone. Without names: show what is connected.

  claude   Claude Code may start other Claude Codes and message them
  codex    Claude Code may start Codex and message it, and your Codex may use ccu
  cursor   your Cursor may use ccu
  forge    ccu's window shows what to paste into Forge
  grok     Grok bot may message them too. You approve each message, and ccu's window shows how to let it in

Messages also reach the windows you have open. An agent that gets started works on a copy of a Git project,
and the agent that starts it says which one.
None of them may use your screen, mouse or keyboard through ccu until you allow it in the ccu app.""")
    co.add_argument("names", nargs="*", metavar="NAME", choices=[[], "claude", "codex", "cursor", "forge", "grok"], help="claude, codex, cursor, forge, grok")
    co.add_argument("--folder", help="allow only this Git project, instead of whichever one the agent that starts another names")
    co.add_argument("--messages", choices=["ask", "allow"], help="ask: you approve each message (default). allow: they go without asking you")
    co.add_argument("--windows", action=argparse.BooleanOptionalAction, default=True, help="messages also reach the Claude Code, Codex and Cursor windows you have open")
    co.add_argument("--run-as", choices=["me", "separate"], help="me: agents that get started, and the part Grok talks to, run as you. "
                    "separate: as a separate user, which `ccu isolate` makes. Without it that stays as it is")
    co.add_argument("--check", action="store_true", help="those windows ask your phone before they change files or run commands")
    co.set_defaults(fn=cmd_connect)

    pa = sub.add_parser("patch", help="save the file changes a run made")
    pa.add_argument("run")
    pa.add_argument("-o", "--output", help="where to save it (default RUN.diff)")
    pa.set_defaults(fn=cmd_patch)

    sub.add_parser("lock", help="emergency stop: stop agents and refuse every call").set_defaults(fn=cmd_lock, on=True)
    sub.add_parser("unlock", help="let agents work again (approve on your phone)").set_defaults(fn=cmd_lock, on=False)

    au = sub.add_parser("audit", help="recent tool calls and decisions")
    au.add_argument("-n", type=int, default=30)
    au.add_argument("--verify", action="store_true", help="check the log's hash chain")
    au.set_defaults(fn=cmd_audit)

    sub.add_parser("native-host", help=argparse.SUPPRESS).set_defaults(
        fn=lambda a: native_host.main() or 0)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.fn(args) or 0)


if __name__ == "__main__":
    sys.exit(main())

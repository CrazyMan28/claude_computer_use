"""``ccu``: install, run and check Claude Computer Use.

    ccu setup        one-time setup (token, autostart, Claude Code, Chrome pairing)
    ccu doctor       check everything is wired up
    ccu serve        run the server in the foreground
    ccu start/stop   start/stop the background server
    ccu pair         Chrome pairing help (--show prints port + token)
    ccu uninstall    undo `ccu setup` (--purge also deletes the config/token)

  Security (see SECURITY.md):
    ccu client add NAME     give another agent (e.g. a Grok bot) its own token
    ccu client list|set|rotate|remove
    ccu approver pair       link your phone to the approval page
    ccu lock / ccu unlock   kill switch: deny every agent call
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
import urllib.request
from pathlib import Path

from claude_computer_use import __version__
from claude_computer_use import config as cfgmod
from claude_computer_use import native_host

MCP_NAME = "ccu"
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

def health(port: int, timeout: float = 2.0) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=timeout) as r:
            return json.loads(r.read().decode())
    except (urllib.error.URLError, OSError, ValueError):
        return None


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
    return shutil.which("claude")


# ----------------------------------------------------------------- autostart + process

def pid_file() -> Path:
    return cfgmod.data_dir() / "server.pid"


def install_autostart() -> None:
    if not IS_WIN:
        _warn("autostart is Windows-only for now; run `ccu serve` yourself on Linux")
        return
    import winreg

    exe = _script("ccu-serve-w")
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY)
    winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, f'"{exe}"')
    winreg.CloseKey(key)
    _ok(f'autostart at logon (HKCU Run "{RUN_VALUE}")')


def remove_autostart() -> None:
    if not IS_WIN:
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


def stop_server() -> bool:
    """Stop the server recorded in the pid file (only ever OUR server)."""
    try:
        pid = int(pid_file().read_text().strip())
    except (OSError, ValueError):
        return False
    try:
        if IS_WIN:
            _run(["taskkill", "/PID", str(pid), "/T", "/F"])
        else:
            import signal

            os.kill(pid, signal.SIGTERM)
    except OSError:
        pass
    pid_file().unlink(missing_ok=True)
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


def print_extension_steps(open_browser: bool) -> None:
    path = str(extension_dir())
    print()
    print("  Chrome extension (one time):")
    _info("1. Open chrome://extensions")
    _info("2. Turn on 'Developer mode' (top right)")
    _info("3. Click 'Load unpacked' and pick this folder:")
    _info(f"     {path}")
    _info("It pairs itself (no token to paste). Its toolbar badge shows ON when connected.")
    if IS_WIN:
        try:
            subprocess.run(["clip"], input=path, text=True, check=False)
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
        _ok(f"server running on http://127.0.0.1:{port}")
    else:
        _fail(f"server did not come up — see {cfgmod.data_dir() / 'server.log'}")

    if not args.no_claude:
        register_claude(port, token)

    if not args.no_chrome:
        dst = install_extension_files()
        _ok(f"extension files at {dst}")
        try:
            browsers = register_native_host()
            _ok(f"native pairing host registered ({', '.join(browsers)})")
        except Exception as exc:  # noqa: BLE001
            _fail(f"native host registration failed: {exc}")
        print_extension_steps(open_browser=not args.no_open)

    print()
    print("Done. Start `claude` and run /mcp: you should see `ccu` connected.")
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
    print()
    print("All good." if not bad else f"{bad} problem(s) found.")
    return 1 if bad else 0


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
    _ok(f'removed Claude Code MCP server "{MCP_NAME}"')
    stop_server()
    remove_autostart()
    _ok("stopped the server and removed autostart")
    unregister_native_host()
    _ok("removed native pairing host")
    shutil.rmtree(extension_dir(), ignore_errors=True)
    _ok("removed extension files (also click 'Remove' on CCU Bridge in chrome://extensions)")
    if args.purge:
        shutil.rmtree(cfgmod.config_dir(), ignore_errors=True)
        shutil.rmtree(cfgmod.data_dir(), ignore_errors=True)
        _ok("deleted config, token and logs")
    return 0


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
        if args.action == "rotate":
            old = policy.load_policy()["clients"].get(args.name)
            if not old or args.name == policy.LOCAL_CLIENT:
                raise SystemExit("no such client (rotate claude-code with `ccu setup --rotate-token`)")
        token = policy.add_client(args.name, preset=args.preset, ttl_days=args.ttl_days,
                                  loopback_only=args.local_only)
        if args.action == "rotate":
            policy.set_rules(args.name, tiers=old.get("tiers"), tools=old.get("tools"))
        port = int(cfgmod.load_config()["port"])
        what = "New token for" if args.action == "rotate" else f"Client ({args.preset}):"
        print(f"{what} {args.name!r}. It is shown once; give it only to that agent:")
        print(f"  {token}")
        print(f"MCP URL: http://<this PC's Tailscale IP>:{port}/mcp  (header Authorization: Bearer <token>)")
        print("Every call it makes follows its rules; 'ask' waits for you on the approval page.")
        return 0
    if args.action == "remove":
        print("removed" if policy.remove_client(args.name) else "no such client")
        return 0
    if args.action == "set":
        enabled = True if args.enable else False if args.disable else None
        try:
            c = policy.set_rules(args.name, tiers=_rule_pairs(args.tier), tools=_rule_pairs(args.tool),
                                 enabled=enabled)
        except KeyError:
            raise SystemExit("no such client") from None
        print(f"tiers {c.get('tiers')}  tools {c.get('tools')}  enabled {c.get('enabled', True)}")
        return 0
    return 2


def cmd_approver(args) -> int:
    from claude_computer_use.security import policy

    if args.listen:
        def edit(pol):
            pol["approver"]["listen_host"] = args.listen
        policy.update_policy(edit)
    if args.ntfy is not None:
        policy.update_policy(lambda pol: pol["approver"].__setitem__("ntfy_url", args.ntfy))
    token = policy.new_approver_token()
    ap = policy.load_policy()["approver"]
    base = f"http://{ap['listen_host']}:{ap['listen_port']}/approve"
    policy.update_policy(lambda pol: pol["approver"].__setitem__("public_url", base))
    print("Open this link once on your phone (on Tailscale), then 'Add to Home screen':")
    print(f"  {base}#token={token}")
    print("Any older phone pairing stops working. Restart the server (`ccu stop; ccu start`) "
          "if you changed --listen.")
    if ap["listen_host"].startswith("127."):
        print("Note: the page only listens on this PC. Use --listen <your Tailscale IP> to reach it from your phone.")
    return 0


def cmd_lock(args) -> int:
    from claude_computer_use.security import audit, policy

    policy.set_kill_switch(args.on)
    audit.record("cli", "kill_switch", "on" if args.on else "off")
    print("kill switch ON: every agent call is denied" if args.on else "kill switch off")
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

    sub.add_parser("doctor", help="check the install").set_defaults(fn=cmd_doctor)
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

    a = sub.add_parser("approver", help="phone approval page")
    a.add_argument("action", choices=["pair"])
    a.add_argument("--listen", help="address for the approval page, e.g. your Tailscale IP 100.x.y.z")
    a.add_argument("--ntfy", help="ntfy topic URL for push alerts ('' to turn off)")
    a.set_defaults(fn=cmd_approver)

    sub.add_parser("lock", help="kill switch on: deny every agent call").set_defaults(fn=cmd_lock, on=True)
    sub.add_parser("unlock", help="kill switch off").set_defaults(fn=cmd_lock, on=False)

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

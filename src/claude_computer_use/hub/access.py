"""Joins remote access and screen access to the real computer: Tailscale, windows, routes."""

from __future__ import annotations

import asyncio
import subprocess
import sys
import threading
from typing import Optional

from fastapi import APIRouter, Request

from claude_computer_use import config as cfgmod
from claude_computer_use import worker
from claude_computer_use.hub import service
from claude_computer_use.hub.contain import Contained, clean_env
from claude_computer_use.hub.remote import PUBLIC_PORT, Remote
from claude_computer_use.hub.screen import CONTROL, LOOK, Screen, Window
from claude_computer_use.security import api, listeners
from claude_computer_use.security.core import CoreError, get_core

_remote: Remote | None = None


# ------------------------------------------------------------------ Tailscale

def _tailscale(*args: str) -> str:
    exe = listeners.tailscale_exe()
    if not exe:
        raise OSError("Tailscale is not installed")
    r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", timeout=10,
                       stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise OSError("Tailscale refused")
    return r.stdout


class _Child:
    """Dies with core, and the tunnel with it."""

    def __init__(self, argv: list[str]) -> None:
        data = cfgmod.data_dir()
        data.mkdir(parents=True, exist_ok=True)
        self._p = Contained(argv, cwd=data, env=clean_env())
        threading.Thread(target=self._drain, daemon=True).start()

    def _drain(self) -> None:
        for _ in self._p.stdout:
            pass

    def alive(self) -> bool:
        return self._p.proc.poll() is None

    def kill(self) -> None:
        self._p.kill()


def _spawn(args: list[str]) -> _Child:
    exe = listeners.tailscale_exe()
    if not exe:
        raise OSError("Tailscale is not installed")
    return _Child([exe, *args])


# ------------------------------------------------------------------ the desktop

GROK = "@grok"  # whose pictures its clicks are measured on. No client can have this name

def _describe(hwnd) -> Window:
    import ctypes
    from ctypes import wintypes

    from claude_computer_use.win.win_platform import _exe_name

    u = ctypes.windll.user32
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    cls = ctypes.create_unicode_buffer(256)
    u.GetClassNameW(wintypes.HWND(hwnd), cls, 256)
    return _exe_name(pid.value), cls.value


def foreground() -> Window:
    if sys.platform != "win32":
        return None  # unknown, so control stays blocked
    import ctypes

    ctypes.windll.user32.GetForegroundWindow.restype = ctypes.c_void_p
    return _describe(ctypes.windll.user32.GetForegroundWindow())


def window_at_pixel(x: int, y: int) -> Window:
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32")
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [wintypes.POINT], ctypes.c_void_p
    u.GetAncestor.argtypes, u.GetAncestor.restype = [ctypes.c_void_p, wintypes.UINT], ctypes.c_void_p
    hwnd = u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    return _describe(u.GetAncestor(hwnd, 2) or hwnd) if hwnd else None


def _window_at(x: float, y: float) -> Window:
    """Takes the coordinates Grok read off its last screenshot, as the click will."""
    from claude_computer_use import screen

    screen.CALLER.set(GROK)
    return window_at_pixel(*screen.map_to_desktop(x, y, "image", "active"))


def _here() -> Window:
    """The window under the mouse right now."""
    from claude_computer_use.win import backend_windows

    at = backend_windows._cursor_pos()
    return window_at_pixel(*at) if at else None


def _window_of(window_id) -> Window:
    """The window with this id from window_list."""
    if sys.platform != "win32":
        return None
    from claude_computer_use.win.win_platform import _resolve_hwnd

    try:
        return _describe(_resolve_hwnd(window_id))
    except Exception:  # noqa: BLE001 - no such window, or not an id at all
        return None


def _bounds() -> tuple[int, int, int, int]:
    from claude_computer_use import session

    b = session.get_session("active").bbox
    if not b:
        raise CoreError("the screens can't be read right now")
    return b["x"], b["y"], b["w"], b["h"]


class Banner:
    """A bar on top of everything while Grok has the screen. No bar, no access."""

    def __init__(self) -> None:
        self._p: Contained | None = None

    def __call__(self, on: bool, text: str) -> bool:
        if not on:
            p, self._p = self._p, None
            if p:
                p.kill()
            return False
        if self._p is not None:
            return self._p.proc.poll() is None
        p = Contained([sys.executable, "-m", "claude_computer_use.hub.banner", text], cwd=cfgmod.config_dir(),
                      env=clean_env())
        ready: list[str] = []
        t = threading.Thread(target=lambda: ready.append(p.stdout.readline()), daemon=True)
        t.start()
        t.join(8)
        if ready != ["ready\n"]:
            p.kill()
            return False
        self._p = p
        return True


async def _run(tool: str, args: dict, guard) -> dict:
    """The tools move to the desktop thread by themselves, and the guard goes with them."""
    from mcp.server.fastmcp import FastMCP

    from claude_computer_use import screen

    if sys.platform == "win32":
        from claude_computer_use.win import backend_windows

        backend_windows.GUARD.set(guard)
    worker.STILL.set(lambda: guard("start"))
    screen.CALLER.set(GROK)
    # Past the client policy: Screen has decided.
    got = await FastMCP.call_tool(service.mcp_server(), tool, args)
    if isinstance(got, tuple):
        got = got[0]
    return {"content": [c.model_dump(mode="json", exclude_none=True) for c in got]}


# ------------------------------------------------------------------ the public server, without a separate user

class PublicServer:
    """What Grok talks to, as a process of its own that is only there while Grok is let in."""

    def __init__(self, port: Optional[int] = None, listen: int = PUBLIC_PORT) -> None:
        self._port, self._listen = port, listen
        self._p: Contained | None = None

    def alive(self) -> bool:
        return self._p is not None and self._p.proc.poll() is None

    def start(self) -> None:
        from claude_computer_use.cli import _port_free

        if self.alive():
            return
        self.stop()
        if not _port_free(self._listen):  # the tunnel would lead to whoever has it
            raise CoreError(f"Port {self._listen} is in use, so Grok can't be let in. If agents had a separate user before, "
                            "run ccu isolate again, or ccu isolate --undo")
        self._p = service.part([sys.executable, "-m", "claude_computer_use.hub.public_main"], {
            "port": self._port or int(cfgmod.load_config()["port"]), "token": cfgmod.role_token("hub"),
            "data": str(cfgmod.data_dir() / "public"), "listen": self._listen})

    def stop(self) -> None:
        p, self._p = self._p, None
        if p:
            p.kill()


# ------------------------------------------------------------------ one of each

def get_remote() -> Remote:
    global _remote
    core = get_core()
    if _remote is None or _remote.core is not core:
        _remote = Remote(core, lambda: service.isolated(), _tailscale, _spawn,
                         later=lambda fn: threading.Thread(target=fn, daemon=True).start())
        _remote.server = PublicServer()
        _remote.screen = Screen(_remote, _run, foreground, _window_at, _here, _window_of, _bounds, Banner(), service.release_input,
                                can_control=sys.platform == "win32")
        core.state_parts["remote"] = lambda: get_remote().state()
        core.state_parts["screen"] = lambda: get_remote().screen.state()
    return _remote


def check_pairing() -> None:
    if get_remote().on:
        raise CoreError("Grok bot can reach your computer now. Close that before you pair a phone")


async def supervise() -> None:
    remote = get_remote()
    await asyncio.to_thread(remote.sweep)  # left over from a crash
    try:
        while True:
            try:
                remote.tick()
            except Exception as exc:  # noqa: BLE001 - if the checks fail, close
                print(f"ccu: remote access closed: {type(exc).__name__}", flush=True)
                remote.close()
            await asyncio.sleep(1)
    finally:
        remote.close()


# ------------------------------------------------------------------ routes

def _tools(grant: str) -> list[dict]:
    """What Grok sees. Short, because every word costs it tokens."""
    remote = get_remote()
    if not remote.on or not remote.signed_in(grant):
        return []
    known = {t.name: t for t in service.mcp_server()._tool_manager.list_tools()}
    hub = {**(service.TOOLS if service.get_broker().profiles("grok")["agents"] else {}),
           **(service.TALK if service.get_broker().talk.can_send("@grok") else {})}
    out = [{"name": n, "description": known[n].description, "inputSchema": known[n].parameters} for n in hub]
    for n in remote.screen.tools(grant):
        if n in known:
            p = known[n].parameters
            takes = LOOK.get(n) if n in LOOK else CONTROL[n]
            out.append({"name": n, "description": known[n].description.split(". ")[0].strip() + ".", "inputSchema": {
                "type": "object", "properties": {k: v for k, v in p.get("properties", {}).items() if k in takes},
                "required": [k for k in p.get("required", []) if k in takes]}})
    return out


def hub_routes() -> APIRouter:
    """For the public server only."""
    r = APIRouter(prefix="/hub/v1")

    @r.get("/config")
    async def config():
        return get_remote().config()

    @r.post("/signin")
    async def signin(request: Request):
        b = await api.json_body(request)
        return {"id": get_remote().signin(*(str(b.get(k, "")) for k in ("code", "client", "callback", "peer")))}

    @r.post("/signin/status")
    async def status(request: Request):
        return get_remote().signin_status(str((await api.json_body(request)).get("id", "")))

    @r.post("/tools")
    async def tools(request: Request):
        return {"tools": _tools(str((await api.json_body(request)).get("grant", "")))}

    @r.post("/call")
    async def call(request: Request):
        b = await api.json_body(request)
        grant, tool, args = str(b.get("grant", "")), str(b.get("tool", "")), b.get("args") or {}
        if not isinstance(args, dict):
            raise CoreError("arguments must be an object")
        remote = get_remote()
        if tool in service.ALL:
            return remote.call(grant, tool, args)
        return await remote.screen.call(grant, tool, args)

    @r.post("/warn")
    async def warn(request: Request):
        get_remote().warn(str((await api.json_body(request)).get("what", "")))
        return {}

    @r.post("/signed_out")
    async def signed_out(request: Request):
        get_remote().signed_out(str((await api.json_body(request)).get("grant", "")))
        return {}

    @r.post("/alarm")
    async def alarm(request: Request):
        get_remote().alarm(str((await api.json_body(request)).get("what", "")))
        return {}

    return r


def owner_routes(who) -> APIRouter:
    r = APIRouter(prefix="/v1")

    def switch(b: dict) -> bool:
        if not isinstance(b.get("on"), bool):
            raise CoreError("on must be true or false")
        return b["on"]

    @r.post("/remote")
    async def remote(request: Request):
        b = await api.json_body(request)
        if not switch(b):
            return get_remote().turn_off(who(request))
        return await asyncio.to_thread(get_remote().turn_on, who(request), b.get("minutes"))

    @r.post("/remote/pairing")
    async def pairing():
        return get_remote().open_pairing()

    @r.post("/remote/disconnect")
    async def disconnect(request: Request):
        return get_remote().disconnect(who(request))

    @r.post("/screen")
    async def screen(request: Request):
        b = await api.json_body(request)
        if not switch(b):
            get_remote().screen.off()
            return {"status": "done"}
        return get_remote().screen.turn_on(who(request), b.get("level"), b.get("minutes"))

    return r


def phone_routes() -> APIRouter:
    r = APIRouter(prefix="/v1")

    @r.post("/signin/lookup")
    async def lookup(request: Request):
        return get_remote().lookup(str((await api.json_body(request)).get("code", "")))

    return r

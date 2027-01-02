"""Connects the broker to agents (MCP tools), the runner and the owner's apps."""

from __future__ import annotations

import asyncio
import inspect
import json
import subprocess
import sys
import time
from typing import Annotated, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from pydantic import Field

from claude_computer_use import config as cfgmod
from claude_computer_use.hub import codex_app, connect, forge, hooks, isolation, steps
from claude_computer_use.hub.broker import Broker, HubError
from claude_computer_use.hub.contain import Contained, clean_env
from claude_computer_use.hub.workspace import WorkspaceError, make_bundle
from claude_computer_use.security import api, files, policy
from claude_computer_use.security.core import Core, CoreError, get_core

CAN = {
    "claude": ["Read and edit files in its own copy of a project", "Run that project's test commands",
               "Ask you before any other command, the internet or files outside its copy"],
    "codex": ["Read and edit files in its own copy of a project", "Run that project's test commands",
              "Look at other files its account can read, without asking",
              "Ask you before any other command, the internet or changes outside its copy"],
    "forge": ["Work in the project's real folder, not a copy", "Do what Forge's own settings allow without asking",
              "Ask you on your phone whenever Forge would ask"],
}
_broker: Broker | None = None


def release_input() -> None:
    """Let go of any mouse button or key an agent is still holding."""
    if sys.platform == "win32":
        from claude_computer_use.win import backend_windows

        backend_windows.release_all()


def isolated() -> bool:
    return isolation.isolated()


def get_broker() -> Broker:
    global _broker
    core = get_core()
    if _broker is None or _broker.core is not core:
        _broker = Broker(core, make_bundle, isolated)
        _broker.bridges["forge"] = forge.Bridge(_broker)
        _broker.talk.reachable = hooks.shows_messages
        core.on_stop(lambda: release_input())
        core.state_parts["hub"] = lambda: hub_state(core)
        core.state_parts["steps"] = lambda: steps.steps(core)
        core.state_parts["connect"] = lambda: connect.state(core)
        core.state_parts["runs"] = lambda: get_broker().list(None)["runs"]
        core.state_parts["windows"] = lambda: get_broker().windows.state()
        core.state_parts["hooks"] = lambda: hooks.state(core)
    return _broker


def hub_state(core: Core) -> dict:
    hub = policy.load_policy()["hub"]
    agents = {n: {**a, "can": CAN.get(a.get("kind"), [])} for n, a in hub["agents"].items()}
    apart = isolated()
    return {**hub, "agents": agents, "isolated": apart, "renew": isolation.made() and not apart,
            "running": time.time() - _seen["runner"] < 20, "problem": files.exposed()}


_seen = {"runner": 0.0}

# ------------------------------------------------------------------ tools for agents

Run = Annotated[str, Field(description="Run id")]
Key = Annotated[str, Field(description="Any unique text; repeat it only to retry the same request")]
Project = Annotated[str, Field(description="Full path of the project's folder, the one you work in unless told otherwise. Or a name from agent_profiles")]


def agent_profiles(caller):
    """Coding agents you may start, and the projects they may work on."""
    return get_broker().profiles(caller)


def agent_start(caller, agent: str, project: Project, message: str, key: Key):
    """Start a coding agent on its own copy of a project. Returns at once. If the status is
    awaiting_approval the owner must approve on their phone first; check agent_status, about once a minute."""
    return get_broker().start(caller, agent, project, message, key)


def agent_send(caller, run: Run, message: str, key: Key):
    """Text a run whose status is waiting."""
    return get_broker().send(caller, run, message, key)


def agent_status(caller, run: Run):
    """A run's status and last line. Cheaper than agent_output."""
    return get_broker().status(caller, run)


def agent_output(caller, run: Run, after: int = 0):
    """What a run said. Pass the last `next` as `after` for only what is new."""
    return get_broker().output(caller, run, after)


def agent_diff(caller, run: Run):
    """The file changes a run made so far."""
    got = get_broker().diff(caller, run)
    return got if got["text"] or "error" in got else {"text": "No changes so far."}


def agent_stop(caller, run: Run):
    """Stop a run."""
    return get_broker().stop(caller, run)


def agent_list(caller):
    """Your runs, newest first."""
    return get_broker().list(caller)


TOOLS = {f.__name__: f for f in (agent_profiles, agent_start, agent_send, agent_status, agent_output,
                                 agent_diff, agent_stop, agent_list)}


# For messages. The caller is a run that ccu started, or @ and the name of an app the owner uses.

def message_peers(caller):
    """Agents you may message: other agents and windows the owner has open."""
    return get_broker().talk.peers(caller)


def message_send(caller, to: Annotated[str, Field(description="Id from message_peers, or from the message you answer")],
                 message: str, key: Key, window: Annotated[str, Field(description="Your own window's id, if you were told one")] = ""):
    """Message another agent. To wait for its answer, end your turn: the answer arrives as your next message,
    so never check or sleep. If the status is awaiting_approval, the owner must approve it first."""
    return get_broker().talk.send(caller, to, message, key, window)


TALK = {f.__name__: f for f in (message_peers, message_send)}
ALL = {**TOOLS, **TALK}


def can_talk(client: Optional[str]) -> bool:
    if not client or policy.blocked(client):
        return False
    return bool(policy.load_policy()["hub"]["enabled"] and get_broker().talk.can_send(f"@{client}"))


def visible(client: Optional[str]) -> bool:
    """Whether to spend this client's tokens on the hub tools at all."""
    if not client or policy.blocked(client):
        return False
    return bool(get_broker().profiles(client)["agents"])


def call(client: Optional[str], name: str, args: dict, run=None) -> dict:
    """``run`` is the caller when it is an agent that ccu started. All it can do is message."""
    if run is not None:
        if name not in TALK:
            raise HubError("not allowed")
        return _slim(TALK[name](run, **{k: v for k, v in args.items() if k != "window"}))
    if not client or name not in ALL:
        raise HubError("not allowed")
    why = policy.blocked(client)
    if why and name != "agent_stop":
        raise HubError(f"not allowed ({why})")
    return _slim(TALK[name](f"@{client}", **args) if name in TALK else TOOLS[name](client, **args))


def call_remote(name: str, args: dict) -> dict:
    """A hub tool for Grok. The caller's name is fixed here and never comes from outside."""
    if policy.load_policy().get("kill_switch"):
        raise HubError("ccu is locked")
    if name not in ALL or not isinstance(args, dict):
        raise HubError("not allowed")
    params = [p for p in list(inspect.signature(ALL[name]).parameters.values())[1:] if p.name != "window"]
    types = {p.name: int if p.name == "after" else str for p in params}
    need = {p.name for p in params if p.default is p.empty}
    if not need <= set(args) <= set(types) or any(type(v) is not types[k] for k, v in args.items()):
        raise HubError(f"{name} takes: {', '.join(types) or 'nothing'}")
    return _slim(ALL[name]("@grok" if name in TALK else "grok", **args))


def _slim(v):
    """Drop what the calling agent already knows. It pays for every word."""
    if isinstance(v, dict):
        return {k: _slim(x) for k, x in v.items()
                if x not in (None, "") and k not in ("caller", "started") and not (k == "id" and "run" in v)}
    return [_slim(x) for x in v] if isinstance(v, list) else v


_server = None


def mcp_server():
    return _server


def register(mcp, client_name, run=lambda: None) -> None:
    """Add the tools to an MCP server. ``client_name()`` or ``run()`` says who is calling."""
    global _server
    _server = mcp
    def wrap(fn):
        def tool(**kw):
            return call(client_name(), fn.__name__, kw, run())

        if fn is agent_start:  # it looks at a folder, which can take as long as the disk does
            async def tool(**kw):
                return await asyncio.to_thread(call, client_name(), fn.__name__, kw, run())

        sig = inspect.signature(fn, eval_str=True)
        tool.__signature__ = sig.replace(parameters=list(sig.parameters.values())[1:],
                                         return_annotation=dict)
        tool.__annotations__ = {p.name: p.annotation for p in list(sig.parameters.values())[1:]}
        return tool

    for name, fn in ALL.items():
        mcp.add_tool(wrap(fn), name=name, description=" ".join(inspect.getdoc(fn).split()),
                     structured_output=False)


# ------------------------------------------------------------------ routes

def owner_routes() -> APIRouter:
    r = APIRouter(prefix="/v1/runs")

    @r.get("/{run}/output")
    async def output(run: str, after: int = 0):
        return get_broker().output(None, run, after)

    @r.post("/{run}/stop")
    async def stop(run: str):
        get_broker().stop(None, run)
        return {"status": "done"}

    return r


def runner_routes() -> APIRouter:
    r = APIRouter(prefix="/runner/v1")

    def other(body: dict) -> bool:
        """The service of a separate user goes on after an update, or after a setup that failed. Only one runner may
        have the agents: ours while they run as the owner, and otherwise the service."""
        return (body.get("own") is True) == isolated()

    @r.post("/poll")
    async def poll(request: Request):
        body = await api.json_body(request)
        if other(body):
            await asyncio.sleep(1)
            alive = body.get("alive")
            return {"commands": [{"cmd": "stop", "run": x} for x in (alive if isinstance(alive, list) else [])], "n": 0}
        b, _seen["runner"] = get_broker(), time.time()
        b.tick()
        commands = b.poll(body.get("alive") or [])
        if not commands:  # hold the line briefly, so orders arrive fast without busy polling
            wake, loop = asyncio.Event(), asyncio.get_running_loop()
            b.wake = lambda: loop.call_soon_threadsafe(wake.set)
            try:
                await asyncio.wait_for(wake.wait(), 1)
            except asyncio.TimeoutError:
                pass
            finally:
                b.wake = lambda: None  # nobody is waiting any more
            commands = b.take()
        got = body.get("got")
        return b.batch(commands, got if isinstance(got, int) else 0)

    @r.post("/events")
    async def events(request: Request):
        body = await api.json_body(request)
        got = body.get("events")
        if not other(body):
            get_broker().events(got if isinstance(got, list) else [])
        return {}

    @r.get("/bundle/{run}")
    async def bundle(run: str):
        try:
            return Response(await asyncio.to_thread(get_broker().bundle, run),
                            media_type="application/octet-stream")
        except WorkspaceError as exc:
            raise CoreError(str(exc)) from None

    return r


def hook_routes() -> APIRouter:
    """For the small program that Claude Code, Codex and Cursor run in the owner's windows."""
    r = APIRouter(prefix="/hook/v1")

    async def body(request: Request, hook: str = "") -> tuple[dict, list[str]]:
        b = await api.json_body(request)
        if str(b.get("app")) not in hooks.APPS:
            raise HubError("no such app")
        if hook:
            hooks.ran[(str(b.get("app")), hook)] = time.time()
        return b, [str(b.get(k, "")) for k in ("app", "session")]

    @r.post("/event")
    async def event(request: Request):
        b, (app, session) = await body(request, "messages")
        return get_broker().windows.event(app, str(b.get("event")), session, str(b.get("cwd", "")), b.get("typed") is not False,
                                          b.get("hold") is True)

    @r.post("/check")
    async def check(request: Request):
        b, (app, session) = await body(request, "check")
        return await get_broker().windows.check(app, session, str(b.get("cwd", "")), str(b.get("tool", "")), b.get("input"),
                                                  str(b.get("source") or ""))

    @r.post("/wait")
    async def wait(request: Request):
        b, (app, session) = await body(request)
        n = b.get("n")
        return await get_broker().windows.wait(app, session, n if type(n) is int else None)

    return r


def install(app) -> None:
    """For the server on this computer. The phone gets only ``install_owner``."""
    app.include_router(runner_routes())
    app.include_router(hook_routes())

    @app.get("/v1/hooks/{name}/{hook}")
    async def hook_preview(name: str, hook: str):
        return hooks.preview(name, hook)

    @app.post("/v1/hooks")
    async def hook_change(request: Request):
        b = await api.json_body(request)
        return hooks.change(get_core(), "desktop", b.get("app"), b.get("hook"), b.get("on"))

    @app.get("/v1/codex-app")
    async def codex_app_status():
        return await asyncio.to_thread(codex_app.status)

    @app.post("/v1/codex-app")
    async def codex_app_trust(request: Request):
        b = await api.json_body(request)
        return await asyncio.to_thread(codex_app.trust, get_core(), "desktop", b.get("approved"))

    @app.get("/v1/runs/{run}/patch")
    async def patch(run: str):  # the exact bytes, whatever the project's encoding
        return Response(get_broker().patch(run), headers={"Content-Type": "text/plain"})

    install_owner(app)


def install_owner(app) -> None:
    app.include_router(owner_routes())

    @app.exception_handler(HubError)
    async def refused(_request, exc):
        return JSONResponse({"error": str(exc)}, status_code=400)


# ------------------------------------------------------------------ the runner process

def part(argv: list[str], settings: dict) -> Contained:
    """Starts a part of ccu as a process of its own. It reads its settings from stdin, and ends when that closes."""
    data = cfgmod.data_dir()
    data.mkdir(parents=True, exist_ok=True)
    p = Contained(argv, cwd=data, env=clean_env(), stderr=subprocess.DEVNULL)
    p.stdin.write(json.dumps(settings) + "\n")
    p.stdin.flush()
    return p


class RunnerProcess:
    """Keeps the runner alive while agents run as the owner.

    With a separate user, a service runs it instead."""

    def __init__(self, broker: Broker, port: int, argv: Optional[list[str]] = None) -> None:
        self.broker, self.port = broker, port
        self._argv = argv or [sys.executable, "-m", "claude_computer_use.hub.runner"]
        self._proc: Contained | None = None
        self.retry_at, self._delay = 0.0, 5.0
        broker.core.on_stop(self.close)

    @property
    def pid(self) -> Optional[int]:
        return self._proc.proc.pid if self._proc else None

    def wanted(self) -> bool:
        pol = policy.load_policy()
        return bool(pol["hub"]["enabled"] and not pol.get("kill_switch") and not isolated()
                    and isolation.runs(pol["hub"], False))

    def check(self) -> None:
        """Call about once a second."""
        if self._proc and self._proc.proc.poll() is not None:
            self.close()
            self.retry_at = time.time() + self._delay
            self._delay = min(self._delay * 2, 300)
        if not self.wanted():
            self.close()
        elif self._proc is None and time.time() >= self.retry_at:
            self._proc = part(self._argv, {"port": self.port, "token": cfgmod.role_token("runner"),
                                           "runs": str(cfgmod.data_dir() / "runs"),
                                           "homes": str(cfgmod.config_dir() / "agents")})

    def wait(self, timeout: float) -> None:
        if self._proc:
            self._proc.wait(timeout)

    def close(self) -> None:
        proc, self._proc = self._proc, None
        if proc:
            proc.kill()
            self.broker.runner_lost()

    async def supervise(self) -> None:
        try:
            while True:
                try:
                    self.check()
                    self.broker.tick()
                except Exception as exc:  # noqa: BLE001 - keep supervising
                    print(f"ccu: agent runner: {type(exc).__name__}", flush=True)
                await asyncio.sleep(1)
        finally:
            self.close()

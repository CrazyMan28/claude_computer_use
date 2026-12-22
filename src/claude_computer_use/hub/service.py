"""Connects the broker to agents (MCP tools), the runner and the owner's apps."""

from __future__ import annotations

import asyncio
import hmac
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
from claude_computer_use.hub import connect, forge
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
    from claude_computer_use.hub import isolation

    return isolation.isolated()


def get_broker() -> Broker:
    global _broker
    core = get_core()
    if _broker is None or _broker.core is not core:
        _broker = Broker(core, make_bundle, isolated)
        _broker.bridges["forge"] = forge.Bridge(_broker)
        core.on_stop(lambda: release_input())
        core.state_parts["hub"] = lambda: hub_state(core)
        core.state_parts["connect"] = lambda: connect.state(core)
        core.state_parts["runs"] = lambda: get_broker().list(None)["runs"]
    return _broker


def hub_state(core: Core) -> dict:
    hub = policy.load_policy()["hub"]
    agents = {n: {**a, "can": CAN.get(a.get("kind"), [])} for n, a in hub["agents"].items()}
    return {**hub, "agents": agents, "isolated": isolated(), "running": time.time() - _seen["runner"] < 20,
            "problem": files.exposed()}


_seen = {"runner": 0.0}

# ------------------------------------------------------------------ tools for agents

Run = Annotated[str, Field(description="Run id")]
Key = Annotated[str, Field(description="Any unique text; repeat it only to retry the same request")]


def agent_profiles(caller):
    """Coding agents and projects you may use."""
    return get_broker().profiles(caller)


def agent_start(caller, agent: str, project: str, message: str, key: Key):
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
    return get_broker().diff(caller, run)


def agent_stop(caller, run: Run):
    """Stop a run."""
    return get_broker().stop(caller, run)


def agent_list(caller):
    """Your runs, newest first."""
    return get_broker().list(caller)


TOOLS = {f.__name__: f for f in (agent_profiles, agent_start, agent_send, agent_status, agent_output,
                                 agent_diff, agent_stop, agent_list)}


def visible(client: Optional[str]) -> bool:
    """Whether to spend this client's tokens on the hub tools at all."""
    if not client or policy.blocked(client):
        return False
    return bool(get_broker().profiles(client)["agents"])


def call(client: Optional[str], name: str, args: dict) -> dict:
    if not client or name not in TOOLS:
        raise HubError("not allowed")
    why = policy.blocked(client)
    if why and name != "agent_stop":
        raise HubError(f"not allowed ({why})")
    return _slim(TOOLS[name](client, **args))


def call_remote(name: str, args: dict) -> dict:
    """A hub tool for Grok. The caller's name is fixed here and never comes from outside."""
    if policy.load_policy().get("kill_switch"):
        raise HubError("ccu is locked")
    if name not in TOOLS or not isinstance(args, dict):
        raise HubError("not allowed")
    params = list(inspect.signature(TOOLS[name]).parameters.values())[1:]
    types = {p.name: int if p.name == "after" else str for p in params}
    need = {p.name for p in params if p.default is p.empty}
    if not need <= set(args) <= set(types) or any(type(v) is not types[k] for k, v in args.items()):
        raise HubError(f"{name} takes: {', '.join(types) or 'nothing'}")
    return _slim(TOOLS[name]("grok", **args))


def _slim(v):
    """Drop what the calling agent already knows. It pays for every word."""
    if isinstance(v, dict):
        return {k: _slim(x) for k, x in v.items()
                if x not in (None, "") and k not in ("caller", "started") and not (k == "id" and "run" in v)}
    return [_slim(x) for x in v] if isinstance(v, list) else v


_server = None


def mcp_server():
    return _server


def register(mcp, client_name) -> None:
    """Add the tools to an MCP server. ``client_name()`` says who is calling."""
    global _server
    _server = mcp
    def wrap(fn):
        def tool(**kw):
            return call(client_name(), fn.__name__, kw)

        sig = inspect.signature(fn, eval_str=True)
        tool.__signature__ = sig.replace(parameters=list(sig.parameters.values())[1:],
                                         return_annotation=dict)
        tool.__annotations__ = {p.name: p.annotation for p in list(sig.parameters.values())[1:]}
        return tool

    for name, fn in TOOLS.items():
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

    @r.post("/poll")
    async def poll(request: Request):
        body = await api.json_body(request)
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
        got = (await api.json_body(request)).get("events")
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


def runner_token_ok(token: str) -> bool:
    return hmac.compare_digest(token.encode(), cfgmod.role_token("runner").encode())


def install(app) -> None:
    """For the server on this computer. The phone gets only ``install_owner``."""
    app.include_router(runner_routes())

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

class RunnerProcess:
    """Keeps the runner alive while agents may run under this account.

    With separate accounts set up, a service runs it instead."""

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
        hub = pol["hub"]
        return bool(hub["enabled"] and hub["reduced_protection"] and not pol.get("kill_switch")
                    and not isolated())

    def check(self) -> None:
        """Call about once a second."""
        if self._proc and self._proc.proc.poll() is not None:
            self.close()
            self.retry_at = time.time() + self._delay
            self._delay = min(self._delay * 2, 300)
        if not self.wanted():
            self.close()
        elif self._proc is None and time.time() >= self.retry_at:
            data = cfgmod.data_dir()
            data.mkdir(parents=True, exist_ok=True)
            self._proc = Contained(self._argv, cwd=data, env=clean_env(), stderr=subprocess.DEVNULL)
            self._proc.stdin.write(json.dumps({
                "port": self.port, "token": cfgmod.role_token("runner"), "runs": str(data / "runs"),
                "homes": str(cfgmod.config_dir() / "agents")}) + "\n")
            self._proc.stdin.flush()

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

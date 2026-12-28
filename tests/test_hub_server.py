"""The hub over real HTTP: MCP tools for agents, the runner's API, the owner's view."""

import json
import sys
import time

import pytest
from starlette.testclient import TestClient

import signed

from claude_computer_use import config as cfg
from claude_computer_use.hub import service
from claude_computer_use.security import core as coremod
from claude_computer_use.security import policy
from policyhelp import add_client, edit

H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
HUB = {"agent_profiles", "agent_start", "agent_send", "agent_status", "agent_output", "agent_diff",
       "agent_stop", "agent_list"}


@pytest.fixture(scope="module")
def web(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("hub")
    mp = pytest.MonkeyPatch()
    mp.setenv("CCU_HOME", str(tmp / "home"))
    mp.setenv("CCU_DATA_DIR", str(tmp / "data"))
    policy._cache = None
    from claude_computer_use import server

    # The MCP session manager starts once per process, so test each call without it.
    yield TestClient(server.app, base_url="http://127.0.0.1:8830")
    mp.undo()
    policy._cache = None


@pytest.fixture
def hub(web, tmp_path):
    repo = tmp_path / "music"
    (repo / ".git").mkdir(parents=True)
    pol = policy.load_policy()
    pol["kill_switch"] = False
    policy.save_policy(pol)
    edit("agent_set", "codex-1", kind="codex", enabled=True)
    edit("project_set", "music", path=str(repo), tests=[], enabled=True)
    edit("pair_set", caller="claude-code", target="codex-1", mode="allow")
    edit("reduced_protection", on=True)
    edit("hub", enabled=True)
    b = service.get_broker()
    b.stop_all()
    b.poll([])
    yield b
    b.stop_all()
    b.poll([])


def auth(role):
    return {"Authorization": f"Bearer {cfg.role_token(role)}"}


def tool(name, client="claude-code", **args):
    return service.call(client, name, args)


def begin(key="k"):
    return tool("agent_start", agent="codex-1", project="music", message="hi", key=f"{key}{time.time()}")["run"]


def test_agents_get_hub_tools_only_when_a_pair_is_on(hub):
    assert service.visible("claude-code") is True
    add_client("lonely")
    assert service.visible("lonely") is False
    edit("hub", enabled=False)
    assert service.visible("claude-code") is False


def test_hub_tools_are_registered_and_small(web):
    import asyncio

    from claude_computer_use import server

    tools = {t.name: t for t in asyncio.run(server.FastMCP.list_tools(server.mcp))}
    assert HUB <= set(tools)
    # Every agent pays for these descriptions in every session.
    size = sum(len(t.description or "") + len(json.dumps(t.inputSchema)) for n, t in tools.items() if n in HUB)
    assert size < 4000
    assert not HUB & set(server.tool_names())


def test_start_send_status_output_stop_round_trip(web, hub):
    run = begin()
    (cmd,) = signed.call(web, "runner", "POST", "/runner/v1/poll", {"alive": [], "own": True}).json()["commands"]
    assert cmd["run"] == run
    r = signed.call(web, "runner", "POST", "/runner/v1/events", {"own": True, "events": [
        {"run": run, "type": "started"}, {"run": run, "type": "output", "kind": "text", "text": "working on it"},
        {"run": run, "type": "turn_done"}]})
    assert r.status_code == 200
    assert tool("agent_status", run=run)["status"] == "waiting"
    assert tool("agent_output", run=run)["items"][0]["text"] == "working on it"
    assert tool("agent_send", run=run, message="more", key="s")["status"] == "working"
    assert tool("agent_stop", run=run)["status"] == "stopped"
    (mine,) = [r for r in tool("agent_list")["runs"] if r["run"] == run]
    assert "caller" not in mine and "id" not in mine  # nothing the agent already knows


@pytest.fixture
def talker(web, hub):
    """A run that may message, and its key."""
    edit("agent_set", "claude", kind="claude", enabled=True)
    edit("pair_set", caller="claude-code", target="claude", mode="allow")
    edit("talk_set", sender="claude", receiver="codex-1", mode="allow")
    edit("limits", runs=6)
    other = begin("other")
    run = tool("agent_start", agent="claude", project="music", message="hi", key=f"t{time.time()}")["run"]
    (cmd,) = [c for c in hub.poll([other]) if c["run"] == run]
    hub.events([{"run": r, "type": "started"} for r in (run, other)])
    yield run, other, cmd["talk"]
    edit("agent_remove", "claude")


def test_a_runs_key_opens_messages_and_nothing_else(web, hub, talker):
    run, other, key = talker
    mine = {"Authorization": f"Bearer {key}"}
    for path in ("/v1/state", "/runner/v1/bundle/x", "/hub/v1/config", "/v1/hooks/codex/check"):
        assert web.get(path, headers=mine).status_code == 401
    assert web.post("/hook/v1/event", json={}, headers=mine).status_code == 401
    assert web.post("/mcp", json={}, headers={**mine, **H, "x-forwarded-for": "1.1.1.1"}).status_code == 401
    assert web.post("/mcp/x", json={}, headers={**mine, **H}).status_code == 401
    caller = hub._runs[run]
    assert service.call(None, "message_peers", {}, caller)["peers"][0]["to"] == other
    assert service.call(None, "message_send", {"to": other, "message": "hi", "key": "a"}, caller)["status"] == "queued"
    for name in ("agent_start", "agent_list", "window_list"):
        with pytest.raises(service.HubError, match="not allowed"):
            service.call(None, name, {}, caller)
    tool("agent_stop", run=run)
    assert web.post("/mcp", json={}, headers={**mine, **H}).status_code == 401


def test_events_of_an_unknown_app_are_not_remembered(web, hub):
    from claude_computer_use.hub import hooks

    hooks.ran.clear()
    r = signed.call(web, "hook", "POST", "/hook/v1/event", {"app": "x" * 1000, "event": "Stop", "session": "s"})
    assert r.status_code == 400 and not hooks.ran


def test_message_tools_appear_only_when_a_rule_lets_an_app_write(web, hub):
    assert service.can_talk("claude-code") is False
    edit("talk_set", sender="@claude-code", receiver="@codex", mode="ask")
    assert service.can_talk("claude-code") is True and service.can_talk("codex") is False and service.can_talk(None) is False
    edit("talk_set", sender="@claude-code", receiver="@codex", mode="off")


def test_a_run_that_changed_nothing_says_so(web, hub):
    assert tool("agent_diff", run=begin())["text"] == "No changes so far."


def test_grok_cannot_say_which_window_it_is(web, hub):
    with pytest.raises(service.HubError, match="takes: to, message, key"):
        service.call_remote("message_send", {"to": "win_x", "message": "hi", "key": "k", "window": "win_y"})


def test_refusals_reach_the_agent_as_plain_words(hub):
    with pytest.raises(service.HubError, match="not allowed"):
        tool("agent_start", agent="claude", project="music", message="hi", key="k")
    with pytest.raises(service.HubError):
        tool("agent_nonsense")


def test_locked_or_disabled_callers_can_do_nothing_but_stop(hub):
    run = begin()
    edit("lock")
    with pytest.raises(service.HubError, match="kill switch"):
        tool("agent_output", run=run)
    assert tool("agent_stop", run=run)["status"] == "stopped"
    edit("unlock")
    add_client("temp")
    edit("client_rules", "temp", enabled=False)
    with pytest.raises(service.HubError, match="disabled"):
        tool("agent_list", client="temp")


@pytest.mark.parametrize("role", ["claude", "desktop", "extension", "hub"])
def test_runner_api_takes_only_the_runner_token(web, role):
    assert signed.call(web, role, "POST", "/runner/v1/poll", {"alive": []}).status_code == 401


def test_runner_token_opens_nothing_else(web):
    assert web.get("/v1/state", auth=signed.As("runner")).status_code == 401
    assert web.post("/mcp", json={}, headers={**auth("runner"), **H}).status_code == 401
    assert signed.call(web, "runner", "POST", "/runner/v1/poll", {"alive": []},
                       headers={"x-forwarded-for": "1.1.1.1"}).status_code == 401


def test_owner_sees_and_stops_every_run_without_a_signature(web, hub):
    run = begin()
    state = web.get("/v1/state", auth=signed.As("desktop")).json()
    assert run in [r["id"] for r in state["runs"]]
    agent = state["hub"]["agents"]["codex-1"]
    assert agent["can"] and state["hub"]["pairs"] == {"claude-code>codex-1": "allow"}
    assert web.get(f"/v1/runs/{run}/output", auth=signed.As("desktop")).status_code == 200
    assert web.post(f"/v1/runs/{run}/stop", auth=signed.As("desktop")).json() == {"status": "done"}
    assert web.post("/v1/runs/run_nope/stop", auth=signed.As("desktop")).status_code == 400


def test_finished_patch_is_saved_for_the_owner(web, hub):
    run = begin()
    hub.poll([])
    hub.events([{"run": run, "type": "started"}, {"run": run, "type": "diff", "b64": "ZGlmZiAtLWdpdCBhL3ggYi94Cg=="}])
    r = web.get(f"/v1/runs/{run}/patch", auth=signed.As("desktop"))
    assert r.content == b"diff --git a/x b/x\n" and r.headers["content-type"].startswith("text/plain")
    assert run in [r["run"] for r in tool("agent_list")["runs"] if r["changes"] == 1]


def test_the_phone_door_has_the_output_but_not_the_patch():
    from fastapi import FastAPI

    def paths(install):
        app = FastAPI()
        install(app)
        return set(app.openapi()["paths"])

    assert "/v1/runs/{run}/patch" in paths(service.install)
    phone = paths(service.install_owner)
    assert "/v1/runs/{run}/output" in phone and "/v1/runs/{run}/patch" not in phone


def test_the_state_says_why_agents_cannot_run(web, hub, monkeypatch):
    from claude_computer_use.security import files

    assert web.get("/v1/state", auth=signed.As("desktop")).json()["hub"]["problem"] is None
    monkeypatch.setattr(files, "exposed", lambda: "Other accounts can open config.yaml")
    assert "config.yaml" in web.get("/v1/state", auth=signed.As("desktop")).json()["hub"]["problem"]


def test_a_run_the_runner_no_longer_has_is_failed(hub):
    run = begin()
    hub.poll([])
    hub.events([{"run": run, "type": "started"}])
    hub.poll([])
    assert tool("agent_status", run=run)["status"] == "working"  # its last report may still be on the way
    hub.poll([])
    assert tool("agent_status", run=run)["status"] == "failed"


# ---- the runner process

def test_runner_process_lives_only_while_the_hub_may_run(hub, tmp_path):
    code = "import sys,json; json.loads(sys.stdin.readline()); print('up',flush=True); sys.stdin.read()"
    sup = service.RunnerProcess(hub, port=1, argv=[sys.executable, "-c", code])
    sup.check()
    first = sup.pid
    assert first
    sup.check()
    assert sup.pid == first
    edit("reduced_protection", on=False)
    sup.check()
    assert sup.pid is None
    edit("reduced_protection", on=True)
    sup.check()
    coremod.get_core().stop_everything("phone")
    assert sup.pid is None
    sup.close()


def test_runner_crash_fails_its_runs_and_restarts_later(hub):
    sup = service.RunnerProcess(hub, port=1, argv=[sys.executable, "-c", "pass"])
    run = begin()
    sup.check()
    sup.wait(10)
    sup.check()
    assert tool("agent_status", run=run)["status"] == "failed"
    assert sup.pid is None  # backing off
    sup.retry_at = 0
    sup.check()
    assert sup.pid
    sup.close()


def test_a_text_whose_delivery_failed_reaches_the_runner_after_all(web, hub, monkeypatch):
    from claude_computer_use.hub import runner

    link, lose = runner.HttpLink(1, "t", own=True), []

    def call(path, body, _timeout):
        r = signed.call(web, "runner", "POST", "/runner/v1" + path, body)
        if lose:
            raise ConnectionError(lose.pop())
        return r.content

    monkeypatch.setattr(link, "_call", call)
    run = begin()
    assert [c["cmd"] for c in link.poll([])] == ["start"]
    link.events([{"run": run, "type": "started"}, {"run": run, "type": "turn_done"}])
    tool("agent_send", run=run, message="more", key="s")
    lose.append("the line broke")
    with pytest.raises(ConnectionError):
        link.poll([run])
    assert [c["message"] for c in link.poll([run])] == ["more"]
    assert link.poll([run]) == []


def test_the_runner_of_a_separate_user_gets_no_orders_while_agents_run_as_the_owner(web, hub, monkeypatch):
    """Its service goes on after an update of ccu, and after a setup that failed halfway. Two would start every agent twice."""
    def poll(**body):
        return signed.call(web, "runner", "POST", "/runner/v1/poll", {"alive": [], **body}).json()["commands"]

    run = begin()
    assert poll(alive=["run_old"]) == [{"cmd": "stop", "run": "run_old"}]
    ended = {"run": run, "type": "exited", "ok": False, "why": "no"}
    assert signed.call(web, "runner", "POST", "/runner/v1/events", {"events": [ended]}).status_code == 200
    assert tool("agent_status", run=run)["status"] == "starting"
    assert [c["cmd"] for c in poll(own=True)] == ["start"]
    monkeypatch.setattr(service, "isolated", lambda: True)  # and the other way round
    run = begin("again")
    assert not [c for c in poll(own=True) if c["cmd"] == "start"]
    assert run in [c["run"] for c in poll() if c["cmd"] == "start"]


@pytest.mark.parametrize("role,path,limit", [("hub", "/hub/v1/warn", 300_000), ("runner", "/runner/v1/events", 40_000_000)])
def test_a_huge_body_is_refused_before_it_is_read(web, hub, role, path, limit):
    assert signed.call(web, role, "POST", path, "x" * limit).status_code == 413
    assert signed.call(web, "desktop", "POST", path, "x" * limit).status_code == 401


def test_a_large_patch_still_fits(web, hub):
    from claude_computer_use.hub import workspace

    r = begin()
    hub.events([{"run": r, "type": "started"}])
    body = {"own": True, "events": [{"run": r, "type": "diff", "b64": "QUFB" * (workspace.MAX_PATCH // 3)}]}
    assert signed.call(web, "runner", "POST", "/runner/v1/events", body).status_code == 200
    assert len(hub.patch(r)) >= workspace.MAX_PATCH - 3

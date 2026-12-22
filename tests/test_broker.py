"""The broker: who may start or text whom, and what the runner is told to do."""

import json

import pytest

from claude_computer_use.hub.broker import Broker, HubError
from claude_computer_use.security import core as coremod
from claude_computer_use.security import devices, policy
from claude_computer_use.security.changes import apply, loosenings
from fakephone import Phone
from policyhelp import edit


@pytest.fixture
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    yield coremod.Core(devices.DeviceRegistry(tmp_path / "devices.json"), "pc-1")
    policy._cache = None


@pytest.fixture
def phone(core):
    p = Phone()
    p.pair(core.registry)
    return p


@pytest.fixture
def repo(tmp_path):
    d = tmp_path / "music"
    (d / ".git").mkdir(parents=True)
    return d


@pytest.fixture
def broker(core, repo, phone):
    edit("agent_set", "claude", kind="claude", label="Claude Code", enabled=True)
    edit("agent_set", "codex-1", kind="codex", label="Codex", enabled=True)
    edit("project_set", "music", path=str(repo), tests=["npm test"], enabled=True)
    edit("pair_set", caller="grok", target="claude", mode="ask")
    edit("pair_set", caller="claude-code", target="codex-1", mode="allow")
    edit("reduced_protection", on=True)
    edit("hub", enabled=True)
    return Broker(core, bundle=lambda path: path.encode())


def start(b, caller="grok", target="claude", message="Fix login", key="k1", project="music"):
    return b.start(caller, target, project, message, key)


def commands(b):
    return b.poll(list(b._runs))


# ---- permissions

def test_hub_settings_loosen_and_tighten_correctly():
    def pol(**kw):
        p = policy._merged({})
        for op in ({"op": "agent_set", "name": "c", "kind": "claude", "enabled": True},
                   {"op": "project_set", "name": "p", "path": "C:\\x", "tests": ["a"], "enabled": True},
                   {"op": "pair_set", "caller": "g", "target": "c", "mode": "ask"}):
            apply(p, op)
        for op in kw.get("ops", ()):
            apply(p, op)
        return p

    loose = [{"op": "hub", "enabled": True}, {"op": "reduced_protection", "on": True},
             {"op": "agent_set", "name": "d", "kind": "codex", "enabled": True},
             {"op": "project_set", "name": "p", "path": "C:\\"},
             {"op": "project_set", "name": "p", "tests": ["a", "rm -rf /"]},
             {"op": "pair_set", "caller": "g", "target": "c", "mode": "allow"},
             {"op": "limits", "runs": 4}, {"op": "limits", "minutes": 60}]
    tight = [{"op": "agent_set", "name": "c", "enabled": False}, {"op": "agent_remove", "name": "c"},
             {"op": "project_set", "name": "p", "tests": []}, {"op": "project_remove", "name": "p"},
             {"op": "pair_set", "caller": "g", "target": "c", "mode": "off"}, {"op": "limits", "runs": 1}]
    for op in loose:
        assert loosenings(pol(), pol(ops=[op])), op
        if "path" not in op:  # another folder is new access whichever way it changes
            assert not loosenings(pol(ops=[op]), pol()), op
    for op in tight:
        assert loosenings(pol(), pol(ops=[op])) == [], op


@pytest.mark.parametrize("op", [
    {"op": "agent_set", "name": "x", "kind": "bash", "enabled": True},
    {"op": "agent_set", "name": "new"},
    {"op": "project_set", "name": "x", "path": "relative\\path"},
    {"op": "project_set", "name": "x", "path": "\\\\server\\share"},
    {"op": "pair_set", "caller": "grok", "target": "claude", "mode": "allow"},
    {"op": "pair_set", "caller": "a>b", "target": "c", "mode": "ask"},
    {"op": "limits", "runs": 0}, {"op": "limits", "minutes": 1000}, {"op": "limits", "runs": True},
])
def test_unsafe_hub_settings_are_refused(op):
    with pytest.raises(ValueError):
        apply(policy._merged({}), op)


@pytest.mark.parametrize("change,why", [
    (lambda: edit("hub", enabled=False), "off"),
    (lambda: edit("lock"), "lock"),
    (lambda: edit("reduced_protection", on=False), "separate account"),
    (lambda: edit("agent_set", "claude", enabled=False), "not allowed"),
    (lambda: edit("project_set", "music", enabled=False), "project"),
    (lambda: edit("pair_set", caller="grok", target="claude", mode="off"), "not allowed"),
])
def test_start_is_refused_when_anything_is_off(broker, change, why):
    change()
    with pytest.raises(HubError, match=why):
        start(broker)


def test_unknown_names_do_not_reveal_what_exists(broker):
    with pytest.raises(HubError) as a:
        start(broker, target="codex-1")
    with pytest.raises(HubError) as b:
        start(broker, target="nothing")
    assert str(a.value).replace("codex-1", "X") == str(b.value).replace("nothing", "X")


def test_profiles_show_only_what_the_caller_may_use(broker):
    assert [a["name"] for a in broker.profiles("grok")["agents"]] == ["claude"]
    assert broker.profiles("stranger")["agents"] == []
    assert "path" not in json.dumps(broker.profiles("grok"))


# ---- a run

def test_grok_start_waits_for_the_phone_then_reaches_the_runner(core, broker, phone):
    r = start(broker)
    assert r["status"] == "awaiting_approval" and commands(broker) == []
    (req,) = core.waiting()
    body = json.loads(core.raw(req["id"]))
    assert (body["kind"], body["actor"], body["target"], body["project"], body["message"]) == (
        "agent_start", "grok", "claude", "music", "Fix login")
    assert body["limits"]["minutes"] == 30 and body["limits"]["tests"] == ["npm test"]
    phone.approve(core, req["id"])
    (cmd,) = commands(broker)
    assert (cmd["cmd"], cmd["run"], cmd["kind"], cmd["message"]) == ("start", r["run"], "claude", "Fix login")
    assert broker.status("grok", r["run"])["status"] == "starting"


def test_the_project_copy_is_only_available_to_a_run_that_is_starting(core, broker, phone, repo):
    r = start(broker)
    with pytest.raises(HubError):
        broker.bundle(r["run"])
    phone.approve(core, core.waiting()[0]["id"])
    assert broker.bundle(r["run"]) == str(repo).encode()
    broker.events([{"run": r["run"], "type": "started"}])
    with pytest.raises(HubError):
        broker.bundle(r["run"])


def test_denied_start_never_reaches_the_runner(core, broker, phone):
    r = start(broker)
    phone.deny(core, core.waiting()[0]["id"])
    assert commands(broker) == []
    assert broker.status("grok", r["run"])["status"] == "denied"


def test_permission_removed_while_waiting_stops_the_start(core, broker, phone):
    r = start(broker)
    core.change("desktop", {"op": "agent_set", "name": "claude", "enabled": False})
    assert core.waiting() == [] and commands(broker) == []
    assert broker.status("grok", r["run"])["status"] == "denied"


def test_same_key_is_the_same_run_and_a_changed_message_is_an_error(broker):
    a, b = start(broker), start(broker)
    assert a["run"] == b["run"]
    with pytest.raises(HubError, match="key"):
        start(broker, message="Something else")


def test_run_limit_counts_waiting_ones(broker):
    start(broker, "claude-code", "codex-1", key="a")
    start(broker, "claude-code", "codex-1", key="b")
    with pytest.raises(HubError, match="2 runs"):
        start(broker, "claude-code", "codex-1", key="c")


@pytest.mark.parametrize("bad", [dict(message=""), dict(message="x" * 8001), dict(key=""), dict(key="x" * 200)])
def test_bad_start_input(broker, bad):
    with pytest.raises(HubError):
        start(broker, **bad)


def running(b, **kw):
    r = start(b, "claude-code", "codex-1", **kw)["run"]
    commands(b)
    b.events([{"run": r, "type": "started"}])
    return r


def test_text_is_sent_only_between_turns_and_needs_the_pair(core, broker, phone):
    r = running(broker)
    with pytest.raises(HubError, match="busy"):
        broker.send("claude-code", r, "more", "s1")
    broker.events([{"run": r, "type": "turn_done", "text": "Done, 2 files"}])
    assert broker.status("claude-code", r)["status"] == "waiting"
    broker.send("claude-code", r, "more", "s1")
    broker.send("claude-code", r, "more", "s1")  # a retry sends nothing twice
    (cmd,) = commands(broker)
    assert (cmd["cmd"], cmd["message"]) == ("send", "more")
    assert broker.status("claude-code", r)["status"] == "working"


def test_callers_cannot_see_or_touch_each_others_runs(broker):
    r = running(broker)
    for call in (lambda: broker.status("grok", r), lambda: broker.output("grok", r, 0),
                 lambda: broker.stop("grok", r), lambda: broker.diff("grok", r),
                 lambda: broker.send("grok", r, "hi", "k")):
        with pytest.raises(HubError, match="no such run"):
            call()
    assert broker.list("grok")["runs"] == []


def test_output_is_paged_redacted_and_capped(broker):
    r = running(broker)
    key = "sk-ant-api03-" + "a" * 40
    broker.events([{"run": r, "type": "output", "kind": "text", "text": f"key {key}"}]
                  + [{"run": r, "type": "output", "kind": "text", "text": "y" * 1500} for _ in range(20)])
    first = broker.output("claude-code", r, 0)
    assert key not in json.dumps(first) and "[hidden]" in first["items"][0]["text"]
    assert len(json.dumps(first)) < 8000 and "untrusted" in first["note"].lower()
    seen, cur = len(first["items"]), first["next"]
    while True:
        page = broker.output("claude-code", r, cur)
        if not page["items"]:
            break
        seen, cur = seen + len(page["items"]), page["next"]
    assert seen == 21


def test_question_from_a_run_goes_to_the_phone_and_the_answer_comes_back(core, broker, phone):
    r = running(broker)
    broker.events([{"run": r, "type": "ask", "ask": "q1", "what": "Run: curl example.com"}])
    (req,) = core.waiting()
    body = json.loads(core.raw(req["id"]))
    assert body["kind"] == "agent_ask" and body["actor"] == "codex-1" and "curl" in body["message"]
    phone.approve(core, req["id"])
    (cmd,) = commands(broker)
    assert (cmd["cmd"], cmd["ask"], cmd["allow"]) == ("answer", "q1", True)


def test_unshowable_question_is_answered_no(broker):
    r = running(broker)
    broker.events([{"run": r, "type": "ask", "ask": "q1", "what": "x" * 9000}])
    assert commands(broker)[0]["allow"] is False


def test_time_limit_starts_at_launch_and_stops_the_run(broker):
    r = running(broker)
    ends = broker.status("claude-code", r)["ends"]
    broker.tick(ends - 1)
    assert broker.status("claude-code", r)["status"] == "working"
    broker.tick(ends + 1)
    assert broker.status("claude-code", r)["status"] == "stopped"
    assert commands(broker)[0]["cmd"] == "stop"


def test_emergency_stop_stops_every_run(core, broker):
    r = running(broker)
    core.stop_everything("phone")
    assert broker.status("claude-code", r)["status"] == "stopped"
    assert [c["cmd"] for c in commands(broker)] == ["stop"]


def test_turning_an_agent_or_pair_off_stops_its_runs(core, broker):
    r = running(broker)
    core.change("desktop", {"op": "pair_set", "caller": "claude-code", "target": "codex-1", "mode": "off"})
    assert broker.status("claude-code", r)["status"] == "stopped"


def test_a_vanished_runner_fails_its_runs(broker):
    r = running(broker)
    broker.runner_lost()
    assert broker.status("claude-code", r)["status"] == "failed"


def test_late_events_cannot_revive_a_finished_run(broker):
    r = running(broker)
    broker.stop("claude-code", r)
    broker.events([{"run": r, "type": "turn_done", "text": "hi"}, {"run": "nope", "type": "started"}, {"junk": 1}])
    assert broker.status("claude-code", r)["status"] == "stopped"


def test_diff_is_kept_after_the_run_ends(broker):
    r = running(broker)
    broker.events([{"run": r, "type": "diff", "text": "diff --git a b\n+x"}, {"run": r, "type": "exited", "ok": True}])
    assert "+x" in broker.diff("claude-code", r)["text"]
    assert broker.status("claude-code", r)["status"] == "done"

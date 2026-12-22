"""The broker: who may start or text whom, and what the runner is told to do."""

import base64
import json
import time

import pytest

from claude_computer_use.hub.broker import ACTIVE, Broker, HubError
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


def b64(text):
    return base64.b64encode(text if isinstance(text, bytes) else text.encode()).decode()


def commands(b):
    return b.poll([r.id for r in b._runs.values() if r.status in ACTIVE])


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
    {"op": "project_set", "name": "x", "path": "C:\\x", "tests": ["npm \ud800"]},
    {"op": "project_set", "name": "x", "path": "C:\\x\ud800"},
    {"op": "client_rules", "name": "claude-code", "tools": {"\ud800": "deny"}},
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
    assert body["limits"]["labels"] == {"claude": policy.load_policy()["hub"]["agents"]["claude"]["label"]}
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
    assert list(body["limits"]["labels"]) == ["codex-1"]
    phone.approve(core, req["id"])
    (cmd,) = commands(broker)
    assert (cmd["cmd"], cmd["ask"], cmd["allow"]) == ("answer", "q1", True)


def test_unshowable_question_is_answered_no(broker):
    r = running(broker)
    broker.events([{"run": r, "type": "ask", "ask": "q1", "what": "x" * 9000}])
    assert commands(broker)[0]["allow"] is False


def test_without_a_phone_a_question_is_refused_at_once_and_the_run_says_why(core, broker, phone):
    r = running(broker)
    core.registry.list = lambda: []  # the phone was removed
    broker.events([{"run": r, "type": "ask", "ask": "q1", "what": "Run: curl example.com"}])
    assert core.waiting() == [] and commands(broker)[0]["allow"] is False
    (item,) = broker.output("claude-code", r)["items"]
    assert "no phone is paired" in item["text"] and "curl example.com" in item["text"]


def test_a_question_the_owner_refused_shows_in_the_output(core, broker, phone):
    r = running(broker)
    broker.events([{"run": r, "type": "ask", "ask": "q1", "what": "Run: curl example.com"}])
    core.dismiss(core.waiting()[0]["id"], "desktop")
    assert "the owner said no" in broker.output("claude-code", r)["items"][0]["text"]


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
    broker.events([{"run": r, "type": "diff", "b64": b64("diff --git a b\n+x")}, {"run": r, "type": "exited", "ok": True}])
    assert "+x" in broker.diff("claude-code", r)["text"]
    assert broker.status("claude-code", r)["status"] == "done"


# ---- nothing may outlive the run it belongs to

def test_stopping_a_waiting_run_takes_its_request_off_the_phone(core, broker, phone):
    r = start(broker)
    broker.stop("grok", r["run"])
    assert core.waiting() == [] and broker.status("grok", r["run"])["status"] == "stopped"
    r = running(broker)
    broker.events([{"run": r, "type": "ask", "ask": "q", "what": "curl x"}])
    broker.events([{"run": r, "type": "exited", "ok": True}])
    assert core.waiting() == []


def test_a_caller_cannot_flood_the_phone(broker):
    with pytest.raises(HubError, match="few minutes"):
        for i in range(50):
            broker.stop("grok", start(broker, message=f"please {i}", key=f"k{i}")["run"])
    assert i == 20


def test_a_start_nobody_answers_ends_without_anyone_looking(core, broker, monkeypatch):
    monkeypatch.setattr("claude_computer_use.hub.broker.ASK_TTL", 0.01)
    r = start(broker)
    seen = []
    core.on_event(lambda: seen.append(1))
    time.sleep(0.03)
    broker.tick()
    assert broker._runs[r["run"]].status == "denied" and seen


def test_every_run_the_runner_has_but_should_not_have_is_told_to_stop(core, broker):
    r = running(broker)
    assert broker.poll([r]) == []
    broker.stop("claude-code", r)
    assert broker.poll([r]) == [{"cmd": "stop", "run": r}]
    assert broker.poll([r]) == [{"cmd": "stop", "run": r}]  # until it is really gone
    assert broker.poll(["run_from_before_a_restart"]) == [{"cmd": "stop", "run": "run_from_before_a_restart"}]
    assert broker.poll([]) == []


def test_a_callers_token_running_out_stops_its_runs(core, broker):
    from policyhelp import add_client

    add_client("temp")
    edit("pair_set", caller="temp", target="codex-1", mode="allow")
    r = start(broker, "temp", "codex-1")["run"]
    pol = policy.load_policy()
    pol["clients"]["temp"]["expires_at"] = "2020-01-01T00:00:00+00:00"
    policy.save_policy(pol)
    broker.tick()
    assert broker._runs[r].status == "stopped" and "expired" in broker._runs[r].why


def test_a_caller_nobody_added_can_start_nothing_but_grok_needs_no_token(broker):
    edit("pair_set", caller="ghost", target="claude", mode="allow")
    with pytest.raises(HubError, match="unknown"):
        start(broker, "ghost")
    assert start(broker, "grok")["status"] == "awaiting_approval"


def test_nothing_starts_while_others_can_read_ccus_keys(broker, monkeypatch):
    from claude_computer_use.security import files

    monkeypatch.setattr(files, "exposed", lambda: "Other accounts can open config.yaml")
    with pytest.raises(HubError, match="config.yaml"):
        start(broker)


def test_exposed_names_the_file(tmp_path, monkeypatch):
    from claude_computer_use.security import files

    monkeypatch.setenv("CCU_HOME", str(tmp_path))
    files._seen = None
    assert files.exposed() is None
    (tmp_path / "policy.yaml").write_text("{}")
    monkeypatch.setattr(files, "others", lambda p: ["someone"])
    assert files.exposed() is None  # looked a moment ago
    files._seen = None
    assert "policy.yaml" in files.exposed()
    files._seen = None


# ---- odd input

def test_broken_characters_never_stop_the_broker(core, broker, phone):
    bad = "x \ud800"
    r = start(broker, message=bad)
    phone.approve(core, core.waiting()[0]["id"])
    broker.events([{"run": r["run"], "type": "started"}, {"run": r["run"], "type": "output", "kind": "text", "text": bad},
                   {"run": r["run"], "type": "ask", "ask": "q", "what": bad}])
    assert len(core.waiting()) == 1
    broker.events([{"run": r["run"], "type": "exited", "ok": False, "why": bad}])
    for v in (broker.list(None), broker.output(None, r["run"])):
        json.dumps(v, ensure_ascii=False).encode("utf-8")


def test_one_bad_event_does_not_lose_the_others(broker):
    r = running(broker)
    broker.events([{"run": r, "type": "diff", "b64": 5}, {"run": r, "type": "output", "kind": "text", "text": "fine"}])
    assert broker.status("claude-code", r)["last"] == "fine"


def test_a_failure_is_redacted_too(broker):
    r = running(broker)
    broker.events([{"run": r, "type": "exited", "ok": False, "why": "bad key sk-ant-api03-" + "a" * 40}])
    assert "[hidden]" in broker.status("claude-code", r)["why"]


# ---- changes

def test_a_patch_is_kept_byte_for_byte_and_counted(broker):
    r = running(broker)
    raw = b"diff --git a/x b/x\n+caf\xe9\r\ndiff --git a/y b/y\n+diff --git a b\n"
    assert broker.status("claude-code", r)["changes"] == 0
    broker.events([{"run": r, "type": "diff", "b64": b64(raw)}])
    assert broker.patch(r) == raw and broker.status("claude-code", r)["changes"] == 2
    json.dumps(broker.diff("claude-code", r))
    broker.events([{"run": r, "type": "diff", "error": "too big; everything is in C:\\runs\\x"}])
    assert "too big" in broker.diff("claude-code", r)["error"]
    with pytest.raises(HubError, match="too big"):  # never an older or partial patch without saying so
        broker.patch(r)


# ---- time

def test_a_run_nobody_texts_for_ten_minutes_ends(core, broker):
    r = running(broker)
    broker.events([{"run": r, "type": "turn_done"}])
    now = time.time()
    broker.tick(now + 590)
    assert broker._runs[r].status == "waiting"
    broker.tick(now + 610)
    assert broker._runs[r].status == "done"
    assert {"cmd": "stop", "run": r} in broker.poll([r])


def test_a_start_that_takes_over_two_minutes_fails(broker):
    r = start(broker, "claude-code", "codex-1")["run"]
    now = time.time()
    broker.tick(now + 110)
    assert broker._runs[r].status == "starting"
    broker.tick(now + 130)
    assert broker._runs[r].status == "failed" and "in time" in broker._runs[r].why


def test_a_refused_text_leaves_time_for_another(core, broker, phone):
    r = start(broker)["run"]
    phone.approve(core, core.waiting()[0]["id"])
    broker.events([{"run": r, "type": "started"}, {"run": r, "type": "turn_done"}])
    broker._runs[r].touched -= 599
    broker.send("grok", r, "more", "s")
    phone.deny(core, core.waiting()[0]["id"])
    broker.tick(time.time() + 60)
    assert broker._runs[r].status == "waiting"


def test_a_permissions_file_that_is_busy_for_a_moment_ends_nothing(core, broker, monkeypatch):
    r, load = running(broker), policy._load

    def busy():
        raise PermissionError("another program has it open")

    monkeypatch.setattr(policy, "_load", busy)
    broker._recheck()
    broker._recheck()
    assert broker._runs[r].status == "working"
    with pytest.raises(HubError, match="could not be read"):
        start(broker, "claude-code", "codex-1", key="new")
    broker._blind -= 4  # and now it has been a while
    broker._recheck()
    assert broker._runs[r].status == "stopped"
    monkeypatch.setattr(policy, "_load", load)


def test_orders_that_never_arrived_are_given_again(core, broker):
    r = running(broker)
    broker.events([{"run": r, "type": "turn_done"}])
    first = broker.batch(broker.poll([r]), got=0)
    broker.send("claude-code", r, "more", "s1")
    lost = broker.batch(broker.poll([r]), got=first["n"])
    assert [c["cmd"] for c in lost["commands"]] == ["send"]
    again = broker.batch(broker.poll([r]), got=first["n"])  # the reply above got lost
    assert [c["cmd"] for c in again["commands"]] == ["send"] and again["n"] != lost["n"]
    assert broker.batch(broker.poll([r]), got=again["n"])["commands"] == []
    broker.events([{"run": r, "type": "turn_done"}])
    broker.send("claude-code", r, "even more", "s2")
    gone = broker.batch(broker.poll([r]), got=again["n"])
    broker.stop("claude-code", r)
    assert [c["cmd"] for c in broker.batch(broker.poll([r]), got=again["n"])["commands"]] == ["stop"] and gone
    assert broker.batch(broker.poll([]), got=0)["commands"] == []  # a new runner starts clean


# ---- waiting for an answer takes nobody's place

def test_unanswered_requests_do_not_use_up_the_places(broker):
    for i in range(3):
        assert start(broker, key=f"k{i}")["status"] == "awaiting_approval"
    assert start(broker, "claude-code", "codex-1")["status"] == "starting"


def test_the_limit_is_checked_again_when_the_owner_answers(broker, core, phone):
    edit("limits", runs=1)
    waiting = start(broker)["run"]
    start(broker, "claude-code", "codex-1")
    with pytest.raises(HubError, match="already going"):
        start(broker, "claude-code", "codex-1", key="k2", message="another")
    phone.approve(core, core.waiting()[0]["id"])
    got = broker.status("grok", waiting)
    assert got["status"] == "denied" and "already going" in got["why"]


def test_one_caller_can_only_have_a_few_requests_waiting(broker):
    for i in range(5):
        start(broker, key=f"k{i}")
    with pytest.raises(HubError, match="waiting"):
        start(broker, key="k9")

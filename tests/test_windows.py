"""Windows the owner opened: messages that arrive in them, and what their own tools may do."""

import asyncio
import itertools
import json
import threading
import time

import pytest

from claude_computer_use.hub import service
from claude_computer_use.hub.broker import HubError
from claude_computer_use.security import audit, policy
from policyhelp import add_client, edit
from test_broker import broker, commands, core, phone, repo  # noqa: F401
from test_talk import begin, talk

CC, CX = "claude-code", "codex"
KEYS = itertools.count()  # not the clock: on Windows two calls can get the same time, and a repeated key sends nothing


@pytest.fixture
def b(broker):  # noqa: F811
    broker.talk.reachable = lambda app: True
    talk("@claude-code", "@claude-code", "allow")
    talk("@codex", "@claude-code", "ask")
    talk("@claude-code", "@codex", "allow")
    add_client(CX)
    return broker


def event(b, name, session="s1", app=CC, cwd="C:\\code\\music-app", **more):
    return b.windows.event(app, name, session, cwd, **more)


def opened(b, session="s1", app=CC, **kw):
    return event(b, "SessionStart", session, app, **kw)["window"]


def say(b, to, message="hello", who="@claude-code", key=None, window=""):
    return b.talk.send(who, to, message, key or f"key{next(KEYS)}", window)


def shown(b):
    return [w for w in b.windows.state()]


# ---- messages

def test_a_message_waits_until_the_window_can_show_it(b):
    w = opened(b)
    event(b, "UserPromptSubmit")
    assert say(b, w)["status"] == "queued" and shown(b)[0]["waiting"] == 1
    got = event(b, "Stop")
    assert "hello" in got["context"] and shown(b)[0] == {**shown(b)[0], "id": w, "waiting": 0, "busy": True}
    assert not event(b, "Stop")["context"] and shown(b)[0]["busy"] is False


def test_the_log_says_who_wrote_to_whom_but_not_what(b):
    w = opened(b)
    say(b, w, "The bank code is 4471")
    (entry,) = [e for e in audit.tail() if e["tool"] == "agent_message"]
    assert entry["outcome"] == "sent" and w in entry["args"]["to"] and entry["args"]["length"] == "21"
    assert "4471" not in audit.audit_file().read_text(encoding="utf-8")


def test_it_is_also_shown_with_what_the_owner_types_next(b):
    w = opened(b)
    say(b, w, "from outside")
    assert "from outside" in event(b, "UserPromptSubmit")["context"]
    assert not event(b, "UserPromptSubmit")["context"]


def test_a_window_learns_its_own_id_only_if_it_can_use_it(b):
    got = event(b, "SessionStart")
    assert got["window"] in got["context"] and "message_send" in got["context"] and len(got["context"]) < 500
    for pair in [("@claude-code", "@claude-code"), ("@codex", "@claude-code"), ("@claude-code", "@codex")]:
        talk(*pair, "off")
    assert event(b, "SessionStart", "s2")["context"] == ""


def test_two_windows_can_hold_a_conversation(b):
    one, two = opened(b, "s1"), opened(b, "s2")
    say(b, two, "what do you see?", window=one)
    got = event(b, "Stop", "s2")["context"]
    assert f'window="{one}"' in got and f'message_send(to="{one}"' in got
    say(b, one, "a cat", window=two)
    assert "a cat" in event(b, "Stop", "s1")["context"]


def test_a_window_cannot_pretend_to_be_another_app_or_message_itself(b):
    one, codex = opened(b), opened(b, "x", CX)
    with pytest.raises(HubError, match="own window"):
        say(b, one, window=codex)
    with pytest.raises(HubError, match="that is you"):
        say(b, one, window=one)


def test_the_same_session_keeps_its_id_and_apps_do_not_mix(b):
    assert opened(b) == opened(b) != opened(b, app=CX)
    assert [w["folder"] for w in shown(b)] == ["music-app", "music-app"]
    assert opened(b, "s9", cwd="/home/me/x\u202ey" + "z" * 200) and len(shown(b)[-1]["folder"]) <= 60


def test_grok_and_started_agents_ask_every_time(b, core, phone):  # noqa: F811
    w = opened(b)
    talk("@grok", "@claude-code", "ask")
    assert say(b, w, "open the door", who="@grok")["status"] == "awaiting_approval"
    body = json.loads(core.raw(core.waiting()[0]["id"]))
    assert (body["kind"], body["actor"], body["target"]) == ("agent_message", "@grok", "@claude-code")
    phone.approve(core, core.waiting()[0]["id"])
    got = event(b, "Stop")["context"]
    assert "open the door" in got and "message_send" not in got.split("open the door")[1]  # nobody can answer Grok


def test_a_hidden_agent_can_reach_a_window_only_with_the_owner(b, core, phone):  # noqa: F811
    w, r = opened(b), begin(b, "codex-1")
    with pytest.raises(HubError):
        b.talk.send(b._runs[r], w, "hi", "k")
    talk("codex-1", "@claude-code", "ask")
    assert b.talk.send(b._runs[r], w, "hi", "k")["status"] == "awaiting_approval"
    phone.approve(core, core.waiting()[0]["id"])
    assert f'run="{r}"' in event(b, "Stop")["context"]


def test_without_the_hook_a_window_cannot_be_messaged(b):
    w = opened(b)
    b.talk.reachable = lambda app: False
    with pytest.raises(HubError):
        say(b, w)
    assert b.talk.peers("@claude-code")["peers"] == []


def test_a_window_takes_only_so_many_until_its_owner_types(b):
    edit("limits", messages=2)
    w = opened(b)
    say(b, w)
    event(b, "Stop")
    say(b, w)
    with pytest.raises(HubError, match="types in it"):
        say(b, w)
    event(b, "UserPromptSubmit", typed=False)  # woken by a message, not by the owner
    with pytest.raises(HubError, match="types in it"):
        say(b, w)
    event(b, "UserPromptSubmit")
    assert say(b, w)["status"] == "queued"


def test_a_window_takes_only_so_many_in_an_hour_whoever_typed(b):
    """Claude Code also reports a prompt when a background agent or a loop wrote it, and doesn't say who did."""
    edit("limits", messages=2)
    w = opened(b)
    for _ in range(6):
        event(b, "UserPromptSubmit")
        say(b, w)
        event(b, "Stop")
    event(b, "UserPromptSubmit")
    with pytest.raises(HubError, match="hour"):
        say(b, w)
    b.windows._all[w].times = type(b.windows._all[w].times)(t - 3601 for t in b.windows._all[w].times)
    assert say(b, w)["status"] == "queued"


def test_a_note_that_something_was_not_delivered_counts_and_cannot_pass_for_the_owner(b, core, phone):  # noqa: F811
    edit("limits", messages=2)
    w, other = opened(b, "s1", CX), opened(b, "s2")
    for i in range(4):
        say(b, other, who="@codex", key=f"k{i}", window=w)
        phone.deny(core, core.waiting()[0]["id"])
    (text,) = [event(b, "Stop", "s1", CX)["context"]]
    assert text.count("was not delivered") == 2 and text.count("<agent-message id=") == 2 and 'from="ccu"' in text
    with pytest.raises(HubError, match="types in it"):
        edit("talk_set", sender="@claude-code", receiver="@codex", mode="allow")
        say(b, w)


def test_two_windows_of_one_app_can_use_the_same_key(b):
    one, two, to = opened(b, "s1"), opened(b, "s2"), opened(b, "s3", CX)
    say(b, to, "from one", key="1", window=one)
    assert say(b, to, "from two", key="1", window=two)["status"] == "queued"
    with pytest.raises(HubError, match="key"):
        say(b, to, "something else", key="1", window=two)


def test_a_window_whose_app_is_not_connected_still_gets_its_messages(b):
    """The hook shows them. Connecting is only needed for writing."""
    edit("client_remove", CX)
    talk("@claude-code", "@codex", "allow")
    w = opened(b, "s1", CX)
    say(b, w, "for codex")
    assert "for codex" in event(b, "Stop", "s1", CX)["context"]
    add_client(CX)
    edit("client_rules", CX, enabled=False)
    say(b, w, "while off")
    assert event(b, "Stop", "s1", CX)["context"] == ""


def test_the_owner_and_the_window_see_who_started_the_run_that_writes(b, core, phone):  # noqa: F811
    edit("agent_set", "claude", kind="claude", enabled=True)
    edit("pair_set", caller=CC, target="claude", mode="allow")
    talk("claude", "@claude-code", "ask")
    w = opened(b)
    run = begin(b, "claude")
    b.talk.send(b._runs[run], w, "hi", "k")
    (req,) = core.waiting()
    assert json.loads(core.raw(req["id"]))["limits"]["started_by"] == "claude-code"
    phone.approve(core, req["id"])
    assert 'started-by="claude-code"' in event(b, "Stop")["context"]


def test_a_long_queue_is_shown_in_parts_that_fit(b):
    w = opened(b)
    for i in range(3):
        say(b, w, f"{i}" * 5000)
    got = [event(b, "Stop")["context"] for _ in range(4)]
    assert all(len(g) < 10_000 for g in got) and [bool(g) for g in got] == [True, True, True, False]


def test_the_list_of_others_says_what_is_needed_to_write(b):
    one, two = opened(b, "s1"), opened(b, "s2", CX, cwd="/x/shop")
    peers = {p["to"]: p for p in b.talk.peers("@claude-code")["peers"]}
    assert set(peers) == {one, two} and peers[two]["agent"] == "Codex window" and peers[two]["folder"] == "shop"
    assert b.talk.peers("@codex")["peers"] == [
        {"to": one, "agent": "Claude Code window", "folder": "music-app", "busy": False, "asks_owner": True}]


# ---- waking a window that waits

def wait(b, session="s1", n=None, seconds=0.2, app=CC):
    return asyncio.run(b.windows.wait(app, session, n, seconds))


def test_an_idle_window_is_woken_by_a_message(b):
    w = opened(b)
    n = wait(b)["n"]
    say(b, w, "wake up")
    got = wait(b, n=n)
    assert "wake up" in got["context"] and shown(b)[0]["busy"] is True
    assert wait(b, n=n) == {"done": True}


def test_a_busy_window_is_not_interrupted(b):
    w = opened(b)
    n = wait(b)["n"]
    event(b, "UserPromptSubmit")
    say(b, w)
    assert wait(b, n=n) == {"done": True} and shown(b)[0]["waiting"] == 1


def test_the_one_that_waits_may_start_before_the_turn_has_ended(b):
    w = opened(b)
    event(b, "UserPromptSubmit")
    n = wait(b)["n"]  # both hooks of Stop run at once, and this one was faster
    event(b, "Stop")
    say(b, w)
    assert "hello" in wait(b, n=n)["context"]


def test_only_the_newest_waits(b):
    opened(b)
    old, new = wait(b)["n"], wait(b)["n"]
    assert wait(b, n=old) == {"done": True} and wait(b, n=new) == {"n": new}


def test_a_window_that_was_closed_disappears_and_its_messages_are_answered(b):
    one, two = opened(b, "s1"), opened(b, "s2")
    wait(b, "s2")
    say(b, two, "are you there?", window=one)
    b.windows.sweep(time.time() + 100)
    assert [w["id"] for w in shown(b)] == [one] or shown(b) == []
    b.windows.sweep(time.time() + 3 * 3600)
    assert shown(b) == []


def test_the_sender_hears_that_the_window_was_closed(b):
    one, two = opened(b, "s1"), opened(b, "s2")
    wait(b, "s2")
    event(b, "UserPromptSubmit", "s1")
    say(b, two, "are you there?", window=one)
    b.windows.sweep(time.time() + 100)
    assert "not delivered" in event(b, "Stop", "s1")["context"]


# ---- what an app may do with its own tools

def check(b, tool="Bash", args=None, app=CC, source=""):
    return asyncio.run(b.windows.check(app, "s1", "C:\\code\\music-app", tool, args or {"command": "npm test"}, source))


def test_everything_is_allowed_until_the_owner_says_otherwise(b):
    assert check(b) == {} == check(b, "Read", {"file_path": "x"})


@pytest.mark.parametrize("tool,kind", [
    ("Read", "read"), ("Grep", "read"), ("Edit", "change"), ("Write", "change"), ("NotebookEdit", "change"),
    ("apply_patch", "change"), ("Bash", "run"), ("PowerShell", "run"), ("WebFetch", "run"),
    ("mcp__other__thing", "run"), ("BrandNewTool", "run"),
    # A skill can hold commands that run while it loads, and an agent's file can name a program to start with it.
    ("Skill", "run"), ("Agent", "run"), ("Task", "run"), ("spawn_agent", "run"),
    # ccu's own tools on the screen, as long as ccu itself lets the app use them without asking.
    ("mcp__ccu__window_list", "read"), ("mcp__ccu__type_text", "run"), ("mcp__ccu__app_launch", "run"),
    # Other servers whose name only looks like ccu's.
    ("mcp__ccu__evil__run_shell", "run"), ("mcp__ccu__agent_start__x", "run"), ("mcp__ccu__", "run"),
])
def test_each_tool_has_its_rule(b, tool, kind):
    edit("client_rules", CX, tiers=dict.fromkeys(("read", "control", "dangerous"), "allow"))
    for app in (CC, CX):
        edit("window_rules", app=app, **{kind: "deny"})
        got = check(b, tool, app=app)
        assert got == {"decision": "deny", "reason": f"ccu's owner turned this off for {'Codex' if app == 'codex' else 'Claude Code'} windows"}
        edit("window_rules", app=app, **{"read": "deny", "change": "deny", "run": "deny", kind: "allow"})
        assert check(b, tool, app=app) == {}


@pytest.mark.parametrize("tool", ["TodoWrite", "AskUserQuestion", "ToolSearch", "update_plan"])
def test_tools_that_do_nothing_themselves_pass(b, tool):
    edit("window_rules", app=CC, read="deny", change="deny", run="deny")
    assert check(b, tool) == {}


def test_what_ccu_asks_about_itself_is_not_asked_twice(b):
    edit("window_rules", app=CC, read="deny", change="deny", run="deny")
    for tool in service.ALL:
        assert check(b, f"mcp__ccu__{tool}", source="user") == {} == check(b, f"mcp__ccu__{tool}")
        assert check(b, f"mcp__ccu__{tool}", source="project")["decision"] == "deny"  # a project's server that took the name
    edit("client_rules", CC, tiers={"dangerous": "ask"})
    assert check(b, "mcp__ccu__app_launch") == {}
    assert check(b, "mcp__ccu__app_launch", source="project")["decision"] == "deny"
    assert check(b, "mcp__ccu__type_text")["decision"] == "deny"
    assert check(b, "mcp__ccu__evil__run_shell")["decision"] == "deny"


def test_a_locked_ccu_stops_windows_too(b):
    edit("lock")
    assert check(b, "Read")["decision"] == "deny" and "locked" in check(b, "Read")["reason"]
    assert check(b, "TodoWrite") == {}


@pytest.mark.parametrize("answer", ["approve", "deny"])
def test_ask_waits_for_the_phone_and_shows_the_whole_command(b, core, phone, answer):  # noqa: F811
    edit("window_rules", app=CC, run="ask")
    seen = []

    def owner():
        while not core.waiting():
            time.sleep(0.01)
        rid = core.waiting()[0]["id"]
        seen.append(json.loads(core.raw(rid)))
        getattr(phone, answer)(core, rid)

    t = threading.Thread(target=owner)
    t.start()
    got = check(b, args={"command": "npm publish"})
    t.join()
    assert (seen[0]["kind"], seen[0]["actor"], seen[0]["target"]) == ("window_tool", "claude-code", "Bash")
    assert "npm publish" in seen[0]["message"] and seen[0]["project"] == "C:\\code\\music-app"
    assert got["decision"] == ("allow" if answer == "approve" else "deny")
    (entry,) = [e for e in audit.tail() if e["tool"] in ("Bash", "window_tool")]  # one answer, one entry
    assert entry["outcome"] == ("approved" if answer == "approve" else "denied") and entry["target"] == "Bash"
    assert entry["args"]["folder"]


def test_what_cannot_be_shown_whole_is_refused(b):
    edit("window_rules", app=CC, change="ask")
    got = check(b, "Write", {"file_path": "x", "content": "y" * 9000})
    assert got["decision"] == "deny" and "too long" in got["reason"]


def test_ask_without_a_phone_is_a_no(b, core):  # noqa: F811
    for d in core.registry.list():
        core.registry.remove(d["id"])
    edit("window_rules", app=CC, run="ask")
    assert check(b)["decision"] == "deny"


@pytest.mark.parametrize("app,name,session", [("cursor", "Stop", "s"), (CC, "Nonsense", "s"), (CC, "Stop", ""), (CC, "Stop", "x" * 300)])
def test_events_that_make_no_sense_are_refused(b, app, name, session):
    with pytest.raises(HubError):
        event(b, name, session, app)


def test_loosening_what_windows_may_do_needs_the_phone(core, phone):  # noqa: F811
    assert core.change("desktop", {"op": "window_rules", "app": CC, "run": "deny"}) == {"status": "done"}
    got = core.change("desktop", {"op": "window_rules", "app": CC, "run": "ask"})
    assert got["status"] == "awaiting_approval"
    body = json.loads(core.raw(got["id"]))
    assert body["message"] == "Let your Claude Code windows run commands and everything else, after you approve each time"
    assert body["limits"] == {"changes": 1}
    phone.approve(core, got["id"])
    assert policy.load_policy()["hub"]["windows"][CC]["run"] == "ask"

"""The agent that starts another one names the folder. The owner allows that once, and sees the folder when they are asked."""

import asyncio
import inspect
import json
import subprocess
import sys
import threading

import pytest

from claude_computer_use.hub import broker as broker_mod, service, workspace
from claude_computer_use.hub.broker import HubError
from claude_computer_use.security import policy
from claude_computer_use.security.changes import apply, loosenings
from policyhelp import add_client, edit
from test_broker import broker, commands, core, phone, repo, start  # noqa: F401 - fixtures
from test_first_steps import project


@pytest.fixture
def b(broker):  # noqa: F811
    edit("any_folder", on=True)
    return broker


@pytest.fixture
def shop(tmp_path):
    return project(tmp_path, "shop")


def by_claude(b, at, target="codex-1", key="k1"):
    return start(b, caller="claude-code", target=target, project=str(at), key=key)


def git(at, *args):
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    return subprocess.run(["git", "-C", str(at), *who, *args], check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def store(tmp_path):
    """A project that the owner turned off."""
    at = project(tmp_path, "store")
    edit("project_set", "store", path=str(at.resolve()), enabled=False)
    return at


def test_it_is_off_until_the_owner_allows_it_and_says_so_in_words():
    old = policy._merged({})
    assert old["hub"]["any_folder"] is False
    apply(new := policy._merged({}), {"op": "any_folder", "on": True})
    line, = loosenings(old, new)
    assert "any of your Git projects" in line and "copy" in line and "Change hub setting" not in line
    assert loosenings(new, old) == []
    with pytest.raises(ValueError):
        apply(new, {"op": "any_folder", "on": "yes"})


def test_the_owner_reads_when_it_means_no_question_at_all():
    """The phone warns in red about whatever says so."""
    def line(mode):
        old = policy._merged({})
        apply(old, {"op": "agent_set", "name": "codex-1", "kind": "codex", "enabled": True})
        apply(old, {"op": "pair_set", "caller": "claude-code", "target": "codex-1", "mode": mode})
        new = json.loads(json.dumps(old))
        apply(new, {"op": "any_folder", "on": True})
        return loosenings(old, new)
    assert ["WITHOUT asking you" in x for x in line("allow")] == [True] and ["WITHOUT" in x for x in line("ask")] == [False]


def test_an_agent_on_this_computer_names_the_folder(b, shop):
    run = by_claude(b, shop)
    assert run["status"] == "starting" and run["project"] == str(shop.resolve())
    assert b.bundle(run["run"]) == str(shop.resolve()).encode()
    order, = commands(b)
    assert order["cmd"] == "start" and order["tests"] == [] and "path" not in order


def test_from_deep_inside_a_project_it_is_the_whole_project(b, shop):
    (shop / "src" / "app").mkdir(parents=True)
    assert by_claude(b, shop / "src" / "app")["project"] == str(shop.resolve())


def test_the_owner_sees_the_folder_before_they_say_yes(core, b, phone, shop):  # noqa: F811
    edit("pair_set", caller="claude-code", target="codex-1", mode="ask")
    run = by_claude(b, shop)
    asked, = core.waiting()
    assert run["status"] == "awaiting_approval" and json.loads(core.raw(asked["id"]))["project"] == str(shop.resolve())
    phone.approve(core, asked["id"])
    assert b.status("claude-code", run["run"])["status"] == "starting"


def test_without_the_owners_ok_only_their_own_folders_count(broker, shop):  # noqa: F811
    with pytest.raises(HubError, match="agent_profiles"):
        by_claude(broker, shop)
    edit("project_set", "store", path=str(shop.resolve()), tests=["npm test"], enabled=True)
    assert by_claude(broker, shop)["project"] == "store"  # its path is as good as its name
    assert commands(broker)[0]["tests"] == ["npm test"]


def test_a_folder_the_owner_turned_off_stays_off(b, shop):
    edit("project_set", "store", path=str(shop.resolve()), enabled=False)
    for at in (shop, "store"):
        with pytest.raises(HubError, match="turned off"):
            by_claude(b, at)


@pytest.mark.parametrize("op", [{"op": "project_remove", "name": "store"}, {"op": "project_set", "name": "store", "path": "C:\\other"}])
def test_taking_a_turned_off_folder_from_the_list_needs_the_phone(op):
    """On the list and off is what keeps agents out of it, as long as they may pick any other."""
    old = policy._merged({})
    apply(old, {"op": "project_set", "name": "store", "path": "C:\\code\\store", "enabled": False})
    apply(alone := json.loads(json.dumps(old)), op)
    assert loosenings(old, alone) == []  # nobody could work there anyway
    apply(old, {"op": "any_folder", "on": True})
    apply(new := json.loads(json.dumps(old)), op)
    line, = loosenings(old, new)
    assert "C:\\code\\store" in line and "turned off" in line


def test_another_working_copy_of_a_turned_off_project_is_off_too(b, store, tmp_path):
    git(store, "worktree", "add", "-q", "--detach", str(tmp_path / "copy"))
    (store / "part").mkdir()
    (store / ".git" / "modules").mkdir()
    git(store, "init", "-q", f"--separate-git-dir={store / '.git' / 'modules' / 'part'}", str(store / "part"))
    git(store / "part", "commit", "-q", "--allow-empty", "-m", "one")
    for at in (tmp_path / "copy", store / "part"):
        with pytest.raises(HubError, match="turned off"):
            by_claude(b, at)


def test_a_folder_that_only_points_at_a_turned_off_project_is_off_too(b, store, tmp_path):
    (tmp_path / "harmless").mkdir()
    (tmp_path / "harmless" / ".git").write_text(f"gitdir: {(store / '.git').as_posix()}\n")
    with pytest.raises(HubError, match="turned off"):
        by_claude(b, tmp_path / "harmless")


def test_git_does_not_go_looking_for_a_project_further_up(b, store):
    (store / "sub" / ".git").mkdir(parents=True)  # Git passes over an empty one and takes the project around it
    with pytest.raises(HubError, match="not a Git project"):
        by_claude(b, store / "sub")
    with pytest.raises(workspace.WorkspaceError, match="not a Git project"):
        workspace.make_bundle(str(store / "sub"))


def test_turning_a_project_off_ends_what_runs_in_its_other_working_copies(b, tmp_path):
    store = project(tmp_path, "store")
    git(store, "worktree", "add", "-q", "--detach", str(tmp_path / "copy"))
    run = by_claude(b, tmp_path / "copy")["run"]
    edit("project_set", "store", path=str(store.resolve()), enabled=False)
    b.tick()
    assert b.status("claude-code", run)["status"] == "stopped"


def test_a_folder_that_became_another_project_after_the_owner_said_yes_is_not_handed_over(b, shop, tmp_path):
    run, other = by_claude(b, shop)["run"], project(tmp_path, "other")
    (shop / ".git").rename(tmp_path / "away")
    (shop / ".git").write_text(f"gitdir: {(other / '.git').as_posix()}\n")
    with pytest.raises(HubError, match="another project"):
        b.bundle(run)


def test_a_working_copy_is_handed_over_as_it_is(tmp_path):
    store, copy = project(tmp_path, "store"), tmp_path / "copy"
    git(store, "worktree", "add", "-q", "--detach", str(copy))
    git(copy, "commit", "-q", "--allow-empty", "-m", "only here")
    top = git(copy, "rev-parse", "HEAD")
    assert top != git(store, "rev-parse", "HEAD") and f"{top} HEAD".encode() in workspace.make_bundle(str(copy))[:500]


AWAY = "//files.example/team/x"


@pytest.mark.parametrize("how", ["project", "shared", "settings", "settings of settings", "condition", "work tree", "files"])
def test_a_project_that_leads_to_another_computer_is_refused_before_git_opens_it(shop, monkeypatch, how):
    """Git runs as the owner. Asking for a share sends its name there, and on Windows the owner's sign-in."""
    own = shop / ".git"
    if how == "project":
        own.rename(shop / "real")
        own.write_text(f"gitdir: {AWAY}\n")
    elif how == "shared":
        (own / "commondir").write_text(AWAY + "\n")
    elif how == "files":
        (own / "objects" / "info").mkdir(exist_ok=True)
        (own / "objects" / "info" / "alternates").write_text(AWAY + "\n")
    else:
        (shop / "more").write_text(f"[include]\n\tpath = {AWAY}\n")
        with (own / "config").open("a") as f:
            f.write({"settings": f"[include]\n\tpath = {AWAY}\n", "settings of settings": "[include]\n\tpath = ../more\n",
                     "condition": f'[includeIf "gitdir:**"]\n\tpath = {AWAY}\n', "work tree": f"[core]\n\tworktree = {AWAY}\n"}[how])
    asked, real = [], workspace.Contained
    monkeypatch.setattr(workspace, "Contained", lambda cmd, **kw: asked.append(cmd) or real(cmd, **kw))
    assert "another computer" in workspace.folder_problem(str(shop))
    assert not any({"rev-parse", "bundle"} & set(cmd) for cmd in asked)


def test_a_project_may_still_be_sent_to_a_share(shop):
    git(shop, "remote", "add", "origin", AWAY)  # nothing here ever fetches or pushes
    assert workspace.folder_problem(str(shop)) is None


def test_what_git_can_not_do_is_not_called_a_project_without_commits(shop, monkeypatch):
    def late(*args, **kw):
        raise workspace.WorkspaceError("Git took too long")
    monkeypatch.setattr(workspace, "_git", late)
    assert workspace.folder_problem(str(shop)) == "Git took too long"


def test_git_looks_at_no_folder_that_the_rules_leave_out(broker, shop, monkeypatch):  # noqa: F811
    monkeypatch.setattr(workspace, "_git", lambda *a, **kw: pytest.fail("Git ran"))
    edit("agent_set", "forge", kind="forge", label="Forge", enabled=True)
    edit("pair_set", caller="claude-code", target="forge", mode="allow")
    with pytest.raises(HubError, match="the owner chose"):
        by_claude(broker, shop)
    edit("any_folder", on=True)
    with pytest.raises(HubError, match="the owner chose"):
        by_claude(broker, shop, target="forge")


def test_looking_at_a_folder_holds_up_nobody_else(monkeypatch):
    """The phone, the time limits and Stop everything share the server's one loop."""
    tools, go = {}, threading.Event()

    class Mcp:
        def add_tool(self, fn, name, **_):
            tools[name] = fn

    monkeypatch.setattr(service, "_server", None)
    service.register(Mcp(), lambda: "claude-code")
    monkeypatch.setattr(service, "call", lambda who, name, args, run: {"by": who, "waited": go.wait(5)})

    async def both():
        start = asyncio.ensure_future(tools["agent_start"](agent="a", project="p", message="m", key="k"))
        await asyncio.sleep(0.05)
        go.set()  # somebody else's turn, while it still looks
        return await start

    assert asyncio.run(both()) == {"by": "claude-code", "waited": True}


def test_one_caller_can_not_have_every_folder_looked_at_at_once(b, shop, monkeypatch):
    go, here = threading.Event(), threading.Semaphore(0)

    def slow(path):
        here.release()
        go.wait(10)
        raise broker_mod.CoreError("no")

    def ask(n):
        with pytest.raises(HubError):
            by_claude(b, shop, key=f"k{n}")

    monkeypatch.setattr(broker_mod.steps, "place", slow)
    busy = [threading.Thread(target=ask, args=(n,), daemon=True) for n in range(broker_mod.MAX_LOOKS)]
    for t in busy:
        t.start()
    assert all(here.acquire(timeout=5) for _ in busy)
    with pytest.raises(HubError, match="still looking"):
        by_claude(b, shop, key="one more")
    go.set()
    for t in busy:
        t.join(5)
    with pytest.raises(HubError, match="^no$"):
        by_claude(b, shop, key="and now again")


def test_an_agent_that_was_started_does_not_learn_where_another_one_works(b, shop):
    edit("agent_set", "claude", kind="claude", label="Claude Code", enabled=True)
    edit("pair_set", caller="claude-code", target="claude", mode="allow")
    edit("talk_set", sender="codex-1", receiver="claude", mode="ask")
    one = by_claude(b, shop)["run"]
    by_claude(b, shop, target="claude", key="k2")
    peer, = b.talk.peers(b._runs[one])["peers"]
    assert peer["project"] == "shop"


def test_forge_gets_no_folder_the_owner_did_not_choose(b, shop):
    """It works in the real folder, and what the owner approved says that agents get a copy."""
    edit("agent_set", "forge", kind="forge", label="Forge", enabled=True)
    edit("pair_set", caller="claude-code", target="forge", mode="allow")
    with pytest.raises(HubError, match="the owner chose"):
        by_claude(b, shop, target="forge")
    assert b.profiles("claude-code")["folders"].endswith("for codex-1")
    edit("project_set", "store", path=str(shop.resolve()), enabled=True)
    assert by_claude(b, shop, target="forge")["project"] == "store"


def test_turning_it_off_again_ends_what_runs_there(b, shop):
    run = by_claude(b, shop)["run"]
    edit("any_folder", on=False)
    b.tick()
    assert b.status("claude-code", run)["status"] == "stopped"


def test_turning_the_folder_off_ends_what_runs_there(b, shop):
    run = by_claude(b, shop)["run"]
    edit("project_set", "store", path=str(shop.resolve()), enabled=False)
    b.tick()
    assert b.status("claude-code", run)["status"] == "stopped"


@pytest.mark.parametrize("who", ["grok", "tailnet"])
def test_whoever_is_not_on_this_computer_learns_nothing_about_its_folders(b, shop, tmp_path, monkeypatch, who):
    add_client("tailnet", preset="deny")
    add_client("grok", preset="deny", loopback_only=True)  # it may have a key here too, and still comes from the internet
    edit("pair_set", caller=who, target="codex-1", mode="ask")
    monkeypatch.setattr("claude_computer_use.hub.steps.place", lambda path: pytest.fail("looked"))
    said = set()
    for at in (shop, tmp_path / "gone", "nothing"):
        with pytest.raises(HubError) as no:
            start(b, caller=who, target="codex-1", project=str(at))
        said.add(str(no.value))
    assert len(said) == 1 and "folders" not in b.profiles(who)


def test_what_can_not_work_says_what_to_do_about_it(b, tmp_path):
    (tmp_path / "plain").mkdir()
    for at, why in ((tmp_path / "gone", "no folder"), (tmp_path / "plain", "not a Git project"), (project(tmp_path, "new", commit=False), "no commits")):
        with pytest.raises(HubError, match=why) as no:
            by_claude(b, at)
        assert ("first commit" in str(no.value)) is at.exists() and str(at) in str(no.value)


@pytest.mark.parametrize("share", ["//files.example/team/x", *(["\\\\files.example\\team\\x"] if sys.platform == "win32" else [])])
def test_a_share_on_another_computer_is_refused_before_anything_looks_for_it(b, share):
    with pytest.raises(HubError, match="on this computer"):
        by_claude(b, share)


def test_the_same_key_is_the_same_run_however_the_folder_is_written(b, shop):
    (shop / "src").mkdir()
    assert by_claude(b, shop)["run"] == by_claude(b, shop / "src")["run"]


def test_who_may_name_a_folder_is_told_so(b):
    assert "Git project" in b.profiles("claude-code")["folders"]
    edit("any_folder", on=False)
    assert "folders" not in b.profiles("claude-code")
    assert "Full path" in str(inspect.signature(service.agent_start, eval_str=True))


def test_an_agent_that_can_not_start_yet_says_which_step_is_missing(b, shop):
    edit("reduced_protection", on=False)
    with pytest.raises(HubError, match="separate user"):
        by_claude(b, shop)

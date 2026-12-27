"""The agent that starts another one names the folder. The owner allows that once, and sees the folder when they are asked."""

import inspect
import json
import sys

import pytest

from claude_computer_use.hub import service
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


def test_it_is_off_until_the_owner_allows_it_and_says_so_in_words():
    old = policy._merged({})
    assert old["hub"]["any_folder"] is False
    apply(new := policy._merged({}), {"op": "any_folder", "on": True})
    line, = loosenings(old, new)
    assert "any of your Git projects" in line and "copy" in line and "Change hub setting" not in line
    assert loosenings(new, old) == []
    with pytest.raises(ValueError):
        apply(new, {"op": "any_folder", "on": "yes"})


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
    monkeypatch.setattr("claude_computer_use.hub.steps.folder", lambda path: pytest.fail("looked"))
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
        assert "ask the owner" in str(no.value) and str(at) in str(no.value)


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
    with pytest.raises(HubError, match="ccu isolate"):
        by_claude(b, shop)

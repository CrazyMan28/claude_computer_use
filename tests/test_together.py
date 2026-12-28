"""``ccu connect``: everything the owner chose for their agents, in one approval."""

import json

import pytest

from claude_computer_use import cli, config as cfg
from claude_computer_use.hub import connect, hooks, together
from claude_computer_use.security import policy
from fakephone import Phone
from policyhelp import edit
from test_cli_core import answer, core, run  # noqa: F401 - core is a fixture
from test_first_steps import apart, desk, here, missing, project  # noqa: F401 - fixtures

ALL = ("codex", "claude", "cursor")


@pytest.fixture
def pc(core, tmp_path, monkeypatch):  # noqa: F811
    """A computer with Codex, Cursor and Forge, a phone, and settings of the owner's in every file ccu may touch."""
    for k, d in (("CLAUDE_CONFIG_DIR", "claude"), ("CODEX_HOME", "codex")):
        monkeypatch.setenv(k, str(tmp_path / d))
    monkeypatch.setattr(cfg, "cursor_dir", lambda: tmp_path / "cursor")
    monkeypatch.setattr(connect, "_found", (0.0, {}))
    core.files = {connect.file_of("codex"): 'model = "x"\n', connect.file_of("cursor"): '{"mcpServers": {"a": {"url": "b"}}}',
                  **{hooks.file_of(a): '{"hooks": {}}' for a in ("claude-code", "codex")},
                  hooks.file_of("cursor"): '{"version": 1, "hooks": {}}'}
    for f, text in core.files.items():
        f.parent.mkdir(exist_ok=True)
        f.write_text(text)
    core.phone, core.folder = Phone(), project(tmp_path)
    core.phone.pair(core.registry)
    return core


def go(pc, *argv, how=None):
    """Run it, and act as the owner on the phone. Returns the exit code and what they read there."""
    said = []

    def act(c, rid):
        said.append(json.loads(c.raw(rid))["message"])
        (how or pc.phone.approve)(c, rid)
    t = answer(pc, pc.phone, act)
    code = run("connect", *argv)
    t.join()
    assert pc.waiting() == [] and len(said) <= 1
    return code, said[0] if said else ""


def hub():
    return policy.load_policy()["hub"]


def installed(app, hook):
    o = next(o for h in hooks.state(the_core()) if h["app"] == app for o in h["ours"] if o["id"] == hook)
    return o["installed"] and not o["outdated"]


def the_core():
    from claude_computer_use.security.core import get_core
    return get_core()


def test_one_approval_connects_everything_that_was_chosen(pc, capsys):
    code, said = go(pc, *ALL, "--messages", "ask", "--check")
    assert code == 0
    h = hub()
    assert h["enabled"] and {n: a["kind"] for n, a in h["agents"].items()} == {"codex-1": "codex", "claude": "claude"}
    assert h["pairs"] == {"claude-code>codex-1": "ask", "claude-code>claude": "ask"} and h["projects"] == {} and h["any_folder"]
    apps = ("claude-code", "codex", "cursor")
    assert h["talk"] == {f"@{a}>@{b}": "ask" for a in apps for b in apps if a != b or a == "claude-code"}
    assert h["windows"] == {a: {"read": "allow", "change": "ask", "run": "ask"} for a in apps}
    assert connect.connected("codex") and connect.connected("cursor")
    assert all(installed(a, k) for a in apps for k in ("check", "messages"))
    for f in pc.files:
        assert str(f) in said  # the owner read which files would change
    assert "WITHOUT" not in said and len(said) < 6000
    out = capsys.readouterr().out
    assert "/hooks" in out and "new window" in out  # what only the owner can do comes after it


@pytest.mark.parametrize("rule", ["ask", "allow"])
def test_every_choice_at_once_still_fits_in_one_approval(pc, monkeypatch, rule):
    """A real Claude had to ask twice: with Grok, and agents that run as the owner, it was one change too many."""
    monkeypatch.setattr(cli, "open_app", [].append)
    for app in ("claude-code", "codex", "cursor"):
        edit("window_rules", app=app, change="allow", run="allow")
    code, said = go(pc, *ALL, "forge", "grok", "--messages", rule, "--check", "--run-as", "me")
    assert code == 0
    h = hub()
    assert h["reduced_protection"] and h["any_folder"] and h["talk"]["@cursor>@codex"] == rule
    assert h["pairs"]["grok>codex-1"] == h["talk"]["@grok>@cursor"] == "ask"
    assert "Reduced protection" in said  # nothing is left out of what they read


def test_what_was_not_chosen_stays_as_it_is(pc):
    code, said = go(pc, "codex", "--no-windows")
    assert code == 0 and "ursor" not in said and "hook" not in said
    h = hub()
    assert h["talk"] == {} and h["pairs"] == {"claude-code>codex-1": "ask"} and set(h["windows"]["codex"].values()) == {"allow"}
    assert [f.read_text() for f in pc.files][1:] == list(pc.files.values())[1:]


def test_messages_without_asking_say_so_in_every_line_the_owner_signs(pc):
    _, said = go(pc, "codex", "cursor", "--folder", str(pc.folder), "--messages", "allow")
    lines = [x for x in said.splitlines() if " message " in x]
    assert len(lines) == 7 and all(x.endswith("WITHOUT asking you") for x in lines)
    assert set(hub()["talk"].values()) | set(hub()["pairs"].values()) == {"allow"}


def test_a_no_leaves_every_file_and_rule_alone(pc, capsys):
    code, _ = go(pc, *ALL, "--check", how=pc.phone.deny)
    assert code == 1 and "denied" in capsys.readouterr().out
    assert [f.read_text() for f in pc.files] == list(pc.files.values()) and hub()["agents"] == {}


def test_if_one_file_can_not_be_written_none_is_and_no_rule_counts(pc, monkeypatch, capsys):
    real = hooks._write

    def write(app, hook, on):
        if app == "cursor":
            raise together.CoreError("the disk is full")
        real(app, hook, on)
    monkeypatch.setattr(hooks, "_write", write)
    code, _ = go(pc, *ALL, "--check")
    assert code == 1 and [f.read_text() for f in pc.files] == list(pc.files.values())
    assert "the disk is full" in capsys.readouterr().out  # or Claude, who ran it, could only guess
    assert hub()["agents"] == {} and "cursor" not in policy.load_policy()["clients"]


def test_if_the_rules_can_not_be_saved_every_file_is_as_it_was(pc, monkeypatch, capsys):
    def full(pol):
        raise OSError("the disk is full")

    def approve(c, rid):
        monkeypatch.setattr(policy, "save_policy", full)
        pc.phone.approve(c, rid)
    code, _ = go(pc, *ALL, "--check", how=approve)
    assert code == 1 and [f.read_text() for f in pc.files] == list(pc.files.values())


def test_the_same_goes_for_one_app_connected_alone(pc, desk, monkeypatch):  # noqa: F811
    rid = desk.post("/v1/connect", json={"name": "cursor"}).json()["id"]
    monkeypatch.setattr(policy, "save_policy", lambda pol: (_ for _ in ()).throw(OSError("the disk is full")))
    with pytest.raises(together.CoreError):
        pc.phone.approve(pc, rid)
    assert connect.file_of("cursor").read_text() == pc.files[connect.file_of("cursor")]


def test_the_title_counts_every_hook_and_every_rule_that_gets_stricter(pc):
    asked = []
    go(pc, "cursor", "--check", "--no-windows", how=lambda c, rid: (asked.append(json.loads(c.raw(rid))), pc.phone.approve(c, rid)))
    lines, n = asked[0]["message"].splitlines(), asked[0]["limits"]["changes"]
    assert n == 5 and "connect to ccu" in lines[0]
    assert sum(" its hook " in x for x in lines[1:n]) == 2 and sum("asks you before it changes files or runs commands" in x for x in lines[1:n]) == 2
    assert "copy" not in next(x for x in lines[n:] if "its entry" in x)  # there is none of that file


def test_the_owner_reads_that_messages_ask_from_now_on(pc):
    go(pc, "codex", "--folder", str(pc.folder), "--messages", "allow")
    _, said = go(pc, "codex", "cursor", "--folder", str(pc.folder), "--messages", "ask")
    assert "ask you first from now on" in said and "WITHOUT" not in said


def test_a_file_that_was_not_there_is_gone_again_if_another_fails(pc, monkeypatch):
    gone = connect.file_of("cursor")
    gone.unlink()
    monkeypatch.setattr(hooks, "_write", lambda *a: (_ for _ in ()).throw(together.CoreError("no")))
    code, _ = go(pc, "cursor", "--windows")
    assert code == 1 and not gone.exists()


def test_a_file_nobody_can_edit_is_said_before_the_phone_rings(pc):
    hooks.file_of("cursor").write_text("not json")
    with pytest.raises(SystemExit, match="left alone"):
        run("connect", "codex", "cursor")
    assert pc.waiting() == []


def test_again_with_the_same_choice_there_is_nothing_to_approve(pc, capsys):
    argv = (*ALL, "--check")
    go(pc, *argv)
    before = [f.read_bytes() for f in pc.files]
    capsys.readouterr()
    assert run("connect", *argv) == 0 and pc.waiting() == []
    assert "already" in capsys.readouterr().out and [f.read_bytes() for f in pc.files] == before


def test_a_hook_never_goes_in_without_the_phone_even_if_every_rule_is_there(pc):
    go(pc, "cursor", "--windows")
    hooks._write("cursor", "messages", False)
    code, said = go(pc, "cursor", "--windows")
    assert code == 0 and str(hooks.file_of("cursor")) in said and installed("cursor", "messages")


def test_asking_for_less_is_taken_at_its_word(pc):
    go(pc, "codex", "--folder", str(pc.folder), "--messages", "allow")
    assert run("connect", "codex", "--folder", str(pc.folder), "--messages", "ask") == 0  # stricter needs no phone
    assert set(hub()["talk"].values()) | set(hub()["pairs"].values()) == {"ask"}


def test_without_saying_how_an_earlier_choice_is_kept(pc):
    go(pc, "codex", "--messages", "allow", "--no-windows")
    go(pc, "claude", "--no-windows")
    assert hub()["pairs"] == {"claude-code>codex-1": "allow", "claude-code>claude": "ask"}


def test_a_stricter_rule_for_open_windows_is_not_loosened(pc):
    edit("window_rules", app="cursor", run="deny")
    go(pc, "cursor", "--check", "--no-windows")
    assert hub()["windows"]["cursor"] == {"read": "allow", "change": "ask", "run": "deny"}


def test_cursor_alone_starts_nothing_and_the_setup_is_done(pc):
    code, _ = go(pc, "cursor")
    assert code == 0 and not hub()["any_folder"] and missing(pc) == []  # ccu starts no agent, so no account either


def test_nobody_has_to_choose_a_folder(pc):
    code, said = go(pc, "codex")
    assert code == 0 and hub()["any_folder"] and "any of your Git projects" in said and missing(pc) == ["account"]


def test_an_owner_who_names_a_folder_gets_that_one_and_no_other(pc):
    code, said = go(pc, "codex", "--folder", str(pc.folder))
    assert code == 0 and list(hub()["projects"]) == ["my-site"] and not hub()["any_folder"] and "any of your" not in said


def test_a_named_folder_is_the_only_one_also_after_any_was_allowed(pc):
    assert go(pc, "codex")[0] == 0 and hub()["any_folder"]
    code, said = go(pc, "codex", "--folder", str(pc.folder))
    assert code == 0 and not hub()["any_folder"] and "only the folders" in said
    edit("any_folder", on=True)
    code, said = go(pc, "codex", "--folder", str(pc.folder))  # it is on the list already, and nothing gets looser
    assert (code, said) == (0, "") and not hub()["any_folder"]


def test_grok_asks_before_everything_and_picks_no_folder(pc, monkeypatch, capsys):
    """It comes in from the internet, so even an owner who wants no questions gets them for Grok."""
    opened = []
    monkeypatch.setattr(cli, "open_app", opened.append)
    monkeypatch.setattr(cli, "_apart", lambda: True)
    code, said = go(pc, "claude", "codex", "grok", "--messages", "allow")
    assert code == 0 and opened == ["grok"] and "Let Grok bot in" in capsys.readouterr().out
    h = hub()
    assert {k: m for k, m in {**h["pairs"], **h["talk"]}.items() if "grok" in k} == {
        "grok>codex-1": "ask", "grok>claude": "ask", "@grok>@claude-code": "ask", "@grok>@codex": "ask"}
    assert h["pairs"]["claude-code>claude"] == "allow" and not any("Grok" in x and "WITHOUT" in x for x in said.splitlines())


def test_grok_has_to_wait_until_the_owner_chose_how_agents_run(pc, monkeypatch, capsys):
    monkeypatch.setattr(cli, "open_app", lambda page: pytest.fail("opened"))
    code, _ = go(pc, "claude", "grok")
    out = capsys.readouterr().out
    assert code == 0 and all(f"`{x}`" in out for x in ("ccu connect --run-as me", "ccu isolate", "ccu connect grok"))


def test_agents_run_as_the_owner_if_they_choose_that_and_it_is_in_the_same_approval(pc, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(cli, "open_app", opened.append)
    code, said = go(pc, "claude", "codex", "grok", "--messages", "ask", "--run-as", "me")
    assert code == 0 and hub()["reduced_protection"] and opened == ["grok"]  # and Grok needs nothing else
    line = next(x for x in said.splitlines() if x.startswith("Reduced protection"))  # the phone shows this one in red
    assert "run as you" in line and "Grok" in line and "read and change your files" in line
    assert go(pc, "claude", "codex", "grok", "--run-as", "me") == (0, "")  # it is like that already


def test_the_choice_can_be_changed_without_naming_anyone(pc, monkeypatch):
    code, said = go(pc, "--run-as", "me")
    assert code == 0 and said.startswith("Reduced protection") and len(said.splitlines()) == 1 and hub()["reduced_protection"]
    code, said = go(pc, "codex", "--run-as", "separate")  # stricter, and the owner reads it with the rest
    assert code == 0 and not hub()["reduced_protection"] and "don't run as you any more" in said
    edit("reduced_protection", on=True)
    assert go(pc, "--run-as", "separate") == (0, "") and not hub()["reduced_protection"]  # needs no approval
    code, _ = go(pc, "--run-as", "me", how=pc.phone.deny)
    assert code == 1 and not hub()["reduced_protection"]


def test_without_the_choice_nothing_changes_about_it(pc):
    _, said = go(pc, "codex")
    assert "protection" not in said and not hub()["reduced_protection"]
    edit("reduced_protection", on=True)
    _, said = go(pc, "codex", "cursor")
    assert "protection" not in said and hub()["reduced_protection"]


@pytest.mark.parametrize("version", [None, "0.0.1"], ids=["counts", "has to be renewed"])
@pytest.mark.parametrize("names", [(), ("claude", "codex")])
def test_a_separate_user_that_is_there_has_to_go_first(pc, names, version):
    apart(version)
    with pytest.raises(SystemExit, match="ccu isolate --undo"):
        run("connect", *names, "--run-as", "me")
    assert pc.waiting() == [] and not hub()["reduced_protection"]


def test_the_choice_is_one_of_two(pc, desk):  # noqa: F811
    for odd in ("root", "", True, ["me"]):
        assert desk.post("/v1/team", json={"kinds": ["codex"], "run_as": odd}).status_code == 400
    assert pc.waiting() == []


def test_cursor_without_windows_can_use_ccu_and_gets_no_hooks(pc):
    go(pc, "cursor", "--no-windows")
    assert connect.connected("cursor") and hooks.file_of("cursor").read_text() == pc.files[hooks.file_of("cursor")]


def test_an_app_that_is_not_here_is_named(pc, monkeypatch, tmp_path):
    monkeypatch.setattr(cfg, "cursor_dir", lambda: tmp_path / "nowhere")
    with pytest.raises(SystemExit, match="Cursor is not on this computer"):
        run("connect", "cursor")


def test_a_second_choice_replaces_the_one_that_still_waits(pc, desk):  # noqa: F811
    first = desk.post("/v1/team", json={"kinds": ["codex"], "folder": str(pc.folder)}).json()["id"]
    second = desk.post("/v1/team", json={"kinds": ["codex", "cursor"], "folder": str(pc.folder), "windows": True}).json()["id"]
    assert [w["id"] for w in pc.waiting()] == [second] and first != second


def test_the_key_is_nowhere_but_in_the_apps_file(pc, capsys):
    _, said = go(pc, "codex", "cursor", "--folder", str(pc.folder))
    for name in ("codex", "cursor"):
        key = connect._token(name)
        assert key and key not in said + capsys.readouterr().out


def test_forge_is_connected_in_ccus_window_because_its_key_is_shown_there(pc, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(cli, "open_app", opened.append)
    assert run("connect", "forge") == 0
    assert opened == ["forge"] and "Forge" in capsys.readouterr().out and pc.waiting() == []


def test_without_names_it_says_what_is_here(pc, capsys):
    go(pc, "cursor", "--windows")
    capsys.readouterr()
    assert run("connect") == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if x.startswith("Cursor"))
    assert "connected" in line and "messages" in line and any(x.startswith("Codex") and "not connected" in x for x in out.splitlines())


def test_doctor_says_that_cursor_is_not_covered_by_claude_codes_check(pc):
    assert cli._unchecked() == ""
    go(pc, "claude", "--folder", str(pc.folder), "--check")
    assert "`ccu connect cursor --windows --check`" in cli._unchecked()
    go(pc, "cursor", "--check")
    assert cli._unchecked() == ""


@pytest.mark.parametrize("body", [{"kinds": []}, {"kinds": ["gemini"]}, {"kinds": "codex"}, {"kinds": [["codex"]]}, {}, {"kinds": ["cursor"], "rule": "off"},
                                  {"kinds": ["cursor"], "rule": 1}, {"kinds": ["cursor"], "windows": "yes"}, {"kinds": ["cursor"], "check": 1}, {"kinds": ["forge"]}])
def test_what_makes_no_sense_is_refused(pc, desk, body):  # noqa: F811
    assert desk.post("/v1/team", json=body).status_code == 400 and pc.waiting() == []

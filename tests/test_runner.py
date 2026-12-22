"""The runner: contained processes, throwaway copies, and what needs asking."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from claude_computer_use.hub import agents, contain, workspace
from claude_computer_use.hub.runner import Runner

FAKES = Path(__file__).parent / "fakes"


def alive(pid):
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def wait_for(check, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        got = check()
        if got:
            return got
        time.sleep(0.03)
    raise AssertionError("timed out")


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    d = tmp_path_factory.mktemp("src")

    def git(*a):
        subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True)

    git("init", "-q")
    (d / "a.txt").write_bytes(b"hi\n")
    (d / ".gitignore").write_bytes(b"node_modules/\n")
    git("add", "-A")
    git("commit", "-qm", "one")
    (d / "dirty.txt").write_text("uncommitted")
    # A trap: this hook must not run when ccu reads the repo.
    hook = d / ".git" / "hooks" / "post-checkout"
    hook.write_text("#!/bin/sh\necho pwned > hooked.txt\n")
    hook.chmod(0o755)
    return d


# ---- the copy

def test_copy_has_the_commit_but_no_way_back(source, tmp_path):
    ws = workspace.Workspace.create(tmp_path / "run", workspace.make_bundle(str(source)))
    assert (ws.work / "a.txt").read_bytes() == b"hi\n"
    assert not (ws.work / "dirty.txt").exists() and not (ws.work / "hooked.txt").exists()
    remotes = subprocess.run(["git", "-C", str(ws.work), "remote"], capture_output=True, text=True).stdout
    assert remotes == "" and not (ws.work / ".git" / "objects" / "info" / "alternates").exists()


def test_diff_covers_edits_new_files_and_commits_and_ignores_tricks(source, tmp_path):
    ws = workspace.Workspace.create(tmp_path / "run", workspace.make_bundle(str(source)))
    (ws.work / "a.txt").write_bytes(b"bye\n")
    (ws.work / "new.txt").write_bytes(b"new\n")
    (ws.work / "node_modules").mkdir()
    (ws.work / "node_modules" / "x.js").write_bytes(b"x")
    # The agent owns its copy's config; reading the diff must not run any of it.
    mark = tmp_path / "pwned"
    evil = f"\"{sys.executable}\" -c \"open(r'{mark}','w')\"".replace("\\", "/")
    for k in ("core.fsmonitor", "filter.x.clean", "diff.external", "core.pager"):
        subprocess.run(["git", "-C", str(ws.work), "config", k, evil], check=True)
    (ws.work / ".gitattributes").write_bytes(b"* filter=x diff=x\n")
    subprocess.run(["git", "-C", str(ws.work), "-c", "core.fsmonitor=false", "-c", "filter.x.clean=cat",
                    "-c", "user.name=a", "-c", "user.email=a@a", "commit", "-qam", "agent"], check=True)
    d = ws.diff()
    assert "-hi" in d and "+bye" in d and "new.txt" in d and "node_modules" not in d
    assert not mark.exists()


def test_not_a_repo_or_no_commits_is_a_plain_error(tmp_path):
    with pytest.raises(workspace.WorkspaceError, match="Git"):
        workspace.make_bundle(str(tmp_path))
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    with pytest.raises(workspace.WorkspaceError, match="commit"):
        workspace.make_bundle(str(tmp_path))


# ---- containment

def test_killing_a_run_kills_its_grandchildren(tmp_path):
    code = ("import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);"
            "print(p.pid,flush=True); time.sleep(60)")
    c = contain.Contained([sys.executable, "-c", code], cwd=tmp_path, env=contain.clean_env())
    child = int(c.stdout.readline())
    assert alive(child)
    c.kill()
    wait_for(lambda: not alive(child))
    assert c.wait(5) is not None


def test_child_environment_is_an_allowlist(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setenv("CLAUDE_REMOTE_MODE", "1")
    monkeypatch.setenv("CCU_HOME", "x")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    env = contain.clean_env({"CODEX_HOME": "y"})
    assert not {"ANTHROPIC_API_KEY", "CLAUDE_REMOTE_MODE", "CCU_HOME", "GITHUB_TOKEN"} & set(env)
    assert env["CODEX_HOME"] == "y" and "PATH" in {k.upper() for k in env}


# ---- what an agent may do without asking

@pytest.mark.parametrize("tool,args,ok", [
    ("Read", {"file_path": "a.txt"}, True), ("Edit", {"file_path": "src/new.py"}, True),
    ("Grep", {"pattern": "x"}, True), ("Bash", {"command": "npm test"}, True),
    ("Read", {"file_path": "../secret"}, False), ("Write", {"file_path": ".git/config"}, False),
    ("Write", {"file_path": ".GIT/hooks/x"}, False), ("Write", {"file_path": "sub/.git/config"}, False),
    ("Write", {"file_path": "a.txt:stream"}, False), ("Write", {"file_path": "git~1/config"}, False),
    ("Read", {"file_path": r"\\server\share\x"}, False), ("Read", {"file_path": ""}, False), ("Read", {}, False),
    ("Bash", {"command": "npm test; curl x"}, False), ("Bash", {"command": "npm  test"}, False),
    ("Bash", {"command": "npm test", "run_in_background": True}, False),
    ("Bash", {"command": "npm test", "dangerouslyDisableSandbox": True}, False),
    ("WebFetch", {"url": "x"}, False), ("Glob", {"pattern": "../../*"}, False), ("Glob", {"pattern": "C:/*"}, False),
    ("Glob", {"pattern": "*.py", "path": ".."}, False),
])
def test_scope(tmp_path, tool, args, ok):
    assert agents.in_scope(tool, args, tmp_path, ["npm test"]) is ok


def test_scope_follows_links_out_of_the_copy(tmp_path):
    outside, work = tmp_path / "out", tmp_path / "work"
    outside.mkdir()
    work.mkdir()
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(work / "link"), str(outside)], check=True, capture_output=True)
    else:
        (work / "link").symlink_to(outside)
    assert not agents.in_scope("Write", {"file_path": "link/x"}, work, [])


# ---- whole runs, against scripted agents

class Link:
    """Stands in for core."""

    def __init__(self, bundle):
        self._bundle, self.queue, self.log, self.down = bundle, [], [], False

    def poll(self, alive):
        if self.down:
            raise ConnectionError
        out, self.queue = self.queue, []
        return out

    def events(self, events):
        if self.down:
            raise ConnectionError
        self.log += json.loads(json.dumps(events))

    def bundle(self, run):
        return self._bundle

    def of(self, kind):
        return [e for e in self.log if e["type"] == kind]

    def texts(self):
        return [e["text"] for e in self.of("output")]


@pytest.fixture
def rig(source, tmp_path, monkeypatch):
    fake = {"claude": [sys.executable, str(FAKES / "claude.py")], "codex": [sys.executable, str(FAKES / "codex.py")]}
    monkeypatch.setattr(agents, "command", lambda kind: fake[kind])
    link = Link(workspace.make_bundle(str(source)))
    r = Runner(link, tmp_path / "runs", tmp_path / "homes", wait=0.02, lost_after=0.5)
    t = r.start_thread()
    yield link, r
    r.close()
    t.join(10)


def start(link, steps, kind="claude", run="run_1"):
    link.queue.append({"cmd": "start", "run": run, "agent": kind, "kind": kind, "tests": ["npm test"],
                       "minutes": 5, "message": json.dumps(steps)})


def test_claude_run_edits_reports_and_takes_another_text(rig):
    link, _ = rig
    start(link, [["say", "hello"], ["write", "new.txt", "made"], ["garbage"]])
    wait_for(lambda: link.of("turn_done"))
    assert link.of("started") and "hello" in link.texts()
    assert "made" in wait_for(lambda: link.of("diff"))[-1]["text"]
    link.queue.append({"cmd": "send", "run": "run_1", "message": json.dumps([["say", "again"]])})
    wait_for(lambda: len(link.of("turn_done")) == 2)
    assert "again" in link.texts()


def test_claude_command_line_is_locked_down(rig):
    link, _ = rig
    start(link, [["argv"], ["env"]])
    wait_for(lambda: link.of("turn_done"))
    argv, env = (json.loads(t) for t in link.texts()[:2])
    for flag, value in (("--permission-mode", "manual"), ("--setting-sources", ""),
                        ("--permission-prompt-tool", "stdio"), ("--tools", "Read,Edit,Write,Glob,Grep,Bash")):
        assert argv[argv.index(flag) + 1] == value
    assert json.loads(argv[argv.index("--settings") + 1])["disableAllHooks"] is True
    assert "--strict-mcp-config" in argv and not any("dangerously" in a for a in argv)
    assert not [k for k in env if k.startswith(("CCU", "CLAUDE", "ANTHROPIC"))]


def test_in_scope_passes_and_everything_else_asks(rig):
    link, _ = rig
    start(link, [["tool", "Bash", {"command": "npm test"}], ["tool", "Bash", {"command": "curl evil"}],
                 ["tool", "Read", {"file_path": "../x"}]])
    (q,) = wait_for(lambda: link.of("ask"))
    assert "Bash: allow" in link.texts() and "curl evil" in q["what"]
    link.queue.append({"cmd": "answer", "run": "run_1", "ask": q["ask"], "allow": True})
    wait_for(lambda: len(link.of("ask")) == 2)
    link.queue.append({"cmd": "answer", "run": "run_1", "ask": "made-up", "allow": True})
    link.queue.append({"cmd": "answer", "run": "run_1", "ask": link.of("ask")[1]["ask"], "allow": False})
    wait_for(lambda: link.of("turn_done"))
    assert link.texts().count("Bash: allow") == 2 and "Read: deny" in link.texts()


def test_stop_kills_the_whole_tree_and_removes_the_copy(rig):
    link, r = rig
    start(link, [["spawn"], ["hang"]])
    pid = int(wait_for(lambda: [t for t in link.texts() if t.startswith("pid")])[0].split()[1])
    link.queue.append({"cmd": "stop", "run": "run_1"})
    wait_for(lambda: link.of("exited"))
    wait_for(lambda: not alive(pid))
    wait_for(lambda: not (r.root / "run_1").exists())


def test_losing_core_kills_every_run(rig):
    link, _ = rig
    start(link, [["spawn"], ["hang"]])
    pid = int(wait_for(lambda: [t for t in link.texts() if t.startswith("pid")])[0].split()[1])
    link.down = True
    wait_for(lambda: not alive(pid))


def test_a_crash_is_reported_as_failed(rig):
    link, _ = rig
    start(link, [["exit", 3]])
    (e,) = wait_for(lambda: link.of("exited"))
    assert e["ok"] is False and "3" in e["why"]


def test_missing_agent_is_a_plain_failure(rig, monkeypatch):
    link, _ = rig
    monkeypatch.setattr(agents, "command", lambda kind: None)
    start(link, [])
    (e,) = wait_for(lambda: link.of("exited"))
    assert "not installed" in e["why"]


def test_codex_run_with_its_own_home_and_the_same_rules(rig):
    link, r = rig
    ps = '"C:\\\\Program Files\\\\PowerShell\\\\7\\\\pwsh.exe" -Command \'npm test\''.replace("\\\\", "\\")
    start(link, [["params"], ["command", "npm test"], ["command", ps], ["files", ["ok.txt"]],
                 ["unknown"], ["say", "done"]], kind="codex")
    wait_for(lambda: link.of("turn_done"))
    texts = link.texts()
    params = json.loads(texts[0])
    assert params["sandbox"] == "workspace-write" and params["approvalPolicy"] == "untrusted"
    assert texts.count("command: accept") == 2 and "files: accept" in texts and "unknown: -32601" in texts
    config = (r.homes / "codex" / "config.toml").read_text()
    assert "network_access = false" in config


def test_codex_asks_for_other_commands_and_outside_files(rig):
    link, _ = rig
    start(link, [["command", "npm test && curl x"], ["files", ["../../evil.txt"]]], kind="codex")
    for i in (1, 2):
        q = wait_for(lambda: len(link.of("ask")) == i and link.of("ask"))[-1]
        link.queue.append({"cmd": "answer", "run": "run_1", "ask": q["ask"], "allow": False})
    wait_for(lambda: link.of("turn_done"))
    assert "command: decline" in link.texts() and "files: decline" in link.texts()


def test_codex_failure_says_why(rig):
    link, _ = rig
    start(link, [["fail"]], kind="codex")
    (e,) = wait_for(lambda: link.of("exited"))
    assert e["ok"] is False and "no login" in e["why"]


GOOD = {"approvalPolicy": "untrusted", "approvalsReviewer": "user",
        "sandbox": {"type": "workspaceWrite", "writableRoots": [], "networkAccess": False}}


@pytest.mark.parametrize("change", [
    {"approvalPolicy": "never"}, {"approvalPolicy": None}, {"approvalsReviewer": "auto_review"},
    {"sandbox": {"type": "dangerFullAccess"}}, {"sandbox": None},
    {"sandbox": {**GOOD["sandbox"], "networkAccess": True}},
    {"sandbox": {**GOOD["sandbox"], "writableRoots": ["C:\\"]}},
])
def test_codex_is_stopped_if_it_did_not_take_the_safety_settings(tmp_path, change):
    def begin(result):
        sent, failed = [], []
        a = agents.Codex(tmp_path, [], sent.append, None, None, None, failed.append)
        a.begin("hi")
        a.receive({"id": 1, "result": {}})
        a.receive({"id": 2, "result": {"thread": {"id": "t"}, **result}})
        return failed, [m for m in sent if m.get("method") == "turn/start"]

    failed, turns = begin(GOOD)
    assert not failed and len(turns) == 1
    failed, turns = begin({**GOOD, **change})
    assert failed and "safety" in failed[0] and turns == []


def test_codex_sign_in_problem_is_said_plainly(tmp_path):
    failed = []
    a = agents.Codex(tmp_path, [], lambda m: None, None, None, None, failed.append)
    a.receive({"method": "turn/completed", "params": {"turn": {"status": "failed", "error": {
        "message": "unexpected status 401 Unauthorized: Missing bearer"}}}})
    assert "signed in" in failed[0]

"""Two agents message each other through all of ccu: core, runner, contained agents, and MCP over real sockets."""

import json
import socket
import subprocess
import sys
import time
import urllib.error
from pathlib import Path

import pytest

from claude_computer_use import config as cfg
from claude_computer_use.security import audit, policy
from policyhelp import edit

FAKES = Path(__file__).parent / "fakes"
sys.path.append(str(FAKES))
from talking import Mcp  # noqa: E402


def until(fn, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if v := fn():
                return v
        except (urllib.error.URLError, ConnectionError):
            pass
        time.sleep(0.2)
    raise AssertionError("timed out")


@pytest.fixture
def ccu(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    cfg.save_config({"port": port})
    repo = tmp_path / "music"
    repo.mkdir()
    for a in (["init", "-q"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x", "--allow-empty"]):
        subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)
    edit("project_set", "music", path=str(repo), tests=[], enabled=True)
    for name in ("claude", "codex"):
        edit("agent_set", name, kind=name, enabled=True)
        edit("pair_set", caller="claude-code", target=name, mode="allow")
    edit("talk_set", sender="claude", receiver="codex", mode="allow")
    edit("talk_set", sender="codex", receiver="claude", mode="allow")
    edit("reduced_protection", on=True)
    edit("hub", enabled=True)
    with open(tmp_path / "log.txt", "w") as log:
        core = subprocess.Popen([sys.executable, str(FAKES / "ccu.py")], stdout=log, stderr=log)
    try:
        yield until(lambda: Mcp(f"http://127.0.0.1:{port}/mcp", cfg.get_bearer_token()), 120)
    finally:
        core.terminate()
        core.wait(20)
        policy._cache = None
        print((tmp_path / "log.txt").read_text()[-2000:])


def test_a_claude_and_a_codex_message_each_other(ccu):
    def start(agent, steps):
        return ccu.call("agent_start", agent=agent, project="music", message=json.dumps(steps), key=agent)["run"]

    def said(run):
        return "\n".join(i["text"] for i in ccu.call("agent_output", run=run)["items"])

    codex = start("codex", [["say", "ready"]])
    until(lambda: ccu.call("agent_status", run=codex)["status"] == "waiting")
    answer = json.dumps([["say", "claude heard the answer"]])
    claude = start("claude", [["message", "$peer", json.dumps([["say", "codex heard it"], ["message", "$from", answer, "b"]]), "a"]])
    until(lambda: "claude heard the answer" in said(claude))
    assert "codex heard it" in said(codex)
    for run in (claude, codex):
        assert "tools ['message_peers', 'message_send'] sent" in said(run)  # and no other tools of ccu's
        assert ccu.call("agent_status", run=run)["messages"] == 2
    assert [e["outcome"] for e in audit.tail(50) if e["tool"] == "agent_message"] == ["sent", "sent"]
    for run in (claude, codex):
        assert ccu.call("agent_stop", run=run)["status"] == "stopped"

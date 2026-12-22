"""The small program Claude Code and Codex run at set moments: ``ccu-hook <app> <event>``.

It passes the event on to ccu on this computer and prints the answer the way the
app wants it. It holds no rules of its own, except when ccu doesn't answer: then
only what the owner always allows goes on.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from typing import Callable

from claude_computer_use import config

DOWN_FOR = 300  # seconds the waiting hook keeps trying while ccu is away


def _post(path: str, body: dict, timeout: float) -> dict:
    cfg = config.load_config()
    req = urllib.request.Request(
        f"http://127.0.0.1:{int(cfg['port'])}{path}", data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {config.role_token('hook')}", "Content-Type": "application/json"})
    # No proxy from the environment: this must stay on this computer.
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as r:
        return json.loads(r.read())


def _without_ccu(app: str, tool: str) -> tuple[str, str]:
    try:
        from claude_computer_use.hub.windows import decide
        from claude_computer_use.security import policy

        rule, why = decide(policy.load_policy(), app, tool)
        return rule, why or "ccu isn't running, so your owner's phone can't be asked"
    except Exception:  # noqa: BLE001 - not knowing the rules is a no
        return "deny", "ccu isn't running and its rules can't be read"


def _own(event: str, **fields) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}})


def _check(app: str, data: dict, who: dict, post: Callable) -> tuple[int, str, str]:
    tool = str(data.get("tool_name", ""))
    try:
        got = post("/hook/v1/check", {**who, "tool": tool, "input": data.get("tool_input")}, 80)
        decision, why = got.get("decision", "allow" if got == {} else "deny"), got.get("reason", "ccu said no")
    except Exception:  # noqa: BLE001 - whatever went wrong, ccu didn't say yes
        got, (decision, why) = {}, _without_ccu(app, tool)
    if decision == "allow" and not got:  # nothing to add: the app's own rules go on as usual
        return 0, "", ""
    return 0, _own("PreToolUse", permissionDecision="allow" if decision == "allow" else "deny", permissionDecisionReason=why), ""


def _wait(who: dict, post: Callable) -> tuple[int, str, str]:
    n, last = None, time.monotonic()
    while time.monotonic() - last < DOWN_FOR:
        try:
            got = post("/hook/v1/wait", {**who, "n": n}, 60)
        except Exception:  # noqa: BLE001 - ccu may be restarting
            if not config.pid_file().exists():  # stopped on purpose. An update can't replace files that are in use
                break
            n = None
            time.sleep(5)
            continue
        if got.get("context"):
            return 2, "", got["context"]  # this exit code and stderr are what wakes the window
        if got.get("done") or "n" not in got:
            break
        n, last = got["n"], time.monotonic()
    return 0, "", ""


def run(app: str, event: str, data: dict, post: Callable[[str, dict, float], dict] = _post) -> tuple[int, str, str]:
    """(exit code, stdout, stderr)"""
    who = {"app": app, "session": str(data.get("session_id", "")), "cwd": str(data.get("cwd", ""))}
    if event == "PreToolUse":
        return _check(app, data, who, post)
    if event == "wait":
        return _wait(who, post)
    try:
        # Whether the owner typed, but never what: that is none of ccu's business.
        typed = "<agent-message id=" not in str(data.get("prompt", ""))
        text = post("/hook/v1/event", {**who, "event": event, "typed": typed}, 10).get("context")
    except Exception:  # noqa: BLE001 - messages can wait, the window can't
        return 0, "", ""
    if not text:
        return 0, "", ""
    return 0, json.dumps({"decision": "block", "reason": text}) if event == "Stop" else _own(event, additionalContext=text), ""


def main() -> None:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except ValueError:
        data = {}
    app, event = (sys.argv[1:3] + ["", ""])[:2]
    code, text, err = run(app, event, data if isinstance(data, dict) else {})
    sys.stdout.write(text)
    sys.stderr.buffer.write(err.encode("utf-8"))
    sys.exit(code)


if __name__ == "__main__":
    main()

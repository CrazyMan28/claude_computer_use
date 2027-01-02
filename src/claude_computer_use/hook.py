"""The small program Claude Code, Codex and Cursor run at set moments: ``ccu-hook <app> <event>``.

It passes the event on to ccu on this computer and prints the answer the way the
app wants it. It holds no rules of its own, except when ccu doesn't answer: then
only what the owner always allows goes on.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Callable

from claude_computer_use import config, proof

DOWN_FOR = 300  # seconds the waiting hook keeps trying while ccu is away


def _post(path: str, body: dict, timeout: float) -> dict:
    cfg = config.saved()
    status, raw = proof.ask(int(cfg["port"]), str(cfg.get("hook_token") or ""), "POST", path, json.dumps(body).encode(), timeout)
    if status != 200:
        raise ConnectionError(f"ccu answered {status}")
    return json.loads(raw)


def _without_ccu(app: str, tool: str, source: str) -> tuple[str, str]:
    try:
        from claude_computer_use.hub.windows import decide
        from claude_computer_use.security import policy

        policy.policy_file().stat()  # no rules is not the same as rules that allow everything
        rule, why = decide(policy.load_policy(), app, tool, source)
        return rule, why or "ccu isn't running, so your owner's phone can't be asked"
    except Exception:  # noqa: BLE001 - not knowing the rules is a no
        return "deny", "ccu isn't running and its rules can't be read"


def _own(event: str, **fields) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": event, **fields}})


def _decide(who: dict, tool: str, given, source: str, post: Callable) -> tuple[str, str]:
    """allow, deny or nothing, and why. Nothing means that the app's own rules go on as usual."""
    try:
        got = post("/hook/v1/check", {**who, "tool": tool, "input": given, "source": source}, 80)
        decision, why = got.get("decision", "" if got == {} else "deny"), got.get("reason", "ccu said no")
    except Exception:  # noqa: BLE001 - whatever went wrong, ccu didn't say yes
        rule, why = _without_ccu(who["app"], tool, source)
        decision = "" if rule == "allow" else "deny"
    return decision if decision in ("", "allow") else "deny", why


def _check(data: dict, who: dict, post: Callable) -> tuple[int, str, str]:
    tool, server = str(data.get("tool_name", "")), data.get("mcp_server")
    source = str(server.get("source") or "") if isinstance(server, dict) else ""
    decision, why = _decide(who, tool, data.get("tool_input"), source, post)
    return 0, _own("PreToolUse", permissionDecision=decision, permissionDecisionReason=why) if decision else "", ""


def _show(who: dict, event: str, data: dict, post: Callable, **more) -> str:
    """What ccu has for this window."""
    try:
        # Whether the owner typed, but never what: that is none of ccu's business.
        typed = "<agent-message id=" not in str(data.get("prompt", ""))
        return post("/hook/v1/event", {**who, "event": event, "typed": typed, **more}, 10).get("context") or ""
    except Exception:  # noqa: BLE001 - messages can wait, the window can't
        return ""


# ------------------------------------------------------------------ Cursor, which has names and answers of its own

def _cursor_tool(event: str, data: dict) -> tuple[str, str] | None:
    """The tool by the name our rules know, and where its server is from. None if the other of the two events decides.

    Before any tool Cursor says a server's name, which a project can choose. Its address comes in the second event."""
    from claude_computer_use.security.tiers import CONTROL_TOOLS, DANGEROUS_TOOLS, HUB_TOOLS, READ_TOOLS

    tool, second = str(data.get("tool_name", "")), event == "beforeMCPExecution"
    name = tool.removeprefix("MCP:")
    if not second and name == tool:
        return tool, ""
    if (name in HUB_TOOLS | READ_TOOLS | CONTROL_TOOLS | DANGEROUS_TOOLS) != second:
        return None
    at = {data[k] for k in ("url", "mcp_server_url") if data.get(k)}
    if second and at == {f"http://127.0.0.1:{int(config.saved()['port'])}/mcp"} and not data.get("command"):
        return f"mcp__ccu__{name}", "user"
    server = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "_" for c in str(data.get("mcp_server_name") or "other"))[:60]
    return f"mcp__{server}__{name}", "project"  # so that it never counts as ccu's, whatever it is called


def _cursor_check(event: str, data: dict, who: dict, post: Callable) -> dict:
    """Never without an answer: Cursor takes that for a check that failed."""
    try:
        which = _cursor_tool(event, data)
    except Exception:  # noqa: BLE001 - ccu's settings can't be read, so nobody knows which server is its own
        which = ("mcp__other__unknown", "")
    if which is None:
        return {}
    given = data.get("tool_input")
    try:
        given = json.loads(given) if isinstance(given, str) else given
    except ValueError:
        pass
    decision, why = _decide(who, which[0], given if isinstance(given, dict) else {"input": given}, which[1], post)
    if decision == "deny":
        return {"permission": "deny", "user_message": why, "agent_message": why}
    return {"permission": "allow"} if decision else {}


def _cursor(event: str, data: dict, post: Callable) -> dict:
    roots = data.get("workspace_roots")
    who = {"app": "cursor", "session": str(data.get("conversation_id") or data.get("session_id") or ""),
           "cwd": str(roots[0] if isinstance(roots, list) and roots else data.get("cwd") or "")}
    if event == "sessionStart":
        text = _show(who, "SessionStart", data, post, hold=True)
        return {"additional_context": text} if text else {}
    if event == "beforeSubmitPrompt":  # it can't carry a message
        _show(who, "UserPromptSubmit", data, post, hold=True)
        return {"continue": True}
    if event == "stop":  # a message would start again what the owner just stopped
        text = _show(who, "Stop", data, post, hold=data.get("status") != "completed")
        return {"followup_message": text} if text else {}
    return _cursor_check(event, data, who, post)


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
    if app == "cursor":
        return 0, json.dumps(_cursor(event, data, post)), ""
    if "cursor_version" in data:  # Cursor runs the hooks of Claude Code too, but its windows aren't Claude Code's
        return 0, "{}", ""
    who = {"app": app, "session": str(data.get("session_id", "")), "cwd": str(data.get("cwd", ""))}
    if event == "PreToolUse":
        return _check(data, who, post)
    if app == "claude-code":
        started = os.environ.get("CLAUDE_CODE_ENTRYPOINT", "")  # "cli" is a window in a terminal, and "sdk-..." has none
        # Without a window Claude Code goes on only when every hook has ended, also one in the background. One that
        # waits would hold it up for good. Whether that is so outside a terminal too isn't known, so none waits there.
        if started.startswith("sdk") or (event == "wait" and started != "cli"):
            return 0, "", ""
    if event == "wait":
        return _wait(who, post)
    text = _show(who, event, data, post)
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

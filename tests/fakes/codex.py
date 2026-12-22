"""Speaks the Codex app-server protocol (0.167), newline-delimited JSON-RPC."""
import json
import os
import sys
import tomllib

import talking


def out(o):
    print(json.dumps(o), flush=True)


def ask(method, params):
    out({"id": 900, "method": method, "params": {"threadId": "th", "turnId": "tu", "itemId": "i1",
                                                "startedAtMs": 1, **params}})
    while True:
        m = json.loads(sys.stdin.readline())
        if m.get("id") == 900:
            return m


def say(text):
    out({"method": "item/completed", "params": {"threadId": "th", "turnId": "tu", "item": {
        "type": "agentMessage", "id": "m", "text": text}}})


for line in sys.stdin:
    m = json.loads(line)
    if m.get("method") == "initialize":
        out({"id": m["id"], "result": {"userAgent": "fake"}})
    elif m.get("method") == "thread/start":
        started = m["params"]
        out({"id": m["id"], "result": {
            "thread": {"id": "th"}, "approvalPolicy": started["approvalPolicy"], "approvalsReviewer": "user",
            "sandbox": {"type": "workspaceWrite", "writableRoots": [], "networkAccess": False}}})
    elif m.get("method") == "turn/start":
        out({"id": m["id"], "result": {"turn": {"id": "tu", "status": "inProgress", "items": []}}})
        ok = "completed"
        for step in talking.steps(m["params"]["input"][0]["text"]):
            if step[0] == "say":
                say(step[1])
            elif step[0] == "message":
                given = tomllib.loads("\n".join(sys.argv[i + 1] for i, a in enumerate(sys.argv) if a == "-c"))["mcp_servers"]["ccu"]
                say(talking.message(talking.Mcp(given["url"], os.environ[given["bearer_token_env_var"]]), *step[1:]))
            elif step[0] == "params":
                say(json.dumps(started))
            elif step[0] == "command":
                say("command: " + ask("item/commandExecution/requestApproval",
                                      {"command": step[1], "cwd": started["cwd"], **(step[2] if len(step) > 2 else {})}
                                      )["result"]["decision"])
            elif step[0] == "files":
                out({"method": "item/started", "params": {"threadId": "th", "turnId": "tu", "item": {
                    "type": "fileChange", "id": "i1", "status": "inProgress",
                    "changes": [{"path": p, "kind": {"type": "add"}, "diff": "x"} for p in step[1]]}}})
                say("files: " + ask("item/fileChange/requestApproval", {})["result"]["decision"])
            elif step[0] == "unknown":
                say("unknown: " + json.dumps(ask("item/brandNew/request", {}).get("error", {}).get("code")))
            elif step[0] == "fail":
                ok = "failed"
        out({"method": "turn/completed", "params": {"threadId": "th", "turn": {
            "id": "tu", "status": ok, "items": [], "error": {"message": "no login"} if ok == "failed" else None}}})

"""Speaks Claude Code's stream-json protocol the way 2.1.354 really does.

The user's text is a JSON list of steps: ["say", text], ["tool", name, input],
["spawn"], ["env"], ["hang"], ["garbage"], ["exit", code], ["message", to, text, key].
"""
import json
import os
import subprocess
import sys
import time

import talking


def out(o):
    print(json.dumps(o), flush=True)


def say(text):
    out({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": text}]}})


out({"type": "system", "subtype": "init", "tools": ["Bash"], "permissionMode": "default"})
n = 0
for line in sys.stdin:
    msg = json.loads(line)
    if msg["type"] != "user":
        continue
    for step in talking.steps(msg["message"]["content"]):
        if step[0] == "say":
            say(step[1])
        elif step[0] == "argv":
            say(json.dumps(sys.argv[1:]))
        elif step[0] == "env":
            say(json.dumps(sorted(os.environ)))
        elif step[0] == "message":
            ccu = json.loads(sys.argv[sys.argv.index("--mcp-config") + 1])["mcpServers"]["ccu"]
            key = os.path.expandvars(ccu["headers"]["Authorization"]).removeprefix("Bearer ")
            say(talking.message(talking.Mcp(ccu["url"], key), *step[1:]))
        elif step[0] == "write":
            with open(step[1], "w") as f:
                f.write(step[2])
        elif step[0] == "spawn":
            p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            say(f"pid {p.pid}")
        elif step[0] == "hang":
            time.sleep(60)
        elif step[0] == "garbage":
            print("not json {", flush=True)
            out({"type": "brand_new_event", "x": 1})
        elif step[0] == "exit":
            sys.exit(step[1])
        elif step[0] == "tool":
            n += 1
            out({"type": "assistant", "message": {"role": "assistant", "content": [
                {"type": "tool_use", "id": f"t{n}", "name": step[1], "input": step[2]}]}})
            out({"type": "control_request", "request_id": f"c{n}", "request": {
                "subtype": "can_use_tool", "tool_name": step[1], "input": step[2]}})
            reply = json.loads(sys.stdin.readline())["response"]
            assert reply["request_id"] == f"c{n}"
            say(f"{step[1]}: {reply['response']['behavior']}")
    out({"type": "result", "subtype": "success", "is_error": False, "result": "turn over"})

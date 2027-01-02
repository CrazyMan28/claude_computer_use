"""Speaks the app-server protocol of the Codex in the ChatGPT app (0.180): hooks/list, config/batchWrite and
mcpServerStatus/list, as far as ccu uses them.

It keeps what Codex keeps under hooks.state in its own trust.json, and never touches config.toml. What it should do
wrong comes from fake.json in CODEX_HOME: "modes", "extra" hooks that come from somewhere else, and "off": the
events whose hooks it has switched off.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

home = Path(os.environ["CODEX_HOME"])
opts = json.loads((home / "fake.json").read_text()) if (home / "fake.json").exists() else {}
modes = set(opts.get("modes", []))
trust_file = home / "trust.json"
with open(home / "pids.txt", "a") as f:
    f.write(f"{os.getpid()}\n")
assert sys.argv[1:] == ["app-server"], sys.argv


def out(o):
    print(json.dumps(o), flush=True)


def trusted():
    return json.loads(trust_file.read_text()) if trust_file.exists() else {}


def listed():
    path, hooks = home / "hooks.json", []
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    if "touch" in modes and not (home / "touched").exists():  # another program changes ccu's entry just now
        data["hooks"]["Stop"][-1]["hooks"][0]["statusMessage"] = "changed"
        path.write_text(json.dumps(data))
        (home / "touched").write_text("")
    for event, groups in data.get("hooks", {}).items():
        for g, group in enumerate(groups):
            for n, h in enumerate(group.get("hooks", [])):
                what = h.get("command") if "loose-hash" in modes else h  # a Codex whose hash leaves things out
                hooks.append({"key": f"{path}:{event}:{g}:{n}", "command": h.get("command"),
                              "eventName": event[0].lower() + event[1:], "sourcePath": str(path),
                              "enabled": event not in opts.get("off", []),
                              "currentHash": "sha256:" + hashlib.sha256(json.dumps(what, sort_keys=True).encode()).hexdigest()})
    hooks += [dict(h) for h in opts.get("extra", [])]
    state = trusted()
    for h in hooks:
        if "trustStatus" not in h:
            t = state.get(h["key"])
            h["trustStatus"] = "untrusted" if t is None else "trusted" if t == h["currentHash"] else "modified"
    return hooks


experimental = False
for line in sys.stdin:
    m = json.loads(line)
    method, p, rid = m.get("method"), m.get("params") or {}, m.get("id")
    if method == "initialize":
        experimental = (p.get("capabilities") or {}).get("experimentalApi") is True
        out({"id": rid, "result": {"userAgent": "fake/0.180.0-alpha"}})
    elif method == "initialized":
        pass
    elif method == "hooks/list":
        if "old" in modes:
            out({"id": rid, "error": {"code": -32600, "message": "Invalid request: unknown variant `hooks/list`"}})
        elif "hang" in modes or ("hang-later" in modes and (home / "writes.json").exists()):
            time.sleep(120)
        elif "refuse-later" in modes and (home / "writes.json").exists():
            out({"id": rid, "error": {"code": -32603, "message": "busy"}})
        elif not experimental:
            out({"id": rid, "error": {"code": -32600, "message": "hooks/list requires experimentalApi"}})
        else:
            out({"method": "some/notification", "params": {}})  # which ccu has to pass over
            out({"id": rid, "result": {"data": [{"cwd": c, "hooks": listed(), "warnings": [], "errors": []}
                                                 for c in p["cwds"]]}})
    elif method == "config/batchWrite":
        with open(home / "writes.json", "a") as f:
            f.write(json.dumps(p) + "\n")
        edits = p.get("edits") or []
        ok = (p.get("reloadUserConfig") is True and len(edits) == 1 and edits[0].get("keyPath") == "hooks.state"
              and edits[0].get("mergeStrategy") == "upsert")
        if "refuse" in modes or not ok:
            out({"id": rid, "error": {"code": -32603, "message": "config is locked"}})
            continue
        if "ignore" not in modes:
            state = trusted()
            state.update({k: v["trusted_hash"] for k, v in edits[0]["value"].items()})
            trust_file.write_text(json.dumps(state))
        if "die-on-write" in modes:  # saved, and gone before it said so
            os._exit(1)
        out({"id": rid, "result": {"status": "ok", "version": "1", "filePath": str(home / "config.toml")}})
    elif method == "mcpServerStatus/list":
        if "no-mcp" in modes:
            out({"id": rid, "error": {"code": -32601, "message": "method not found"}})
        else:
            out({"id": rid, "result": {"data": [{"name": "ccu", "tools": {"message_send": {}, "message_peers": {}},
                                                 "authStatus": "bearerToken"}], "nextCursor": None}})
    elif rid is not None:
        out({"id": rid, "error": {"code": -32601, "message": "method not found"}})

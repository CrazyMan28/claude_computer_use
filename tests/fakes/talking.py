"""How the stand-in agents message each other: over real MCP, as the real ones do."""
import json
import re
import urllib.request

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class Mcp:
    def __init__(self, url, token):
        self.url, self.head, self.n = url, {"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                            "Accept": "application/json, text/event-stream"}, 0
        self.rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
        self.rpc("notifications/initialized", None)

    def rpc(self, method, params):
        self.n += 1
        body = {"jsonrpc": "2.0", "method": method, **({} if params is None else {"id": self.n, "params": params})}
        with _open(urllib.request.Request(self.url, json.dumps(body).encode(), self.head), timeout=20) as r:
            text = r.read().decode()
            if sid := r.headers.get("mcp-session-id"):
                self.head["mcp-session-id"] = sid
        found = re.search(r"^(?:data: )?(\{.*)$", text, re.M)
        return json.loads(found[1]).get("result") if found else None

    def tools(self):
        return sorted(t["name"] for t in self.rpc("tools/list", {})["tools"])

    def call(self, name, **args):
        r = self.rpc("tools/call", {"name": name, "arguments": args})
        text = r["content"][0]["text"]
        return text if r.get("isError") else json.loads(text)


def steps(text):
    """The steps in a text. In a message from another agent, $from is who can be answered."""
    m = re.fullmatch(r'<agent-message id="(\w+)" from="[^"]+"(?: \w+="([^"]+)")?>\n(.*)\n</agent-message id="\1">\n.*', text, re.S)
    return json.loads(m[3].replace("$from", m[2] or "nobody")) if m else json.loads(text)


def message(mcp, to, text, key):
    """What a ["message", to, text, key] step says. $peer is the first one that may be messaged."""
    if to == "$peer":
        to = mcp.call("message_peers")["peers"][0]["to"]
    return f"tools {mcp.tools()} sent {mcp.call('message_send', to=to, message=text, key=key)}"

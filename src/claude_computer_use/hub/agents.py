"""How to talk to Claude Code and Codex, and what they may do without asking.

Without asking: read and edit files inside the run's own copy, and run the
project's named test commands, letter for letter. Everything else is a question
for the owner. An agent that may message others gets a key that does nothing
else: it reaches the agent in KEY, never on a command line, and dies with the run.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Callable, Optional

from claude_computer_use import __version__
from claude_computer_use.hub import isolation

CLAUDE_TOOLS = "Read,Edit,Write,Glob,Grep,Bash"
_FILE_TOOLS = {"Read", "Edit", "Write"}
KEY = "CCU_RUN_TOKEN"
MESSAGES = ("message_peers", "message_send")


def command(kind: str) -> Optional[list[str]]:
    """The real program, by full path. Never a wrapper found on PATH: this
    computer's ``claude`` wrapper can send work to another machine."""
    home = Path.home()
    exe = ".exe" if sys.platform == "win32" else ""
    if isolation.in_copy():  # only the copy an administrator made
        p = isolation.ROOT / "agents" / kind / f"{kind}{exe}"
        return [str(p)] if kind in ("claude", "codex") and p.is_file() else None
    if kind == "claude":
        winget = Path(os.environ.get("LOCALAPPDATA") or home) / "Microsoft" / "WinGet"
        found = [home / ".local" / "bin" / f"claude{exe}", Path("/usr/local/bin/claude"), Path("/usr/bin/claude"),
                 winget / "Links" / "claude.exe", *winget.glob("Packages/Anthropic.ClaudeCode_*/claude.exe")]
        extra: list[str] = []
    elif kind == "codex":
        found = codex_installs()
        w = shutil.which(f"codex{exe}")
        found += [Path(w)] if w and os.path.isabs(w) else []
        extra = []
    else:
        return None
    return next(([str(p), *extra] for p in found if p.is_file()), None)


def codex_installs(exe: str = ".exe" if sys.platform == "win32" else "") -> list[Path]:
    """Where OpenAI's installer puts Codex, the newest first. Nothing that is found on PATH."""
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "OpenAI" / "Codex" / "bin"
    return sorted(base.glob(f"*/codex{exe}"), key=lambda p: p.stat().st_mtime, reverse=True)


# ------------------------------------------------------------------ scope

def _inside(raw, work: Path, write: bool) -> bool:
    if not isinstance(raw, str) or not raw or "\0" in raw or re.search(r"~\d|^~", raw):
        return False
    if raw.startswith(("\\\\", "//")) or ":" in re.sub(r"^[A-Za-z]:(?=[\\/])", "", raw):
        return False  # network shares, drive-relative paths and alternate data streams
    try:
        root, p = work.resolve(), (work / raw).resolve()
        rel = p.relative_to(root)
    except (ValueError, OSError):
        return False
    return not (write and any(part.lower().rstrip(". ") == ".git" for part in rel.parts))


def _pattern_ok(raw) -> bool:
    return (isinstance(raw, str) and ".." not in raw and "~" not in raw
            and not re.match(r"[\\/]|[A-Za-z]:", raw))


def in_scope(tool: str, args: dict, work: Path, tests: list[str]) -> bool:
    if tool in _FILE_TOOLS:
        return _inside(args.get("file_path"), work, write=tool != "Read")
    if tool in ("Glob", "Grep"):
        pattern = args.get("pattern") if tool == "Glob" else args.get("glob", "")
        return _pattern_ok(pattern) and _inside(args.get("path") or ".", work, write=False)
    if tool == "Bash":
        return args.get("command") in tests and set(args) <= {"command", "description", "timeout"}
    return False


_SHELL = re.compile(
    r"\"?(?:[A-Za-z]:\\(?:Windows|Program Files)\\[^\"'\n]*\\(?:pwsh|powershell)\.exe\"? (?:-NoProfile )?-Command"
    r"|/(?:usr/)?bin/(?:ba|z)?sh -l?c) (.+)", re.I)


def plain_command(raw: str) -> str:
    """Take off the shell that Codex wraps around a command."""
    m = _SHELL.fullmatch(raw or "")
    if not m or ".." in raw[:m.start(1)]:
        return raw or ""
    inner = m[1]
    if len(inner) > 1 and inner[0] == inner[-1] and inner[0] in "'\"" and inner[0] not in inner[1:-1]:
        return inner[1:-1]
    return inner


def _short(value, limit: int = 300) -> str:
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return s if len(s) <= limit else s[:limit] + "…"


# ------------------------------------------------------------------ adapters

class Adapter:
    """Turns one agent's protocol into: say, ask, turn_done, fail."""

    def __init__(self, work: Path, tests: list[str], write: Callable[[dict], None],
                 say: Callable[[str, str], None], ask: Callable[[str, Callable[[bool], None]], None],
                 turn_done: Callable[[], None], fail: Callable[[str], None], talks: bool = False) -> None:
        self.work, self.tests, self.write, self.talks = work, tests, write, talks
        self.say, self.ask, self.turn_done, self.fail = say, ask, turn_done, fail

    def begin(self, message: str) -> None:
        raise NotImplementedError

    def text(self, message: str) -> None:
        raise NotImplementedError

    def receive(self, m: dict) -> None:
        raise NotImplementedError


class Claude(Adapter):
    @staticmethod
    def argv(base: list[str], url: Optional[str] = None) -> list[str]:
        ccu = {"type": "http", "url": url, "headers": {"Authorization": f"Bearer ${{{KEY}}}"}}
        servers = ["--mcp-config", json.dumps({"mcpServers": {"ccu": ccu}})] if url else []
        return [*base, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                "--permission-mode", "manual", "--permission-prompt-tool", "stdio", "--setting-sources", "",
                "--settings", json.dumps({"disableAllHooks": True}), "--tools", CLAUDE_TOOLS,
                *servers, "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"]

    @staticmethod
    def env(home: Path) -> dict[str, str]:
        # Or "@" and a path in another agent's message would put that file in front of this one, unasked.
        return {"CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1"}

    def begin(self, message: str) -> None:
        self.text(message)

    def text(self, message: str) -> None:
        self.write({"type": "user", "message": {"role": "user", "content": message}})

    def receive(self, m: dict) -> None:
        kind = m.get("type")
        if kind == "assistant":
            for part in (m.get("message") or {}).get("content") or []:
                if part.get("type") == "text":
                    self.say("text", part.get("text", ""))
                elif part.get("type") == "tool_use":
                    a = part.get("input") or {}
                    self.say("tool", f"{part.get('name')} {_short(a.get('command') or a.get('file_path') or a)}")
        elif kind == "control_request":
            self._permission(m)
        elif kind == "result":
            if m.get("is_error"):
                self.fail(f"Claude Code said: {_short(m.get('result') or m.get('subtype') or 'it failed')}")
            else:
                self.turn_done()

    def _permission(self, m: dict) -> None:
        req, rid = m.get("request") or {}, m.get("request_id")
        if req.get("subtype") != "can_use_tool":
            self.write({"type": "control_response", "response": {
                "subtype": "error", "request_id": rid, "error": "not supported"}})
            return
        tool, args = str(req.get("tool_name")), req.get("input") or {}

        def answer(ok: bool) -> None:
            body = {"behavior": "allow", "updatedInput": args} if ok else {
                "behavior": "deny", "message": "The owner did not allow this. Carry on without it."}
            self.write({"type": "control_response", "response": {
                "subtype": "success", "request_id": rid, "response": body}})

        # Core decides about each message itself, so asking here as well would ask twice.
        if in_scope(tool, args, self.work, self.tests) or (self.talks and tool in {f"mcp__ccu__{m}" for m in MESSAGES}):
            answer(True)
        else:
            self.ask(f"{tool}\n{json.dumps(args, indent=1, ensure_ascii=False)}", answer)


CODEX_CONFIG = """\
# Written by ccu for this agent only. Your own Codex settings are not used here.
cli_auth_credentials_store = "file"
sandbox_mode = "workspace-write"
web_search = "disabled"

[history]
persistence = "none"

[features]
remote_control = false
remote_plugin = false
tool_suggest = false

[sandbox_workspace_write]
network_access = false

[windows]
sandbox = "unelevated"
"""


class Codex(Adapter):
    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self._id, self._thread, self._first = 0, None, ""
        self._waiting: dict[int, Callable[[dict], None]] = {}
        self._changes: dict[str, list[str]] = {}

    @staticmethod
    def argv(base: list[str], url: Optional[str] = None) -> list[str]:
        ccu = {"url": url, "bearer_token_env_var": KEY, "default_tools_approval_mode": "approve",
               "enabled_tools": list(MESSAGES)} if url else {}
        settings = [part for k, v in ccu.items() for part in ("-c", f"mcp_servers.ccu.{k}={json.dumps(v)}")]
        return [*base, *settings, "app-server"]

    @staticmethod
    def env(home: Path) -> dict[str, str]:
        home.mkdir(parents=True, exist_ok=True)
        (home / "config.toml").write_text(CODEX_CONFIG, encoding="utf-8")
        return {"CODEX_HOME": str(home)}

    def _call(self, method: str, params: dict, then: Callable[[dict], None]) -> None:
        self._id += 1
        self._waiting[self._id] = then
        self.write({"id": self._id, "method": method, "params": params})

    def begin(self, message: str) -> None:
        def opened(r: dict) -> None:
            box = r.get("sandbox") or {}
            if (r.get("approvalPolicy") != "untrusted" or r.get("approvalsReviewer", "user") != "user"
                    or box.get("type") != "workspaceWrite" or box.get("networkAccess") is not False
                    or box.get("writableRoots")):
                self.fail("Codex did not take ccu's safety settings, so it was stopped. "
                          "This version of Codex may need a ccu update")
                return
            self._thread = r["thread"]["id"]
            self.text(message)

        def ready(_r: dict) -> None:
            self.write({"method": "initialized"})
            self._call("thread/start", {"cwd": str(self.work), "sandbox": "workspace-write",
                                        "approvalPolicy": "untrusted", "ephemeral": True}, opened)

        self._call("initialize", {"clientInfo": {"name": "ccu", "version": __version__}}, ready)

    def text(self, message: str) -> None:
        self._call("turn/start", {"threadId": self._thread, "input": [{"type": "text", "text": message}]},
                   lambda r: None)

    def receive(self, m: dict) -> None:
        method, p = m.get("method"), m.get("params") or {}
        if method is None:
            then = self._waiting.pop(m.get("id"), None)
            if "error" in m:
                self.fail(f"Codex said: {_short((m['error'] or {}).get('message', 'no'))}")
            elif then:
                then(m.get("result") or {})
        elif "id" in m:
            self._question(m["id"], method, p)
        elif method in ("item/started", "item/completed"):
            self._item(method, p.get("item") or {})
        elif method == "turn/completed":
            t = p.get("turn") or {}
            if t.get("status") == "failed":
                why = str((t.get("error") or {}).get("message", "the turn failed"))
                self.fail("this Codex account is not signed in. Sign in to it in ccu, under Settings" if "401" in why
                          else f"Codex said: {_short(why)}")
            else:
                self.turn_done()

    def _item(self, method: str, item: dict) -> None:
        kind = item.get("type")
        if kind == "fileChange":
            paths = []
            for c in item.get("changes") or []:
                how = c.get("kind") if isinstance(c.get("kind"), dict) else {}
                to = c.get("move_path") or how.get("move_path")
                paths += [str(c.get("path")), *([str(to)] if to else [])]
            self._changes[item.get("id", "")] = paths
        if method == "item/completed":
            if kind == "agentMessage":
                self.say("text", item.get("text", ""))
            elif kind == "commandExecution":
                self.say("tool", f"{_short(plain_command(item.get('command', '')))} (exit {item.get('exitCode')})")
            elif kind == "fileChange":
                self.say("tool", "Changed " + _short(", ".join(self._changes[item.get("id", "")])))

    def _at_top(self, cwd) -> bool:
        try:
            return isinstance(cwd, str) and Path(cwd).is_absolute() and Path(cwd).resolve() == self.work.resolve()
        except (OSError, ValueError):
            return False

    @staticmethod
    def _extra(p: dict) -> str:
        """Whatever a command wants besides running: the network, more folders, or something newer than ccu."""
        plain = {"threadId", "turnId", "itemId", "approvalId", "startedAtMs", "command", "commandActions", "cwd",
                 "reason", "proposedExecpolicyAmendment", "proposedNetworkPolicyAmendments", "availableDecisions"}
        usual = {"kind": "command", "environmentId": "local"}
        return "".join(f"\n{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in p.items()  # all of it, never cut
                       if v and k not in plain and usual.get(k) != v)

    def _question(self, rid, method: str, p: dict) -> None:
        def answer(ok: bool) -> None:
            self.write({"id": rid, "result": {"decision": "accept" if ok else "decline"}})

        if method == "item/commandExecution/requestApproval":
            raw, extra = p.get("command") or "", self._extra(p)
            if plain_command(raw) in self.tests and not extra and not p.get("reason") and self._at_top(p.get("cwd")):
                answer(True)
            else:
                self.ask(f"Run in {p.get('cwd') or 'a folder it did not name'}:\n{raw}{extra}\n"
                         f"{p.get('reason') or ''}".strip(), answer)
        elif method == "item/fileChange/requestApproval":
            paths = self._changes.get(p.get("itemId", ""), [])
            if paths and not p.get("grantRoot") and all(_inside(x, self.work, write=True) for x in paths):
                answer(True)
            else:
                self.ask("Change files outside its copy:\n" + "\n".join(paths or ["(it did not say which)"])
                         + (f"\nAnd everything under {p['grantRoot']}" if p.get("grantRoot") else ""), answer)
        else:
            self.write({"id": rid, "error": {"code": -32601, "message": "not supported"}})


ADAPTERS: dict[str, type[Adapter]] = {"claude": Claude, "codex": Codex}

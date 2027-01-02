"""Codex in the ChatGPT app, and ccu's hooks.

Codex runs a hook only once its exact definition is trusted, and the ChatGPT app has no place where the owner could
do that. So ccu asks Codex itself, through its app-server: which hooks it has, and to trust ccu's own. Only those
that come from the owner's hooks.json with exactly the command that ccu put there, only after the owner approved
those commands on their phone, and only if nothing about them changed in between. ccu never edits Codex's settings
for this: Codex saves the trust itself.
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from claude_computer_use import __version__
from claude_computer_use import config as cfgmod
from claude_computer_use.hub import agents, connect, hooks
from claude_computer_use.hub.contain import Contained, clean_env
from claude_computer_use.security.core import Core, CoreError

WINDOWS = sys.platform == "win32"
PACKAGE = "OpenAI.Codex"
SECONDS = 8  # for one whole talk with Codex
STALE = 600  # a look at Codex is kept this long in the server's memory, unless Codex's files change
KEEP = 600  # how long an approval can wait to be used
WHEN = {"SessionStart": "When a chat starts", "UserPromptSubmit": "When you send a message",
        "Stop": "When Codex finishes a reply", "PreToolUse": "Before Codex uses a tool"}
DONE = ("trusted", "managed")  # what runs already. Anything else still needs the owner

_where: tuple[Optional[float], Optional[list[str]]] = (None, None)
_look: dict = {}
_talking = threading.Lock()  # one Codex at a time
_granted: dict[str, tuple[float, list[dict]]] = {}  # request -> exactly what the owner approved
_asked = ""


class _Late(Exception):
    pass


class _Said(Exception):
    """Codex answered with an error."""


class _Gone(Exception):
    pass


def forget() -> None:
    """Look again next time."""
    global _where
    _where = (None, None)
    _look.clear()


# ------------------------------------------------------------------ finding it

def _package() -> Optional[Path]:
    """Where Windows installed the ChatGPT app's package. Its folder can't be listed, but its programs can be started."""
    ps = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    try:
        r = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command",
                            f"(Get-AppxPackage -Name {PACKAGE}).InstallLocation"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=5, stdin=subprocess.DEVNULL, env=clean_env(),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = [Path(line.strip()) for line in r.stdout.splitlines() if line.strip()]
    return next((p for p in reversed(found) if p.is_absolute()), None)


def find() -> Optional[list[str]]:
    """The Codex of the ChatGPT app. Without the app, one that OpenAI's installer put in its own folder. Never
    whatever `codex` is on PATH: that can be a wrapper that sends the work to another computer."""
    global _where
    if not WINDOWS:
        return None
    if _where[0] is None or time.monotonic() - _where[0] > (STALE if _where[1] else 60):
        folder = _package()
        exe = [str(folder / "app" / "resources" / "codex.exe")] if folder else \
            next(([str(p)] for p in agents.codex_installs(".exe") if p.is_file()), None)
        _where = (time.monotonic(), exe)
    return _where[1]


def program() -> Optional[list[str]]:
    return find()


def by_hand(exe: Optional[list[str]]) -> str:
    if exe:
        return f'To do it by hand: open PowerShell, run & "{exe[0]}", type /hooks and trust ccu\'s hooks there.'
    return "To do it by hand: start Codex in a terminal, type /hooks and trust ccu's hooks there."


# ------------------------------------------------------------------ talking to it

class _Talk:
    """One app-server, for one look or one change. It ends with it, and so does everything it started."""

    def __init__(self, exe: list[str]) -> None:
        self.until, self._id, self._lines = time.monotonic() + SECONDS, 0, queue.Queue()
        at = cfgmod.data_dir()
        at.mkdir(parents=True, exist_ok=True)
        try:
            self._p = Contained([*exe, "app-server"], at, clean_env({"CODEX_HOME": str(hooks.file_of("codex").parent)}))
        except OSError as exc:
            forget()  # an update of the app moves it
            raise CoreError(f"Codex in the ChatGPT app could not be started ({exc.strerror or exc}), so ccu changed "
                            f"nothing. {by_hand(exe)}") from None
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        try:
            for line in self._p.stdout:
                self._lines.put(line)
        except (OSError, ValueError):
            pass
        self._lines.put(None)

    def _send(self, m: dict) -> None:
        try:
            self._p.stdin.write(json.dumps(m) + "\n")
            self._p.stdin.flush()
        except (OSError, ValueError):
            raise _Gone from None

    def call(self, method: str, params: dict) -> dict:
        self._id += 1
        self._send({"id": self._id, "method": method, "params": params})
        while True:
            try:
                line = self._lines.get(timeout=max(0.0, self.until - time.monotonic()))
            except queue.Empty:
                raise _Late from None
            if line is None:
                raise _Gone
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if not isinstance(m, dict):
                continue
            if "method" in m and "id" in m:  # Codex asks something. Nothing that ccu would say yes to
                self._send({"id": m["id"], "error": {"code": -32601, "message": "not supported"}})
            elif m.get("id") == self._id and "method" not in m:
                if "error" in m:
                    raise _Said(str((m["error"] or {}).get("message") or "no")[:300])
                return m["result"] if isinstance(m.get("result"), dict) else {}

    def close(self) -> None:
        try:
            self._p.stdin.close()
        except (OSError, ValueError):
            pass
        self._p.wait(2)
        self._p.kill()
        self._p.wait(2)  # and gone for good: on Linux, or it would linger as a zombie


def _with_codex(exe: list[str], do: Callable[[_Talk], object], saved: bool = False):
    """Start Codex, greet it, let ``do`` talk to it, and end it again. Whatever goes wrong is said plainly.
    ``saved``: Codex saved the trust already, and this is the look whether it counts."""
    with _talking:
        talk = _Talk(exe)
        try:
            try:
                talk.call("initialize", {"clientInfo": {"name": "ccu", "version": __version__},
                                         "capabilities": {"experimentalApi": True}})
                talk._send({"method": "initialized"})
            except _Said as exc:
                raise CoreError(f"This Codex doesn't let ccu in (it said: {exc}). Update the ChatGPT app, then try "
                                f"again. {by_hand(exe)}") from None
            return do(talk)
        except (_Late, _Gone) as exc:
            why = f"didn't answer within {SECONDS} seconds" if isinstance(exc, _Late) else "stopped before it answered"
            problem = CoreError(f"Codex {why}." if saved else f"Codex {why}, so ccu changed nothing. {by_hand(exe)}")
        except CoreError as exc:
            problem = exc
        finally:
            talk.close()
    if saved:
        raise CoreError(f"Codex saved it, but ccu couldn't look again whether it counts. {problem} "
                        "Run `ccu codex-app` again to check")
    raise problem


def _listed(talk: _Talk, exe: list[str]) -> list[dict]:
    try:
        r = talk.call("hooks/list", {"cwds": [str(cfgmod.data_dir())]})
    except _Said as exc:
        raise CoreError(f"This Codex can't list its hooks (it said: {exc}). Update the ChatGPT app, then try again. "
                        f"{by_hand(exe)}") from None
    return [h for d in r.get("data") or [] if isinstance(d, dict) for h in d.get("hooks") or [] if isinstance(h, dict)]


# ------------------------------------------------------------------ which hooks are ccu's

def _wanted() -> dict[str, str]:
    """Each event where ccu put a hook in Codex's settings, and the exact command it put there."""
    data, out = hooks._readable("codex"), {}
    for hook in hooks.EVENTS:
        have, want = hooks._ours("codex", data, hook), hooks.entries("codex", hook)
        if not any(have.values()):
            continue
        if have != want:
            raise CoreError("ccu's hooks in Codex are from an older ccu. Renew them first: run the `ccu connect` "
                            "command that added them once more, then this again")
        out.update({event: groups[0]["hooks"][0]["command"] for event, groups in want.items()})
    return out


def _hooks_file() -> bytes:
    try:
        return hooks.file_of("codex").read_bytes()
    except OSError:
        return b""


def _as_written(talk: _Talk, exe: list[str]) -> tuple[list[dict], dict[str, str]]:
    """What Codex lists, and ccu's commands, while ccu's entries are exactly what ccu put there. Otherwise the hash
    that Codex gives could be that of an entry the owner never saw."""
    before = _hooks_file()
    wanted = _wanted()
    listed = _listed(talk, exe)
    if _hooks_file() != before:
        raise CoreError(f"{hooks.file_of('codex')} changed while ccu looked at it, so ccu changed nothing. "
                        "Run `ccu codex-app` again")
    return listed, wanted


def _plain(event) -> str:
    return re.sub(r"[^a-z]", "", str(event).lower())


def _same_file(path) -> bool:
    try:
        return isinstance(path, str) and Path(path).resolve() == hooks.file_of("codex").resolve()
    except (OSError, ValueError):
        return False


def _ours(listed: list[dict], wanted: dict[str, str]) -> list[dict]:
    """ccu's hooks among what Codex listed: from the owner's hooks.json, with exactly ccu's command for that event."""
    events = {_plain(e): e for e in wanted}
    out = []
    for h in listed:
        event = events.get(_plain(h.get("eventName")))
        if (event and h.get("command") == wanted[event] and _same_file(h.get("sourcePath"))
                and isinstance(h.get("key"), str) and isinstance(h.get("currentHash"), str)):
            out.append({"key": h["key"], "event": event, "command": wanted[event], "hash": h["currentHash"],
                        "status": h.get("trustStatus"), "on": h.get("enabled") is not False})
    return out


def _all_ours(listed: list[dict], wanted: dict[str, str], exe: list[str]) -> list[dict]:
    ours = _ours(listed, wanted)
    if missing := [e for e in wanted if e not in {o["event"] for o in ours}]:
        raise CoreError(f"Codex doesn't show ccu's hooks from {hooks.file_of('codex')} ({', '.join(missing)}), so "
                        f"ccu can't have them trusted. {by_hand(exe)}")
    return ours


def _stamp() -> tuple:
    out = []
    for p in (hooks.file_of("codex"), connect.file_of("codex")):
        try:
            s = p.stat()
            out.append((s.st_mtime_ns, s.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def _remember(exe: list[str], said: dict) -> dict:
    _look.update(at=time.monotonic(), key=(tuple(exe), _stamp()), said=said)
    return said


# ------------------------------------------------------------------ for doctor and the list of connections

def status() -> dict:
    """Whether Codex in the ChatGPT app runs ccu's hooks. ``trusted`` is None when ccu can't tell.

    Doctor and ``ccu connect`` ask this, so it must not take long: a look is kept in the memory of ccu's server for
    10 minutes, and only until Codex's hooks.json or config.toml changes, or the server restarts."""
    try:
        wanted = _wanted() if connect.connected("codex") else {}
    except CoreError as exc:
        return {"app": None, "trusted": None, "problem": str(exc)}
    exe = program() if wanted else None
    if not exe:
        return {"app": False if wanted else None, "trusted": None}
    with _talking:
        if _look.get("key") == (tuple(exe), _stamp()) and time.monotonic() - _look["at"] < STALE:
            return _look["said"]
    try:
        ours = _with_codex(exe, lambda t: _all_ours(*_as_written(t, exe), exe))
        said = {"app": True, "trusted": all(o["status"] in DONE for o in ours),
                "off": sorted({o["event"] for o in ours if not o["on"]})}
    except CoreError as exc:
        said = {"app": True, "trusted": None, "problem": str(exc)}
    return _remember(exe, said)


# ------------------------------------------------------------------ ccu codex-app

def _works(wanted: dict[str, str]) -> list[str]:
    out = ["In a new Codex chat, messages from your other agents show up."] if "Stop" in wanted else []
    return out + (["Before each tool, Codex asks ccu whether it may."] if "PreToolUse" in wanted else [])


def _message(need: list[dict], wanted: dict[str, str]) -> str:
    each = "\n\n".join(f"{WHEN[o['event']]} ({o['event']}):\n{o['command']}" for o in need)
    does = [*(["show messages from your other agents in Codex"] if "Stop" in wanted else []),
            *(["have Codex ask ccu before each tool"] if "PreToolUse" in wanted else [])]
    these = "this one" if len(need) == 1 else f"these {len(need)}"
    return (f"Let Codex in the ChatGPT app run ccu's hooks.\n\nCodex runs a hook only once you trust it. Codex saves "
            f"that it trusts {these} from\n{hooks.file_of('codex')}\nand nothing else:\n\n{each}\n\n"
            f"ccu's hooks {' and '.join(does)}. ccu doesn't change Codex's settings itself.")


def trust(core: Core, actor: str, approved=None) -> dict:
    """Without ``approved``: look, and ask the phone about ccu's hooks that Codex doesn't trust yet. With the id of
    that request, once the phone said yes: have Codex trust exactly those, and look again whether it did."""
    global _asked
    if approved is not None:
        return _apply(approved)
    if not WINDOWS:
        raise CoreError(f"ccu codex-app is for Codex in the ChatGPT app on Windows. {by_hand(None)}")
    if not connect.connected("codex"):
        raise CoreError("ccu isn't connected to Codex yet. First run `ccu connect claude codex`, then this again")
    wanted = _wanted()
    if not wanted:
        raise CoreError("ccu has no hooks in Codex, so there is nothing to trust. First run `ccu connect claude codex`, "
                        "then this again")
    exe = program()
    if not exe:
        raise CoreError(f"The ChatGPT app with Codex isn't on this computer. {by_hand(None)}")
    ours = _with_codex(exe, lambda t: _all_ours(*_as_written(t, exe), exe))
    need = [{k: o[k] for k in ("key", "event", "command", "hash")} for o in ours if o["status"] not in DONE]
    if not need:
        _remember(exe, {"app": True, "trusted": True})
        return {"status": "done", "nothing": True,
                "said": ["Nothing to do: Codex in the ChatGPT app trusts ccu's hooks already.", *_works(wanted), *_off(ours)]}
    if not core.registry.list():
        raise CoreError("Pair your phone first: this change needs its approval")
    core.withdraw(_asked)

    def done(outcome: str) -> None:
        if outcome == "approved":
            _granted[rid] = (time.monotonic(), need)

    rid = _asked = core.request(kind="codex_trust", actor=actor, target="codex", message=_message(need, wanted),
                                ttl=600, on_done=done, still=lambda: True)
    return {"status": "awaiting_approval", "id": rid}


def _off(ours: list[dict]) -> list[str]:
    off = sorted({o["event"] for o in ours if not o["on"]})
    return [f"Codex has these of ccu's hooks switched off, so they don't run: {', '.join(off)}."] if off else []


def _apply(rid) -> dict:
    for old in [r for r, (at, _) in _granted.items() if time.monotonic() - at > KEEP]:
        del _granted[old]
    got = _granted.pop(rid, None) if isinstance(rid, str) else None
    if not got:
        raise CoreError("ccu has no approval for that (any more). Run `ccu codex-app` again")
    need, exe = got[1], program()
    approved = {o["event"]: o["command"] for o in need}  # only these, as they were when the owner saw them
    if not exe:
        raise CoreError(f"The ChatGPT app with Codex isn't on this computer any more. {by_hand(None)}")

    def save(talk: _Talk) -> None:
        before = _hooks_file()
        try:
            wanted = _wanted()  # ccu's entries still exactly as ccu put them there
        except CoreError:
            wanted = {}
        listed = _listed(talk, exe)
        now = {o["key"]: o for o in _ours(listed, approved)} if _hooks_file() == before else {}
        for o in need:
            n = now.get(o["key"])
            if not n or wanted.get(o["event"]) != o["command"] or n["hash"] != o["hash"]:
                raise CoreError(f"ccu's hook for {o['event']} changed in Codex after you approved it, so nothing was "
                                "trusted. Run `ccu codex-app` again")
        try:
            r = talk.call("config/batchWrite", {"edits": [{
                "keyPath": "hooks.state", "value": {o["key"]: {"trusted_hash": o["hash"]} for o in need},
                "mergeStrategy": "upsert"}], "reloadUserConfig": True})
        except _Said as exc:
            raise CoreError(f"Codex didn't save it (it said: {exc}). ccu changed nothing. {by_hand(exe)}") from None
        except (_Late, _Gone):
            raise CoreError("Codex didn't answer, so ccu can't tell whether it saved it. Run `ccu codex-app` "
                            "again: it looks, and asks only if something is still missing") from None
        if r.get("status") != "ok":
            raise CoreError(f"Codex didn't save it (it answered {str(r.get('status'))[:40]}). {by_hand(exe)}")

    def again(talk: _Talk) -> tuple[list[dict], Optional[bool]]:
        ours = _ours(_listed(talk, exe), approved)
        try:
            servers = talk.call("mcpServerStatus/list", {}).get("data") or []
            tools = any(isinstance(s, dict) and s.get("name") == "ccu" and s.get("tools") for s in servers)
        except (_Said, _Late):
            tools = None
        return ours, tools

    _with_codex(exe, save)
    ours, tools = _with_codex(exe, again, saved=True)  # a second look, by a Codex that starts afresh
    status = {o["key"]: o["status"] for o in ours}
    if left := sorted({o["event"] for o in need if status.get(o["key"]) not in DONE}):
        _remember(exe, {"app": True, "trusted": False})
        raise CoreError(f"Codex said yes, but a second look shows ccu's hooks still aren't trusted: {', '.join(left)}. "
                        f"{by_hand(exe)}")
    try:
        wanted = _wanted()
    except CoreError:
        wanted = approved
    _remember(exe, {"app": True, "trusted": True})  # the rest was trusted already when the owner was asked
    return {"status": "done", "said": [
        "Codex in the ChatGPT app trusts ccu's hooks now.", *_works(wanted), *_off(ours),
        *(["ccu's tools load in Codex."] if tools else []),
        "Left to do: open a new chat in Codex. Chats that are open now don't run the hooks yet."]}

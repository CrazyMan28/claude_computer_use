"""Grok's way in: one switch, one tunnel, and signing in by a code typed on the phone.

Turning it on needs a signature and always ends by itself. Turning it off never
needs anything. Core's clock decides: the public server only answers until the
deadline it reads from here, so a tunnel that is slow to close leads nowhere.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import threading
import time
from collections import deque
from typing import Any, Callable, Optional

from claude_computer_use import config as cfgmod
from claude_computer_use.hub import isolation
from claude_computer_use.hub.public import PER_NETWORK, SIGN_INS, home_of, network_of
from claude_computer_use.security import audit, files, policy
from claude_computer_use.security.core import Core, CoreError

PUBLIC_PORT = 8832
TARGET = f"http://127.0.0.1:{PUBLIC_PORT}"
MAX_MINUTES = 480
PAIRING_TTL = 600
SIGN_IN_TTL = 300
SERVER_SEEN = 20
SERVER_START = 30  # seconds it may take when we start it ourselves
WRONG_CODES, WRONG_WINDOW = 10, 300
GRANT_TTL = 30 * 86400
# The internet side only names what happened. The words are ours, so it can't put its own in the app.
NOTES = {"flood": "Many wrong requests are coming from the internet. Nothing got in. Shut Grok bot out if you "
                  "don't need it now",
         "replay": "An old Grok sign-in token was used again"}
ODD = "The part of ccu that faces the internet reported a problem it has no name for"
NEW = {"epoch": 0, "grant": "", "since": 0.0}


def _plain(v: Any, limit: int) -> str:
    return "".join(c for c in str(v)[:limit] if c.isprintable())


def _hash(code: str) -> str:
    return hashlib.sha256("".join(c for c in code.upper() if c.isalnum()).encode()).hexdigest()


def public_targets(serve: dict) -> list[str]:
    """Everything Tailscale shows to the internet right now, from `serve status --json`."""
    out = []
    for conf in [serve, *(serve.get("Foreground") or {}).values()]:
        for host, on in (conf.get("AllowFunnel") or {}).items():
            if not on:
                continue
            handlers = ((conf.get("Web") or {}).get(host) or {}).get("Handlers") or {}
            for path, h in handlers.items():
                out.append((h.get("Proxy") or "a file or text") + (path if path != "/" else ""))
            if not handlers:
                tcp = (conf.get("TCP") or {}).get(host.rpartition(":")[2]) or {}
                out.append(tcp.get("TCPForward") or host)
    return out


class Remote:
    def __init__(self, core: Core, isolated: Callable[[], bool], tailscale: Callable[..., str],
                 spawn: Callable[[list[str]], Any], settle: float = 10,
                 later: Callable[[Callable[[], None]], None] = lambda fn: fn()) -> None:
        self.core, self.isolated, self.clock = core, isolated, time.time
        self._tailscale, self._spawn, self._settle, self._later = tailscale, spawn, settle, later
        self.screen: Any = None
        self.server: Any = None  # the public server, for when no separate user runs it
        # Guards only the fields below. Never call core while holding it.
        self._lock = threading.RLock()
        self._opening = threading.Lock()  # one start at a time, or a second tunnel would be forgotten
        self._asked = ""
        self._child: Any = None
        self._turn = 0  # goes up with every open and close, so a slow start can't undo a stop
        self._ours = False  # whether this access uses the public server that we started
        self._serving = threading.RLock()  # held while that starts or ends, so an old access can't end it for a new one
        self._until = self._pairing_until = self._seen = 0.0
        self._url, self.problem = "", ""
        self._signins: dict[str, dict] = {}
        self._wrong: deque[float] = deque(maxlen=WRONG_CODES)
        self._path = cfgmod.config_dir() / "remote.json"
        self._saved = dict(NEW)
        if self._path.exists():
            try:
                got = json.loads(self._path.read_text(encoding="utf-8"))
                self._saved = {k: type(v)(got.get(k, v)) for k, v in NEW.items()}
            except (OSError, ValueError, TypeError, AttributeError):
                self._saved["epoch"] = int(time.time())  # unreadable: signed out, on the public side too
        core.on_stop(self.stopped)

    def _save(self, **kw) -> None:
        self._saved.update(kw)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._saved), encoding="utf-8")
        os.replace(tmp, self._path)

    # ---- what the public server and the apps see

    @property
    def on(self) -> bool:
        return self.clock() < self._until

    def config(self) -> dict:
        self._seen = self.clock()
        return {"url": self._url, "open_until": self._until, "pairing_until": self._pairing_until,
                "epoch": self._saved["epoch"],
                # Only its hash: whoever steals the token for this could otherwise act as Grok.
                "grant": hashlib.sha256(self.grant.encode()).hexdigest() if self.grant else ""}

    @property
    def grant(self) -> str:
        """The one sign-in that counts, or nothing."""
        s = self._saved
        return s["grant"] if s["grant"] and self.clock() - s["since"] < GRANT_TTL else ""

    def signed_in(self, grant: str) -> bool:
        return bool(self.grant) and hmac.compare_digest(str(grant).encode(), self.grant.encode())

    def _blocked(self) -> Optional[str]:
        pol, apart = policy.load_policy(), self.isolated()
        if not isolation.runs(pol["hub"], apart):
            return isolation.problem() or isolation.CHOOSE
        if why := files.exposed():
            return why
        if pol.get("kill_switch"):
            return "ccu is locked"
        if not pol["hub"]["enabled"]:
            return "Turn on messages between agents first"
        if apart and self.clock() - self._seen > SERVER_SEEN:
            return "The public server isn't running"
        return None

    def state(self) -> dict:
        on = self.on
        return {"on": on, "until": self._until if on else None, "url": f"{self._url}/mcp" if on else None,
                "pairing_until": self._pairing_until if on and self._pairing_until > self.clock() else None,
                "connected": bool(self.grant), "blocked": self._blocked(), "problem": self.problem or None}

    # ---- the switch

    def _public(self) -> list[str]:
        try:
            return public_targets(json.loads(self._tailscale("serve", "status", "--json") or "{}"))
        except (ValueError, AttributeError, OSError, subprocess.SubprocessError):
            raise CoreError("Can't read Tailscale's state, so nothing was opened") from None

    def _check(self) -> None:
        why = self._blocked()
        if why:
            raise CoreError(why if why[0].isupper() or why.startswith("ccu") else why.capitalize())
        others = self._public() if not self.on else []
        if others:
            raise CoreError(f"Something else is already public through Tailscale ({others[0]}). Turn that off first")

    def turn_on(self, actor: str, minutes: Any) -> dict:
        if type(minutes) is not int or not 1 <= minutes <= MAX_MINUTES:
            raise CoreError(f"Pick between 1 and {MAX_MINUTES} minutes")
        self._check()
        if not self.core.registry.list():
            raise CoreError("Pair your phone first: this needs its approval")
        self.core.withdraw(self._asked)
        apart = self.isolated()
        self._asked = rid = self.core.request(
            kind="remote_on", actor=actor, target="grok", ttl=600, limits={"minutes": minutes},
            on_done=lambda o: o == "approved" and self._later(lambda: self._open(minutes, apart)),
            message=f"Let Grok reach ccu from the internet for {minutes} minutes. Grok still has to sign "
                    "in, and still has to ask you before each agent it starts. You can turn it off at any time."
                    + ("" if apart else "\nThe part of ccu that Grok talks to runs as you, because you have no "
                       "separate user for it. Somebody who breaks into it could reach your files."))
        return {"status": "awaiting_approval", "id": rid}

    def _open(self, minutes: int, apart: bool) -> None:
        """``apart`` is how agents ran when the owner was asked: they read then what that means."""
        with self._lock:
            self._turn += 1
            turn = self._turn
        with self._opening:
            self._start(minutes, turn, apart)

    def _start(self, minutes: int, turn: int, apart: bool) -> None:
        with self._lock:
            old, self._child = (None, self._child) if self.on else (self._child, None)
        try:
            if old is not None:  # half open, from a start that this one replaces
                old.kill()
                self._wait_public(None, [])
            self._check()
            if self.isolated() != apart:
                raise CoreError("How agents run was changed after you were asked. Let Grok bot in again")
            now = self.clock()
            if self.on:  # already open: only the deadline moves
                with self._lock:
                    if self._turn == turn:
                        self._until = now + minutes * 60
                return self._changed("extended")
            status = json.loads(self._tailscale("status", "--json"))
            name = str((status.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
            if status.get("BackendState") != "Running" or not name:
                raise CoreError("Tailscale is off")
            if not apart and not self._serve(turn):
                return
            child = self._spawn(["funnel", "--https=443", "--yes", TARGET])
            with self._lock:
                stale = self._turn != turn
                if stale:
                    self._ours = False
                else:
                    self._child = child
            if stale:  # closed, or asked for again, while the tunnel started
                child.kill()
                return self._wind_down(child)
            if not self._wait_public(child, [TARGET]):
                raise CoreError("Tailscale did not open the tunnel as asked, so it was closed again")
            with self._lock:
                if self._turn != turn:
                    return
                self._url, self.problem = f"https://{name}", ""
                self._until, self._pairing_until = now + minutes * 60, now + PAIRING_TTL
        except (CoreError, OSError, ValueError, subprocess.SubprocessError) as exc:
            if self._turn == turn:
                self.close()
            self.problem = str(exc) if isinstance(exc, CoreError) else "Tailscale could not open the tunnel"
            return self._changed("failed")
        self._changed("on")

    def _serve(self, turn: int) -> bool:
        """Without a separate user nobody else runs the public server, so it runs only while Grok is let in.
        False if the owner closed it meanwhile."""
        asked, end = self.clock(), time.monotonic() + SERVER_START
        with self._serving:
            self._ours = True
            self.server.start()
        while True:
            up = self.server.alive()
            if self._turn != turn:  # closed before it was up, so that could not end it
                self._ours = False
                self._wind_down(None)
                return False
            if up and self._seen >= asked:
                return True
            if not up or time.monotonic() > end:
                raise CoreError("The part of ccu that Grok talks to did not start")
            time.sleep(0.1)

    def _wind_down(self, child) -> None:
        """After an access, and the tunnel first: it must not lead to a port that any program could take. Until our
        server ends it refuses everything, because the deadline is over."""
        if child is not None:
            self.sweep()
        with self._serving:
            if self.server is not None and not self._ours:
                self.server.stop()

    def _wait_public(self, child, want: list[str]) -> bool:
        end = time.monotonic() + self._settle
        while True:
            if child is not None and not child.alive():
                return False
            if self._public() == want:
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.3)

    def _changed(self, what: str, reason: str = "") -> None:
        audit.record("ccu", "remote", what, reason or self.problem)
        self.core.notify()

    def close(self) -> None:
        """Shut now. The deadline goes first, so nothing is answered while the tunnel closes."""
        with self._lock:
            self._turn += 1
            was, self._until, self._pairing_until = self._until, 0.0, 0.0
            child, self._child = self._child, None
            ours, self._ours = self._ours, False
            self._signins.clear()
            if was:
                self.problem = ""  # a warning was about this access. Whoever closes it for a reason says so after this
        self.core.withdraw(self._asked)
        if self.screen is not None:
            self.screen.off()
        if child is not None:
            child.kill()
        if child is not None or ours:
            self._later(lambda: self._wind_down(child))
        if was:
            self._changed("off")

    def sweep(self) -> None:
        """Make sure no tunnel to the public server is left open while this is off."""
        if self.on or self._child is not None:
            return
        try:
            if self._wait_public(None, []):
                return
            if TARGET in self._public():
                self._tailscale("funnel", "--https=443", "off")
                if TARGET not in self._public():
                    return
            else:
                return  # someone else's tunnel; not ours to touch
        except (CoreError, OSError, subprocess.SubprocessError):
            pass
        self.problem = "The tunnel may still be open in Tailscale, but ccu answers nothing on it"
        self._changed("failed")

    def turn_off(self, actor: str) -> dict:
        audit.record(actor, "remote", "turned off")
        self.close()
        return {"status": "done"}

    def stopped(self) -> None:
        """The emergency stop also signs Grok out."""
        self.close()
        self._sign_out()

    def warn(self, what: str) -> None:
        self.problem = NOTES.get(what, ODD)
        self._changed("warning")

    def alarm(self, what: str) -> None:
        self.close()
        self.problem = f"Closed for safety: {NOTES.get(what, ODD)}"
        self._changed("alarm")

    def tick(self) -> None:
        """Call about once a second."""
        if not self._until:
            return
        child, pol, apart = self._child, policy.load_policy(), self.isolated()
        if self.clock() >= self._until:
            self.close()
        elif child is None or not child.alive():
            self.close()
            self.problem = "The tunnel closed by itself"
        elif self.clock() - self._seen > 60 or (self._ours and not self.server.alive()):
            self.close()
            self.problem = "The public server stopped answering"
        elif self._ours == apart or not isolation.runs(pol["hub"], apart) or pol.get("kill_switch") or not pol["hub"]["enabled"]:
            self.close()
        elif self.screen is not None:
            self.screen.tick()

    # ---- signing Grok in

    def open_pairing(self) -> dict:
        if not self.on:
            raise CoreError("Let Grok bot in first")
        self._pairing_until = self.clock() + PAIRING_TTL
        self.core.notify()
        return {"status": "done"}

    def signin(self, code: str, client: str, callback: str, peer: str = "") -> str:
        if not self.on:
            raise CoreError("Grok bot isn't let in right now")
        now, home, net = self.clock(), home_of(peer), network_of(peer)
        self._signins = {k: v for k, v in self._signins.items() if v["until"] > now}
        mine = [k for k, v in self._signins.items() if v["net"] == net]
        for k in mine[:max(0, len(mine) - PER_NETWORK + 1)]:  # one address can't crowd out the others
            del self._signins[k]
        if len(self._signins) >= SIGN_INS:
            raise CoreError("too many sign-ins at once")
        sid = "signin_" + os.urandom(12).hex()
        self._signins[sid] = {"code": _hash(code), "client": _plain(client, 60) or "An app", "home": home, "net": net,
                              "peer": _plain(peer, 64), "callback": _plain(callback, 500),
                              "until": now + SIGN_IN_TTL, "status": "waiting"}
        return sid

    def signin_status(self, sid: str) -> dict:
        s = self._signins.get(sid)
        if s is None or (self.clock() >= s["until"] and s["status"] == "waiting"):
            return {"status": "denied"}
        return {"status": s["status"], **({"grant": s["grant"]} if s["status"] == "approved" else {})}

    def _where(self, s: dict) -> str:
        """Tailscale knows the owner's own addresses, so nobody has to be asked."""
        here, mine = set(), set()
        try:
            got = json.loads(self._tailscale("status", "--json"))
            me = got.get("Self") or {}
            here = {home_of(a.rpartition(":")[0].strip("[]")) for a in me.get("Addrs") or []}
            mine = {home_of(str(p.get("CurAddr")).rpartition(":")[0].strip("[]"))
                    for p in (got.get("Peer") or {}).values() if p.get("UserID") == me.get("UserID")}
        except (OSError, ValueError, AttributeError, TypeError, subprocess.SubprocessError):
            pass
        same = "A link that somebody sent you looks the same."
        start = f"It was started from {s['peer'] or 'an unknown address'}, "
        if s["home"] and s["home"] in here:
            return start + "the same internet connection as this computer. " + same
        if s["home"] and s["home"] in mine:
            return start + "the same internet connection as one of your other devices. " + same
        return start + ("which is NOT an internet connection that ccu knows as yours. Don't approve unless you "
                        "know why.")

    def lookup(self, code: str) -> dict:
        """The owner typed the code from the browser on their phone."""
        now = self.clock()
        if len(self._wrong) == WRONG_CODES and now - self._wrong[0] < WRONG_WINDOW:
            raise CoreError("Too many wrong codes. Please wait five minutes")
        want = _hash(str(code)[:40])
        sid, s = next(((k, v) for k, v in self._signins.items()
                       if v["code"] == want and v["until"] > now), (None, None))
        if s is None or not self.on:
            self._wrong.append(now)
            raise CoreError("That code is wrong, used or too old. Start again from Grok")
        s["code"] = ""

        def done(outcome: str) -> None:
            if outcome != "approved" or not self.on or sid not in self._signins:
                s["status"] = "denied"
                return
            if self.screen is not None:
                self.screen.off()
            self._pairing_until = 0.0
            s["grant"] = "grant_" + os.urandom(18).hex()
            self._save(grant=s["grant"], since=self.clock())
            s["status"] = "approved"

        rid = self.core.request(
            kind="grok_sign_in", actor="internet", target=s["client"], ttl=max(5, s["until"] - now), on_done=done,
            message=f"Let this app use your hub as Grok.\nIt calls itself: {s['client']}\n"
                    f"It will be sent back to: {s['callback']}\n"
                    + ("" if s["callback"].startswith("https://") else  # only localhost gets here, but be safe
                       "Any app on the computer where the sign-in was opened can use this address, so it doesn't "
                       "show who is asking.\n")
                    + f"{self._where(s)}\n"
                    "Only approve if you started this yourself just now, on Grok's own page, and nobody sent you the "
                    "link or the code." + (" It replaces the sign-in Grok has now." if self.grant else ""))
        return {"request": rid}

    def _sign_out(self) -> None:
        """The public server wipes its grants when it sees the new number."""
        if self.screen is not None:
            self.screen.off()
        with self._lock:
            self._signins.clear()
            self._save(epoch=self._saved["epoch"] + 1, grant="", since=0.0)

    def signed_out(self, grant: str) -> None:
        """Grok ended its own sign-in."""
        if not self.signed_in(grant):
            return
        if self.screen is not None:
            self.screen.off()
        self._save(grant="", since=0.0)
        self._changed("signed out", "Grok ended its sign-in")

    def disconnect(self, actor: str) -> dict:
        """Forget Grok's sign-in."""
        self._sign_out()
        audit.record(actor, "remote", "disconnected")
        self.core.notify()
        return {"status": "done"}

    # ---- what Grok can call

    def call(self, grant: str, tool: str, args: dict) -> dict:
        from claude_computer_use.hub import service

        if not self.on:
            raise CoreError("Grok bot isn't let in right now")
        if not self.signed_in(grant):
            raise CoreError("not signed in")
        if tool not in service.ALL:
            raise CoreError("no such tool")
        return {"content": [{"type": "text", "text": json.dumps(service.call_remote(tool, args), ensure_ascii=False)}]}

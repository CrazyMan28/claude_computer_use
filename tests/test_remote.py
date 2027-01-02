"""Turning Grok's access on and off, signing in by code, and screen access."""

import hashlib
import json

import pytest
from starlette.testclient import TestClient

import signed

from claude_computer_use import config as cfg
from claude_computer_use.hub import access
from claude_computer_use.hub import remote as rm
from claude_computer_use.hub import screen as sc
from claude_computer_use.hub import service
from claude_computer_use.security import core as coremod
from claude_computer_use.security import audit, devices, policy
from fakephone import Phone
from policyhelp import edit

T0 = 1_900_000_000.0


class Tail:
    """The tailscale program: what it says is public right now."""

    def __init__(self):
        self.serve, self.started, self.offs, self.stuck, self.other = {}, 0, 0, False, None

    def run(self, *args):
        if args[0] == "status":
            return json.dumps({"BackendState": "Running", "Self": {
                "DNSName": "pc.tail.ts.net.", "UserID": 1, "Addrs": ["203.0.113.7:41641", "[2001:db8:1:2::9]:41641"]},
                "Peer": {"phone": {"UserID": 1, "CurAddr": "198.51.100.9:5555"},
                         "stranger": {"UserID": 2, "CurAddr": "192.0.2.1:5555"}}})
        if args[:2] == ("serve", "status"):
            return json.dumps(self.serve)
        if args[0] == "funnel" and args[-1] == "off":
            self.offs += 1
            self.serve = {}
            return ""
        raise AssertionError(args)

    @staticmethod
    def public(target, session=None):
        s = {"TCP": {"443": {"HTTPS": True}}, "AllowFunnel": {"pc.tail.ts.net:443": True},
             "Web": {"pc.tail.ts.net:443": {"Handlers": {"/": {"Proxy": target}}}}}
        return {"Foreground": {session: s}} if session else s

    def spawn(self, argv):
        self.started += 1
        assert argv[-1] == "http://127.0.0.1:8832" and "reset" not in argv
        self.serve = self.public(self.other or argv[-1], "sess")
        tail = self

        class P:
            dead = False

            def alive(self):
                return not self.dead

            def kill(self):
                self.dead = True
                if not tail.stuck:
                    tail.serve = {}

        self.child = P()
        return self.child


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    core = coremod.Core(devices.DeviceRegistry(tmp_path / "devices.json"), "pc-1")
    phone = Phone()
    phone.pair(core.registry)
    edit("hub", enabled=True)
    tail = Tail()
    r = rm.Remote(core, isolated=lambda: True, tailscale=tail.run, spawn=tail.spawn, settle=0)
    r.clock = lambda: r.now
    r.now, r.tail, r.phone, r.core = T0, tail, phone, core
    r.config()  # the public server has checked in
    yield r
    policy._cache = None


def approve(r, answer):
    return r.phone.approve(r.core, answer["id"])


def on(r, minutes=60):
    approve(r, r.turn_on("desktop", minutes))


def connect(r, client="Grok", peer="203.0.113.7", code="BCDFGHJK"):
    """Sign Grok in, and return what core calls that sign-in."""
    sid = r.signin(code, client, "https://grok.example/cb", peer)
    r.phone.approve(r.core, r.lookup(code)["request"])
    return r.signin_status(sid)["grant"]


# ---- the switch

def test_on_needs_a_signature_and_off_does_not(rig):
    a = rig.turn_on("desktop", 60)
    assert a["status"] == "awaiting_approval" and rig.tail.started == 0 and not rig.config()["open_until"]
    body = json.loads(rig.core.raw(a["id"]))
    assert body["kind"] == "remote_on" and "60 minutes" in body["message"] and "internet" in body["message"]
    approve(rig, a)
    s = rig.state()
    assert s["on"] and s["until"] == T0 + 3600 and s["url"] == "https://pc.tail.ts.net/mcp"
    assert rig.config()["open_until"] == T0 + 3600
    assert rig.turn_off("desktop") == {"status": "done"}
    assert not rig.state()["on"] and rig.tail.child.dead and rig.config()["open_until"] == 0


@pytest.mark.parametrize("minutes", [0, -5, 481, "60", True, None, 1.5])
def test_time_limit_is_required_and_capped(rig, minutes):
    with pytest.raises(coremod.CoreError, match="480"):
        rig.turn_on("desktop", minutes)


def test_refused_until_the_owner_chose_how_agents_run_and_without_hub_or_public_server(rig):
    rig.isolated = lambda: False
    assert "as you, or as a separate user" in rig.state()["blocked"]
    with pytest.raises(coremod.CoreError, match="separate user"):
        rig.turn_on("desktop", 60)
    rig.isolated = lambda: True
    edit("hub", enabled=False)
    with pytest.raises(coremod.CoreError, match="messages between agents"):
        rig.turn_on("desktop", 60)
    edit("hub", enabled=True)
    rig.now += 60
    with pytest.raises(coremod.CoreError, match="public server"):
        rig.turn_on("desktop", 60)


class Server:
    """The part that Grok talks to, when ccu runs it itself."""

    def __init__(self, r):
        self.r, self.up, self.starts = r, False, 0

    def alive(self):
        return self.up

    def start(self):
        self.up, self.starts = True, self.starts + 1
        self.r.config()

    def stop(self):
        self.up = False


@pytest.fixture
def mine(rig):
    """The owner chose that agents run as them. So there is no separate user, and no service that runs the server."""
    edit("reduced_protection", on=True)
    rig.isolated, rig.server, rig._seen = lambda: False, Server(rig), 0.0
    return rig


def test_grok_can_come_in_without_a_separate_user_and_the_owner_signs_what_that_means(mine):
    assert mine.state()["blocked"] is None
    a = mine.turn_on("desktop", 60)
    said = json.loads(mine.core.raw(a["id"]))["message"]
    assert "runs as you" in said and "your files" in said
    assert not mine.server.up  # nothing faces the internet before the owner approved
    approve(mine, a)
    assert mine.state()["on"] and mine.server.up
    mine.turn_off("desktop")
    assert not mine.server.up and mine.tail.child.dead


def test_with_a_separate_user_ccu_never_runs_that_server_as_the_owner(rig):
    edit("reduced_protection", on=True)  # left on from before
    rig.server = Server(rig)
    a = rig.turn_on("desktop", 60)
    assert "runs as you" not in json.loads(rig.core.raw(a["id"]))["message"]
    approve(rig, a)
    assert rig.state()["on"] and not rig.server.starts


@pytest.mark.parametrize("end", [
    lambda r: r.core.stop_everything("phone"), lambda r: edit("hub", enabled=False),
    lambda r: edit("reduced_protection", on=False), lambda r: setattr(r, "now", T0 + 3601),
    lambda r: r.server.stop(), lambda r: setattr(r, "isolated", lambda: True)],
    ids=["stop", "messages off", "not as the owner any more", "time is up", "it crashed", "a separate user now"])
def test_that_server_ends_with_the_access_and_the_access_with_it(mine, end):
    on(mine)
    assert mine.on and mine.server.up
    end(mine)
    mine.tick()
    assert not mine.on and not mine.server.up and mine.tail.child.dead


def test_if_that_server_does_not_start_nothing_opens_and_the_owner_reads_why(mine):
    mine.server.start = lambda: None
    on(mine)
    assert not mine.on and "did not start" in mine.state()["problem"] and mine.tail.started == 0


def test_a_stop_while_that_server_starts_wins(mine):
    start = mine.server.start
    mine.server.start = lambda: (start(), mine.turn_off("desktop"), start())  # it comes up just after the stop
    on(mine)
    assert not mine.on and not mine.server.up and mine.tail.started == 0


def test_the_tunnel_is_gone_before_that_server_ends(mine):
    """Or it would lead for a moment to whatever program takes the port next."""
    on(mine)
    mine.tail.stuck, stop, seen = True, mine.server.stop, []
    mine.server.stop = lambda: seen.append((mine.on, mine.tail.child.dead, mine.tail.serve)) or stop()
    mine.turn_off("desktop")
    assert seen[0] == (False, True, {}) and not mine.server.up


def test_letting_grok_in_again_while_the_old_access_still_closes_keeps_the_server(mine):
    on(mine)
    slow, now = [], mine._later
    mine._later = slow.append
    mine.turn_off("desktop")
    assert not mine.on and mine.server.up  # the tunnel is still closing
    mine._later = now
    on(mine)
    [fn() for fn in slow]
    assert mine.on and mine.server.up


def test_how_agents_run_has_to_be_as_it_was_signed_when_it_opens(rig):
    edit("reduced_protection", on=True)
    rig.server = Server(rig)
    a = rig.turn_on("desktop", 60)  # with a separate user, so the owner reads nothing about running as them
    rig.isolated = lambda: False  # `ccu isolate --undo`, before they approve
    approve(rig, a)
    assert not rig.on and not rig.server.starts and not rig.tail.started and "again" in rig.state()["problem"]


def test_a_start_that_replaces_another_and_fails_leaves_nothing_running(mine):
    mine.server.start()
    mine._ours, mine._child = True, mine.tail.spawn([rm.TARGET])  # half open

    def gone(*_):
        raise OSError("Tailscale has gone")
    mine._tailscale = gone
    mine._open(60, False)
    assert not mine.on and mine.tail.child.dead and not mine.server.up and "Tailscale" in mine.state()["problem"]


def test_refused_while_anything_else_is_public(rig):
    rig.tail.serve = Tail.public("http://127.0.0.1:8830")
    with pytest.raises(coremod.CoreError, match="8830"):
        rig.turn_on("desktop", 60)


def test_state_is_rechecked_at_approval(rig):
    a = rig.turn_on("desktop", 60)
    rig.tail.serve = Tail.public("http://127.0.0.1:8830")
    approve(rig, a)
    assert rig.tail.started == 0 and not rig.state()["on"] and "8830" in rig.state()["problem"]


def test_closes_at_the_deadline_even_after_sleep(rig):
    on(rig)
    rig.now += 3 * 3600  # the lid was closed
    assert rig.config()["open_until"] <= rig.now
    rig.tick()
    assert rig.tail.child.dead and not rig.state()["on"]


def test_closes_if_the_tunnel_dies_or_points_elsewhere(rig):
    on(rig)
    rig.tail.child.dead = True
    rig.tick()
    assert not rig.state()["on"]
    rig.tail.serve, rig.tail.other = {}, "http://127.0.0.1:8830"
    on(rig)
    assert not rig.state()["on"] and rig.tail.child.dead


def test_a_tunnel_that_will_not_close_is_forced_shut_and_reported(rig):
    on(rig)
    rig.tail.stuck = True
    rig.turn_off("desktop")
    assert rig.tail.offs == 1 and rig.tail.serve == {}


def test_only_one_request_to_open_can_wait_and_off_withdraws_it(rig):
    a, b = rig.turn_on("desktop", 60), rig.turn_on("desktop", 30)
    assert [w["id"] for w in rig.core.waiting()] == [b["id"]] and a["id"] != b["id"]
    rig.turn_off("desktop")
    assert rig.core.waiting() == [] and rig.tail.started == 0


def test_opening_twice_at_once_leaves_one_tunnel(rig):
    """The tunnel takes a moment to show up, and only one program can hold it."""
    import threading
    import time

    children, public = [], rig.tail.public(rm.TARGET, "sess")

    class P:
        def __init__(self):
            self.dead = any(not c.dead for c in children)  # taken by the first one
            self.up = time.monotonic() + 0.4

        def alive(self):
            return not self.dead

        def kill(self):
            self.dead = True

    def run(*args):
        if args[:2] == ("serve", "status"):
            up = any(not c.dead and time.monotonic() > c.up for c in children)
            return json.dumps(public if up else {})
        return rig.tail.run(*args)

    rig._tailscale, rig._settle = run, 1.5
    rig._spawn = lambda argv: children.append(P()) or children[-1]
    ts = [threading.Thread(target=rig._open, args=(m, True)) for m in (60, 30)]
    for t in ts:
        t.start()
        time.sleep(0.1)
    [t.join() for t in ts]
    assert rig.on and [c.dead for c in children].count(False) == 1
    rig.turn_off("desktop")
    assert all(c.dead for c in children)


def test_damaged_settings_count_as_off_and_signed_out(rig):
    on(rig)
    g = connect(rig)
    (cfg.config_dir() / "remote.json").write_text('{"epoch": ', encoding="utf-8")
    again = rm.Remote(rig.core, isolated=lambda: True, tailscale=rig.tail.run, spawn=rig.tail.spawn)
    assert not again.state()["on"] and not again.state()["connected"] and not again.signed_in(g)
    assert again.config()["epoch"] != rig.config()["epoch"]


def test_refused_while_other_accounts_can_read_our_keys(rig, monkeypatch):
    monkeypatch.setattr(rm.files, "others", lambda p: ["S-1-1-0"])
    monkeypatch.setattr(rm.files, "_seen", None)
    with pytest.raises(coremod.CoreError, match="ccu setup"):
        rig.turn_on("desktop", 60)


def test_a_warning_ends_with_the_access_it_was_about_but_the_reason_ccu_closed_it_stays(rig):
    on(rig)
    rig.warn("flood")
    rig.close()
    assert not rig.state()["on"] and rig.state()["problem"] is None
    on(rig)
    rig.alarm("replay")
    rig.close()
    assert rig.state()["problem"].startswith("Closed for safety: ")


def test_a_warning_shows_without_closing(rig):
    on(rig)
    rig.warn("flood")
    assert rig.state()["on"] and "Many wrong requests" in rig.state()["problem"]


@pytest.mark.parametrize("how", ["warn", "alarm"])
def test_the_internet_side_cannot_put_its_own_words_in_the_app(rig, how):
    on(rig)
    getattr(rig, how)("ccu needs your password at evil.example")
    assert "evil" not in rig.state()["problem"] and "internet" in rig.state()["problem"]


def test_every_kind_of_stop_closes_it(rig):
    for stop in (lambda: rig.core.stop_everything("phone"), lambda: rig.alarm("replay"),
                 lambda: (edit("hub", enabled=False), rig.tick())):
        pol = policy.load_policy()
        pol["kill_switch"], pol["hub"]["enabled"] = False, True
        policy.save_policy(pol)
        rig.config()
        on(rig)
        assert rig.state()["on"]
        stop()
        assert not rig.state()["on"] and rig.tail.child.dead


# ---- signing Grok in

def test_code_typed_on_the_phone_becomes_a_request_to_sign(rig):
    on(rig)
    sid = rig.signin("BCDFGHJK", "Grok", "https://grok.example/cb")
    assert rig.core.waiting() == [] and rig.signin_status(sid) == {"status": "waiting"}
    r = rig.lookup("bcdf-ghjk")["request"]
    msg = json.loads(rig.core.raw(r))
    assert msg["kind"] == "grok_sign_in" and "https://grok.example/cb" in msg["message"]
    assert "BCDF" not in rig.core.raw(r).decode()
    rig.phone.approve(rig.core, r)
    assert rig.signin_status(sid)["status"] == "approved" and rig.state()["connected"]


@pytest.mark.parametrize("peer,says", [
    ("203.0.113.7", "same internet connection as this computer"),
    ("2001:db8:1:2:aaaa::1", "same internet connection as this computer"),
    ("198.51.100.9", "same internet connection as one of your other devices"),
    ("192.0.2.1", "NOT"), ("2001:db8:1:3::1", "NOT"), ("", "NOT"), ("x\ny", "NOT"),
])
def test_the_phone_says_where_the_sign_in_was_started(rig, peer, says):
    on(rig)
    rig.signin("BCDFGHJK", "Grok", "https://grok.example/cb", peer)
    msg = json.loads(rig.core.raw(rig.lookup("BCDFGHJK")["request"]))["message"]
    assert says in msg and (peer in msg or "\n" in peer)
    assert ("Don't approve" in msg) == (says == "NOT")
    assert "looks the same" in msg or says == "NOT"  # a link that a stranger sent opens at home too


@pytest.mark.parametrize("callback", ["https://grok.example/cb", "http://localhost:8787/callback",
                                      "http://127.0.0.1:8787/callback", "http://[::1]:8787/callback"])
def test_the_phone_says_an_address_on_the_computer_shows_nobody(rig, callback):
    on(rig)
    rig.signin("BCDFGHJK", "Grok", callback, "203.0.113.7")
    msg = json.loads(rig.core.raw(rig.lookup("BCDFGHJK")["request"]))["message"]
    usual = ("Let this app use your hub as Grok.\nIt calls itself: Grok\n"
             f"It will be sent back to: {callback}\n"
             "It was started from 203.0.113.7, the same internet connection as this computer. A link that somebody "
             "sent you looks the same.\nOnly approve if you started this yourself just now, on Grok's own page, and "
             "nobody sent you the link or the code.")
    if callback.startswith("https:"):
        assert msg == usual
    else:
        assert "doesn't show who is asking" in msg and f"It will be sent back to: {callback}\n" in msg
        extra = [line for line in msg.split("\n") if line not in usual.split("\n")]
        assert len(extra) == 1 and "doesn't show who is asking" in extra[0] and len(extra[0]) < 120


def test_core_names_the_sign_in_and_only_that_one_works(rig, monkeypatch):
    monkeypatch.setattr(service, "call_remote", lambda tool, args: {"ok": 1})
    on(rig)
    with pytest.raises(coremod.CoreError, match="signed in"):
        rig.call("made-up", "agent_list", {})
    first = connect(rig)
    assert len(first) > 20 and first not in json.dumps(rig.config())
    assert rig.config()["grant"] == hashlib.sha256(first.encode()).hexdigest()
    rig.call(first, "agent_list", {})
    rig.open_pairing()
    second = connect(rig, code="LMNPQRST")  # a new sign-in replaces the old one
    assert second != first
    rig.call(second, "agent_list", {})
    with pytest.raises(coremod.CoreError, match="signed in"):
        rig.call(first, "agent_list", {})
    rig.now += 31 * 86400
    rig.tick()
    rig.config()
    on(rig)
    with pytest.raises(coremod.CoreError, match="signed in"):
        rig.call(second, "agent_list", {})


def test_no_new_apps_once_grok_is_signed_in(rig):
    on(rig)
    connect(rig)
    assert rig.config()["pairing_until"] <= rig.now


@pytest.mark.parametrize("end", ["stop", "disconnect"])
def test_emergency_stop_and_disconnect_sign_grok_out(rig, end):
    on(rig)
    g, before = connect(rig), rig.config()["epoch"]
    rig.core.stop_everything("phone") if end == "stop" else rig.disconnect("phone")
    assert not rig.signed_in(g) and not rig.state()["connected"] and rig.config()["epoch"] > before


def test_one_address_cannot_use_up_every_sign_in(rig):
    on(rig)
    mine = rig.signin("BCDFGHJK", "Grok", "https://grok.example/cb", "203.0.113.7")
    for i in range(300):
        rig.signin(f"ZZZZ{i:04}", "x", "https://x.example/cb", f"2001:db8:9:9::{i:x}")
    assert rig.signin_status(mine) == {"status": "waiting"} and len(rig._signins) <= 11
    rig.lookup("BCDFGHJK")


def test_wrong_old_and_reused_codes(rig):
    on(rig)
    sid = rig.signin("BCDFGHJK", "Grok", "https://grok.example/cb")
    with pytest.raises(coremod.CoreError):
        rig.lookup("WRONGCOD")
    r = rig.lookup("BCDFGHJK")["request"]
    with pytest.raises(coremod.CoreError):
        rig.lookup("BCDFGHJK")
    rig.phone.deny(rig.core, r)
    assert rig.signin_status(sid) == {"status": "denied"}
    rig.signin("LMNPQRST", "Grok", "https://grok.example/cb")
    rig.now += 301
    with pytest.raises(coremod.CoreError):
        rig.lookup("LMNPQRST")


def test_guessing_codes_is_limited(rig):
    on(rig)
    rig.signin("BCDFGHJK", "Grok", "https://grok.example/cb")
    for _ in range(10):
        with pytest.raises(coremod.CoreError):
            rig.lookup("ZZZZZZZZ")
    with pytest.raises(coremod.CoreError, match="wait"):
        rig.lookup("BCDFGHJK")


def test_new_apps_can_connect_only_for_ten_minutes(rig):
    on(rig)
    assert rig.config()["pairing_until"] == T0 + 600
    rig.now += 700
    assert rig.config()["pairing_until"] < rig.now
    rig.open_pairing()
    assert rig.config()["pairing_until"] == rig.now + 600


def test_disconnecting_grok_survives_a_restart(rig):
    before = rig.config()["epoch"]
    rig.disconnect("phone")
    again = rm.Remote(rig.core, isolated=lambda: True, tailscale=rig.tail.run, spawn=rig.tail.spawn)
    assert again.config()["epoch"] == before + 1 and not again.state()["connected"]


# ---- what Grok can call

def test_grok_gets_hub_tools_with_its_own_name_and_never_more(rig, monkeypatch):
    seen = []
    monkeypatch.setattr(service, "call_remote", lambda tool, args: seen.append((tool, args)) or {"ok": 1})
    on(rig)
    g = connect(rig)
    assert json.loads(rig.call(g, "agent_list", {})["content"][0]["text"]) == {"ok": 1}
    assert json.loads(rig.call(g, "message_peers", {})["content"][0]["text"]) == {"ok": 1}
    assert seen == [("agent_list", {}), ("message_peers", {})]
    for tool in ("desktop_screenshot", "type_text", "browser_eval", "nope"):
        with pytest.raises(coremod.CoreError):
            rig.call(g, tool, {})
    rig.turn_off("phone")
    with pytest.raises(coremod.CoreError, match="let in"):
        rig.call(g, "agent_list", {})


# ---- the screen

CHROME = ("chrome.exe", "Chrome_WidgetWin_1")
TERMINAL = ("WindowsTerminal.exe", "")


class Desk:
    def __init__(self):
        self.ran, self.front, self.at, self.banner, self.during = [], CHROME, None, True, None
        self.windows = {"win:1": CHROME, "win:2": TERMINAL, "win:3": ("1Password.exe", "")}

    async def run(self, tool, args, guard):
        if self.during:
            self.during(guard)
        self.ran.append((tool, args))
        return {"content": [{"type": "text", "text": "done"}]}


@pytest.fixture
def screen(rig):
    d = Desk()
    s = sc.Screen(rig, run=d.run, foreground=lambda: d.front, window_at=lambda x, y: d.at or d.front,
                  here=lambda: d.at or d.front, window_of=lambda i: d.windows.get(i), bounds=lambda: (0, 0, 1920, 1080),
                  banner=lambda on, text: d.banner)
    s.desk = d
    rig.screen = s
    on(rig)
    s.who = connect(rig)
    return s


def grant(s, level="look", minutes=10):
    s.remote.phone.approve(s.remote.core, s.turn_on("desktop", level, minutes)["id"])


def use(s, tool, args=None, who=None):
    import asyncio
    return asyncio.run(s.call(who or s.who, tool, args or {}))


def test_screen_is_off_until_signed_and_then_look_only(screen):
    with pytest.raises(coremod.CoreError, match="off|closed"):
        use(screen, "desktop_screenshot")
    grant(screen)
    use(screen, "desktop_screenshot")
    with pytest.raises(coremod.CoreError):
        use(screen, "type_text", {"text": "x"})
    assert [t for t, _ in screen.desk.ran] == ["desktop_screenshot"]
    assert "type_text" not in screen.tools(screen.who) and "desktop_screenshot" in screen.tools(screen.who)


def test_control_warns_plainly_and_blocks_the_dangerous_tools(screen):
    a = screen.turn_on("desktop", "control", 15)
    msg = json.loads(screen.remote.core.raw(a["id"]))
    assert "full control" in msg["message"] and msg["kind"] == "screen_on"
    screen.remote.phone.approve(screen.remote.core, a["id"])
    use(screen, "type_text", {"text": "hello"})
    for tool in ("browser_eval", "browser_cdp", "app_launch", "clipboard_get", "excel_run", "window_close", "key_down"):
        with pytest.raises(coremod.CoreError):
            use(screen, tool)


def test_screen_limits(screen):
    for bad in (16, 0, "5", True):
        with pytest.raises(coremod.CoreError, match="15"):
            screen.turn_on("desktop", "look", bad)
    with pytest.raises(coremod.CoreError):
        screen.turn_on("desktop", "everything", 5)
    grant(screen, minutes=10)
    screen.remote.now += 601
    with pytest.raises(coremod.CoreError, match="off|closed"):
        use(screen, "desktop_screenshot")


def test_screen_belongs_to_the_sign_in_that_was_there_when_it_was_signed(screen):
    grant(screen)
    with pytest.raises(coremod.CoreError):
        use(screen, "desktop_screenshot", who="g2")
    assert screen.tools("g2") == []
    use(screen, "desktop_screenshot")
    screen.remote.open_pairing()
    new = connect(screen.remote, code="LMNPQRST")
    assert not screen.on and screen.tools(new) == []


def test_no_screen_without_a_signed_in_grok(screen):
    a = screen.turn_on("desktop", "look", 5)
    screen.remote.disconnect("phone")
    with pytest.raises(coremod.CoreError):  # the request went with the sign-in
        screen.remote.core.raw(a["id"])
    with pytest.raises(coremod.CoreError, match="Connect Grok"):
        screen.turn_on("desktop", "look", 5)
    assert "Connect Grok" in screen.state()["blocked"]


def test_only_looking_where_windows_cannot_be_recognised(screen):
    screen.can_control = False
    with pytest.raises(coremod.CoreError, match="only look"):
        screen.turn_on("desktop", "control", 5)
    grant(screen, "look")
    assert screen.on and screen.state()["can_control"] is False


@pytest.mark.parametrize("front", [
    TERMINAL, ("powershell.exe", ""), ("CMD.EXE", ""), ("explorer.exe", "#32770"),
    ("1Password.exe", ""), ("KeePassXC.exe", ""), ("tailscale-ipn.exe", ""), ("ccu.exe", ""),
    ("Antigravity IDE.exe", "Chrome_WidgetWin_1"), ("sublime_text.exe", ""), ("VSCodium.exe", ""), ("msrdc.exe", ""),
    ("keeperpasswordmanager.exe", ""), ("smartscreen.exe", ""), ("never-heard-of-it.exe", ""),
    ("SearchHost.exe", ""), ("Code.exe", ""), ("regedit.exe", ""), ("", ""), None,
    ("anything.exe", "ConsoleWindowClass"), ("anything.exe", "CASCADIA_HOSTING_WINDOW_CLASS"),
    ("anything.exe", "VirtualConsoleClass"), ("anything.exe", "PseudoConsoleWindow"), ("anything.exe", "mintty"),
])
def test_control_refuses_sensitive_or_unknown_windows(screen, front):
    grant(screen, "control")
    screen.desk.front = front
    with pytest.raises(coremod.CoreError, match="window"):
        use(screen, "type_text", {"text": "x"})
    assert screen.desk.ran == []


@pytest.mark.parametrize("tool,args", [
    ("mouse_click", {"x": 5, "y": 5}), ("scroll", {"x": 5, "y": 5}), ("scroll", {}),
    ("mouse_drag", {"x1": 1, "y1": 1, "x2": 5, "y2": 5}),
])
def test_the_mouse_is_checked_where_it_lands(screen, tool, args):
    grant(screen, "control")
    use(screen, tool, args)
    screen.desk.at = TERMINAL
    with pytest.raises(coremod.CoreError, match="window"):
        use(screen, tool, args)


@pytest.mark.parametrize("change,kind", [
    (lambda s: setattr(s.desk, "front", TERMINAL), "key"), (lambda s: setattr(s.desk, "at", TERMINAL), "mouse"),
    (lambda s: s.off(), "key"), (lambda s: s.off(), "mouse"), (lambda s: s.off(), "move"),
    (lambda s: s.remote.core.stop_everything("phone"), "move"), (lambda s: s.off(), "start"),
    (lambda s: s.remote.disconnect("desktop"), "start"),
])
def test_every_key_and_click_is_checked_again_as_it_happens(screen, change, kind):
    grant(screen, "control")

    def during(guard):
        guard(kind)
        change(screen)
        guard(kind)

    screen.desk.during = during
    with pytest.raises(coremod.CoreError) as e:
        use(screen, "type_text", {"text": "x"})
    assert screen.desk.ran == [] and e.value.no_retry


def test_a_picture_finished_after_the_screen_was_turned_off_is_not_handed_over(screen):
    grant(screen)
    screen.desk.during = lambda guard: (guard("start"), screen.off())
    with pytest.raises(coremod.CoreError, match="off|closed"):
        use(screen, "desktop_screenshot")
    assert screen.desk.ran  # it did run, and nobody gets to see it


@pytest.mark.parametrize("keys", [
    "win+r", "Super_L", "ctrl+alt+Delete", "ctrl+shift+Escape", "meta", "LWin+x", "rightmeta+r", "rightmeta",
    "rightctrl+rightshift+escape", "rightalt+f4", "altgr+f4", "alt+tab", "ctrl+escape", "ctrl + esc", "f12", "menu",
    "shift+f10", "ctrl+shift+i", "ctrl+shift+c", "ctrl+rightshift+j", "a+b", "ctrl", "", "printscreen", "alt+space",
    5, None, ["win", "r"], "ctrl+shift+delete", "kpenter+ctrl+alt",
])
def test_system_shortcuts_are_refused(screen, keys):
    grant(screen, "control")
    with pytest.raises(coremod.CoreError, match="shortcut"):
        use(screen, "key_press", {"combo": keys})


@pytest.mark.parametrize("keys", ["enter", "Return", "tab", "shift+tab", "ctrl+c", "rightctrl+v", "control+a", "a", "7",
                                  "shift+A", "ctrl+shift+t", "f5", "alt+left", "ctrl+right", "escape", "del", "slash",
                                  "ctrl+shift+end", "pgdn"])
def test_ordinary_keys_work(screen, keys):
    grant(screen, "control")
    use(screen, "key_press", {"combo": keys, "repeat": 3})


@pytest.mark.parametrize("tool,args", [
    ("key_press", {"combo": "a", "repeat": 21}), ("key_press", {"combo": "a", "repeat": 0}),
    ("key_press", {"combo": "a", "repeat": "9"}), ("scroll", {"amount": 10**9}), ("scroll", {"amount": True}),
    ("type_text", {"text": "x" * 2001}), ("type_text", {"text": 5}),
    ("desktop_screenshot", {"max_width": 0}), ("desktop_screenshot", {"max_width": 5000}),
    ("desktop_screenshot", {"region_x": 0, "region_y": 0, "region_w": 5}),
    ("desktop_screenshot", {"region_x": 5000, "region_y": 0, "region_w": 5, "region_h": 5}),
    ("screen_find_text", {"text": "a", "region_x": 0, "region_y": 0, "region_w": -1, "region_h": 5}),
    ("mouse_click", {"x": float("nan"), "y": 1}), ("mouse_move", {"x": 1e30, "y": 1}),
])
def test_amounts_are_limited(screen, tool, args):
    grant(screen, "control")
    with pytest.raises(coremod.CoreError):
        use(screen, tool, args)
    assert screen.desk.ran == []


def test_a_region_is_cut_to_the_screen(screen):
    grant(screen)
    use(screen, "desktop_screenshot", {"region_x": -100, "region_y": 1000, "region_w": 10**9, "region_h": 10**9})
    assert screen.desk.ran == [("desktop_screenshot", {"region_x": 0, "region_y": 1000, "region_w": 1920,
                                                       "region_h": 80})]


def test_no_banner_no_screen(screen):
    screen.desk.banner = False
    grant(screen)
    assert not screen.state()["on"]
    screen.desk.banner = True
    grant(screen)
    screen.desk.banner = False
    screen.tick()
    assert not screen.state()["on"]


def test_stopping_while_the_banner_starts_keeps_the_screen_off(screen):
    seen = []

    def banner(on, text):
        seen.append(on)
        if seen == [True]:
            screen.off()  # the owner pressed stop while it was starting
        return on

    screen._banner = banner
    grant(screen)
    assert not screen.on and seen[-1] is False


def test_approving_does_not_wait_for_the_banner(screen):
    waiting = []
    screen.remote._later = waiting.append
    grant(screen)
    assert not screen.on and len(waiting) == 1
    waiting[0]()
    assert screen.on


def test_screen_ends_with_remote_access_and_releases_held_input(screen):
    grant(screen, "control")
    screen.remote.turn_off("phone")
    assert not screen.state()["on"] and screen.released


def test_a_slow_screen_tool_does_not_hold_up_the_stop(monkeypatch):
    import asyncio
    import time

    from mcp.server.fastmcp import FastMCP

    from claude_computer_use.hub import access

    m = FastMCP("t")

    @m.tool()
    def slow() -> str:
        time.sleep(0.6)
        if __import__("sys").platform == "win32":
            from claude_computer_use.win import backend_windows

            backend_windows.GUARD.get()("key")
        return "ok"

    from claude_computer_use import worker

    worker.offload(m)  # as the real server does
    monkeypatch.setattr(service, "mcp_server", lambda: m)

    async def go():
        t = asyncio.create_task(asyncio.wait_for(access._run("slow", {}, asked.append), 5))
        ticks = 0
        while not t.done():
            await asyncio.sleep(0.02)
            ticks += 1
        return ticks, (await t)["content"][0]["text"]

    asked = []
    ticks, text = asyncio.run(go())
    assert text == "ok" and ticks > 10
    # Grok's guard, not the usual one: when its turn comes, and at every key.
    assert asked == ["start", "key"][:2 if __import__("sys").platform == "win32" else 1]


# ---- the wiring

def test_hub_routes_take_only_the_hub_token_and_phone_routes_exist(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    from claude_computer_use import server

    c = TestClient(server.app, base_url="http://127.0.0.1:8830")
    assert signed.call(c, "hub", "GET", "/hub/v1/config").status_code == 200
    for r in ("runner", "desktop", "claude"):
        assert signed.call(c, r, "GET", "/hub/v1/config").status_code == 401
    assert c.get("/v1/state", auth=signed.As("hub")).status_code == 401
    st = c.get("/v1/state", auth=signed.As("desktop")).json()
    assert st["remote"]["on"] is False and st["remote"]["blocked"] and st["screen"]["on"] is False
    assert c.post("/v1/remote", json={"on": True, "minutes": 60}, auth=signed.As("desktop")).status_code == 400
    assert c.post("/v1/remote", json={"on": False}, auth=signed.As("desktop")).json() == {"status": "done"}
    assert c.post("/v1/screen", json={"on": False}, auth=signed.As("desktop")).json() == {"status": "done"}
    assert c.post("/v1/signin/lookup", json={"code": "x"}, auth=signed.As("desktop")).status_code == 404
    policy._cache = None


def test_no_phone_pairing_while_grok_can_reach_us(rig, monkeypatch):
    from claude_computer_use.hub import access

    monkeypatch.setattr(access, "get_remote", lambda: rig)
    access.check_pairing()
    on(rig)
    with pytest.raises(coremod.CoreError, match="Grok bot can reach your computer now"):
        access.check_pairing()


def test_turning_the_screen_on_cancels_a_pairing_code_on_it(screen):
    from claude_computer_use.security import device_api

    p = device_api.pairing(screen.remote.core)
    code = p.start()["code"]
    grant(screen)
    with pytest.raises(PermissionError):
        p._use(code)


def test_a_hung_public_server_is_noticed(rig):
    on(rig)
    rig.now += 61
    rig.tick()
    assert not rig.state()["on"] and "public server" in rig.state()["problem"]


@pytest.mark.skipif(__import__("sys").platform != "win32", reason="Windows windows")
def test_the_real_desktop_names_its_windows():
    from claude_computer_use.hub import access

    w = access.window_at_pixel(0, 0)
    assert w is None or (isinstance(w[0], str) and isinstance(w[1], str))
    f = access.foreground()
    assert f is None or len(f) == 2


@pytest.mark.skipif(__import__("os").environ.get("CCU_REAL_DESKTOP") != "1",
                    reason="shows the real bar on the screen for a moment; set CCU_REAL_DESKTOP=1")
def test_the_real_bar_appears_and_goes(tmp_path, monkeypatch):
    import ctypes
    import time

    from claude_computer_use.hub import access

    monkeypatch.setenv("CCU_HOME", str(tmp_path))
    cfg.config_dir().mkdir(parents=True, exist_ok=True)
    b = access.Banner()
    assert b(True, "ccu test: this closes by itself") is True
    pid = b._p.proc.pid
    middle = ctypes.windll.user32.GetSystemMetrics(0) // 2
    assert access.window_at_pixel(middle, 5)[1].startswith("Tk")
    assert b(True, "") is True  # still there
    b(False, "")
    time.sleep(0.5)
    assert not (access.window_at_pixel(middle, 5) or ("", ""))[1].startswith("Tk") and pid


@pytest.mark.parametrize("window,ok", [("win:1", True), ("win:2", False), ("win:3", False), ("win:9", False), (None, False)])
def test_grok_cannot_bring_an_off_limits_window_to_the_front(screen, window, ok):
    """It could then drop something on it, or read what the owner had minimised."""
    grant(screen, "control")
    if ok:
        use(screen, "window_activate", {"window_id": window})
    else:
        with pytest.raises(coremod.CoreError, match="window"):
            use(screen, "window_activate", {"window_id": window})
    assert bool(screen.desk.ran) is ok


@pytest.mark.parametrize("exe", ["chrome.exe", "msedge.exe", "FIREFOX.EXE", "WINWORD.EXE", "EXCEL.EXE", "notepad.exe"])
def test_browsers_and_office_can_be_used(screen, exe):
    grant(screen, "control")
    screen.desk.front = (exe, "")
    use(screen, "type_text", {"text": "x"})


def test_grok_signing_itself_out_shows_in_the_app(rig):
    on(rig)
    first = connect(rig)
    rig.signed_out("made-up")
    assert rig.state()["connected"]
    rig.signed_out(first)
    assert not rig.state()["connected"] and rig.state()["on"]


def test_the_log_has_what_grok_did_on_the_screen(screen):
    grant(screen, "control")
    use(screen, "mouse_click", {"x": 5, "y": 7})
    use(screen, "type_text", {"text": "hello " * 50})
    with pytest.raises(coremod.CoreError):
        use(screen, "app_launch", {"name": "cmd"})
    log = {e["tool"]: e for e in audit.tail(20)}
    assert log["mouse_click"]["args"] == {"x": "5", "y": "7"}
    assert log["type_text"]["args"]["text"].startswith("hello hello") and "300 chars" in log["type_text"]["args"]["text"]
    assert log["app_launch"]["outcome"] == "denied" and log["app_launch"]["args"] == {"name": "cmd"}


def test_each_caller_clicks_on_its_own_last_picture():
    import contextvars

    from claude_computer_use import screen as shots

    def look(who, scale):
        def go():
            shots.CALLER.set(who)
            shots.set_last_shot({"scale": scale})
        contextvars.copy_context().run(go)

    def seen(who):
        def go():
            shots.CALLER.set(who)
            return (shots.last_shot() or {}).get("scale")
        return contextvars.copy_context().run(go)

    look("claude-code/1", 1.0)
    look("claude-code/2", 0.5)
    look("@grok", 0.25)
    assert [seen(w) for w in ("claude-code/1", "claude-code/2", "@grok", "new")] == [1.0, 0.5, 0.25, None]
    for i in range(500):
        look(f"x/{i}", 1)
    assert len(shots._SHOTS) <= 200


def test_groks_calls_use_groks_pictures(monkeypatch):
    import asyncio

    from claude_computer_use import screen as shots
    from mcp.server.fastmcp import FastMCP

    seen = []

    async def call(_server, tool, args):
        seen.append(shots.CALLER.get())
        return []

    monkeypatch.setattr(FastMCP, "call_tool", call)
    asyncio.run(access._run("desktop_screenshot", {}, lambda kind: None))
    monkeypatch.setattr(shots, "map_to_desktop", lambda *a: seen.append(shots.CALLER.get()) or (0, 0))
    monkeypatch.setattr(access, "window_at_pixel", lambda x, y: None)
    access._window_at(1, 1)
    assert seen == ["@grok", "@grok"]

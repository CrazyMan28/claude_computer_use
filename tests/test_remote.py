"""Turning Grok's access on and off, signing in by code, and screen access."""

import json

import pytest
from starlette.testclient import TestClient

from claude_computer_use import config as cfg
from claude_computer_use.hub import remote as rm
from claude_computer_use.hub import screen as sc
from claude_computer_use.hub import service
from claude_computer_use.security import core as coremod
from claude_computer_use.security import devices, policy
from fakephone import Phone
from policyhelp import edit

T0 = 1_900_000_000.0


class Tail:
    """The tailscale program: what it says is public right now."""

    def __init__(self):
        self.serve, self.started, self.offs, self.stuck, self.other = {}, 0, 0, False, None

    def run(self, *args):
        if args[0] == "status":
            return json.dumps({"BackendState": "Running", "Self": {"DNSName": "pc.tail.ts.net.",
                                                                  "CapMap": {"funnel": None}}})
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


def test_refused_without_isolation_hub_or_public_server(rig):
    rig.isolated = lambda: False
    assert "separate account" in rig.state()["blocked"]
    with pytest.raises(coremod.CoreError, match="separate account"):
        rig.turn_on("desktop", 60)
    rig.isolated = lambda: True
    edit("hub", enabled=False)
    with pytest.raises(coremod.CoreError, match="hub"):
        rig.turn_on("desktop", 60)
    edit("hub", enabled=True)
    rig.now += 60
    with pytest.raises(coremod.CoreError, match="public server"):
        rig.turn_on("desktop", 60)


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


def test_every_kind_of_stop_closes_it(rig):
    for stop in (lambda: rig.core.stop_everything("phone"), lambda: rig.alarm("replayed token"),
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
    assert rig.core.waiting() == [] and rig.signin_status(sid) == "waiting"
    r = rig.lookup("bcdf-ghjk")["request"]
    msg = json.loads(rig.core.raw(r))
    assert msg["kind"] == "grok_sign_in" and "https://grok.example/cb" in msg["message"]
    assert "BCDF" not in rig.core.raw(r).decode()
    rig.phone.approve(rig.core, r)
    assert rig.signin_status(sid) == "approved" and rig.state()["connected"]


def test_wrong_old_and_reused_codes(rig):
    on(rig)
    sid = rig.signin("BCDFGHJK", "Grok", "https://grok.example/cb")
    with pytest.raises(coremod.CoreError):
        rig.lookup("WRONGCOD")
    r = rig.lookup("BCDFGHJK")["request"]
    with pytest.raises(coremod.CoreError):
        rig.lookup("BCDFGHJK")
    rig.phone.deny(rig.core, r)
    assert rig.signin_status(sid) == "denied"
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
    assert json.loads(rig.call("g1", "agent_list", {})["content"][0]["text"]) == {"ok": 1}
    assert seen == [("agent_list", {})]
    for tool in ("desktop_screenshot", "type_text", "browser_eval", "nope"):
        with pytest.raises(coremod.CoreError):
            rig.call("g1", tool, {})
    rig.turn_off("phone")
    with pytest.raises(coremod.CoreError, match="off"):
        rig.call("g1", "agent_list", {})


# ---- the screen

class Desk:
    def __init__(self):
        self.ran, self.front, self.at, self.banner = [], ("chrome.exe", "Chrome_WidgetWin_1"), None, True

    async def run(self, tool, args):
        self.ran.append(tool)
        return {"content": [{"type": "text", "text": "done"}]}


@pytest.fixture
def screen(rig):
    d = Desk()
    s = sc.Screen(rig, run=d.run, foreground=lambda: d.front, window_at=lambda x, y: d.at or d.front,
                  banner=lambda on, text: d.banner)
    s.desk = d
    rig.screen = s
    on(rig)
    rig.call("g1", "agent_list", {}) if False else None
    return s


def grant(s, level="look", minutes=10):
    s.remote.phone.approve(s.remote.core, s.turn_on("desktop", level, minutes)["id"])


def use(s, tool, args=None, who="g1"):
    import asyncio
    return asyncio.run(s.call(who, tool, args or {}))


def test_screen_is_off_until_signed_and_then_look_only(screen):
    with pytest.raises(coremod.CoreError, match="off"):
        use(screen, "desktop_screenshot")
    grant(screen)
    use(screen, "desktop_screenshot")
    with pytest.raises(coremod.CoreError):
        use(screen, "type_text", {"text": "x"})
    assert screen.desk.ran == ["desktop_screenshot"]
    assert "type_text" not in screen.tools("g1") and "desktop_screenshot" in screen.tools("g1")


def test_control_warns_plainly_and_blocks_the_dangerous_tools(screen):
    a = screen.turn_on("desktop", "control", 15)
    msg = json.loads(screen.remote.core.raw(a["id"]))
    assert "full control" in msg["message"] and msg["kind"] == "screen_on"
    screen.remote.phone.approve(screen.remote.core, a["id"])
    use(screen, "type_text", {"text": "hello"})
    for tool in ("browser_eval", "browser_cdp", "app_launch", "clipboard_get", "excel_run", "window_close"):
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
    with pytest.raises(coremod.CoreError, match="off"):
        use(screen, "desktop_screenshot")


def test_screen_belongs_to_one_sign_in(screen):
    grant(screen)
    use(screen, "desktop_screenshot", who="g1")
    with pytest.raises(coremod.CoreError):
        use(screen, "desktop_screenshot", who="g2")
    assert screen.tools("g2") == []


@pytest.mark.parametrize("front", [
    ("WindowsTerminal.exe", ""), ("powershell.exe", ""), ("CMD.EXE", ""), ("explorer.exe", "#32770"),
    ("1Password.exe", ""), ("KeePassXC.exe", ""), ("tailscale-ipn.exe", ""), ("ccu.exe", ""),
    ("SearchHost.exe", ""), ("Code.exe", ""), ("regedit.exe", ""), ("", ""), None,
])
def test_control_refuses_sensitive_or_unknown_windows(screen, front):
    grant(screen, "control")
    screen.desk.front = front
    with pytest.raises(coremod.CoreError, match="window"):
        use(screen, "type_text", {"text": "x"})
    assert screen.desk.ran == []


def test_a_click_is_checked_where_it_lands(screen):
    grant(screen, "control")
    screen.desk.at = ("WindowsTerminal.exe", "")
    with pytest.raises(coremod.CoreError, match="window"):
        use(screen, "mouse_click", {"x": 5, "y": 5})


@pytest.mark.parametrize("keys", ["win+r", "Super_L", "ctrl+alt+Delete", "ctrl+shift+Escape", "meta", "LWin+x"])
def test_system_shortcuts_are_refused(screen, keys):
    grant(screen, "control")
    for tool, args in (("key_press", {"keys": keys}), ("key_down", {"key": keys}), ("browser_key_press", {"x": [keys]})):
        with pytest.raises(coremod.CoreError, match="shortcut"):
            use(screen, tool, args)


def test_no_banner_no_screen(screen):
    screen.desk.banner = False
    grant(screen)
    assert not screen.state()["on"]
    screen.desk.banner = True
    grant(screen)
    screen.desk.banner = False
    screen.tick()
    assert not screen.state()["on"]


def test_screen_ends_with_remote_access_and_releases_held_input(screen):
    grant(screen, "control")
    screen.remote.turn_off("phone")
    assert not screen.state()["on"] and screen.released


# ---- the wiring

def test_hub_routes_take_only_the_hub_token_and_phone_routes_exist(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    from claude_computer_use import server

    c = TestClient(server.app, base_url="http://127.0.0.1:8830")
    h = {r: {"Authorization": f"Bearer {cfg.role_token(r)}"} for r in ("hub", "runner", "desktop", "claude")}
    assert c.get("/hub/v1/config", headers=h["hub"]).status_code == 200
    for r in ("runner", "desktop", "claude"):
        assert c.get("/hub/v1/config", headers=h[r]).status_code == 401
    assert c.get("/v1/state", headers=h["hub"]).status_code == 401
    st = c.get("/v1/state", headers=h["desktop"]).json()
    assert st["remote"]["on"] is False and st["remote"]["blocked"] and st["screen"]["on"] is False
    assert c.post("/v1/remote", json={"on": True, "minutes": 60}, headers=h["desktop"]).status_code == 400
    assert c.post("/v1/remote", json={"on": False}, headers=h["desktop"]).json() == {"status": "done"}
    assert c.post("/v1/screen", json={"on": False}, headers=h["desktop"]).json() == {"status": "done"}
    assert c.post("/v1/signin/lookup", json={"code": "x"}, headers=h["desktop"]).status_code == 404
    policy._cache = None


def test_no_phone_pairing_while_grok_can_reach_us(rig, monkeypatch):
    from claude_computer_use.hub import access

    monkeypatch.setattr(access, "get_remote", lambda: rig)
    access.check_pairing()
    on(rig)
    with pytest.raises(coremod.CoreError, match="remote access"):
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

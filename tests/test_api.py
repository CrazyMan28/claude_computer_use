"""The /v1 API: the desktop app on loopback, the paired phone over TLS."""

import asyncio
import base64
import json
import ssl

import pytest
from starlette.testclient import TestClient

from claude_computer_use import config as cfg
from claude_computer_use.security import core as coremod
from claude_computer_use.security import device_api, listeners, policy
import signed
from fakephone import Phone

LOCAL = {"host": "127.0.0.1:8830"}


@pytest.fixture
def core(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))
    policy._cache = None
    yield coremod.get_core()
    policy._cache = None


@pytest.fixture
def desk(core):
    from claude_computer_use import server

    c = TestClient(server.app, headers=LOCAL)
    c.auth = signed.As("desktop")
    return c


@pytest.fixture
def dev(core):
    return TestClient(device_api.build_app(core), headers={"host": "100.64.0.9:8834"})


def start_pairing(desk):
    r = desk.post("/v1/pair/start")
    assert r.status_code == 200, r.text
    return r.json()


def pair(desk, dev, phone, code=None):
    return dev.post("/v1/pair", json={
        "code": code or start_pairing(desk)["code"], "name": "Pixel",
        "approval_key": phone.public(phone.approval), "session_key": phone.public(phone.session)})


def login(dev, phone, key=None):
    ch = dev.post("/v1/login/challenge", json={"device": phone.id}).json()
    msg = device_api.login_input(ch["computer"], phone.id, ch["challenge"])
    return dev.post("/v1/login", json={"device": phone.id, "challenge": ch["challenge"],
                                       "signature": phone.raw_sign(key or phone.session, msg)})


@pytest.fixture
def phone(desk, dev):
    p = Phone()
    r = pair(desk, dev, p)
    assert r.status_code == 200, r.text
    p.id = r.json()["device"]
    p.auth = {"Authorization": f"Bearer {login(dev, p).json()['token']}"}
    return p


# ---- who gets in

def test_desktop_api_takes_only_the_desktop_token_from_this_computer(desk):
    assert desk.get("/v1/state").status_code == 200
    for role in ("claude", "extension", "hook", "runner", "hub"):
        assert desk.get("/v1/state", auth=signed.As(role)).status_code == 401
    stranger = TestClient(desk.app, headers=LOCAL)  # a token that someone sends could have been overheard
    assert stranger.get("/v1/state", headers={"Authorization": f"Bearer {cfg.role_token('desktop')}"}).status_code == 401
    assert desk.get("/v1/state", headers={"x-forwarded-for": "1.2.3.4"}).status_code == 401
    assert desk.get("/v1/state", headers={"host": "evil.example"}).status_code == 421


def test_browser_pages_cannot_call_the_desktop_api(desk):
    assert desk.post("/v1/stop", headers={"origin": "https://evil.example"}).status_code == 403
    assert policy.load_policy()["kill_switch"] is False


def test_desktop_token_cannot_call_tools(desk):
    assert desk.post("/mcp", json={}).status_code == 401
    assert desk.post("/mcp", json={}, headers={"Authorization": f"Bearer {cfg.role_token('desktop')}"}).status_code == 401


def test_phone_api_needs_a_login(dev, phone):
    assert dev.get("/v1/state").status_code == 401
    assert dev.get("/v1/state", headers={"Authorization": f"Bearer {cfg.role_token('desktop')}"}).status_code == 401
    assert dev.get("/v1/state", headers=phone.auth).status_code == 200


def test_login_rejects_the_wrong_key_and_a_reused_challenge(dev, phone):
    assert login(dev, phone, key=Phone().session).status_code == 401
    ch = dev.post("/v1/login/challenge", json={"device": phone.id}).json()
    body = {"device": phone.id, "challenge": ch["challenge"], "signature": phone.raw_sign(
        phone.session, device_api.login_input(ch["computer"], phone.id, ch["challenge"]))}
    assert dev.post("/v1/login", json=body).status_code == 200
    assert dev.post("/v1/login", json=body).status_code == 401


def test_removed_phone_is_cut_off_at_once(core, dev, phone):
    core.registry.remove(phone.id)
    assert dev.get("/v1/state", headers=phone.auth).status_code == 401


# ---- pairing

def test_pairing_code_works_once(desk, dev, phone):
    code = start_pairing(desk)["code"]
    # A second phone needs the first one's signature.
    r = pair(desk, dev, Phone(), code)
    assert r.status_code == 202
    assert pair(desk, dev, Phone(), code).status_code == 403


def test_pairing_needs_a_live_code(desk, dev, monkeypatch):
    assert pair(desk, dev, Phone(), "guess").status_code == 403
    code = start_pairing(desk)["code"]
    monkeypatch.setattr(device_api.time, "time", lambda: 9e9)
    assert pair(desk, dev, Phone(), code).status_code == 403


def test_wrong_guesses_close_the_pairing_window(desk, dev):
    code = start_pairing(desk)["code"]
    for _ in range(5):
        pair(desk, dev, Phone(), "guess")
    assert pair(desk, dev, Phone(), code).status_code == 403


def test_second_phone_is_added_only_after_the_first_signs(core, desk, dev, phone):
    second = Phone()
    r = pair(desk, dev, second).json()
    assert len(core.registry.list()) == 1
    assert json.loads(core.raw(r["request"]))["kind"] == "pair_phone"
    phone.approve(core, r["request"])
    assert len(core.registry.list()) == 2


def test_the_only_phone_cannot_be_removed_from_the_desktop(core, desk, phone):
    r = desk.post(f"/v1/devices/{phone.id}/remove")
    assert r.status_code == 400 and "only phone" in r.json()["error"]


def test_phones_with_the_same_name_can_be_told_apart_and_one_always_stays(core, desk, dev, phone):
    second = Phone()
    phone.approve(core, pair(desk, dev, second).json()["request"])
    a, b = desk.get("/v1/state").json()["phones"]
    assert a["name"] == b["name"] and a["mark"] != b["mark"]
    asks = [desk.post(f"/v1/devices/{d['id']}/remove").json()["id"] for d in (a, b)]
    for d, rid in zip((a, b), asks):
        assert f"check code {d['mark']}" in json.loads(core.raw(rid))["message"]
    phone.approve(core, asks[1])
    with pytest.raises(coremod.CoreError, match="only phone"):
        phone.approve(core, asks[0])
    assert [d["id"] for d in core.registry.list()] == [a["id"]]


def test_a_code_made_earlier_does_not_pair_while_grok_can_reach_us(core, desk, dev, phone, monkeypatch):
    from claude_computer_use.hub import access

    code = start_pairing(desk)["code"]
    monkeypatch.setattr(access.get_remote(), "_until", 9e12)
    r = pair(desk, dev, Phone(), code)
    assert r.status_code == 400 and "Grok bot can reach your computer now" in r.json()["error"]
    monkeypatch.setattr(access.get_remote(), "_until", 0.0)
    rid = pair(desk, dev, Phone(), code).json()["request"]  # the code was not used up
    monkeypatch.setattr(access.get_remote(), "_until", 9e12)
    with pytest.raises(coremod.CoreError, match="Grok bot can reach your computer now"):
        phone.approve(core, rid)
    assert len(core.registry.list()) == 1


def test_a_phone_name_cannot_break_the_state(core, desk, dev):
    p = Phone()
    r = dev.post("/v1/pair", content=json.dumps({
        "code": start_pairing(desk)["code"], "name": "\ud800\nPixel", "approval_key": p.public(p.approval),
        "session_key": p.public(p.session)}))
    assert r.status_code == 200
    assert desk.get("/v1/state").json()["phones"][0]["name"] == "Pixel"


def test_the_phone_door_answers_only_to_an_address_not_a_name(core, phone):
    app = device_api.build_app(core)
    for host in ("evil.example:8834", "100.64.0.9.evil.example", "", "100.64.0.9:x"):
        assert TestClient(app, headers={"host": host}).post("/v1/login/challenge", json={}).status_code == 421, host
    for host in ("100.64.0.9:8834", "[fd7a:115c:a1e0::1]:8834"):
        assert TestClient(app, headers={"host": host}).post("/v1/login/challenge", json={}).status_code == 200, host


# ---- using it

def test_state_has_the_time_and_changes_can_come_in_one_go(core, desk, phone):
    import time

    assert abs(desk.get("/v1/state").json()["now"] - time.time()) < 5
    r = desk.post("/v1/change", json={"changes": [{"op": "hub", "enabled": True}, {"op": "limits", "runs": 3}]})
    assert r.json()["status"] == "awaiting_approval"
    (w,) = desk.get("/v1/state").json()["requests"]
    assert [c["op"] for c in w["changes"]] == ["hub", "limits"]


def test_phone_reads_exact_bytes_and_approves(core, desk, dev, phone):
    desk.post("/v1/change", json={"op": "lock"})
    rid = desk.post("/v1/change", json={"op": "unlock"}).json()["id"]
    (req,) = dev.get("/v1/state", headers=phone.auth).json()["requests"]
    raw = base64.b64decode(req["raw"])
    assert raw == core.raw(rid)
    r = dev.post(f"/v1/requests/{rid}/resolve", headers=phone.auth,
                 json={"decision": "approve", "signature": phone.sign(phone.approval, "approve", raw)})
    assert r.json() == {"status": "approved"}
    assert desk.get(f"/v1/requests/{rid}").json() == {"status": "approved"}
    assert desk.get("/v1/state").json()["locked"] is False


def test_desktop_can_deny_and_stop_but_never_approve(core, desk, dev, phone):
    desk.post("/v1/change", json={"op": "lock"})
    rid = desk.post("/v1/change", json={"op": "unlock"}).json()["id"]
    assert desk.post(f"/v1/requests/{rid}/resolve", json={"decision": "approve", "signature": ""}).status_code == 404
    assert desk.post(f"/v1/requests/{rid}/deny").json() == {"status": "denied"}
    assert desk.post("/v1/stop").json()["status"] == "done"


def test_phone_stops_everything_without_a_fingerprint(dev, phone):
    assert dev.post("/v1/stop", headers=phone.auth).status_code == 200
    assert policy.load_policy()["kill_switch"] is True


def test_state_never_contains_token_hashes(core, desk, phone):
    r = core.change("cli", {"op": "client_add", "name": "grok", "token_sha256": "c" * 64})
    phone.approve(core, r["id"])
    assert "c" * 64 not in desk.get("/v1/state").text
    assert "approval_key" not in desk.get("/v1/state").text


def test_bad_input_is_a_plain_400(desk):
    for body in ("[]", "nope", '{"op": 5}'):
        r = desk.post("/v1/change", content=body)
        assert r.status_code == 400 and r.json()["error"]


def test_huge_bodies_are_refused(dev):
    assert dev.post("/v1/pair", content=b"x" * 70_000).status_code == 413


def test_events_say_when_something_changed(core):
    async def go():
        gen = device_api.event_stream(core, heartbeat=5)
        assert "ready" in await anext(gen)
        core.stop_everything("phone")
        assert "changed" in await asyncio.wait_for(anext(gen), 1)
        await gen.aclose()

    asyncio.run(go())
    assert core._listeners == []


def test_events_say_when_another_program_finished_a_step(core):
    """`ccu isolate` runs as administrator, in a program of its own. Nothing in this one is told."""
    steps = [{"id": "account", "done": False}]
    core.state_parts["steps"] = lambda: [dict(s) for s in steps]

    async def go():
        gen = device_api.event_stream(core, heartbeat=0.2, look=0.02)
        assert "ready" in await anext(gen)
        assert "still here" in await asyncio.wait_for(anext(gen), 2)  # quiet as long as nothing is new
        steps[0]["done"] = True
        assert "changed" in await asyncio.wait_for(anext(gen), 2)
        assert "still here" in await asyncio.wait_for(anext(gen), 2)
        await gen.aclose()

    asyncio.run(go())


# ---- listener

def test_certificate_is_kept_and_its_fingerprint_matches(core):
    a, b = listeners.certificate(), listeners.certificate()
    assert a == b and len(a.fingerprint) == 64
    ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(a.cert, a.key)


def test_missing_tailscale_never_ends_the_supervisor():
    calls, waits = [], []

    async def go():
        async def sleep(s):
            waits.append(s)
            if len(waits) == 4:
                raise asyncio.CancelledError

        async def serve(ip):
            calls.append(ip)
            raise OSError("in use")

        ips = iter([None, None, "100.64.0.9", None])
        with pytest.raises(asyncio.CancelledError):
            await listeners.supervise(lambda: next(ips), serve, sleep=sleep)

    asyncio.run(go())
    assert calls == ["100.64.0.9"] and waits[1] > waits[0]


def test_device_listener_binds_only_a_tailscale_address():
    for bad in ("0.0.0.0", "192.168.1.5", "8.8.8.8", "127.0.0.1"):
        assert not listeners.is_tailscale(bad)
    assert listeners.is_tailscale("100.64.0.9")


def test_real_tls_socket_serves_the_pinned_certificate_then_stops(core, monkeypatch):
    """The whole listener on a real socket (loopback standing in for Tailscale)."""
    import hashlib
    import socket

    monkeypatch.setattr(listeners, "is_tailscale", lambda h: True)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    up = [True]

    def fetch():
        ctx = ssl._create_unverified_context()
        with socket.create_connection(("127.0.0.1", port), 3) as raw, ctx.wrap_socket(raw) as tls:
            seen = hashlib.sha256(tls.getpeercert(True)).hexdigest()
            tls.sendall(b"GET /v1/state HTTP/1.1\r\nHost: 100.64.0.9\r\nConnection: close\r\n\r\n")
            return seen, tls.recv(200)

    async def go():
        task = asyncio.create_task(listeners.serve_device(
            device_api.build_app(core), "127.0.0.1", port,
            find_ip=lambda: "127.0.0.1" if up[0] else None, every=0.1))
        for _ in range(50):
            await asyncio.sleep(0.05)
            try:
                seen, reply = await asyncio.to_thread(fetch)
                break
            except OSError:
                continue
        up[0] = False
        await asyncio.wait_for(task, 10)
        return seen, reply

    seen, reply = asyncio.run(go())
    assert seen == listeners.certificate().fingerprint
    assert reply.startswith(b"HTTP/1.1 401")


@pytest.mark.parametrize("door", ["desktop", "phone"])
@pytest.mark.parametrize("file", [b"clients: [unclosed", b"\xff\xfe\x00bad", b"- a\n- b\n", b"clients: 5\n", "busy"])
def test_the_stop_button_works_when_the_permissions_cannot_be_read(desk, dev, phone, monkeypatch, door, file):
    c = desk
    if door == "phone":
        c = TestClient(dev.app, headers={"host": "100.64.0.9:8834",
                                         "Authorization": f"Bearer {login(dev, phone).json()['token']}"})
    if file == "busy":
        def busy():
            raise PermissionError("another program has it open")

        monkeypatch.setattr(policy, "_load", busy)
    else:
        policy.policy_file().write_bytes(file)
        policy._cache = None
    r = c.post("/v1/stop")
    assert r.status_code == 200 and r.json()["status"] == "done" and policy.locked()
    assert c.get("/v1/state").json()["locked"] is True
    assert file == "busy" or policy.policy_file().read_bytes() == file
    policy._forced = ""


def test_a_strange_name_is_still_refused_when_the_permissions_cannot_be_read(desk):
    policy.policy_file().parent.mkdir(parents=True, exist_ok=True)
    policy.policy_file().write_bytes(b"clients: [unclosed")
    policy._cache = None
    assert desk.post("/v1/stop", headers={"host": "evil.example"}).status_code == 421
    assert not policy.forced()

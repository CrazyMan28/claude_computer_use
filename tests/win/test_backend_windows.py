"""Linux-runnable tests for the isolated Windows backend (Win32 absent).

Run:  env -u PYTHONPATH computer-use/.venv/bin/python -m pytest windows/engine/tests -q
"""

from __future__ import annotations

import importlib
import json
import os
import sys

import pytest

from claude_computer_use.win import backend_windows as bw


# ---------------------------------------------------------------------------
# (a) absolute-coordinate normalization math  (desktop px -> 0..65535)
# ---------------------------------------------------------------------------
def test_normalize_endpoints_single_monitor():
    virt = (0, 0, 1920, 1080)
    assert bw._normalize_abs(0, 0, virt) == (0, 0)
    # last pixel maps to exactly ABS_MAX
    assert bw._normalize_abs(1919, 1079, virt) == (65535, 65535)


def test_normalize_interior_matches_convention():
    virt = (0, 0, 1920, 1080)
    gx, gy = 960, 540
    expect = (
        round(gx * 65535 / 1919),
        round(gy * 65535 / 1079),
    )
    assert bw._normalize_abs(gx, gy, virt) == expect


def test_normalize_multi_monitor_negative_origin():
    # Virtual desktop spanning a left monitor at x=-1920: origin maps to 0,
    # far-right pixel to ABS_MAX.
    virt = (-1920, 0, 3840, 1080)
    assert bw._normalize_abs(-1920, 0, virt) == (0, 0)
    assert bw._normalize_abs(1919, 1079, virt) == (65535, 65535)


def test_normalize_clamps_out_of_range():
    virt = (0, 0, 1920, 1080)
    assert bw._normalize_abs(-50, -50, virt) == (0, 0)
    assert bw._normalize_abs(9999, 9999, virt) == (65535, 65535)


# ---------------------------------------------------------------------------
# (b) VK-table completeness  (every input._resolve_combo key has a VK mapping)
# ---------------------------------------------------------------------------
def test_vk_table_covers_every_engine_key_name():
    from claude_computer_use import input as engine_input

    missing = sorted(set(engine_input._KEY_CODES) - set(bw._VK_CODES))
    assert not missing, f"VK table missing key names: {missing}"


def test_resolve_vk_parses_combo_and_rejects_unknown():
    vks = bw._resolve_vk("ctrl+shift+t")
    assert [vk for vk, _ext in vks] == [0x11, 0x10, 0x54]  # Ctrl, Shift, T
    with pytest.raises(ValueError):
        bw._resolve_vk("ctrl+nope")
    with pytest.raises(ValueError):
        bw._resolve_vk("")


# ---------------------------------------------------------------------------
# (c) import backend_windows works on Linux with NO Win32 present
# ---------------------------------------------------------------------------
def test_import_succeeds_without_win32():
    # Re-import cleanly and confirm Win32-only deps were not eagerly imported.
    mod = importlib.reload(bw)
    assert mod is not None
    assert "mss" not in sys.modules, "mss must be imported lazily, not at module load"
    # The ctypes Win32 layer must refuse to build off-Windows (proves the guard).
    if sys.platform != "win32":
        with pytest.raises(RuntimeError):
            mod._winapi()


def test_get_session_agent_is_linux_only():
    with pytest.raises(RuntimeError):
        bw.get_session("agent")


def test_compositor_hint_is_windows():
    assert bw.compositor_hint() == "windows"


# ---------------------------------------------------------------------------
# (d) the server_windows monkeypatch rebinds the engine primitives to bw
# ---------------------------------------------------------------------------
def test_monkeypatch_rebinds_engine_primitives():
    from claude_computer_use import platform_boot as server_windows  # applies patches at import
    server_windows.apply_patches()  # idempotent

    from claude_computer_use import input as _i, screen as _s, session as _se

    # identity: the engine modules now expose the bw functions
    assert _i.move is bw.move
    assert _i.click is bw.click
    assert _i.drag is bw.drag
    assert _i.scroll is bw.scroll
    assert _i.key_press is bw.key_press
    assert _i.type_text is bw.type_text
    assert _s.take_screenshot is bw.take_screenshot
    assert _s.grab_jpeg_frame is bw.grab_jpeg_frame
    assert _se.detect is bw.detect
    assert _se.get_session is bw.get_session
    assert _se.compositor_hint is bw.compositor_hint


def test_patched_move_routes_through_backend(monkeypatch):
    """End-to-end: the PATCHED engine input.move runs bw.move, which maps via the
    (unchanged) screen.map_to_desktop + bw.get_session, then emits the absolute
    move. Win32 internals are mocked, so this runs on Linux."""
    from claude_computer_use import platform_boot as server_windows  # ensures patches are applied
    server_windows.apply_patches()

    from claude_computer_use import input as _i

    # Fake a single 1920x1080 monitor so map_to_desktop validates the point.
    monkeypatch.setattr(
        bw, "_enumerate_monitors",
        lambda: [bw.Output("DISPLAY1", 0, 0, 1920, 1080)],
    )
    bw.detect(refresh=True)  # rebuild the session cache with the fake monitor

    # Capture the absolute-move emit instead of calling SendInput.
    calls: list[tuple[int, int]] = []
    monkeypatch.setattr(bw, "_mouse_move_abs", lambda gx, gy: calls.append((gx, gy)))

    gx, gy = _i.move(100, 200, coord_space="desktop")
    assert (gx, gy) == (100, 200)
    assert calls == [(100, 200)]


# ---------------------------------------------------------------------------
# (e) mouse ops publish to agent_bus, tagged like the Linux real-screen path
#     (agent#<windows-driving-overlay>: backend_windows never published, so
#     the desktop sidebar's "the agent is using your computer" banner + glowing
#     cursor overlay never auto-armed on Windows). Mirrors
#     computer-use/tests/test_agent_pointer_bus.py's contract exactly.
# ---------------------------------------------------------------------------
def _lines(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


@pytest.fixture
def bus_file(tmp_path, monkeypatch):
    path = tmp_path / "agent_pointer.jsonl"
    monkeypatch.setenv("CCU_AGENT_POINTER_LOG", str(path))
    return path


@pytest.fixture
def fake_win32(monkeypatch):
    """Stub every Win32 touchpoint (SendInput ctypes layer + absolute-move
    emit) so click/drag/scroll run hermetically off-Windows; map_to_desktop
    is pinned to identity (desktop coord_space) like the Linux bus tests."""
    fake = type("FakeWin32", (), {
        "MOUSEEVENTF_LEFTDOWN": 1, "MOUSEEVENTF_LEFTUP": 2,
        "MOUSEEVENTF_RIGHTDOWN": 3, "MOUSEEVENTF_RIGHTUP": 4,
        "MOUSEEVENTF_MIDDLEDOWN": 5, "MOUSEEVENTF_MIDDLEUP": 6,
        "MOUSEEVENTF_WHEEL": 7, "MOUSEEVENTF_HWHEEL": 8,
    })()
    monkeypatch.setattr(bw, "_winapi", lambda: fake)
    monkeypatch.setattr(bw, "_mouse_input", lambda *a, **k: None)
    monkeypatch.setattr(bw, "_send", lambda *a, **k: None)
    monkeypatch.setattr(bw, "_mouse_move_abs", lambda gx, gy: None)
    monkeypatch.setattr(
        bw._screen, "map_to_desktop",
        lambda x, y, cs="image", which="active": (int(x), int(y)),
    )
    monkeypatch.setattr(bw.time, "sleep", lambda *_a, **_k: None)


def test_move_publishes_real_session_event(bus_file, fake_win32):
    bw.move(5, 7, coord_space="desktop", which="active")
    events = _lines(bus_file)
    assert len(events) == 1
    assert events[0]["kind"] == "move"
    assert events[0]["session"] == "real"
    assert events[0]["x"] == 5 and events[0]["y"] == 7


def test_click_publishes_move_and_click_events(bus_file, fake_win32):
    bw.click(100, 200, button="left", coord_space="desktop", which="active")
    events = _lines(bus_file)
    kinds = [e["kind"] for e in events]
    assert "move" in kinds and "click" in kinds
    click_ev = next(e for e in events if e["kind"] == "click")
    assert click_ev["session"] == "real"
    assert click_ev["button"] == "left"
    assert click_ev["x"] == 100 and click_ev["y"] == 200


def test_click_in_place_publishes_nothing(bus_file, fake_win32):
    """No x/y => no desktop_pos => nothing to publish (matches Linux: a
    click-in-place has no meaningful position for the overlay to draw at)."""
    bw.click(button="left")
    assert _lines(bus_file) == []


def test_drag_emits_down_drag_up_tagged_real(bus_file, fake_win32):
    bw.drag(0, 0, 100, 100, coord_space="desktop", which="active", steps=4)
    events = _lines(bus_file)
    kinds = [e["kind"] for e in events]
    assert kinds[0] == "down"
    assert "drag" in kinds
    assert kinds[-1] == "up"
    assert all(e["session"] == "real" for e in events)


def test_scroll_publishes_scroll_event_tagged_real(bus_file, fake_win32):
    bw.scroll(amount=1, direction="down", x=10, y=20, coord_space="desktop",
              which="active")
    events = _lines(bus_file)
    scroll_ev = next(e for e in events if e["kind"] == "scroll")
    assert scroll_ev["session"] == "real"
    assert scroll_ev["button"] == "down"


def test_agent_which_tags_session_agent_not_real(bus_file, fake_win32):
    """which='agent' (the v2 isolated-sandbox desktop, )
    tags events 'agent' so the real-screen take-over banner does NOT auto-arm
    for actions confined to the isolated agent desktop."""
    bw.move(1, 2, coord_space="desktop", which="agent")
    events = _lines(bus_file)
    assert events[0]["session"] == "agent"


def test_patched_click_routes_through_backend_and_publishes(bus_file, fake_win32):
    """End-to-end through the monkeypatch server_windows installs (mirrors
    test_patched_move_routes_through_backend but for click, which is the path
    an actual computer_use_click tool call takes on Windows)."""
    from claude_computer_use import platform_boot as server_windows
    server_windows.apply_patches()

    from claude_computer_use import input as _i

    _i.click(50, 60, button="left", coord_space="desktop")
    events = _lines(bus_file)
    assert any(e["kind"] == "click" and e["session"] == "real" for e in events)


# ---------------------------------------------------------------------------
# (f) _mouse_move_abs verifies the cursor actually landed and falls back to
#     SetCursorPos on a mismatch -- SendInput has been observed (live, on a
#     field machine) to report success while the cursor never moves, which is
#     dangerous because click()/drag() fire button-down/up as a SEPARATE
#     zero-relative SendInput call that lands wherever the cursor CURRENTLY
#     is: a silently-swallowed move makes the click land at the OLD position
#     instead of the intended one ("clicks land somewhere else").
# ---------------------------------------------------------------------------
def _stub_winapi(monkeypatch):
    """A minimal fake _winapi() covering exactly what _mouse_move_abs touches
    directly (the flag constants + user32.SetCursorPos); _mouse_input/_send
    are separately no-op'd so no real ctypes structures are needed."""
    import types

    calls: list[tuple[int, int]] = []
    fake = types.SimpleNamespace(
        MOUSEEVENTF_MOVE=0, MOUSEEVENTF_ABSOLUTE=0, MOUSEEVENTF_VIRTUALDESK=0,
        user32=types.SimpleNamespace(
            SetCursorPos=lambda x, y: calls.append((x, y)) or True,
        ),
    )
    monkeypatch.setattr(bw, "_winapi", lambda: fake)
    monkeypatch.setattr(bw, "_normalize_abs", lambda gx, gy: (0, 0))
    monkeypatch.setattr(bw, "_mouse_input", lambda *a, **k: None)
    monkeypatch.setattr(bw, "_send", lambda *a, **k: None)
    return calls


def test_mouse_move_abs_falls_back_to_setcursorpos_on_mismatch(monkeypatch):
    calls = _stub_winapi(monkeypatch)
    monkeypatch.setattr(bw, "_cursor_pos", lambda: (0, 0))  # SendInput no-op'd
    bw._mouse_move_abs(500, 400)
    assert calls == [(500, 400)]


def test_mouse_move_abs_skips_fallback_when_cursor_landed(monkeypatch):
    calls = _stub_winapi(monkeypatch)
    monkeypatch.setattr(bw, "_cursor_pos", lambda: (500, 400))  # landed correctly
    bw._mouse_move_abs(500, 400)
    assert calls == []


def test_mouse_move_abs_skips_fallback_within_tolerance(monkeypatch):
    calls = _stub_winapi(monkeypatch)
    monkeypatch.setattr(bw, "_cursor_pos", lambda: (501, 399))  # off by <=2px
    bw._mouse_move_abs(500, 400)
    assert calls == []


def test_mouse_move_abs_skips_fallback_when_cursor_pos_unavailable(monkeypatch):
    calls = _stub_winapi(monkeypatch)
    monkeypatch.setattr(bw, "_cursor_pos", lambda: None)  # GetCursorPos failed
    bw._mouse_move_abs(500, 400)
    assert calls == []


# ---------------------------------------------------------------------------
# (g) multi-monitor input reliability: wait for the async move to land, and
#     never touch DPI awareness off Windows.
# ---------------------------------------------------------------------------
def test_await_cursor_polls_until_move_lands(monkeypatch):
    seq = iter([(10, 10), (300, 200), (480, 380), (500, 400)])
    monkeypatch.setattr(bw, "_cursor_pos", lambda: next(seq))
    monkeypatch.setattr(bw.time, "sleep", lambda s: None)
    assert bw._await_cursor(500, 400) == (500, 400)


def test_mouse_move_abs_waits_for_in_flight_move_before_fallback(monkeypatch):
    """An injected move still in flight (cursor reads a stale spot for the first
    polls) must NOT trigger the SetCursorPos fallback once it lands."""
    calls = _stub_winapi(monkeypatch)
    seq = iter([(10, 10), (300, 200), (500, 400)])
    monkeypatch.setattr(bw, "_cursor_pos", lambda: next(seq))
    monkeypatch.setattr(bw.time, "sleep", lambda s: None)
    bw._mouse_move_abs(500, 400)
    assert calls == []


def test_ensure_dpi_aware_is_noop_off_windows(monkeypatch):
    monkeypatch.setattr(bw, "_DPI_DONE", False)
    monkeypatch.setattr(bw.sys, "platform", "linux")
    bw._ensure_dpi_aware()          # must not touch ctypes.windll
    assert bw._DPI_DONE is False


# ---------------------------------------------------------------------------
# (h) labelled desktop-coordinate grid on screenshots
# ---------------------------------------------------------------------------
def test_grid_step_keeps_line_count_reasonable():
    assert bw._grid_step(600) == 50
    assert bw._grid_step(1000) == 100
    assert bw._grid_step(2560) == 250
    assert bw._grid_step(6400) == 1000
    assert all(span / bw._grid_step(span) <= 12 for span in (300, 1080, 1920, 2560, 4480, 6400, 20000))


def test_grid_disabled_for_thumbnails_and_env(monkeypatch):
    monkeypatch.delenv("CCU_SCREENSHOT_GRID", raising=False)
    assert bw._grid_enabled(None) and bw._grid_enabled(1536)
    assert not bw._grid_enabled(128)            # selfheal verification thumbnail
    monkeypatch.setenv("CCU_SCREENSHOT_GRID", "0")
    assert not bw._grid_enabled(1536)


def test_draw_grid_marks_the_image_and_keeps_size():
    from PIL import Image

    rect = bw._screen.Rect(-1920, 459, 1920, 1080)       # the negative-X monitor
    img = Image.new("RGB", (1536, 864), (255, 255, 255))
    before = img.tobytes()
    bw._draw_grid(img, rect, 1536 / 1920)
    assert img.size == (1536, 864) and img.tobytes() != before


# ---- the guard: asked right before every key, click and move

@pytest.fixture
def sent(monkeypatch):
    """The real event building, with only the last call to Windows replaced."""
    if os.name != "nt":
        pytest.skip("Win32 structures")
    out = []

    class User32:
        SendInput = staticmethod(lambda n, arr, size: out.append(n) or n)
        SetCursorPos = staticmethod(lambda x, y: 1)
        GetSystemMetrics = staticmethod(lambda i: 1000)

    monkeypatch.setattr(bw._winapi(), "user32", User32)
    monkeypatch.setattr(bw, "_cursor_pos", lambda: (0, 0))
    monkeypatch.setattr(bw.time, "sleep", lambda s: None)
    return out


class Stopped(RuntimeError):
    no_retry = True


def guarded(fn, stop_after=99, on=None):
    import contextvars

    asked = []

    def guard(kind):
        asked.append(kind)
        if len(asked) > stop_after or kind == on:
            raise Stopped(kind)

    def go():
        bw.GUARD.set(guard)
        return fn()

    try:
        contextvars.copy_context().run(go)
    except Stopped:
        asked.append("stopped")
    return asked


def test_every_key_is_asked_about_and_stops_at_once(sent):
    assert guarded(lambda: bw.key_press("a", 5)) == ["key"] * 5
    sent.clear()
    assert guarded(lambda: bw.key_press("a", 20), stop_after=2) == ["key"] * 3 + ["stopped"]
    assert len(sent) == 2


def test_clicks_moves_and_wheel_are_asked_about(sent, monkeypatch):
    monkeypatch.setattr(bw._screen, "map_to_desktop", lambda x, y, *a: (x, y))
    assert guarded(lambda: bw.click(0, 0)) == ["move", "mouse"]
    assert guarded(lambda: bw.scroll(3)) == ["mouse"] * 3


def test_a_held_button_is_always_let_go(sent, monkeypatch):
    monkeypatch.setattr(bw._screen, "map_to_desktop", lambda x, y, *a: (x, y))
    asked = guarded(lambda: bw.drag(0, 0, 0, 0), stop_after=2)
    assert asked == ["move", "mouse", "move", "stopped"]
    assert len(sent) == 4  # move, down, back to the start, up


@pytest.mark.parametrize("fits", [True, False])
def test_a_drag_is_dropped_only_where_a_click_is_allowed(sent, monkeypatch, fits):
    monkeypatch.setattr(bw._screen, "map_to_desktop", lambda x, y, *a: (x, y))
    did, move, make, w = [], bw._mouse_move_abs, bw._mouse_input, bw._winapi()
    monkeypatch.setattr(bw, "_mouse_move_abs", lambda x, y: (did.append((x, y)), move(x, y)))
    monkeypatch.setattr(bw, "_mouse_input", lambda *a: (did.append("up") if a[3] & w.MOUSEEVENTF_LEFTUP else None, make(*a))[1])
    clicks = []

    def guard(kind):
        clicks.append(kind) if kind == "mouse" else None
        if len(clicks) == 2 and not fits:  # the button went down fine; what is under the mouse now is off limits
            raise Stopped(kind)

    import contextvars

    def go():
        bw.GUARD.set(guard)
        bw.drag(1, 2, 90, 80)

    if fits:
        contextvars.copy_context().run(go)
    else:
        with pytest.raises(Stopped):
            contextvars.copy_context().run(go)
    assert len(clicks) == 2 and did[-2:] == [(90, 80) if fits else (1, 2), "up"]


def test_long_text_goes_out_in_pieces_only_when_guarded(sent):
    bw.type_text("x" * 200)
    assert sent == [400]
    sent.clear()
    assert guarded(lambda: bw.type_text("x" * 200), stop_after=1) == ["key", "key", "stopped"]
    assert len(sent) == 1 and sent[0] <= 64


def test_a_refusal_is_not_tried_again(monkeypatch):
    from claude_computer_use import selfheal

    monkeypatch.setattr(selfheal, "_enabled", lambda: False)
    monkeypatch.setattr(selfheal.time, "sleep", lambda s: None)
    tries = []

    def act():
        tries.append(1)
        raise Stopped("off limits")

    with pytest.raises(Stopped):
        selfheal.run("type_text", "active", act)
    assert len(tries) == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows screens")
def test_grok_can_ask_for_a_part_of_the_real_screens():
    from claude_computer_use import platform_boot
    from claude_computer_use.hub import access

    platform_boot.apply_patches()
    x, y, w, h = access._bounds()
    assert w > 0 and h > 0 and all(type(v) is int for v in (x, y, w, h))

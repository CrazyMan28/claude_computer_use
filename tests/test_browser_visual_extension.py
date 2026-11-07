"""Static checks on the shipped CCU Bridge extension (no browser needed)."""

import base64
import hashlib
import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EXT = REPO / "extension"


def _manifest():
    return json.loads((EXT / "manifest.json").read_text())


def test_service_worker_loads_visual_js_and_exposes_its_handlers():
    sw = (EXT / "sw.js").read_text()
    # importScripts must run at top level, before HANDLERS is used.
    assert re.search(r'^importScripts\("visual\.js"\);$', sw, re.M)
    assert sw.index('importScripts("visual.js")') < sw.index("const HANDLERS")
    assert "Object.assign(HANDLERS, VISUAL_HANDLERS);" in sw
    m = _manifest()
    assert m["background"]["service_worker"] == "sw.js"
    assert m["background"].get("type") != "module"   # importScripts needs classic
    for perm in ("debugger", "scripting", "nativeMessaging"):
        assert perm in m["permissions"]
    assert "sidePanel" not in m["permissions"]


def test_visual_handlers_cover_the_engine_protocol():
    js = (EXT / "visual.js").read_text()
    for method in ("page.inspect", "page.surfaces", "page.focus", "input.sequence"):
        assert f'"{method}"' in js
    # The input path is an allowlist of Input.* — never a generic CDP passthrough.
    allowed = re.search(r"VISUAL_INPUT_METHODS = new Set\(\[(.*?)\]\)", js, re.S).group(1)
    assert sorted(re.findall(r'"([^"]+)"', allowed)) == [
        "Input.dispatchKeyEvent", "Input.dispatchMouseEvent", "Input.insertText"]


def test_content_script_moves_the_glow_cursor_for_xy_input():
    content = (EXT / "content.js").read_text()
    assert re.search(r"pointAt: \(p\) =>", content)


def test_fixed_key_gives_the_id_the_native_host_trusts():
    from claude_computer_use import native_host

    der = base64.b64decode(_manifest()["key"])
    h = hashlib.sha256(der).hexdigest()[:32]
    ext_id = "".join(chr(ord("a") + int(c, 16)) for c in h)
    assert ext_id == native_host.EXTENSION_ID


def test_pairs_through_the_ccu_native_host_on_the_ccu_port():
    sw = (EXT / "sw.js").read_text()
    assert 'const NATIVE_HOST = "com.ccu.bridge";' in sw
    assert "const DEFAULT_PORT = 8830;" in sw
    assert "8794" not in sw  # never the original engine port


def test_no_foreign_branding_in_extension():
    for f in EXT.iterdir():
        text = f.read_text(errors="ignore").lower()
        for word in ("jar" + "vis", "cin" + "dro"):
            assert word not in text, f"{f.name} mentions {word}"

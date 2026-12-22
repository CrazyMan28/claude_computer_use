"""Chrome native messaging host ``com.ccu.bridge``: pairs the CCU Bridge extension.

Chrome starts this program when the extension calls
``chrome.runtime.sendNativeMessage("com.ccu.bridge", {op: "pair"})``. Chrome only
allows origins listed in the host manifest (``allowed_origins``), and ``ccu setup``
lists only the CCU Bridge extension ID, so no other extension can ask for the token.

Wire format (Chrome's): each message is a 4-byte little-endian length followed by
that many bytes of UTF-8 JSON, on stdin (requests) and stdout (replies).
"""

from __future__ import annotations

import io
import json
import struct
import sys
from typing import BinaryIO

HOST_NAME = "com.ccu.bridge"
# Derived from the public "key" in extension/manifest.json (fixed, so the
# unpacked extension always gets this ID). A test checks they match.
EXTENSION_ID = "fbldfgondodonajfkcfofmfabnjighea"
ALLOWED_ORIGINS = [f"chrome-extension://{EXTENSION_ID}/"]
MAX_MESSAGE = 1024 * 1024


def read_message(stream: BinaryIO) -> dict | None:
    header = stream.read(4)
    if len(header) < 4:
        return None
    (length,) = struct.unpack("<I", header)
    if length > MAX_MESSAGE:
        raise ValueError(f"message too large: {length} bytes")
    data = stream.read(length)
    return json.loads(data.decode("utf-8")) if data else {}


def write_message(stream: BinaryIO, msg: dict) -> None:
    data = json.dumps(msg).encode("utf-8")
    stream.write(struct.pack("<I", len(data)))
    stream.write(data)
    stream.flush()


def handle(msg: dict) -> dict:
    op = (msg or {}).get("op")
    if op == "pair":
        from claude_computer_use.config import load_config, role_token

        cfg = load_config()
        return {"ok": True, "port": int(cfg["port"]), "token": role_token("extension")}
    if op == "ping":
        from claude_computer_use import __version__

        return {"ok": True, "version": __version__}
    return {"ok": False, "error": f"unknown op {op!r}"}


def host_manifest(exe_path: str) -> dict:
    return {
        "name": HOST_NAME,
        "description": "Claude Computer Use — pairs the CCU Bridge extension with the local ccu server",
        "path": exe_path,
        "type": "stdio",
        "allowed_origins": ALLOWED_ORIGINS,
    }


def main() -> None:
    if sys.platform == "win32":
        # Chrome's pipes must be binary (no CRLF translation). Only real file
        # handles have a fileno; in-memory streams (tests) are binary already.
        import msvcrt
        import os

        for stream in (sys.stdin, sys.stdout):
            try:
                msvcrt.setmode(stream.fileno(), os.O_BINARY)
            except (OSError, ValueError, io.UnsupportedOperation):
                pass
    stdin, stdout = sys.stdin.buffer, sys.stdout.buffer
    # sendNativeMessage sends exactly one request; loop anyway for connectNative.
    while True:
        try:
            msg = read_message(stdin)
        except Exception as exc:  # noqa: BLE001
            write_message(stdout, {"ok": False, "error": str(exc)})
            return
        if msg is None:
            return
        try:
            reply = handle(msg)
        except Exception as exc:  # noqa: BLE001
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        write_message(stdout, reply)


if __name__ == "__main__":
    main()

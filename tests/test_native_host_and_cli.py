"""Native messaging pairing protocol and the ccu CLI's no-collision rules."""

from __future__ import annotations

import io
import json
import socket
import struct

import pytest

from claude_computer_use import cli, native_host


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("CCU_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CCU_DATA_DIR", str(tmp_path / "data"))


def _frame(obj) -> bytes:
    data = json.dumps(obj).encode()
    return struct.pack("<I", len(data)) + data


def test_pair_returns_this_users_port_and_token(monkeypatch):
    from claude_computer_use import config

    stdin = io.BytesIO(_frame({"op": "pair"}))
    stdout = io.BytesIO()
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(stdin))
    monkeypatch.setattr("sys.stdout", io.TextIOWrapper(stdout))
    native_host.main()
    raw = stdout.getvalue()
    (n,) = struct.unpack("<I", raw[:4])
    reply = json.loads(raw[4:4 + n])
    assert reply == {"ok": True, "port": 8830, "token": config.role_token("extension")}


def test_unknown_op_and_oversized_message():
    assert native_host.handle({"op": "nope"})["ok"] is False
    with pytest.raises(ValueError):
        native_host.read_message(io.BytesIO(struct.pack("<I", native_host.MAX_MESSAGE + 1)))


def test_host_manifest_only_trusts_the_ccu_extension():
    m = native_host.host_manifest(r"C:\x\ccu-native-host.exe")
    assert m["name"] == "com.ccu.bridge" and m["type"] == "stdio"
    assert m["allowed_origins"] == [f"chrome-extension://{native_host.EXTENSION_ID}/"]


def test_choose_port_skips_busy_and_reserved_ports(monkeypatch):
    monkeypatch.setattr(cli, "health", lambda port, timeout=0.5: None)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        busy = s.getsockname()[1]
        monkeypatch.setattr(cli, "PORT_RANGE", range(busy, busy + 5))
        assert cli.choose_port(busy) != busy
    assert 8794 in cli.RESERVED_PORTS
    monkeypatch.setattr(cli, "PORT_RANGE", range(8794, 8800))
    assert cli.choose_port(8794) != 8794


def test_choose_port_keeps_a_port_our_server_already_holds(monkeypatch):
    monkeypatch.setattr(cli, "health", lambda port, timeout=0.5: {"service": "ccu"})
    monkeypatch.setattr(cli, "_port_free", lambda port: False)
    assert cli.choose_port(8830) == 8830


def test_extension_source_is_found():
    assert (cli.extension_source() / "manifest.json").exists()


def test_parser_has_all_commands():
    p = cli.build_parser()
    for cmd in ("setup", "doctor", "serve", "start", "stop", "pair", "uninstall"):
        assert p.parse_args([cmd]).cmd == cmd


@pytest.mark.parametrize("code, says", [(0, True), (1, False)])
def test_setup_says_the_path_is_on_the_clipboard_only_if_it_is(monkeypatch, capsys, code, says):
    import subprocess

    ran = []

    def run(cmd, **kw):
        ran.append(kw)
        return subprocess.CompletedProcess(cmd, code, "", "ERROR: Access is denied.\n")

    monkeypatch.setattr(cli, "IS_WIN", True)
    monkeypatch.setattr(cli.subprocess, "run", run)
    cli.print_extension_steps(open_browser=False)
    out = capsys.readouterr()
    assert ("on your clipboard" in out.out) is says
    assert ran[0].get("capture_output"), "a locked screen blocks the clipboard, and that is no error of ccu's"
    cli.print_extension_steps(open_browser=False, clip=False)
    assert len(ran) == 1  # `ccu setup --no-open` leaves the clipboard alone

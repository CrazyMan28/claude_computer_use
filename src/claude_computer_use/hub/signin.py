"""Signs an agent in as ccu-agents, without giving that account a window on the owner's desktop.

A program in a window could read the screen and type into other windows. So the
sign-in runs in the background, and only its text comes over: the administrator's
console shows it, and passes on what the owner types. The text is not trusted.
Links are shown only when they lead to a sign-in page.
"""

from __future__ import annotations

import hmac
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

START = 60  # seconds the background program may take to show up
PAGES = tuple(f"https://{h}/" for h in ("claude.ai", "claude.com", "platform.claude.com", "console.anthropic.com",
                                        "auth.openai.com", "chatgpt.com"))
HIDDEN = "[hidden: not a sign-in page ccu knows]"
_CODES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b\[[0-?]*[ -/]*[@-~]|\x1b.?")


def plain(text: str) -> str:
    """Only words: no terminal commands, nothing invisible, no unknown links."""
    text = "".join(c for c in _CODES.sub("", text) if c == "\n" or c.isprintable())
    return re.sub(r"\S*://\S*", lambda m: m[0] if m[0].startswith(PAGES) or
                  m[0].rstrip(".,") == "http://localhost:1455" else HIDDEN, text)


def host(door: socket.socket, token: str, say: Callable[[str], object], typed: Callable[[], bytes],
         patience: float = 900) -> int:
    """The administrator's side. Returns the agent's exit code."""
    end = time.monotonic() + START
    while True:
        door.settimeout(max(0.1, end - time.monotonic()))
        try:
            line, _ = door.accept()
            line.settimeout(5)
            hello = b""
            while len(hello) < len(token) and (got := line.recv(len(token) - len(hello))):
                hello += got
        except OSError:
            hello = b""
        if hmac.compare_digest(hello, token.encode()):
            break
        if time.monotonic() >= end:
            raise OSError("the sign-in program did not start")

    def pass_on() -> None:
        while words := typed():
            try:
                line.sendall(words)
            except OSError:
                return

    threading.Thread(target=pass_on, daemon=True).start()
    held, end = b"", time.monotonic() + patience
    with line:
        while time.monotonic() < end:
            line.settimeout(0.5)
            try:
                got = line.recv(4096)
            except TimeoutError:  # a question has no line end. Half a link could be anything, so it waits
                if held and b"://" not in held and b"http" not in held and b"\x1b" not in held:
                    say(plain(held.decode("utf-8", "replace")))
                    held = b""
                continue
            except OSError:
                got = b""
            held += got
            whole, ended, code = held.partition(b"\0")
            if not ended:
                whole, nl, held = held.rpartition(b"\n")
                whole += nl
            if whole:
                say(plain(whole.decode("utf-8", "replace")))
            if ended or not got:
                return int(code) if code.isdigit() else 1
            if len(held) > 65536:
                return 1
    return 1


def main(argv: list[str]) -> None:
    """The background side, running as ccu-agents."""
    from claude_computer_use.hub import isolation
    from claude_computer_use.hub.contain import Contained, clean_env

    port, token, agent, kind = argv
    line = socket.create_connection(("127.0.0.1", int(port)), 10)
    line.settimeout(None)
    line.sendall(token.encode())
    command, env = isolation.sign_in_command(agent, kind)
    p = Contained(command, cwd=Path.home(), env=clean_env(env), stderr=subprocess.STDOUT, binary=True)

    def typed() -> None:
        try:
            while got := line.recv(4096):
                p.stdin.write(got)
                p.stdin.flush()
        except OSError:
            pass
        p.kill()  # the console went away

    listener = threading.Thread(target=typed, daemon=True)
    listener.start()
    try:
        while got := p.stdout.read1(4096):
            line.sendall(got.replace(b"\0", b""))
        line.sendall(b"\0%d" % abs(p.proc.wait(10)))
        # Closing while the listener waits resets the connection on Windows, and the exit code is lost.
        # So the console, which hangs up once it has the code, goes first.
        line.shutdown(socket.SHUT_WR)
        listener.join(30)
    finally:
        p.kill()
        line.close()


if __name__ == "__main__":
    main(sys.argv[1:])

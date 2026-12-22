"""The real phone listener on loopback, for the Kotlin interop test.

Runs only against the throwaway CCU_HOME and CCU_DATA_DIR the test sets. Reads
one JSON command per line and answers each with one JSON line.
"""

import asyncio
import json
import os
import socket
import sys
import time
from pathlib import Path

home = Path(os.environ["CCU_HOME"]).resolve()
if not os.environ.get("CCU_DATA_DIR") or home == Path.home() / ".ccu" or Path.home() / ".ccu" in home.parents:
    sys.exit("refusing to run without a throwaway CCU_HOME and CCU_DATA_DIR")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

if sys.platform == "win32":
    from claude_computer_use import winshim

    winshim.install()

from claude_computer_use.hub import access  # noqa: E402
from claude_computer_use.hub.remote import Remote  # noqa: E402
from claude_computer_use.security import core as coremod  # noqa: E402
from claude_computer_use.security import device_api, listeners, policy  # noqa: E402


def answer(**body):
    print(json.dumps(body), flush=True)


def handle(core, cmd):
    op = cmd.pop("do")
    if op == "pair":
        return device_api.pairing(core).start()
    if op == "change":
        return core.change("desktop", cmd["op"])
    if op == "ask":
        done = []
        rid = core.request(on_done=done.append, **cmd)
        return {"id": rid}
    if op == "outcome":
        return {"status": core.outcome(cmd["id"])}
    if op == "phones":
        return {"phones": [d["name"] for d in core.registry.list()]}
    if op == "unpair":
        return {"removed": [core.registry.remove(d["id"]) for d in core.registry.list()]}
    if op == "locked":
        return {"locked": bool(policy.load_policy()["kill_switch"])}
    if op == "open_remote":
        access.get_remote()._until = time.time() + 600  # as if the owner had approved and the tunnel were up
        return {}
    if op == "browser":  # what the public sign-in page does
        return {"id": access.get_remote().signin(cmd["code"], "Grok", "https://grok.example/cb", cmd.get("peer", ""))}
    if op == "browser_status":
        return access.get_remote().signin_status(cmd["id"])
    if op == "remote_state":
        r = access.get_remote()
        return {"pairing": r._pairing_until > time.time(), **r._saved}
    raise ValueError(op)


def no_tailscale(*args):
    raise OSError("the test never touches Tailscale")


async def main():
    core = coremod.get_core()
    listeners.is_tailscale = lambda host: True  # loopback stands in for Tailscale
    access._remote = Remote(core, lambda: True, no_tailscale, no_tailscale)
    app = device_api.build_app(core)
    app.include_router(access.owner_routes(lambda r: r.state.device))
    app.include_router(access.phone_routes())
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = asyncio.create_task(listeners.serve_device(
        app, "127.0.0.1", port, find_ip=lambda: "127.0.0.1"))
    while True:
        try:
            (await asyncio.open_connection("127.0.0.1", port))[1].close()
            break
        except OSError:
            if server.done():
                server.result()
            await asyncio.sleep(0.05)
    answer(port=port, fingerprint=listeners.certificate().fingerprint, computer=core.computer_id)
    while line := await asyncio.to_thread(sys.stdin.readline):
        try:
            answer(**handle(core, json.loads(line)))
        except Exception as exc:  # noqa: BLE001 - the test reads it
            answer(error=f"{type(exc).__name__}: {exc}")
    os._exit(0)  # the test closed our input


asyncio.run(main())

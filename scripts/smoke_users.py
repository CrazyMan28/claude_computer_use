"""How agents run, tried on a real computer: as a separate user, with one that an older ccu made, and as the owner.

    ccu isolate         &&  python scripts/smoke_users.py separate  &&  python scripts/smoke_users.py old
    ccu isolate --undo  &&  python scripts/smoke_users.py me

Used by CI on windows-latest, as administrator. It writes ccu's rules itself, which nobody but the owner's phone should
do anywhere else, so it runs only there.
"""

from __future__ import annotations

import json
import os
import sys
import time

from claude_computer_use import cli
from claude_computer_use.hub import isolation
from claude_computer_use.security import policy


def hub() -> dict:
    return cli._core("GET", "/v1/state")["hub"]


def rules(**kw) -> None:
    pol = policy.load_policy()
    pol["hub"].update(kw)
    policy.save_policy(pol)


def until(what: str, ok) -> None:
    for _ in range(60):  # a runner that went away counts for 20 seconds
        now = hub()
        if ok(now):
            return print(f"ok: {what}")
        time.sleep(1)
    sys.exit(f"FAIL: {what}: { {k: now[k] for k in ('enabled', 'isolated', 'renew', 'reduced_protection', 'running')} }")


def separate() -> None:
    until("the separate user counts, and its program calls", lambda h: h["isolated"] and h["running"] and not h["renew"])


def old() -> None:
    rules(enabled=True, reduced_protection=True)  # somebody who had both
    (isolation.ROOT / "isolated.json").write_text(json.dumps({"version": "0.0.1"}), encoding="utf-8")
    until("after an update nothing runs, not as the owner either", lambda h: h["renew"] and not h["isolated"] and not h["running"])


def me() -> None:
    if hub()["reduced_protection"] or hub()["renew"]:
        sys.exit("FAIL: without the separate user agents run as the owner, and nobody said so")
    rules(enabled=True, reduced_protection=True)
    until("agents run as the owner once they chose that", lambda h: h["running"] and not h["isolated"])
    rules(reduced_protection=False)
    until("and not any more when they switch it off", lambda h: not h["running"])


if __name__ == "__main__":
    if os.environ.get("GITHUB_ACTIONS") != "true":
        sys.exit("This changes ccu's rules without the phone, so it runs only on GitHub")
    {"separate": separate, "old": old, "me": me}[sys.argv[1]]()

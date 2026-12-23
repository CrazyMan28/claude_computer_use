"""What is still missing before Claude Code can message an agent.

Worked out here once, for the app and for ``ccu doctor``. In the order the owner does them.
"""

from __future__ import annotations

from claude_computer_use.hub import isolation
from claude_computer_use.security import policy
from claude_computer_use.security.core import Core


def steps(core: Core) -> list[dict]:
    from claude_computer_use.hub import service

    hub = policy.load_policy()["hub"]
    on = {n: a for n, a in hub["agents"].items() if a.get("enabled")}
    may = {t for pair, mode in hub["pairs"].items() if mode != "off" and (t := pair.partition(">")[2]) in on}
    folder = any(p.get("enabled") for p in hub["projects"].values())
    apart = service.isolated()
    todo = [n for n in isolation.accounts(on) if n not in isolation.signed_in()] if apart else []
    return [
        {"id": "phone", "done": bool(core.registry.list())},
        {"id": "agent", "done": bool(hub["enabled"] and may and folder)},
        {"id": "account", "done": bool(hub["reduced_protection"] or apart)},
        {"id": "signin", "done": not todo, "agents": todo},
    ]

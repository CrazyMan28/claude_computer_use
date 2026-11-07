"""Smoke-test a running ccu server through a real MCP client.

    python scripts/smoke_mcp.py            # reads port/token from ~/.ccu/config.yaml

Lists the tools and calls a few safe read-only ones (session_info,
desktop_screenshot, and on Windows mouse_position + clipboard_formats).
Exits non-zero on any failure. Used by CI on windows-latest.
"""

from __future__ import annotations

import asyncio
import sys

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from claude_computer_use.config import load_config

MIN_TOOLS = 45


async def main() -> int:
    cfg = load_config()
    url = f"http://127.0.0.1:{cfg['port']}/mcp"
    headers = {"Authorization": f"Bearer {cfg['bearer_token']}"}
    failures = 0
    async with streamablehttp_client(url, headers=headers) as (read, write, _):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = {t.name for t in (await s.list_tools()).tools}
            print(f"{len(tools)} tools")
            if len(tools) < MIN_TOOLS:
                print(f"FAIL: expected at least {MIN_TOOLS} tools")
                failures += 1

            calls = [("session_info", {}), ("desktop_screenshot", {"max_width": 800})]
            if sys.platform == "win32":
                calls += [("mouse_position", {}), ("clipboard_formats", {})]
            for name, args in calls:
                res = await s.call_tool(name, args)
                kinds = [c.type for c in res.content]
                text = " ".join(c.text for c in res.content if c.type == "text")[:300]
                bad = res.isError or '"error"' in text
                if name == "desktop_screenshot" and "image" not in kinds:
                    bad = True
                print(f"{'FAIL' if bad else 'ok  '} {name}: {kinds} {text}")
                failures += bool(bad)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))

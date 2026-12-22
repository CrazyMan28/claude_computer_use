"""ccu itself, for tests that need all of it at once: `python ccu.py [--real]`.

Its agents are the stand-ins beside this file, unless --real is given. It never
opens the door for phones, so a test can't be reached from another device.
"""
import sys
from pathlib import Path

from claude_computer_use import server
from claude_computer_use.hub import agents, runner, service
from claude_computer_use.security import listeners

HERE = Path(__file__).resolve()
real = "--real" in sys.argv
if not real:
    agents.command = lambda kind: [sys.executable, str(HERE.parent / f"{kind}.py")]
if "runner" in sys.argv:
    sys.argv[1:] = []
    runner.main()
else:
    listeners.tailscale_ip = lambda: None
    made = service.RunnerProcess.__init__
    service.RunnerProcess.__init__ = lambda self, broker, port: made(
        self, broker, port, [sys.executable, str(HERE), "runner", *(["--real"] if real else [])])
    server.main()

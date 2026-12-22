"""Puts ccu itself into desktop/server, so that the desktop app can install it.

That is ccu's wheel, the exact versions of what it needs (from uv.lock), the
installer script and uv, which brings Python. `npm run dist:win` and
`dist:linux` run this first.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
WIN = sys.platform == "win32"


def bundle(out: Path) -> None:
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("uv is needed to build the app: https://docs.astral.sh/uv/")
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    subprocess.run([uv, "build", "--wheel", "--out-dir", str(out)], cwd=REPO, check=True)
    subprocess.run([uv, "export", "--frozen", "--no-dev", "--no-emit-project", "--no-hashes", "--no-annotate",
                    "--no-header", "--output-file", str(out / "constraints.txt")],
                   cwd=REPO, check=True, stdout=subprocess.DEVNULL)
    (out / ".gitignore").unlink(missing_ok=True)  # uv puts one there
    script = "install.ps1" if WIN else "install.sh"
    shutil.copy(REPO / script, out / script)
    shutil.copy(uv, out / ("uv.exe" if WIN else "uv"))
    shutil.copy(REPO / "scripts" / "uv-license.txt", out / "uv-license.txt")


if __name__ == "__main__":
    bundle(REPO / "desktop" / "server")

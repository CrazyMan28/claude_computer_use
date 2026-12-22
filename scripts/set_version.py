"""Gives every part of ccu the same version.

    python scripts/set_version.py 0.3.0        # that version
    python scripts/set_version.py --release 7  # the version there is, with 7 as its last part

Prints the version. CI runs it for each release, and nothing is committed.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
# file -> what comes before the version, and how often it is there
PLACES = {
    "pyproject.toml": (r'^version = "', 1),
    "uv.lock": (r'^name = "claude-computer-use"\nversion = "', 1),
    "src/claude_computer_use/__init__.py": (r'^__version__ = "', 1),
    "desktop/package.json": (r'^  "version": "', 1),
    "desktop/package-lock.json": (r'^(?:  "version": "|  "packages": \{\n    "": \{\n      "name": "ccu-desktop",\n      "version": ")', 2),
    "android/app/build.gradle.kts": (r'^\s+versionName = "', 1),
}


def android_code(version: str) -> int:
    """Android only installs an update with a higher number, so later versions need one."""
    m = re.fullmatch(r"(\d{1,3})\.(\d{1,2})\.(\d{1,4})", version)
    if not m or version.endswith("\n"):
        raise ValueError(f"not a version ccu can use: {version!r}")
    major, minor, patch = map(int, m.groups())
    return major * 1_000_000 + minor * 10_000 + patch


def _replace(text: str, before: str, value: str, times: int, name: str) -> str:
    text, n = re.subn(rf'({before})[^"\n]+', lambda m: m[1] + value, text, flags=re.M)
    if n != times:
        raise ValueError(f"{name}: expected {times} version(s), found {n}")
    return text


def set_version(root: Path, version: str) -> None:
    code, new = android_code(version), {}
    for name, (before, times) in PLACES.items():
        text = (root / name).read_bytes().decode()
        new[name] = _replace(text.replace("\r\n", "\n"), before, version, times, name)
    gradle = "android/app/build.gradle.kts"
    new[gradle] = _replace(new[gradle], r"^\s+versionCode = ", str(code), 1, gradle)
    for name, text in new.items():  # only now, so a surprise leaves nothing half done
        (root / name).write_bytes(text.encode())


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("version", nargs="?")
    p.add_argument("--release", type=int, metavar="N")
    p.add_argument("--root", type=Path, default=REPO)
    a = p.parse_args()
    if (a.version is None) == (a.release is None):
        p.error("give a version or --release")
    version = a.version
    if version is None:
        now = re.search(r'^version = "(\d+\.\d+)\.', (a.root / "pyproject.toml").read_text(encoding="utf-8"), re.M)
        version = f"{now[1]}.{a.release}"
    set_version(a.root, version)
    print(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())

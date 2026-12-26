"""Configuration for Claude Computer Use (ccu).

Everything lives under ccu-specific paths so it never collides with any other
computer-use server on the same machine:

  config + token : ~/.ccu/config.yaml            (override with CCU_HOME)
  data / logs    : %LOCALAPPDATA%\\ccu  (Windows) | $XDG_DATA_HOME/ccu (Linux)
                   (override with CCU_DATA_DIR)
"""

from __future__ import annotations

import os
import secrets
import sys
import threading
import time
from pathlib import Path

import yaml

DEFAULT_PORT = 8830


def _default_ydotool_socket() -> str:
    """Per-user ydotool socket path (Linux only; os.getuid is absent on Windows)."""
    getuid = getattr(os, "getuid", None)
    if getuid is None:
        return ""
    return f"/run/user/{getuid()}/.ydotool_socket"


def config_dir() -> Path:
    override = os.environ.get("CCU_HOME")
    return Path(override) if override else Path.home() / ".ccu"


def config_file() -> Path:
    return config_dir() / "config.yaml"


def data_dir() -> Path:
    """Writable state/log dir. Created on demand by callers (mkdir parents)."""
    override = os.environ.get("CCU_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "ccu"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "ccu"


def cursor_dir() -> Path:
    """Where Cursor keeps its settings. It has no way to put them elsewhere."""
    return Path.home() / ".cursor"


def pid_file() -> Path:
    """There from when ccu starts until it is stopped on purpose. After a crash it stays."""
    return data_dir() / "server.pid"


# Backwards-compatible module constants (resolved at import time).
CONFIG_DIR = config_dir()
CONFIG_FILE = config_file()

DEFAULT_CONFIG = {
    # Generated on first load; never commit this file.
    "bearer_token": "",
    # Localhost only: the MCP client (Claude Code) and the Chrome extension
    # both run on this machine.
    "host": "127.0.0.1",
    "port": DEFAULT_PORT,
    "advertise_host": "127.0.0.1",
    "max_image_width": 1536,
    "ws_command_timeout": 30,
    "screenshot_tool": "auto",  # auto | grim | spectacle (Linux)
    "video_width": 1280,
    "scroll_invert": False,
    "accel_autoconfig": True,
    "ydotool_socket": _default_ydotool_socket(),
}


# One token per role, so a leaked one opens only its own door. ``bearer_token``
# keeps its old name because Claude Code is already registered with it.
ROLE_KEYS = {
    "claude": "bearer_token",
    "extension": "extension_token",
    "desktop": "desktop_token",
    "runner": "runner_token",
    "hub": "hub_token",
    "hook": "hook_token",
}


def patiently(do):
    """On Windows a program that has the file open blocks this for a moment."""
    for left in reversed(range(50)):
        try:
            return do()
        except PermissionError:
            if not left:
                raise
            time.sleep(0.02)


def _write(cfg: dict) -> None:
    """In one step: whoever reads half a file would take the tokens for missing, and make new ones."""
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}")
    try:
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f)
        patiently(lambda: os.replace(tmp, path))
    finally:
        tmp.unlink(missing_ok=True)


def saved() -> dict:
    """The settings as they are in the file, which this never makes or changes."""
    return {**DEFAULT_CONFIG, **(yaml.safe_load(patiently(lambda: config_file().read_text(encoding="utf-8"))) or {})}


def load_config() -> dict:
    """Load config from YAML, creating it (with a random token) on first run."""
    path = config_file()
    if not path.exists():
        cfg = {**DEFAULT_CONFIG, **{k: secrets.token_urlsafe(32) for k in ROLE_KEYS.values()}}
        _write(cfg)
        return cfg

    cfg = saved()
    missing = [k for k in ROLE_KEYS.values() if not cfg.get(k)]
    if missing:
        for k in missing:
            cfg[k] = secrets.token_urlsafe(32)
        _write(cfg)
    return cfg


def save_config(updates: dict) -> dict:
    """Merge `updates` into the on-disk config and return the result."""
    cfg = {**load_config(), **updates}
    _write(cfg)
    return cfg


def rotate_token() -> str:
    """New tokens for every role. Returns Claude Code's."""
    return str(save_config({k: secrets.token_urlsafe(32) for k in ROLE_KEYS.values()})["bearer_token"])


def role_token(role: str) -> str:
    if role not in ROLE_KEYS:
        raise ValueError(f"unknown role {role!r}")
    return str(load_config()[ROLE_KEYS[role]])


def get_bearer_token() -> str:
    return str(load_config()["bearer_token"])


def get_server_config() -> tuple[str, int]:
    cfg = load_config()
    return cfg["host"], int(cfg["port"])


def computer_id() -> str:
    """A random id for this computer, so a signature can't be reused on another."""
    cfg = load_config()
    return str(cfg.get("computer_id") or save_config({"computer_id": "pc_" + secrets.token_urlsafe(12)})["computer_id"])

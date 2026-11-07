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


def _write(cfg: dict) -> None:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(cfg, f)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_config() -> dict:
    """Load config from YAML, creating it (with a random token) on first run."""
    path = config_file()
    if not path.exists():
        cfg = dict(DEFAULT_CONFIG)
        cfg["bearer_token"] = secrets.token_urlsafe(32)
        _write(cfg)
        return cfg

    with open(path, encoding="utf-8") as f:
        cfg = {**DEFAULT_CONFIG, **(yaml.safe_load(f) or {})}

    if not cfg["bearer_token"]:
        cfg["bearer_token"] = secrets.token_urlsafe(32)
        _write(cfg)
    return cfg


def save_config(updates: dict) -> dict:
    """Merge `updates` into the on-disk config and return the result."""
    cfg = {**load_config(), **updates}
    _write(cfg)
    return cfg


def rotate_token() -> str:
    token = secrets.token_urlsafe(32)
    save_config({"bearer_token": token})
    return token


def get_bearer_token() -> str:
    return str(load_config()["bearer_token"])


def get_server_config() -> tuple[str, int]:
    cfg = load_config()
    return cfg["host"], int(cfg["port"])

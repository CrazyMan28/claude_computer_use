#!/usr/bin/env bash
# Claude Computer Use (ccu) installer for Linux/macOS.
#
# Windows is the supported platform right now. The Linux backend (KDE/Sway
# Wayland, from the original engine) ships in the package but its installer
# (systemd unit, ydotool, uinput permissions) is not wired up yet.
#
# To try it anyway (server + Claude Code + Chrome pairing, no autostart):
#   CCU_EXPERIMENTAL_LINUX=1 bash install.sh
set -euo pipefail

SOURCE="${CCU_SOURCE:-https://github.com/CrazyMan28/claude_computer_use/archive/refs/heads/main.zip}"

if [[ "${CCU_EXPERIMENTAL_LINUX:-0}" != "1" ]]; then
  echo "Claude Computer Use: Linux support is coming soon (Windows works today)."
  echo "To try the experimental Linux install: CCU_EXPERIMENTAL_LINUX=1 bash install.sh"
  exit 0
fi

command -v claude >/dev/null || { echo "Install Claude Code first: curl -fsSL https://claude.ai/install.sh | bash"; exit 1; }
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
uv tool install --force --python 3.12 "$SOURCE"
BIN="$(uv tool dir --bin)"
"$BIN/ccu" setup --no-autostart
"$BIN/ccu" doctor || true

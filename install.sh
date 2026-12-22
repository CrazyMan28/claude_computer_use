#!/usr/bin/env bash
# Claude Computer Use (ccu) installer for Linux.
#
#   curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | bash
#
# Installs uv (if missing), installs ccu as a uv tool, then runs `ccu setup`.
# Safe to re-run: it upgrades in place, and puts the old version back if the new
# one can't answer a test call. Don't run it as root.
#
# The agent hub, phone approvals and Chrome control work the same as on Windows.
# Mouse, keyboard and screenshots need KDE or Sway on Wayland, plus ydotool.
#
# Overrides (optional):  CCU_SOURCE = path or URL to install from
#                        CCU_SETUP_ARGS = extra args for `ccu setup`
#                        CCU_APP = 1 when the desktop app runs this
set -euo pipefail

say() { echo "  $*"; }
die() { echo "  [FAIL] $*" >&2; exit 1; }

backup() {
  # Only a folder this script made is ever replaced.
  if [[ -e "$BACKUP" ]]; then
    [[ -f "$BACKUP/ccu-backup.txt" ]] || die "$BACKUP is not a ccu backup; move it away first"
    rm -rf "$BACKUP"
  fi
  mkdir -p "$(dirname "$BACKUP")"
  (umask 077; mkdir "$BACKUP")  # it holds tokens
  echo "Made by the ccu installer before an upgrade." > "$BACKUP/ccu-backup.txt"
  cp -a "$TOOL" "$BACKUP/tool"
  if [[ -d "$CONFIG" ]]; then cp -a "$CONFIG" "$BACKUP/config"; fi
  if [[ -d "$DATA/extension" ]]; then cp -a "$DATA/extension" "$BACKUP/extension"; fi
}

put_back() { # what, where
  if [[ -d "$BACKUP/$1" ]]; then rm -rf "$2"; mkdir -p "$(dirname "$2")"; cp -a "$BACKUP/$1" "$2"; fi
}

restore() {
  "$BIN/ccu" stop >/dev/null 2>&1 || true
  put_back tool "$TOOL"
  put_back config "$CONFIG"
  put_back extension "$DATA/extension"
  # New tokens, so nothing handed out by the failed version keeps working.
  "$BIN/ccu" setup "${SETUP_ARGS[@]}" --rotate-token || die "the old version was put back, but its setup failed. Run \`ccu setup\`"
}

update() {
  uv tool install --force --python 3.12 "$SOURCE" && "$BIN/ccu" setup "${SETUP_ARGS[@]}"
}

main() {
  SOURCE="${CCU_SOURCE:-https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.tar.gz}"
  read -r -a SETUP_ARGS <<< "${CCU_SETUP_ARGS:-}"
  echo "Claude Computer Use (ccu) installer"
  if ! command -v claude >/dev/null; then
    # The desktop app can install Claude Code afterwards.
    if [[ -n "${CCU_APP:-}" ]]; then say "[warn] Claude Code not found, so it is not connected yet"
    else die "Install Claude Code first: curl -fsSL https://claude.ai/install.sh | bash"; fi
  fi
  if ! command -v uv >/dev/null; then
    say "...    installing uv"
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
  fi

  CONFIG="${CCU_HOME:-$HOME/.ccu}"
  DATA="${CCU_DATA_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/ccu}"
  BACKUP="$DATA-backup"
  BIN="$(uv tool dir --bin)"
  TOOL="$(uv tool dir)/claude-computer-use"

  if [[ -x "$BIN/ccu" && -d "$TOOL" ]]; then
    "$BIN/ccu" stop >/dev/null 2>&1 || true
    trap '"$BIN/ccu" start >/dev/null 2>&1' EXIT  # if there can't be a backup, the version that works goes on
    backup
    trap - EXIT
    say "[ok]   current version backed up ($BACKUP)"
    if ! update; then
      say "...    putting the previous version back"
      restore
      die "The upgrade failed, so your previous version was put back and is running. Its tokens were replaced."
    fi
  else
    update || die "ccu could not be installed"
  fi
  "$BIN/ccu" doctor || true
}

main

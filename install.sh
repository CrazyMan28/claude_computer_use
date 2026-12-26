#!/usr/bin/env bash
# Claude Computer Use (ccu) installer for Linux.
#
#   curl -fsSL https://raw.githubusercontent.com/CrazyMan28/claude_computer_use/main/install.sh | bash
#
# Installs uv (if missing), installs ccu as a uv tool, then runs `ccu setup`.
# Then it installs the desktop app of the same release. The last line says what to do next.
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

# The desktop app of the release, if what arrives is exactly what the release lists. ccu works without it.
app() {
  local file=ccu.AppImage dir
  if [[ "$(uname -m)" != x86_64 ]]; then say "[warn] there is no desktop app for this kind of computer"; return; fi
  if command -v apt-get >/dev/null; then file=ccu.deb; fi
  say "...    downloading the desktop app"
  dir="$(mktemp -d)"
  if ! { curl -fsSL -o "$dir/SHA256SUMS.txt" "$RELEASE/SHA256SUMS.txt" && curl -fsSL -o "$dir/$file" "$RELEASE/$file" &&
         (cd "$dir" && grep "[ *]$file\$" SHA256SUMS.txt | sha256sum -c - >/dev/null 2>&1); }; then
    say "[warn] the desktop app was not installed: it could not be downloaded whole. Get $file from ${RELEASE%/download}"
  elif [[ "$file" == ccu.deb ]]; then
    mkdir -p "$DATA"; mv "$dir/$file" "$DATA/$file"
    if sudo -n apt-get install -y "$DATA/$file" >/dev/null 2>&1; then rm "$DATA/$file"; say "[ok]   desktop app installed"
    else say "[warn] the desktop app needs your password. In a terminal, run: sudo apt install $DATA/$file"; fi
  else
    mkdir -p "$DATA" "$APPS"; mv "$dir/$file" "$DATA/$file"; chmod 755 "$DATA/$file"
    printf '[Desktop Entry]\nType=Application\nName=ccu\nComment=Control panel for your AI agents\nExec="%s"\nTerminal=false\n' \
      "$DATA/$file" > "$APPS/ccu-desktop.desktop"
    say "[ok]   desktop app installed ($DATA/$file)"
  fi
  rm -rf "$dir"
}

main() {
  RELEASE="https://github.com/CrazyMan28/claude_computer_use/releases/latest/download"
  SOURCE="${CCU_SOURCE:-$RELEASE/ccu.tar.gz}"
  APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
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
  if [[ -z "${CCU_SOURCE:-}${CCU_APP:-}" ]]; then app; fi
  "$BIN/ccu" doctor || true
}

main

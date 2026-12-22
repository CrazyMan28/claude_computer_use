#!/usr/bin/env bash
# Publishes the files in a folder as this run's release: publish_release.sh <folder>
# release.yml runs it, with GH_TOKEN, GITHUB_SHA, GITHUB_REPOSITORY and GITHUB_RUN_NUMBER.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
version="$("${PYTHON:-python3}" "$here/set_version.py" --release "$GITHUB_RUN_NUMBER" | tr -d '\r')"
cd "$1"
for f in "ccu-setup-$version.exe" "ccu-$version-x86_64.AppImage" "ccu-$version-amd64.deb"; do
  [[ -f "$f" ]] || { echo "missing: $f" >&2; ls >&2; exit 1; }
done

notes="| Your device | File |
| --- | --- |
| Windows | \`ccu-setup-$version.exe\` |
| Ubuntu, Debian | \`ccu-$version-amd64.deb\` |
| Other Linux | \`ccu-$version-x86_64.AppImage\` |"
if [[ -f ccu.apk ]]; then
  mv ccu.apk "ccu-$version.apk"
  notes+="
| Android phone | \`ccu-$version.apk\` |"
else
  notes+="

This release has no Android app, because the repository has no signing key for it."
fi
notes+="

The desktop app installs ccu itself, or updates the one you have. Windows may warn that it doesn't know the publisher, because the app isn't signed with a paid certificate. \`SHA256SUMS.txt\` has every file's checksum."

sha256sum -- * > SHA256SUMS.txt
gh release create "v$version" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" --title "ccu $version" --notes "$notes" --generate-notes -- *

#!/usr/bin/env bash
# Publishes the files in a folder as this run's release: publish_release.sh <folder>
# release.yml runs it, with GH_TOKEN, GITHUB_SHA, GITHUB_REPOSITORY and GITHUB_RUN_NUMBER.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
version="$("${PYTHON:-python3}" "$here/set_version.py" --release "$GITHUB_RUN_NUMBER" | tr -d '\r')"
cd "$1"
android="ccu-$version.apk"
if [[ -f ccu-debug.apk ]]; then
  android="ccu-$version-debug.apk"
  mv ccu-debug.apk "$android"
elif [[ -f ccu.apk ]]; then
  mv ccu.apk "$android"
fi
for f in "ccu-setup-$version.exe" "ccu-$version-x86_64.AppImage" "ccu-$version-amd64.deb" ccu.tar.gz "$android"; do
  [[ -f "$f" ]] || { echo "missing: $f" >&2; ls >&2; exit 1; }
done

notes="| Your device | File |
| --- | --- |
| Windows | \`ccu-setup-$version.exe\` |
| Ubuntu, Debian | \`ccu-$version-amd64.deb\` |
| Other Linux | \`ccu-$version-x86_64.AppImage\` |
| Android phone | \`$android\` |"
if [[ "$android" == *-debug.apk ]]; then
  notes+="

The Android app is a test build, and Android doesn't install it over a ccu app from another build. Remove that one first. If it was your only paired phone, run \`ccu reset-phones\` as administrator on the computer. Then pair again."
fi
notes+="

The desktop app installs ccu itself, or updates the one you have. Windows may warn that it doesn't know the publisher, because the app isn't signed with a paid certificate. \`SHA256SUMS.txt\` has every file's checksum. The one-command installs use \`ccu.tar.gz\`."

sha256sum -- * > SHA256SUMS.txt

# Two merges close together may finish in the wrong order.
there="$(gh release list --repo "$GITHUB_REPOSITORY" --limit 100 --json tagName --jq '.[].tagName')"
latest=false
if [[ "$(printf '%s\n' "$there" "v$version" | sort -V | tail -1)" == "v$version" ]]; then latest=true; fi
gh release create "v$version" --repo "$GITHUB_REPOSITORY" --target "$GITHUB_SHA" --title "ccu $version" --notes "$notes" --generate-notes --latest="$latest" -- *

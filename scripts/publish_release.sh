#!/usr/bin/env bash
# Publishes the files in a folder as this run's release: publish_release.sh <folder>
# release.yml runs it, with GH_TOKEN, GITHUB_SHA, GITHUB_REPOSITORY and GITHUB_RUN_NUMBER.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
version="$("${PYTHON:-python3}" "$here/set_version.py" --release "$GITHUB_RUN_NUMBER" | tr -d '\r')"
cd "$1"
test_build=
if [[ -f ccu-debug.apk ]]; then test_build=1; mv ccu-debug.apk ccu.apk; fi
for f in "ccu-setup-$version.exe" "ccu-$version-x86_64.AppImage" "ccu-$version-amd64.deb" ccu.tar.gz ccu.apk; do
  [[ -f "$f" ]] || { echo "missing: $f" >&2; ls >&2; exit 1; }
done
# Names that never change, so that releases/latest/download/<name> always works. The release says the version.
mv "ccu-setup-$version.exe" ccu-setup.exe
mv "ccu-$version-x86_64.AppImage" ccu.AppImage
mv "ccu-$version-amd64.deb" ccu.deb

notes="| Your device | File |
| --- | --- |
| Windows | \`ccu-setup.exe\` |
| Ubuntu, Debian | \`ccu.deb\` |
| Other Linux | \`ccu.AppImage\` |
| Android phone | \`ccu.apk\` |"
if [[ -n "$test_build" ]]; then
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

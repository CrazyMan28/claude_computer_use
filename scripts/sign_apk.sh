#!/usr/bin/env bash
# Signs the Android app: sign_apk.sh <unsigned apk> <signed apk>
#   ANDROID_KEYSTORE           the PKCS#12 key file, in base64
#   ANDROID_KEYSTORE_PASSWORD  its password
set -euo pipefail

[[ $# == 2 && -f "$1" && -n "${ANDROID_KEYSTORE:-}" && -n "${ANDROID_KEYSTORE_PASSWORD:-}" ]] || { echo "usage: see the top of $0" >&2; exit 2; }
tools="$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1)"
dir="$(umask 077; mktemp -d)"
trap 'rm -rf "$dir"' EXIT
base64 -d <<< "$ANDROID_KEYSTORE" > "$dir/key.p12"
unset ANDROID_KEYSTORE

"$tools/zipalign" -c -P 16 4 "$1"
"$tools/apksigner" sign --ks "$dir/key.p12" --ks-type PKCS12 --ks-pass env:ANDROID_KEYSTORE_PASSWORD --out "$2" "$1"
"$tools/apksigner" verify --verbose --print-certs "$2"

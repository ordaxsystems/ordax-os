#!/bin/bash
# Debian: the compositor of bootstrap/browser-engine plus one patch. build.sh OUT_DIR
# On its own, so that a change here does not make every computer download the
# whole browser engine again.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); W=$(mktemp -d)
mkdir -p "$W/bootstrap/surface-runtime/external/patches"
cp -a "$HERE/../browser-engine" "$W/bootstrap/browser-engine"
cp -a "$HERE/../surface-runtime/external/patches/cage" "$W/bootstrap/surface-runtime/external/patches/cage"
cp "$HERE"/*.patch "$W/bootstrap/browser-engine/cage/"
chmod +x "$W/bootstrap/browser-engine/build-cage.sh"
"$W/bootstrap/browser-engine/build-cage.sh" "$1"

#!/bin/bash
# Publishes the image the system already pins; anything else is refused.
# publish.sh IMAGE
set -euo pipefail
PIN=$(cd "$(dirname "$0")/../.." && pwd)/system/surface/runtime/windows-engine.json
read -r url sha < <(python3 -c 'import json,sys; p=json.load(open(sys.argv[1])); print(p["url"], p["sha256"])' "$PIN")
[ "$sha" != None ] || { echo "no Windows engine is pinned" >&2; exit 1; }
tag=$(basename "$(dirname "$url")")
if gh release view "$tag" >/dev/null 2>&1; then echo "$tag is already published"; exit 0; fi
echo "$sha  $1" | sha256sum -c -
gh release create "$tag" "$1" --latest=false --title "Windows engine ${tag##*-}" \
    --notes "Wine 11.0 (LGPL-2.1-or-later), DXVK (Zlib) and the Debian libraries and graphics drivers they need. Sources: bootstrap/windows-compat-runtime/source.json, with the changes in bootstrap/windows-engine/*.patch, and bootstrap/windows-engine/source.json. Checksum in system/surface/runtime/windows-engine.json."

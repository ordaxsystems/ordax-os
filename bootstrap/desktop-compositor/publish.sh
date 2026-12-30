#!/bin/bash
# Publishes the compositor the system already pins; anything else is refused.
# publish.sh COMPOSITOR
set -euo pipefail
PIN=$(cd "$(dirname "$0")/../.." && pwd)/system/surface/runtime/compositor.json
read -r url sha < <(python3 -c 'import json,sys; p=json.load(open(sys.argv[1])); print(p["url"], p["sha256"])' "$PIN")
tag=$(basename "$(dirname "$url")")
if gh release view "$tag" >/dev/null 2>&1; then echo "$tag is already published"; exit 0; fi
echo "$sha  $1" | sha256sum -c -
gh release create "$tag" "$1" --latest=false --title "Desktop compositor ${tag##*-}" \
    --notes "Cage with an area several programs of the OrdaX desktop take turns in. Built by bootstrap/desktop-compositor; checksum in system/surface/runtime/compositor.json."

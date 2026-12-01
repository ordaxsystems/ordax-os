#!/bin/sh
set -eu

PIN=/etc/ordax/portable-stable-base.sha256

case "${1:-}" in
    verify) ;;
    *)
        echo "usage: ordax-portable-base-verify verify" >&2
        exit 2
        ;;
esac

set -- $(cat "$PIN" 2>/dev/null) || {
    echo "ordax-portable-base-verify: Stable Base hash pin is missing or unreadable" >&2
    exit 1
}

DIGEST=${1:-}
PIN_PATH=${2:-}
[ "$#" -eq 2 ] || exit 1
[ "${#DIGEST}" -eq 64 ] || exit 1
case "$DIGEST" in
    *[!0-9a-f]*) exit 1 ;;
esac
BASE="/ordax-data/.ordax/base/sha256/$DIGEST/stable-base.erofs"
[ "$PIN_PATH" = "$BASE" ] || {
    echo "ordax-portable-base-verify: Stable Base pin path is not canonical" >&2
    exit 1
}

cat "$BASE" >/dev/null 2>&1 || {
    echo "ordax-portable-base-verify: pinned Stable Base is missing or unreadable" >&2
    exit 1
}

/bin/busybox sha256sum -c "$PIN" >/dev/null 2>&1 || {
    echo "ordax-portable-base-verify: Stable Base SHA-256 does not match initramfs pin" >&2
    exit 1
}

echo "ORDAX_PORTABLE_STABLE_BASE=VERIFIED"

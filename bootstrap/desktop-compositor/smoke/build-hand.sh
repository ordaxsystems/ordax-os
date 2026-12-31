#!/bin/bash
# build-hand.sh OUT: smoke/hand.c, with the protocol this machine has
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); W=$(mktemp -d)
XML=$(pkg-config --variable=pkgdatadir wlr-protocols)/unstable/wlr-virtual-pointer-unstable-v1.xml
wayland-scanner client-header "$XML" "$W/virtual-pointer.h"; wayland-scanner private-code "$XML" "$W/virtual-pointer.c"
gcc -I"$W" -o "$1" "$HERE/hand.c" "$W/virtual-pointer.c" $(pkg-config --cflags --libs wayland-client)

#!/bin/bash
# build-hand.sh DIR: hand and early, the small programs of floating.sh, with their protocols
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); W=$(mktemp -d)
build() { # NAME PROTOCOL.xml HEADER
    wayland-scanner client-header "$2" "$W/$3.h"; wayland-scanner private-code "$2" "$W/$3.c"
    gcc -I"$W" -o "$OUT/$1" "$HERE/$1.c" "$W/$3.c" $(pkg-config --cflags --libs wayland-client)
}
OUT=$1
build hand "$HERE/wlr-virtual-pointer-unstable-v1.xml" virtual-pointer
build early "$(pkg-config --variable=pkgdatadir wayland-protocols)/stable/xdg-shell/xdg-shell.xml" xdg-shell

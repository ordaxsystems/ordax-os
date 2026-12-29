#!/bin/bash
# Debian: the compositor of the runtime plus one patch. build-cage.sh OUT_DIR
#   OUT_DIR/cage      musl, for the Surface runtime: it loads the runtime's own libraries
#   OUT_DIR/test/     the same source for this machine, with its wlroots, for smoke/area.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); OUT=$(realpath -m "$1"); W=$(mktemp -d)
mkdir -p "$OUT/test"
get() { # get NAME: the pinned source, unpacked in $W/NAME
    local url sha
    read -r url sha < <(python3 -c 'import json,sys; i=json.load(open(sys.argv[1]))[sys.argv[2]]; print(i["url"], i["sha256"])' "$HERE/source.json" "$1")
    curl -fsSL --retry 4 -o "$W/$1.tar.gz" "$url"
    echo "$sha  $W/$1.tar.gz" | sha256sum -c -
    mkdir "$W/$1"; tar xzf "$W/$1.tar.gz" -C "$W/$1" --strip-components=1
}
get wlroots; get cage
for p in "$HERE"/../surface-runtime/external/patches/cage/*.patch "$HERE"/cage/*.patch; do patch -d "$W/cage" -p1 <"$p"; done

meson setup "$W/wb" "$W/wlroots" --prefix="$W/i" --libdir=lib --buildtype=release -Dexamples=false -Dxwayland=disabled \
    -Dbackends=drm,libinput -Drenderers=gles2 -Dallocators=gbm -Dwerror=false
ninja -C "$W/wb" install >"$W/wb.log" || { tail -40 "$W/wb.log"; exit 1; }
export PKG_CONFIG_PATH=$W/i/lib/pkgconfig
meson setup "$W/cb" "$W/cage" --buildtype=release -Dman-pages=disabled -Dwerror=true
ninja -C "$W/cb"
cp "$W/cb/cage" "$W"/i/lib/libwlroots-0.20.so "$OUT/test/"

# The runtime has these libraries under these names; only their names are needed to link.
H=$W/h; mkdir -p "$H" "$W/stub"
for name in linux asm-generic; do ln -s "/usr/include/$name" "$H/$name"; done
ln -s "/usr/include/$(gcc -print-multiarch)/asm" "$H/asm"
for file in /usr/include/wayland-*.h /usr/include/{wayland-protocols,xkbcommon,pixman-1,libinput.h,libudev.h}; do ln -s "$file" "$H/"; done
LIBS=(libwlroots-0.20.so libwayland-server.so.0 libxkbcommon.so.0 libinput.so.10)
for name in "${LIBS[@]}"; do musl-gcc -shared -nostdlib -Wl,-soname,"$name" -o "$W/stub/$name" -x c /dev/null; done
SOURCES=(); for file in "$W"/cage/*.c; do [ "${file##*/}" = xwayland.c ] || SOURCES+=("$file"); done
musl-gcc -std=c11 -O2 -Wall -Wno-unused-parameter -DWLR_USE_UNSTABLE -ffile-prefix-map="$W"=/build \
    -I"$W/cb" -I"$W/cage" -I"$W/i/include/wlroots-0.20" $(find "$W/wb" -name '*-protocol.h' -printf '-I%h\n' | sort -u) \
    -I"$H" -I"$H/pixman-1" -o "$OUT/cage" "${SOURCES[@]}" \
    -Wl,--no-as-needed "${LIBS[@]/#/$W/stub/}" -lm -Wl,--unresolved-symbols=ignore-all -Wl,-z,now -pie -fPIE
strip "$OUT/cage"
readelf -d "$OUT/cage" | grep -E 'NEEDED|FLAGS'; readelf -l "$OUT/cage" | grep interpreter

#!/bin/bash
# Debian: Wine from the pinned source, 64 and 32 bits in one build. build-wine.sh ARCHIVE OUT_DIR
# ARCHIVE is what bootstrap/windows-compat-runtime/build.py fetch-source checked.
# 32-bit programs run without any 32-bit Linux library (new WoW64).
# The place is always the same, so that ccache finds what another build made.
# WINE_BUILD names a finished build directory instead, for a local trial.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); ARCHIVE=$(realpath -m "$1"); OUT=$(realpath -m "$2"); W=/tmp/ordax-wine; rm -rf "$W"; mkdir -p "$W" "$OUT"
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0
if [ -z "${WINE_BUILD:-}" ]; then
    tar xJf "$ARCHIVE" -C "$W"
    for change in "$HERE"/*.patch; do patch -d "$(ls -d "$W"/wine-*/)" -p1 <"$change"; done
    WINE_BUILD=$W/build; mkdir "$WINE_BUILD"; cd "$WINE_BUILD"
    FLAGS="-O2 -g0 -ffile-prefix-map=$W=/build"
    "$(ls -d "$W"/wine-*/)configure" --prefix=/opt/wine --enable-archs=i386,x86_64 --disable-tests --with-wayland --without-x \
        --without-gstreamer --without-ffmpeg --without-cups --without-sane --without-gphoto --without-pcap --without-opencl \
        --without-usb --without-v4l2 --without-oss --without-alsa --without-krb5 --without-netapi --without-capi --without-pcsclite \
        CC="ccache gcc" x86_64_CC="ccache x86_64-w64-mingw32-gcc" i386_CC="ccache i686-w64-mingw32-gcc" CFLAGS="$FLAGS" CROSSCFLAGS="$FLAGS" >configure.log || { tail -40 configure.log; exit 1; }
    make -j"$(nproc)" >make.log 2>&1 || { tail -60 make.log; exit 1; }
fi
cd "$WINE_BUILD"
make install-lib DESTDIR="$OUT" >"$W/install.log" 2>&1 || { tail -40 "$W/install.log"; exit 1; }
cd "$OUT/opt/wine"
find . -type f -name '*.so' -exec strip --strip-unneeded {} +
grep -q ordax-windows lib/wine/x86_64-unix/winewayland.so
du -sh "$OUT/opt/wine"

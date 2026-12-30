#!/bin/bash
# Debian: Wine from the pinned source, 64 and 32 bits in one build. build-wine.sh OUT_DIR
# 32-bit programs run without any 32-bit Linux library (new WoW64).
# WINE_BUILD names a finished build directory instead, for a local trial.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); OUT=$(realpath -m "$1"); W=$(mktemp -d); mkdir -p "$OUT"
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0
if [ -z "${WINE_BUILD:-}" ]; then
    python3 "$HERE/../windows-compat-runtime/build.py" fetch-source --cache-dir "$W/cache" --proof-out "$W/proof.json"
    tar xJf "$W"/cache/wine-*.tar.xz -C "$W"
    WINE_BUILD=$W/build; mkdir "$WINE_BUILD"; cd "$WINE_BUILD"
    FLAGS="-O2 -g0 -ffile-prefix-map=$W=/build"
    "$(ls -d "$W"/wine-*/)configure" --prefix=/opt/wine --enable-archs=i386,x86_64 --disable-tests --with-wayland --without-x \
        --without-gstreamer --without-ffmpeg --without-cups --without-sane --without-gphoto --without-pcap --without-opencl \
        --without-usb --without-v4l2 --without-oss --without-alsa --without-krb5 --without-netapi --without-capi --without-pcsclite \
        CFLAGS="$FLAGS" CROSSCFLAGS="$FLAGS" >configure.log || { tail -40 configure.log; exit 1; }
    make -j"$(nproc)" >make.log 2>&1 || { tail -60 make.log; exit 1; }
fi
cd "$WINE_BUILD"
make install-lib DESTDIR="$OUT" >"$W/install.log" 2>&1 || { tail -40 "$W/install.log"; exit 1; }
cd "$OUT/opt/wine"
find . -type f -name '*.so' -exec strip --strip-unneeded {} +
du -sh "$OUT/opt/wine"

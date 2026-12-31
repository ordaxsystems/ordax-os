#!/bin/bash
# Debian: Wine from the pinned source, 64 and 32 bits in one build. build-wine.sh ARCHIVE OUT_DIR
# ARCHIVE is what bootstrap/windows-compat-runtime/build.py fetch-source checked.
# 32-bit programs run without any 32-bit Linux library (new WoW64).
# WINE_BUILD names a finished build directory instead, for a local trial.
set -euo pipefail
ARCHIVE=$(realpath -m "$1"); OUT=$(realpath -m "$2"); W=$(mktemp -d); mkdir -p "$OUT"
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0
if [ -z "${WINE_BUILD:-}" ]; then
    tar xJf "$ARCHIVE" -C "$W"
    # One name for every window, so the desktop gives them its free area (owner_windows.py).
    DRIVER=$(ls "$W"/wine-*/dlls/winewayland.drv/wayland_surface.c)
    [ "$(grep -c 'xdg_toplevel_set_app_id(surface->xdg_toplevel, process_name);' "$DRIVER")" = 1 ]
    sed -i 's/xdg_toplevel_set_app_id(surface->xdg_toplevel, process_name);/xdg_toplevel_set_app_id(surface->xdg_toplevel, "ordax-windows");/' "$DRIVER"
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
grep -q ordax-windows lib/wine/x86_64-unix/winewayland.so
du -sh "$OUT/opt/wine"

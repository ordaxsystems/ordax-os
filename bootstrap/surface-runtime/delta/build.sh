#!/bin/bash
# Build only what the daily-use runtime adds, against an existing runtime.
#
#   build.sh BASE.erofs CACHE_DIR WORK_DIR OUT.erofs
#
# The canonical producer is ../build.py: one Buildroot build of the whole
# image, hours of CPU. This is the cheap path for the owner's own stick:
# the exact libraries of BASE stay as they are and every new component is
# cross-compiled against them, with the options Buildroot 2026.08 uses.
# sources.json pins BASE and every input. Host needs: gcc, autotools, meson,
# ninja, cmake, flex, bison, gperf, erofs-utils, root.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); FONTS=$HERE/../external/package/ordax-fonts
BASE=$(realpath "$1"); C=$(realpath -m "$2"); W=$(realpath -m "$3"); OUT=$(realpath -m "$4")
J=${JOBS:-$(nproc)}; T=x86_64-linux-musl
MAP=-ffile-prefix-map=$W=/build # same bytes from any directory
SR=$W/sr; I=$W/i; S=$W/s; B=$W/b
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0
mkdir -p "$W" "$W/logs" "$S" "$B" "$I"
[ "$(sha256sum <"$BASE" | cut -c1-64)" = "$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["base_sha256"])' "$HERE/sources.json")" ] ||
    { echo "BASE is not the pinned runtime" >&2; exit 1; }
"$HERE/fetch.py" "$C"

step() { # step NAME cmd...: once per work directory, log kept
    [ -e "$W/logs/$1.ok" ] && return 0
    local n=$1 rc; shift; echo "$(date +%T) $n"
    # Not "( ... ) || ...": that form turns errexit off inside the step.
    set +e; ( set -e; "$@" ) >"$W/logs/$n.log" 2>&1; rc=$?; set -e
    [ "$rc" -eq 0 ] || { tail -30 "$W/logs/$n.log" >&2; echo "FAILED: $n" >&2; exit 1; }
    touch "$W/logs/$n.ok"
}
src() { # src NAME: a fresh source tree
    rm -rf "${S:?}/$1"; mkdir -p "$S/$1"
    if [ -d "$C/git/$1" ]; then
        local commit; commit=$(python3 -c 'import json,sys;print(next(s["commit"] for s in json.load(open(sys.argv[1]))["sources"] if s["name"]==sys.argv[2]))' "$HERE/sources.json" "$1")
        git -C "$C/git/$1" archive "$commit" | tar x -C "$S/$1"
    else
        set -- "$1" "$C/files/$1"[-_][0-9]*; tar xf "$2" -C "$S/$1" --strip-components=1
    fi
}
patches() { local p; for p in "$S/buildroot/package/$1"/*.patch; do patch -d "$S/$1" -p1 -s <"$p"; done; }

base() {
    rm -rf "$W/base" "$SR"; fsck.erofs --extract="$W/base" "$BASE"
    mkdir -p "$SR/usr/include" "$W/debs"
    cp -a "$W/base/lib" "$SR/lib"; cp -a "$W/base/usr/lib" "$SR/usr/lib"; ln -s lib "$SR/lib64"; ln -s lib "$SR/usr/lib64"
    local d; for d in "$C"/debs/*.deb; do dpkg-deb -x "$d" "$W/debs"; done
    # Headers and pkg-config files only: the libraries are BASE's own.
    cp -a "$W/debs/usr/lib/x86_64-linux-musl/." "$SR/usr/lib/"; cp -a "$W/debs/usr/include/." "$SR/usr/include/"
    cp -a "$W/debs/usr/include/x86_64-linux-gnu/." "$SR/usr/include/"; cp -a "$W/debs/usr/include/x86_64-linux-musl/." "$SR/usr/include/"
    rm -rf "$SR/usr/include/x86_64-linux-gnu" "$SR/usr/include/x86_64-linux-musl" "$SR/usr/lib/libc.so" "$SR/usr/lib/libc.a"
    ln -s ../../lib/libc.so "$SR/usr/lib/libc.so"
    mkdir -p "$SR/usr/lib/pkgconfig" "$SR/usr/share" "$SR/usr/bin"
    cp -a "$W"/debs/usr/lib/x86_64-linux-gnu/pkgconfig/. "$SR/usr/lib/pkgconfig/"; cp -a "$W/debs/usr/share/pkgconfig/." "$SR/usr/lib/pkgconfig/" 2>/dev/null || true
    cp -a "$W/debs/usr/bin/." "$SR/usr/bin/"
    local inc; for inc in "$W"/debs/usr/lib/x86_64-linux-gnu/*/include; do d=$(basename "$(dirname "$inc")"); mkdir -p "$SR/usr/lib/$d"; cp -a "$inc" "$SR/usr/lib/$d/"; done
    sed -i 's#/lib/x86_64-linux-gnu#/lib#g; s#/include/x86_64-linux-gnu#/include#g; /^\(Requires\|Libs\).private/d' "$SR"/usr/lib/pkgconfig/*.pc
    rm -f "$SR"/usr/lib/pkgconfig/gstreamer-gl*.pc # Ubuntu's asks for X11; nothing here uses it
    # (Private requirements only matter to static linking.)
    # BASE carries only versioned names for libraries nothing linked by name.
    local l n; for l in "$SR"/usr/lib/*.so.* "$SR"/lib/*.so.*; do n=${l##*/}; n=${n%%.so.*}.so
        [ -e "$SR/usr/lib/$n" ] || ln -s "$(realpath --relative-to="$SR/usr/lib" "$l")" "$SR/usr/lib/$n"; done
}
toolchain() {
    src gcc; local p; for p in "$S"/buildroot/package/gcc/15.3.0/*.patch; do patch -d "$S/gcc" -p1 -s <"$p"; done
    rm -rf "$W/x" "$B/gcc"; mkdir -p "$W/x/bin" "$W/x/$T/bin" "$B/gcc"
    # The host binutils already target x86-64 ELF.
    for p in as ld ld.bfd ar ranlib nm strip objcopy objdump readelf; do
        ln -s "$(command -v $p)" "$W/x/bin/$T-$p"; ln -s "$(command -v $p)" "$W/x/$T/bin/$p"; done
    cd "$B/gcc"; "$S/gcc/configure" --prefix="$W/x" --target=$T --with-sysroot="$SR" --enable-languages=c,c++ \
        --disable-multilib --disable-bootstrap --disable-nls --disable-libsanitizer --disable-libssp --disable-libquadmath \
        --disable-libgomp --disable-libitm --disable-libvtv --enable-threads --enable-tls --enable-shared --disable-werror --enable-libstdcxx-backtrace=no \
        CFLAGS=-O1 CXXFLAGS=-O1
    make -j"$J"; make install; rm -rf "$S/gcc" "$B/gcc"
}

cross() { # environment for autotools and make
    export PATH=$W/x/bin:$PATH CC=$T-gcc CXX=$T-g++ AR=$T-ar RANLIB=$T-ranlib STRIP=$T-strip NM=$T-nm CFLAGS="-O2 $MAP" CXXFLAGS="-O2 $MAP"
    export PKG_CONFIG_LIBDIR=$SR/usr/lib/pkgconfig PKG_CONFIG_SYSROOT_DIR=$SR PKG_CONFIG_PATH=
}
cat >"$W/cross.ini" <<INI
[binaries]
c='$W/x/bin/$T-gcc'
cpp='$W/x/bin/$T-g++'
ar='$W/x/bin/$T-ar'
strip='$W/x/bin/$T-strip'
pkg-config='$(command -v pkg-config)'
exe_wrapper=['$SR/lib/ld-musl-x86_64.so.1','--library-path','$SR/usr/lib:$SR/lib']
[properties]
sys_root='$SR'
pkg_config_libdir='$SR/usr/lib/pkgconfig'
[built-in options]
c_args=['$MAP']
cpp_args=['$MAP']
[host_machine]
system='linux'
cpu_family='x86_64'
cpu='x86_64'
endian='little'
INI
cat >"$W/toolchain.cmake" <<CM
set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR x86_64)
set(CMAKE_C_COMPILER $W/x/bin/$T-gcc)
set(CMAKE_CXX_COMPILER $W/x/bin/$T-g++)
set(CMAKE_C_FLAGS_INIT $MAP)
set(CMAKE_CXX_FLAGS_INIT $MAP)
set(CMAKE_FIND_ROOT_PATH $SR)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)
CM
sysroot() { cp -a "$I/$1/." "$SR/"; find "$SR" -name '*.la' -delete; } # what later packages link against
auto() { # auto NAME args...: configure && make && install, staged into I and the sysroot
    local n=$1; shift; cross; rm -rf "${I:?}/$n" "${B:?}/$n"; mkdir -p "$B/$n"; cd "$B/$n"
    "$S/$n/configure" --host=$T --prefix=/usr --sysconfdir=/etc --localstatedir=/var --libdir=/usr/lib --disable-static --enable-shared "$@"
    make -j"$J" ${MAKE_VAR:+"$MAKE_VAR"}; make install ${MAKE_VAR:+"$MAKE_VAR"} DESTDIR="$I/$n"; sysroot "$n"
}
mes() { # mes NAME SRCDIR "TARGETS" args...
    local n=$1 d=$2 targets=$3; shift 3; rm -rf "${B:?}/$n" "${I:?}/$n"
    meson setup "$B/$n" "$d" --cross-file "$W/cross.ini" --prefix=/usr --libdir=lib --buildtype=release \
        --wrap-mode=nofallback --auto-features=disabled "$@"
    # shellcheck disable=SC2086
    ninja -j"$J" -C "$B/$n" $targets
}
cm() { local n=$1; shift; rm -rf "${B:?}/$n" "${I:?}/$n"
    cmake -S "$S/$n" -B "$B/$n" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$W/toolchain.cmake" -DCMAKE_INSTALL_PREFIX=/usr \
        -DCMAKE_INSTALL_LIBDIR=lib -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=ON "$@"
    PKG_CONFIG_LIBDIR=$SR/usr/lib/pkgconfig PKG_CONFIG_SYSROOT_DIR=$SR ninja -j"$J" -C "$B/$n"
    DESTDIR=$I/$n ninja -C "$B/$n" install; sysroot "$n"
}
cmenv() { export PKG_CONFIG_LIBDIR=$SR/usr/lib/pkgconfig PKG_CONFIG_SYSROOT_DIR=$SR; cm "$@"; }

gudev() { src gudev; mes gudev "$S/gudev" "" -Dintrospection=disabled -Dvapi=disabled -Dtests=disabled
    DESTDIR=$I/gudev meson install -C "$B/gudev" --no-rebuild; sysroot gudev; }
ogg() { src ogg; (cd "$S/ogg" && ./autogen.sh); auto ogg; }
vorbis() { src vorbis; (cd "$S/vorbis" && ./autogen.sh); auto vorbis --disable-oggtest; }
P=usr/lib/gstreamer-1.0
gstbase() { src gst; mes gstbase "$S/gst/subprojects/gst-plugins-base" "" -Dogg=enabled -Dvorbis=enabled -Dvideorate=enabled
    rm -rf "$W/gstdev"; DESTDIR=$W/gstdev meson install -C "$B/gstbase" --no-rebuild
    cp -a "$W/gstdev/usr/include/." "$SR/usr/include/"; cp -a "$W/gstdev/usr/lib/pkgconfig/." "$SR/usr/lib/pkgconfig/" # good needs these
    install -Dt "$I/gstbase/$P" "$W/gstdev/$P"/libgst{ogg,vorbis,videorate}.so; }
gstgood() { mes gstgood "$S/gst/subprojects/gst-plugins-good" "" \
        -Did3demux=enabled -Djpeg=enabled -Dv4l2=enabled -Dv4l2-gudev=enabled -Dv4l2-libv4l2=disabled -Dv4l2-probe=false
    install -Dt "$I/gstgood/$P" "$B"/gstgood/{gst/id3demux/libgstid3demux,ext/jpeg/libgstjpeg,sys/v4l2/libgstvideo4linux2}.so; }
libva() { src libva; mes libva "$S/libva" "" -Ddriverdir=/usr/lib/va -Dwith_x11=no -Dwith_glx=no -Dwith_wayland=no
    DESTDIR=$I/libva meson install -C "$B/libva" --no-rebuild; sysroot libva; }
# i965, not iHD: decodes H.264, HEVC and 8-bit VP9 on Apollo Lake (gen9, PCI 5a84/5a85) at a tenth of the size.
i965() { src i965; mes i965 "$S/i965" "" -Ddriverdir=/usr/lib/va -Dwith_x11=no -Dwith_wayland_drm=no
    DESTDIR=$I/i965 meson install -C "$B/i965" --no-rebuild; }
# No udev: the plugin then tries /dev/dri/renderD* itself.
gstva() { mes gstva "$S/gst/subprojects/gst-plugins-bad" "sys/va/libgstva.so" -Dva=enabled -Dudev=disabled
    install -Dt "$I/gstva/$P" "$B/gstva/sys/va/libgstva.so"
    install -d "$I/gstva/usr/lib"; cp -a "$B"/gstva/gst-libs/gst/va/libgstva-1.0.so.0* "$I/gstva/usr/lib/"; rm -rf "$I"/gstva/usr/lib/*.p "$I"/gstva/usr/lib/*.symbols; }
readline() { src readline; MAKE_VAR=SHLIB_LIBS=-lncurses auto readline --with-curses bash_cv_termcap_lib=libncurses; }
sbc() { src sbc; auto sbc --disable-tester --disable-tools; }
bluez() { src bluez; (cd "$S/bluez" && ./bootstrap)
    auto bluez --with-udevdir=/lib/udev --with-dbussystembusdir=/usr/share/dbus-1/system-services \
        --with-dbussessionbusdir=/usr/share/dbus-1/services --with-dbusconfdir=/usr/share --enable-library --enable-client --enable-udev \
        --disable-{cups,manpages,obex,monitor,tools,experimental,mesh,midi,network,nfc,sixaxis,hid2hci,test,systemd}; }
pipewire() { src pipewire; mes pipewire "$S/pipewire" "$(printf 'spa/plugins/bluez5/libspa-%s.so ' bluez5 codec-bluez5-{faststream,hfp-cvsd,hfp-msbc,opus,opus-g,sbc})" -Dspa-plugins=enabled -Dbluez5=enabled -Dbluez5-codec-opus=enabled \
        -Dopus=enabled -Daudioconvert=enabled -Dsupport=enabled -Ddbus=enabled -Dudev=enabled -Dsession-managers=[]
    install -Dt "$I/pipewire/usr/lib/spa-0.2/bluez5" "$B"/pipewire/spa/plugins/bluez5/libspa-*.so
    install -Dm644 -t "$I/pipewire/usr/share/spa-0.2/bluez5" "$S/pipewire/spa/plugins/bluez5/bluez-hardware.conf"; }
libusb() { src libusb; auto libusb --enable-udev --disable-examples-build --disable-tests-build; }
lcms() { src lcms; auto lcms --without-jpeg --without-tiff; }
cups() { src cups; patches cups; cross; cd "$S/cups"; autoconf -f
    ./configure --host=$T --prefix=/usr --sysconfdir=/etc --localstatedir=/var --libdir=/usr/lib \
        --with-docdir=/usr/share/cups/doc-root --disable-gssapi --disable-pam --with-cups-user=lp --with-cups-group=lp \
        --with-system-groups="lpadmin sys root" --disable-libpaper --without-rcdir --enable-dbus --with-tls=gnutls --enable-libusb --with-dnssd=no
    make -j"$J"; rm -rf "$I/cups"; make install BUILDROOT="$I/cups" DSTROOT="$I/cups"; sysroot cups; }
qpdf() { src qpdf; cmenv qpdf -DREQUIRE_CRYPTO_GNUTLS=ON -DUSE_IMPLICIT_CRYPTO=OFF -DBUILD_STATIC_LIBS=OFF -DINSTALL_EXAMPLES=OFF -DBUILD_DOC=OFF; }
poppler() { src poppler; cmenv poppler -DENABLE_CPP=ON -DENABLE_DCTDECODER=libjpeg -DENABLE_LIBOPENJPEG=none -DENABLE_LCMS=ON \
        -DENABLE_{BOOST,GLIB,GOBJECT_INTROSPECTION,GPGME,LIBCURL,LIBTIFF,NSS3,QT5,QT6,UTILS}=OFF -DENABLE_UNSTABLE_API_ABI_HEADERS=ON \
        -DBUILD_{CPP,GTK,MANUAL,QT5,QT6}_TESTS=OFF; }
filters() { src cups-filters; patches cups-filters; cross; cd "$S/cups-filters"; autoreconf -fi
    printf '#!/bin/sh\nexec /bin/sh %s "$@" | sed "s#-I/usr/include##; s#-L/usr/lib##"\n' "$I/cups/usr/bin/cups-config" >"$W/cups-config"; chmod +x "$W/cups-config"
    ./configure --host=$T --prefix=/usr --sysconfdir=/etc --localstatedir=/var --libdir=/usr/lib --disable-static --enable-imagefilters \
        --with-cups-config="$W/cups-config" --with-pdftops=pdftops --with-jpeg --with-png --without-tiff --without-rcdir \
        --with-test-font-path=/dev/null --enable-dbus --enable-poppler \
        --disable-{mutool,foomatic,braille,avahi,ghostscript,ijs,exif}
    make -j"$J"; rm -rf "$I/cups-filters"; make install DESTDIR="$I/cups-filters"; }

step src-buildroot src buildroot
step base base
for p in toolchain gudev ogg vorbis gstbase gstgood libva i965 gstva readline sbc bluez pipewire libusb lcms cups qpdf poppler filters; do step $p $p; done
step fonts python3 -c '
import hashlib,sys,subprocess,pathlib
pkg,cache,out=map(pathlib.Path,sys.argv[1:4]); out.mkdir(parents=True,exist_ok=True)
mk=(pkg/"ordax-fonts.mk").read_text(); v=mk.split("ORDAX_FONTS_VERSION = ")[1].split()[0]
urls=[f"https://github.com/mozilla/twemoji-colr/releases/download/v{v}/Twemoji.Mozilla.ttf",next(w for w in mk.split() if w.endswith("/DroidSansFallback.ttf") and w.startswith("https"))]
want={l.split()[2]:l.split()[1] for l in (pkg/"ordax-fonts.hash").read_text().splitlines() if l.startswith("sha256")}
for u in urls:
    n=u.rsplit("/",1)[1]; f=cache/"files"/n
    if not f.exists(): subprocess.run(["curl","-fsSL","-o",f,u],check=True)
    assert hashlib.sha256(f.read_bytes()).hexdigest()==want[n],n
    (out/n).write_bytes(f.read_bytes())
' "$FONTS" "$C" "$I/fonts/usr/share/fonts/ordax"
"$HERE/assemble.py" "$W" "$OUT"

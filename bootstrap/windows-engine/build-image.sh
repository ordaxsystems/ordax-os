#!/bin/bash
# Debian: the read-only image. build-image.sh WINE_DIR OUT.erofs (WINE_DIR from build-wine.sh)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); WINE=$(realpath "$1"); OUT=$(realpath -m "$2"); W=$(mktemp -d); R=$W/root
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0
pin() { python3 -c 'import functools,json,sys; v=functools.reduce(dict.__getitem__, sys.argv[2:], json.load(open(sys.argv[1])))
print(",".join(v) if isinstance(v, list) else v)' "$HERE/source.json" "$@"; }

# A dated snapshot: the same packages every time. The graphics drivers alone come
# from the newer suite: the stable ones do not know older NVIDIA cards well.
SNAPSHOT="deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/$(pin debian snapshot)"
for name in $(pin debian newer sources | tr , ' '); do
    printf 'Package: src:%s\nPin: release n=%s\nPin-Priority: 900\n\n' "$name" "$(pin debian newer suite)"
done >"$W/newer"
mmdebstrap --variant=extract --include="$(pin debian packages)" \
    --setup-hook='mkdir -p "$1/etc/apt/preferences.d"' --setup-hook="copy-in $W/newer /etc/apt/preferences.d" \
    "$(pin debian suite)" "$R" "$SNAPSHOT $(pin debian suite) main" "$SNAPSHOT $(pin debian newer suite) main"
grep -A8 -E '^Package: (mesa-vulkan-drivers|libgl1-mesa-dri|libdrm2)$' "$R/var/lib/dpkg/status" | grep -E '^(Package|Version)' || true
for name in bin sbin lib lib64; do # one place for programs and libraries, whatever each package chose
    if [ -d "$R/$name" ] && [ ! -L "$R/$name" ]; then mkdir -p "$R/usr/$name"; cp -a "$R/$name/." "$R/usr/$name/"; rm -rf "${R:?}/$name"; fi
    mkdir -p "$R/usr/$name"; ln -sfn "usr/$name" "$R/$name"
done
test -e "$R/lib64/ld-linux-x86-64.so.2"
ldconfig -r "$R"
mkdir -p "$W/certs"; find "$R/usr/share/ca-certificates" -name '*.crt' | sort | xargs cat >"$W/certs/ca.crt"
mkdir -p "$R/etc/ssl/certs"; cp "$W/certs/ca.crt" "$R/etc/ssl/certs/ca-certificates.crt"
mkdir -p "$R/usr/lib/locale"; localedef --prefix="$R" --no-archive -i pt_BR -f UTF-8 pt_BR.UTF-8 # Windows in Portuguese
mkdir -p "$R/opt"; cp -a "$WINE/opt/wine" "$R/opt/wine"

# Direct3D: DXVK for the cards that can, Wine's own for the others, and the program that tells which.
curl -fsSL --retry 5 -o "$W/dxvk.tar.gz" "$(pin dxvk url)"; echo "$(pin dxvk sha256)  $W/dxvk.tar.gz" | sha256sum -c -
python3 -I "$HERE/direct3d.py" "$W/dxvk.tar.gz" "$R"
gcc -O2 -Wall -Werror -s -Wl,--build-id=none -o "$R/opt/direct3d/has-vulkan" "$HERE/has-vulkan.c" -lvulkan
# Drivers of virtual machines and of other processors.
for driver in "$R"/usr/share/vulkan/icd.d/*.json; do
    case "${driver##*/}" in intel_icd*|intel_hasvk_icd*|radeon_icd*|nouveau_icd*|lvp_icd*) continue ;; esac
    rm -f "$R"/usr/lib/x86_64-linux-gnu/"$(basename "$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["ICD"]["library_path"])' "$driver")")" "$driver"
done
[ "$(ls "$R"/usr/share/vulkan/icd.d | grep -cE '^(intel|intel_hasvk|radeon|nouveau|lvp)_icd')" = 5 ]

# Only what a program reads while running; the licences stay.
find "$R/usr/share/doc" -type f ! -name copyright -delete 2>/dev/null || true
for path in var/lib/dpkg var/lib/apt var/cache var/log etc/apt etc/hostname etc/resolv.conf run tmp dev \
    usr/share/{man,info,lintian,bug,zoneinfo,gtk-doc,locale,fonts} usr/lib/{systemd,apt,dpkg} usr/sbin usr/include usr/games; do
    rm -rf "${R:?}/$path"
done
find "$R/usr/share/doc" -type d -empty -delete
find "$R/usr/bin" -type f ! -name bash ! -name dash -delete
# Places windows_launch.py fills while a program runs.
mkdir -p "$R"/{app,dev,proc,sys,tmp,run,home/ordax,usr/sbin,usr/share/fonts,var/log,var/cache}
: >"$R/etc/resolv.conf"
printf 'root:x:0:0::/root:/bin/sh\nordax:x:1200:1200::/home/ordax:/bin/sh\n' >"$R/etc/passwd"
printf 'root:x:0:\nordax:x:1200:\n' >"$R/etc/group"
# Every library Wine is linked to is inside.
missing=$(cd "$R"; find opt/wine opt/direct3d usr/lib/x86_64-linux-gnu/libvulkan_*.so -type f \( -name '*.so' -o -path '*/bin/*' -o -name has-vulkan \) |
    while read -r file; do # Wine loads its own ones by hand
        [ "$(head -c4 "$file" | tail -c3)" = ELF ] || continue
        found=$(chroot "$R" /lib64/ld-linux-x86-64.so.2 --library-path /opt/wine/lib/wine/x86_64-unix --list "/$file" 2>&1) || echo "$file: $found"
    done)
[ -z "$missing" ] || { echo "$missing"; echo "libraries are missing" >&2; exit 1; }
# The clock of the image is its release number: Wine brings a C: made by another one up to date when it changes.
RELEASE=$(sed -n 's/.*windows-engine-\([0-9]*\)\/.*/\1/p' "$HERE/../../system/surface/runtime/windows-engine.json"); [ -n "$RELEASE" ]
find "$R" -exec touch -hd "@$RELEASE" {} +
rm -f "$OUT"; mkfs.erofs -zlz4hc,12 -C65536 -T"$RELEASE" --all-root -U00000000-0000-0000-0000-000000000000 --quiet "$OUT" "$R"
du -sh "$R" "$R/opt/wine" "$OUT"; sha256sum "$OUT"; stat -c %s "$OUT"

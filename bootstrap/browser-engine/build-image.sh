#!/bin/bash
# Debian: the read-only image. build-image.sh CAGE OUT.erofs
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); CAGE=$(realpath "$1"); OUT=$(realpath -m "$2"); W=$(mktemp -d); R=$W/root
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=0
apt-get update -q; apt-get install -yq --no-install-recommends mmdebstrap erofs-utils unzip curl ca-certificates libglib2.0-bin python3 >/dev/null
pin() { python3 -c 'import json,sys; v=json.load(open(sys.argv[1]))
for k in sys.argv[2].split("."): v=v[k]
print(",".join(v) if isinstance(v, list) else v)' "$HERE/source.json" "$1"; }

mmdebstrap --variant=extract --include="$(pin debian.packages)" "$(pin debian.suite)" "$R" \
    "deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/$(pin debian.snapshot) $(pin debian.suite) main non-free"
glib-compile-schemas "$R/usr/share/glib-2.0/schemas"
ldconfig -r "$R"
mkdir -p "$W/certs"; find "$R/usr/share/ca-certificates" -name '*.crt' | sort | xargs cat >"$W/certs/ca.crt"
mkdir -p "$R/etc/ssl/certs"; cp "$W/certs/ca.crt" "$R/etc/ssl/certs/ca-certificates.crt"

curl -fsSL --retry 4 -o "$W/electron.zip" "$(pin electron.url)"
echo "$(pin electron.sha256)  $W/electron.zip" | sha256sum -c -
E=$R/opt/electron; mkdir -p "$E"; unzip -q "$W/electron.zip" -d "$E"
rm -f "$E/resources/default_app.asar" "$E/chrome-sandbox"
KEEP=",$(pin locales),"
for pak in "$E"/locales/*.pak; do name=$(basename "$pak" .pak); [[ $KEEP == *",$name,"* ]] || rm -f "$pak" "$pak.info"; done
install -Dm755 "$CAGE" "$R/opt/ordax/cage"

# Only what a program reads while running; the licences stay.
find "$R/usr/share/doc" -type f ! -name copyright -delete 2>/dev/null || true
rm -rf "$R"/var/lib/dpkg/info "$R"/var/cache/* "$R"/var/lib/apt "$R"/usr/share/{man,info,lintian,bug,zoneinfo,gtk-doc} \
    "$R"/usr/share/locale "$R"/usr/lib/{systemd,apt,dpkg} "$R"/usr/sbin/* "$R"/usr/include "$R"/usr/games
find "$R/usr/share/doc" -type d -empty -delete
find "$R/usr/bin" -type f ! -name bash ! -name dash -delete
mkdir -p "$R"/{app,dev,proc,sys,tmp,run/user,home/ordax,etc/fonts}
printf 'root:x:0:0::/root:/bin/sh\nordax:x:1200:1200::/home/ordax:/bin/sh\n' >"$R/etc/passwd"
printf 'root:x:0:\nordax:x:1200:\n' >"$R/etc/group"
find "$R" -exec touch -hd @0 {} +
rm -f "$OUT"; mkfs.erofs -zlz4hc,12 -C65536 -T0 --all-root -Uclear --quiet "$OUT" "$R"
du -sh "$R" "$OUT"; sha256sum "$OUT"; stat -c %s "$OUT"

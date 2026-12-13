#!/bin/sh
# Developer-only cinematic boot splash staging for the Independent Base.
#
# Reimplements, for the Buildroot assembler, the fail-closed staging the
# retired Alpine Base performed in bootstrap/base/alpine_core.py
# (install_developer_boot_splash): closed asset names, size caps,
# SHA-256 verification against bootstrap/boot-splash/asset-lock.json
# before AND after the copy, a statically linked renderer built with
# -Wall -Wextra -Werror, launcher/stop in /usr/local/bin and media in
# /usr/share/ordax/boot-splash/. Any failure aborts the Base build:
# a Developer image never ships a half-staged or unverified splash,
# and other profiles stage nothing (the caller gates on the profile).
set -eu

TARGET_DIR=$1
ROOT=$2
test -n "$TARGET_DIR" && test -d "$TARGET_DIR"
test -n "$ROOT" && test -d "$ROOT"

fail() {
    echo "developer boot splash: $1" >&2
    exit 1
}

SRC="$ROOT/bootstrap/boot-splash"
LOCK="$SRC/asset-lock.json"
FRAMES="$SRC/media/frames.rgb565.zst"
AUDIO="$SRC/media/boot-audio.wav"

# Closed asset set: lock, renderer source, launcher, stop and the two
# hash-locked media files. Missing or symlinked input is a build error,
# never a silent skip (the runtime launcher is the fail-soft layer;
# staging is fail-closed by design).
for required in "$LOCK" "$SRC/fb_splash.c" "$SRC/ordax-boot-splash" \
    "$SRC/ordax-boot-splash-stop" "$FRAMES" "$AUDIO"; do
    test -f "$required" || fail "developer boot media absent: $required"
    test ! -L "$required" || fail "developer boot media is a symlink: $required"
done
grep -q '"ordax.boot-splash-assets/1"' "$LOCK" ||
    fail "asset-lock schema mismatch"
grep -q '"pre-surface-development-base"' "$LOCK" ||
    fail "asset-lock stage mismatch"

# Size caps inherited from the Alpine staging (32 MiB frames, 4 MiB audio).
frames_size=$(wc -c < "$FRAMES")
audio_size=$(wc -c < "$AUDIO")
test "$frames_size" -le 33554432 || fail "frames asset oversized: $frames_size"
test "$audio_size" -le 4194304 || fail "audio asset oversized: $audio_size"

expected_sha() {
    # $1 = asset file name as recorded in asset-lock.json
    sed -n "/\"name\": \"$1\"/,/\"sha256\"/p" "$LOCK" |
        sed -n 's/.*"sha256": "\([0-9a-f]*\)".*/\1/p' | head -n 1
}

verify_sha() {
    # $1 = path, $2 = asset name in the lock
    expected=$(expected_sha "$2")
    test -n "$expected" || fail "asset-lock has no sha256 for $2"
    actual=$(sha256sum "$1" | sed 's/ .*//')
    test "$actual" = "$expected" || fail "sha256 mismatch for $2"
}

verify_sha "$FRAMES" "frames.rgb565.zst"
verify_sha "$AUDIO" "boot-audio.wav"

# Runtime payload the launcher needs inside the target rootfs. These
# are Buildroot packages, not files this script can fabricate: if the
# owner-development configuration did not select them, the build fails
# here instead of shipping a splash that exits silently at boot.
# Enable in bootstrap/independent-base/configs/owner-development.fragment:
#   BR2_PACKAGE_ZSTD=y (zstd CLI), BR2_PACKAGE_ALSA_UTILS=y and
#   BR2_PACKAGE_ALSA_UTILS_APLAY=y (aplay).
zstd_bin=''
for candidate in "$TARGET_DIR/usr/bin/zstd" "$TARGET_DIR/bin/zstd"; do
    test -x "$candidate" && zstd_bin=$candidate && break
done
test -n "$zstd_bin" ||
    fail "zstd CLI absent from target rootfs (enable BR2_PACKAGE_ZSTD)"
test -x "$TARGET_DIR/usr/bin/aplay" ||
    fail "aplay absent from target rootfs (enable BR2_PACKAGE_ALSA_UTILS + BR2_PACKAGE_ALSA_UTILS_APLAY)"

# Statically linked renderer, built with the cross compiler when the
# Buildroot host directory is exposed, else the build host compiler.
# No compiler, no staging: fail closed instead of shipping a binary
# this build did not produce.
CC_BIN=''
if test -n "${HOST_DIR:-}"; then
    for candidate in "$HOST_DIR"/bin/*-gcc; do
        test -x "$candidate" && CC_BIN=$candidate && break
    done
fi
if test -z "$CC_BIN" && test -n "${CROSS_COMPILE:-}"; then
    command -v "${CROSS_COMPILE}gcc" >/dev/null 2>&1 && CC_BIN="${CROSS_COMPILE}gcc"
fi
if test -z "$CC_BIN"; then
    command -v cc >/dev/null 2>&1 && CC_BIN=cc
fi
test -n "$CC_BIN" || fail "no C compiler available to build the splash renderer"

mkdir -p "$TARGET_DIR/usr/local/bin" "$TARGET_DIR/usr/share/ordax/boot-splash"
"$CC_BIN" -static -std=c11 -Os -Wall -Wextra -Werror \
    "$SRC/fb_splash.c" -o "$TARGET_DIR/usr/local/bin/ordax-fb-splash" ||
    fail "renderer build failed"
test -x "$TARGET_DIR/usr/local/bin/ordax-fb-splash" ||
    fail "renderer was not produced"
chmod 0755 "$TARGET_DIR/usr/local/bin/ordax-fb-splash"

cp "$SRC/ordax-boot-splash" "$TARGET_DIR/usr/local/bin/ordax-boot-splash"
cp "$SRC/ordax-boot-splash-stop" "$TARGET_DIR/usr/local/bin/ordax-boot-splash-stop"
chmod 0755 "$TARGET_DIR/usr/local/bin/ordax-boot-splash" \
    "$TARGET_DIR/usr/local/bin/ordax-boot-splash-stop"

cp "$FRAMES" "$TARGET_DIR/usr/share/ordax/boot-splash/frames.rgb565.zst"
cp "$AUDIO" "$TARGET_DIR/usr/share/ordax/boot-splash/boot-audio.wav"
cp "$LOCK" "$TARGET_DIR/usr/share/ordax/boot-splash/asset-lock.json"
chmod 0644 "$TARGET_DIR/usr/share/ordax/boot-splash/frames.rgb565.zst" \
    "$TARGET_DIR/usr/share/ordax/boot-splash/boot-audio.wav" \
    "$TARGET_DIR/usr/share/ordax/boot-splash/asset-lock.json"

# Post-copy verification: the staged bytes must still match the lock.
verify_sha "$TARGET_DIR/usr/share/ordax/boot-splash/frames.rgb565.zst" \
    "frames.rgb565.zst"
verify_sha "$TARGET_DIR/usr/share/ordax/boot-splash/boot-audio.wav" \
    "boot-audio.wav"

printf 'ORDAX_BOOT_SPLASH_STAGED=developer\n'

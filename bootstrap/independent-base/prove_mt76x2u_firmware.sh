#!/bin/sh
# prove_mt76x2u_firmware.sh - runtime proof for the MediaTek MT7662U
# firmware set on the OrdaX owner-development base.
#
# Phase A (offline, build host): the built mt76x2u.ko must declare
# exactly firmware=mt7662.bin and firmware=mt7662_rom_patch.bin
# (modinfo -F firmware), and both files must resolve under
# <rootfs>/lib/firmware (bare name, following WHENCE aliases, with a
# .zst alternative) to regular non-empty files. The driver never
# requests a USB-suffixed firmware name; no such name may appear in
# the declaration.
#
# Phase B (live, booted base): the module loads, the kernel reports no
# failed firmware load for mt7662*, and a wireless interface exists.
# Without a wireless interface the live phase is SKIP (exit 2), not
# PASS: no hardware was present to prove the load.
#
# This script has NOT been run yet: it is a verifiable-by-reading
# artifact. See prove-mt76x2u-firmware-checklist.md for the exact
# commands, expected outputs and acceptance criteria.
#
# Usage:
#   prove_mt76x2u_firmware.sh <rootfs>   # Phase A, on the build host
#   prove_mt76x2u_firmware.sh --live     # Phase B, on the booted base
#
# Exit status: 0 = every applicable check passed; 1 = a check failed;
# 2 = live phase skipped (no wireless interface: load not proven).
set -eu

EXPECTED_FIRMWARE="mt7662.bin
mt7662_rom_patch.bin"

fail() {
    printf 'FAIL: %s\n' "$1" >&2
    exit 1
}

resolve_firmware_file() {
    # $1 = firmware root (absolute), $2 = bare firmware name. Prints
    # the resolved absolute path of a regular non-empty file, or nothing
    # (exit 1). Mirrors bootstrap/base/firmware_policy.py: the bare
    # name, or the name with a .zst suffix when the bare name is absent,
    # must resolve by following symlinks without leaving the firmware
    # root. A dangling alias is unavailable. Uses plain readlink only
    # (no -f: not guaranteed in the minimal base busybox).
    fw_root=$1
    name=$2
    candidate="$fw_root/$name"
    if [ ! -e "$candidate" ] && [ ! -L "$candidate" ]; then
        candidate="$fw_root/$name.zst"
        [ -e "$candidate" ] || [ -L "$candidate" ] || return 1
    fi
    current=$candidate
    depth=0
    while [ -L "$current" ]; do
        depth=$((depth + 1))
        [ "$depth" -le 16 ] || return 1
        target=$(readlink "$current") || return 1
        case "$target" in
            /*) current="$fw_root$target" ;;
            *) current="${current%/*}/$target" ;;
        esac
        normalized=""
        rest=$current
        while [ -n "$rest" ]; do
            part=${rest%%/*}
            case "$rest" in
                */*) rest=${rest#*/} ;;
                *) rest="" ;;
            esac
            case "$part" in
                ""|".") ;;
                "..") normalized=${normalized%/*} ;;
                *) normalized="$normalized/$part" ;;
            esac
        done
        [ -n "$normalized" ] || normalized=/
        current=$normalized
        case "$current" in
            "$fw_root"/*) ;;
            *) return 1 ;;
        esac
    done
    if [ -f "$current" ] && [ -s "$current" ]; then
        printf '%s' "$current"
        return 0
    fi
    return 1
}

LIVE=0
ROOTFS=""
for arg in "$@"; do
    case "$arg" in
        --live) LIVE=1 ;;
        -*) fail "unknown option: $arg" ;;
        *)
            [ -z "$ROOTFS" ] || fail "only one rootfs argument is allowed"
            ROOTFS=$arg
            ;;
    esac
done
if [ "$LIVE" -eq 1 ]; then
    [ -z "$ROOTFS" ] || fail "usage: $0 --live (no rootfs argument)"
    ROOTFS=/
else
    [ -n "$ROOTFS" ] || fail "usage: $0 [--live] <rootfs>"
fi
ROOTFS=$(cd "$ROOTFS" 2>/dev/null && pwd) || fail "rootfs is not a directory: $ROOTFS"
tmp=$(mktemp) || fail "mktemp failed"
trap 'rm -f "$tmp"' EXIT

if [ "$LIVE" -eq 0 ]; then
    # --- Phase A: offline checks on the built rootfs (build host) ---
    [ -d "$ROOTFS/lib/modules" ] || fail "no kernel modules in $ROOTFS"
    module=""
    module_count=0
    for candidate in $(find "$ROOTFS/lib/modules" -name 'mt76x2u.ko' 2>/dev/null); do
        module_count=$((module_count + 1))
        module=$candidate
    done
    [ "$module_count" -eq 1 ] || fail "expected exactly one mt76x2u.ko, found $module_count"
    printf 'PASS: single mt76x2u.ko found: %s\n' "$module"
    command -v modinfo >/dev/null 2>&1 || fail "modinfo not found (kmod is required on the proof host)"
    modinfo -F firmware "$module" >"$tmp" 2>/dev/null || fail "modinfo failed on $module"
    declared=$(sort "$tmp")
    [ "$declared" = "$EXPECTED_FIRMWARE" ] || fail "modinfo -F firmware mismatch: got [$declared], expected [$EXPECTED_FIRMWARE]"
    printf 'PASS: modinfo -F firmware mt76x2u = mt7662.bin, mt7662_rom_patch.bin\n'
    for name in mt7662.bin mt7662_rom_patch.bin; do
        resolve_firmware_file "$ROOTFS/lib/firmware" "$name" >/dev/null || fail "firmware file missing or unresolvable: $name"
        printf 'PASS: firmware file resolves: %s\n' "$name"
    done
else
    # --- Phase B: live checks on the booted base ---
    if ! grep -q '^mt76x2u ' /proc/modules 2>/dev/null; then
        modprobe mt76x2u >/dev/null 2>&1 || fail "modprobe mt76x2u failed (see dmesg)"
    fi
    printf 'PASS: mt76x2u loaded\n'
    dmesg >"$tmp" 2>/dev/null || fail "dmesg unavailable"
    [ -s "$tmp" ] || fail "dmesg produced no output"
    if grep -q 'mt7662.*failed' "$tmp"; then
        fail "kernel reports a failed firmware load for mt7662* (see dmesg)"
    fi
    printf 'PASS: no failed mt7662* firmware load in dmesg\n'
    wifi=""
    for netpath in /sys/class/net/*; do
        [ -d "$netpath/wireless" ] || continue
        wifi=${netpath##*/}
        break
    done
    if [ -z "$wifi" ]; then
        printf 'SKIP: no wireless interface on this boot; firmware load not proven live\n' >&2
        exit 2
    fi
    printf 'PASS: wireless interface present: %s\n' "$wifi"
    for name in mt7662.bin mt7662_rom_patch.bin; do
        resolve_firmware_file /lib/firmware "$name" >/dev/null || fail "firmware file missing in booted rootfs: $name"
    done
    printf 'PASS: firmware files present in booted rootfs\n'
fi

printf 'ALL APPLICABLE CHECKS PASSED\n'

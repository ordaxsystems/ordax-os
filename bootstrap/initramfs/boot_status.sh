#!/bin/sh
# Publish one machine-readable boot marker to every console that matters:
# the physical virtual terminal (/dev/tty0, which owns /dev/console as the
# last console= on the kernel command line) and the serial console
# (/dev/ttyS0 x86, /dev/ttyAMA0 arm64 PL011; CI/QEMU proof harnesses
# capture whichever serial exists — absent devices are skipped).
#
# This must stay a direct userspace write. An echo to /dev/console reaches
# only tty0, so serial proof never sees the marker; a printk write through
# the kernel log is filtered by console_loglevel, and the normal portable
# entry boots quiet with loglevel=3, which suppresses notice-level markers
# on every console. Writing both devices is independent of loglevel and
# keeps the clean normal boot.
set -eu

if [ "$#" -eq 0 ]; then
    echo "ordax-boot-status: no marker supplied" >/dev/console 2>&1 || :
    exit 2
fi

message=$*
emitted=0
for device in /dev/tty0 /dev/ttyS0 /dev/ttyAMA0; do
    if [ -c "$device" ] && echo "$message" >"$device" 2>/dev/null; then
        emitted=1
    fi
done

if [ "$emitted" -eq 0 ]; then
    echo "ordax-boot-status: no physical or serial console available; marker not emitted: $message" >/dev/console 2>&1 || :
    exit 1
fi

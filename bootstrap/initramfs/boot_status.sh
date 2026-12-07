#!/bin/sh
set -eu

if [ "$#" -eq 0 ]; then
    printf '%s\n' "ordax-boot-status: no marker supplied" >/dev/console 2>&1 || :
    exit 2
fi

message=$*
if [ ! -c /dev/kmsg ]; then
    printf 'ordax-boot-status: /dev/kmsg unavailable; marker not emitted: %s\n' "$message" >/dev/console 2>&1 || :
    exit 1
fi

printf '<6>%s\n' "$message" >/dev/kmsg

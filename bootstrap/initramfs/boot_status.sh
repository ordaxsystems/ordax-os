#!/bin/sh
set -eu

if [ "$#" -eq 0 ]; then
    echo "ordax-boot-status: no marker supplied" >/dev/console 2>&1 || :
    exit 2
fi

message=$*
if [ ! -c /dev/kmsg ]; then
    echo "ordax-boot-status: /dev/kmsg unavailable; marker not emitted: $message" >/dev/console 2>&1 || :
    exit 1
fi

echo "<5>$message" >/dev/kmsg

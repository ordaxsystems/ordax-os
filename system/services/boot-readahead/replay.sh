#!/bin/sh
# Read ahead the parts of the graphical engine that the last measured boot
# used, in disk order, while the stick would otherwise be idle.
#
# The list (record.py) belongs to one exact engine image. Without a list, with
# another image or with little memory this does nothing. It never blocks the
# boot: ordax-dev-init starts it in background and nobody waits for it.
#
# Until the browser starts, the boot's own small reads go first: a piece is
# read only after 50 ms without disk activity. From then on the browser needs
# exactly these bytes, and long sequential reads beat its scattered ones.
set -u

STATE_DIR=${ORDAX_STATE_DIR:-/state/ordax}
IMAGE=$STATE_DIR/runtime/native-surface/offline/native-surface-runtime.erofs
LIST=$STATE_DIR/runtime/native-surface/boot-readahead.list
BOOT_TIMING_FILE=${ORDAX_BOOT_TIMING_FILE:-$STATE_DIR/boot-timing.tsv}
DISK_STAT=${ORDAX_READAHEAD_DISK_STAT:-}
PIECE=32            # 64 KiB blocks: 2 MiB
LIMIT=3600          # 64 KiB blocks: 225 MiB
MIN_AVAILABLE_KB=1200000

[ -f "$LIST" ] && [ ! -L "$LIST" ] && [ -f "$IMAGE" ] && [ ! -L "$IMAGE" ] || exit 0
exec 3<"$LIST"
IFS= read -r header <&3 || exit 0
image_sha=${ORDAX_SURFACE_RUNTIME_SHA256:-}
[ "${#image_sha}" -eq 64 ] && [ "$header" = "ordax.boot-readahead/1 $image_sha" ] || exit 0

available=$(/bin/busybox awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo 2>/dev/null)
[ "${available:-0}" -ge "$MIN_AVAILABLE_KB" ] 2>/dev/null || exit 0

if [ -z "$DISK_STAT" ]; then
    disk=$(/bin/busybox awk '$5 == "/state" || $5 == "/ordax" { print $3; exit }' /proc/self/mountinfo 2>/dev/null)
    DISK_STAT=/sys/dev/block/$disk/stat
fi

idle=
/bin/busybox chrt -i 0 /bin/busybox true >/dev/null 2>&1 && idle="/bin/busybox chrt -i 0"
browser_started=0
waits_left=1200     # 60 s of waiting in total, then give up

sectors_read() {
    sectors=
    read -r _ _ sectors _ <"$DISK_STAT" 2>/dev/null || sectors=
}

wait_for_quiet_disk() {
    while [ "$browser_started" -eq 0 ]; do
        if /bin/busybox grep -q '^surface_browser_launched' "$BOOT_TIMING_FILE" 2>/dev/null; then
            browser_started=1
            return 0
        fi
        sectors_read
        before=$sectors
        [ -n "$before" ] || return 1
        /bin/busybox sleep 0.05
        sectors_read
        [ "$sectors" != "$before" ] || return 0
        waits_left=$((waits_left - 1))
        [ "$waits_left" -gt 0 ] || return 1
    done
}

total=0
while read -r start count <&3; do
    case "$start$count" in ''|*[!0-9]*) exit 0 ;; esac
    while [ "$count" -gt 0 ]; do
        piece=$PIECE
        [ "$count" -ge "$piece" ] || piece=$count
        total=$((total + piece))
        [ "$total" -le "$LIMIT" ] || exit 0
        wait_for_quiet_disk || exit 0
        $idle /bin/busybox dd if="$IMAGE" of=/dev/null bs=65536 skip="$start" count="$piece" 2>/dev/null || exit 0
        start=$((start + piece))
        count=$((count - piece))
    done
done
exit 0

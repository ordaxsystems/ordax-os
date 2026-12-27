#!/bin/sh
# Keep a hot notebook below its own shutdown temperature.
#
# Firmware may start throttling only 5C before the critical trip, where Linux
# powers the machine off at once and nothing is written. Measured on the
# LOG-A143 (critical 100C): full load climbs 75C -> 88C in 8s at 2.4 GHz and
# settles at 77C at 1.6 GHz. The distance to the critical trip decides:
#   <= 15C: two thirds of the top speed    <= 8C: one third
#   >= 25C: full speed again               in between: keep the current step
#
# The Guardian owns this process. It also leaves the last seen state on disk
# every five minutes, so a sudden power-off can be explained afterwards.
set -u

THERMAL_ROOT=${ORDAX_THERMAL_ROOT:-/sys/class/thermal}
CPU_ROOT=${ORDAX_CPU_ROOT:-/sys/devices/system/cpu}
SUPPLY_ROOT=${ORDAX_POWER_SUPPLY_DIR:-/sys/class/power_supply}
LID_ROOT=${ORDAX_LID_ROOT:-/proc/acpi/button/lid}
RECORD_DIR=${ORDAX_STATE_DIR:-/state/ordax}/power
TICKS=${ORDAX_THERMAL_GUARD_TICKS:-0}
RECORD_TICKS=150

value_of() {
    value=""
    [ -r "$1" ] && IFS= read -r value 2>/dev/null <"$1"
    return 0
}

# Smallest distance (millidegrees) to a critical trip, over every zone.
read_margin() {
    margin=""
    hottest=""
    for trip_type in "$THERMAL_ROOT"/thermal_zone*/trip_point_*_type; do
        value_of "$trip_type"
        [ "$value" = critical ] || continue
        value_of "${trip_type%_type}_temp"; critical=$value
        value_of "${trip_type%/*}/temp"; temperature=$value
        case "$critical" in ''|*[!0-9]*) continue ;; esac
        case "$temperature" in ''|*[!0-9]*) continue ;; esac
        [ "$critical" -ge 60000 ] || continue
        distance=$((critical - temperature))
        if [ -z "$margin" ] || [ "$distance" -lt "$margin" ]; then
            margin=$distance
            hottest=$temperature
        fi
    done
}

apply_step() {
    for policy in "$CPU_ROOT"/cpu[0-9]*/cpufreq; do
        value_of "$policy/cpuinfo_max_freq"; top=$value
        case "$top" in ''|*[!0-9]*) continue ;; esac
        { printf '%s\n' "$((top * $1 / 3))" >"$policy/scaling_max_freq"; } 2>/dev/null || true
    done
}

record_state() {
    mains=none
    battery=none
    for supply in "$SUPPLY_ROOT"/*; do
        value_of "$supply/type"
        case "$value" in
            Mains) value_of "$supply/online"; mains=$value ;;
            Battery) value_of "$supply/capacity"; battery=$value ;;
        esac
    done
    lid=unknown
    for lid_file in "$LID_ROOT"/*/state; do
        value_of "$lid_file"
        case "$value" in *closed*) lid=closed ;; *open*) lid=open ;; esac
    done
    { printf '%s temp=%s margin=%s speed=%s/3 mains=%s battery=%s lid=%s\n' \
        "$(/bin/busybox date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null)" "$hottest" "$margin" \
        "$step" "$mains" "$battery" "$lid" >"$RECORD_DIR/last-alive"; } 2>/dev/null || true
}

# The previous boot's last words, before this boot writes its own. The marker
# sits beside this script in tmpfs, so a restart within a boot keeps them.
if [ ! -e "$0.started" ]; then
    [ ! -f "$RECORD_DIR/last-alive" ] ||
        /bin/busybox mv -f "$RECORD_DIR/last-alive" "$RECORD_DIR/previous-alive" 2>/dev/null || true
    { : >"$0.started"; } 2>/dev/null || true
fi

step=3
tick=0
read_margin
apply_step 3
record_state
while [ "$TICKS" -eq 0 ] || [ "$tick" -lt "$TICKS" ]; do
    tick=$((tick + 1))
    read_margin
    wanted=$step
    if [ -n "$margin" ]; then
        if [ "$margin" -le 8000 ]; then
            wanted=1
        elif [ "$margin" -le 15000 ]; then
            [ "$step" -eq 1 ] || wanted=2
        elif [ "$margin" -ge 25000 ]; then
            wanted=3
        elif [ "$step" -eq 1 ]; then
            wanted=2
        fi
    fi
    if [ "$wanted" -ne "$step" ]; then
        step=$wanted
        apply_step "$step"
        # Only the rare, dangerous step is worth a write of its own.
        [ "$step" -ne 1 ] || record_state
    fi
    [ $((tick % RECORD_TICKS)) -ne 0 ] || record_state
    /bin/busybox sleep "${ORDAX_THERMAL_GUARD_SECONDS:-2}"
done

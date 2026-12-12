#!/bin/sh
# ACPI input adapter, not a second power controller.
# BusyBox acpid dispatches the mapped physical events here: the script is
# installed under two names in the acpid config dir -- "shutdown" for
# KEY_POWER and "suspend" for lid close (SW_LID) -- and the installed
# name selects the request. The existing root Guardian remains the sole
# owner of shutdown/restart/suspend.
set -eu

request=${ORDAX_HOST_POWER_REQUEST:-/run/ordax-update/host-power-request}
[ "$#" -eq 0 ] || exit 2
case "${0##*/}" in
    suspend) action=suspend ;;
    *) action=shutdown ;;
esac
[ -p "$request" ] && [ ! -L "$request" ] || exit 1
# The Guardian has the only long-lived read/write descriptor. A missing reader
# is an error; never call poweroff/reboot/suspend directly from an ACPI event.
printf '%s\n' "$action" >"$request"

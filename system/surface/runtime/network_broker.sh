#!/bin/sh
set -eu

PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH

STATE_DIR=${ORDAX_NETWORK_STATE_DIR:-/state/network}
SESSION_DIR=${ORDAX_NETWORK_SESSION_DIR:-/run/ordax-surface}
CONTROL=$SESSION_DIR/network-control
REQUEST=$SESSION_DIR/network-request
RESPONSE=$SESSION_DIR/network-response
SCAN_RAW=$SESSION_DIR/network-scan.raw
LINK_RAW=$SESSION_DIR/network-link.raw
SAVED_SSID_LINE=$SESSION_DIR/network-saved-ssid
# Bounded, secret-free link state for the Native host/UI to surface (for
# example a saved password the AP now rejects). One "key=token" per line;
# never an SSID, PSK or raw WPA log. The host snapshot reads this file
# lock-free so auth failure is visible in the UI with an action.
LINK_STATE=$SESSION_DIR/network-link-state
# Persistent, secret-free copy of the same bounded tokens for post-boot
# evidence (QEMU proof reads it from the guest disk; /run tmpfs is gone
# by then). Written only when the tokens change, never per poll.
LINK_STATE_SUMMARY=${ORDAX_LINK_STATE_SUMMARY:-$STATE_DIR/link-state-summary}
LAST_LINK_SUMMARY=""
WPA_CONF=$STATE_DIR/wpa.conf
# The boot/Wizard network owner retains the only WPA control socket and PID.
# The Surface broker consumes that owner; it never starts a second namespace.
WPA_CTRL_DIR=/run/ordax-wpa-supplicant
# wpa_cli creates and removes a client socket on every call, in /tmp unless
# told otherwise. On the USB that is the stick: the 15 s link check alone cost
# 150-230 KB/min of ext4 journal with nobody using the computer.
WPA_CLIENT_DIR=${ORDAX_WPA_CLIENT_DIR:-/run}
WPA_PID_FILE=/run/ordax-wpa-supplicant.pid
# DHCP daemon pidfiles live beside the WPA owner pidfile by default.
DHCP_PID_DIR=${ORDAX_DHCP_PID_DIR:-/run}
CANDIDATE=$STATE_DIR/wpa.conf.candidate.$$
RESOLVER_SYNC_SCRIPT=${ORDAX_RUNTIME_RESOLVER_SYNC_SCRIPT:-}
RESOLVER_ROOT=${ORDAX_RUNTIME_RESOLVER_ROOT:-}
RESOLVER_LOG=${ORDAX_RUNTIME_RESOLVER_LOG:-$SESSION_DIR/network-broker.log}
RESOLVER_HOST_FILE=${ORDAX_RUNTIME_RESOLVER_HOST_FILE:-/etc/resolv.conf}
# Content token of the host resolver as of the last guest sync. udhcpc
# renewals rewrite the host resolver with no broker connect event, so the
# main loop compares content and re-syncs the guest only on real change.
LAST_RESOLVER_SYNC_TOKEN=""
AUTO_CONNECT_PAUSED=$STATE_DIR/autoconnect-paused
RECONNECT_INTERVAL=15
AUTO_RECOVERY_ACTIVE=0
# Give real WPA2 access points time to finish authentication before DHCP.
WIFI_HANDSHAKE_ATTEMPTS=18
# Bounded wait for the first DHCP lease. The renewing daemon stays alive
# after this returns; only the initial lease acquisition is time-boxed.
DHCP_WAIT_SECONDS=8
# Repeated 4WAY_HANDSHAKE drops without COMPLETED mean the AP is rejecting
# authentication (typically a changed password), not a slow handshake.
AUTH_FAILURE_THRESHOLD=2
connect_failure_reason=""
wifi_wait_reason=""
wifi_auth_failures=0
# Unattended-recovery bookkeeping: repeated identical reasons are logged
# once, authentication failures back off instead of hammering the AP, and
# a runtime pause covers a disconnect whose durable receipt failed.
LAST_AUTO_REASON=""
LAST_WIRED_REASON=""
# Wired hotplug retry pacing: a carrier-up cable with no DHCP server
# (direct link, dead switch port) must not be retried every broker
# cycle forever, but a replug/server appearing must still recover
# unattended within about a minute.
WIRED_DHCP_BACKOFF_IFACE=""
WIRED_DHCP_BACKOFF_CYCLES=0
LAST_LINK_REASON=""
AUTO_AUTH_FAILURES=0
AUTO_PREV_WPA_STATE=""
AUTO_NUDGE_CYCLE=0
AUTO_AUTH_BACKOFF_CYCLES=0
RUNTIME_PAUSED=0
SSID_CHECK_WARNED=0

# --- broker functions ---
# Everything between this marker and the main marker is pure function
# definitions so behavior tests can source the checked-in policy with fake
# host tools. No top-level side effects belong in this section.

log_broker() {
    # Bounded reason tokens and interface names only. SSIDs, passwords,
    # PSKs and raw tool output never enter the broker log.
    printf 'ordax-network-broker: %s\n' "$*" >&2
}

bounded() {
    # Every external command the broker runs is time-boxed: a wedged
    # wpa_cli/iw/ip/filesystem call must never stall the single IPC owner
    # (and with it every queued user request) forever.
    _bounded_seconds=$1
    shift
    /bin/busybox timeout -k 1 "$_bounded_seconds" "$@"
}

log_auto_reason() {
    if [ "$1" != "${LAST_AUTO_REASON:-}" ]; then
        log_broker "auto-recovery: $1"
        LAST_AUTO_REASON=$1
    fi
}

clear_auto_reason() {
    if [ -n "${LAST_AUTO_REASON:-}" ]; then
        log_broker "auto-recovery: recovered"
        LAST_AUTO_REASON=""
    fi
}

write_link_state() {
    # $1 bounded state token, $2 auth failure count, $3 wpa_state enum.
    _state_token=$1
    case "$_state_token" in
        connected|connecting|authentication-failed|handshake-timeout|\
        dhcp-failed|ssid-mismatch|disconnected|paused|no-wifi-interface) ;;
        *) _state_token=disconnected ;;
    esac
    case "${3:-}" in
        COMPLETED|4WAY_HANDSHAKE|GROUP_HANDSHAKE|AUTHENTICATING|\
        ASSOCIATING|ASSOCIATED|SCANNING|DISCONNECTED|INACTIVE|\
        INTERFACE_DISABLED) _state_wpa=$3 ;;
        *) _state_wpa="" ;;
    esac
    case "${2:-}" in
        ''|*[!0-9]*) _state_failures=0 ;;
        *) _state_failures=$2 ;;
    esac
    [ -n "${LINK_STATE:-}" ] || return 0
    _state_tmp=$LINK_STATE.tmp.$$
    {
        printf 'state=%s\n' "$_state_token"
        printf 'auth_failures=%s\n' "$_state_failures"
        printf 'wpa_state=%s\n' "$_state_wpa"
        case "${LINK_RFKILL:-clear}" in
            blocked) printf 'rfkill=blocked\n' ;;
            *) printf 'rfkill=clear\n' ;;
        esac
    } >"$_state_tmp" 2>/dev/null || return 0
    bounded 3 chmod 600 "$_state_tmp" >/dev/null 2>&1 || true
    bounded 3 mv -f "$_state_tmp" "$LINK_STATE" >/dev/null 2>&1 || {
        bounded 3 rm -f "$_state_tmp" >/dev/null 2>&1 || true
    }
    # Persistent evidence summary: same bounded tokens plus schema,
    # deduped in memory so steady state costs no flash writes.
    if [ -n "${LINK_STATE_SUMMARY:-}" ]; then
        case "${LINK_RFKILL:-clear}" in
            blocked) _state_rfkill=blocked ;;
            *) _state_rfkill=clear ;;
        esac
        _summary="state=$_state_token auth_failures=$_state_failures wpa_state=$_state_wpa rfkill=$_state_rfkill"
        if [ "$_summary" != "${LAST_LINK_SUMMARY:-}" ]; then
            _summary_tmp=$LINK_STATE_SUMMARY.tmp.$$
            if {
                printf 'schema=ordax.link-state-summary/1\n'
                printf 'state=%s\n' "$_state_token"
                printf 'auth_failures=%s\n' "$_state_failures"
                printf 'wpa_state=%s\n' "$_state_wpa"
                printf 'rfkill=%s\n' "$_state_rfkill"
            } >"$_summary_tmp" 2>/dev/null; then
                bounded 3 chmod 600 "$_summary_tmp" >/dev/null 2>&1 || true
                if bounded 3 mv -f "$_summary_tmp" "$LINK_STATE_SUMMARY" >/dev/null 2>&1; then
                    LAST_LINK_SUMMARY=$_summary
                else
                    bounded 3 rm -f "$_summary_tmp" >/dev/null 2>&1 || true
                fi
            fi
        fi
    fi
    return 0
}

reload_regulatory_db_after_rootfs() {
    # cfg80211 is built into the kernel and can request regulatory.db before
    # the rootfs is mounted. The signed upstream Buildroot regdb appears only
    # after boot handoff. Reload through nl80211 instead of guessing a country
    # or installing a second regulatory owner.
    [ -n "$IW_BIN" ] || return 0
    for file in /lib/firmware/regulatory.db /lib/firmware/regulatory.db.p7s; do
        if [ ! -s "$file" ] || [ -L "$file" ]; then
            echo "ordax-network-broker: signed wireless regulatory database unavailable; retaining kernel default" >&2
            return 0
        fi
    done
    if /bin/busybox timeout -k 1 3 "$IW_BIN" reg reload >/dev/null 2>&1; then
        # A successful netlink request is not a claim that every radio
        # accepted the policy: the kernel verifies the signature independently.
        echo "ordax-network-broker: requested signed regulatory database reload" >&2
    else
        echo "ordax-network-broker: regulatory database reload unavailable; retaining kernel default" >&2
    fi
}

apply_regdomain() {
    # Owner profile default: Brazil. Fail-soft: missing iw/regdb or a
    # kernel refusal never blocks networking; ORDAX_REGDOMAIN overrides.
    [ -n "${IW_BIN:-}" ] || return 0
    _regdomain=${ORDAX_REGDOMAIN:-BR}
    case "$_regdomain" in
        [A-Z][A-Z]) ;;
        *) return 0 ;;
    esac
    if /bin/busybox timeout -k 1 3 "$IW_BIN" reg set "$_regdomain" >/dev/null 2>&1; then
        log_broker "regdomain-set country=$_regdomain"
    else
        log_broker "regdomain-set-failed country=$_regdomain"
    fi
    return 0
}

rfkill_blocked() {
    # $1 wifi iface. Soft or hard block via the phy rfkill node.
    for _rfkill_node in "${SYSFS_NET:-/sys/class/net}/$1/phy80211"/rfkill*; do
        [ -d "$_rfkill_node" ] || continue
        for _rfkill_kind in soft hard; do
            _rfkill_value=$(bounded 2 /bin/busybox cat "$_rfkill_node/$_rfkill_kind" 2>/dev/null || true)
            [ "$_rfkill_value" = 1 ] && return 0
        done
    done
    return 1
}

ensure_radio_ready() {
    # $1 wifi iface. Regdomain once per interface; rfkill unblock only
    # when actually blocked (no hammering). Still blocked afterwards is
    # published in link-state (rfkill=blocked) instead of silent failure.
    _radio_wifi=$1
    if [ "${LAST_REGDOMAIN_IFACE:-}" != "$_radio_wifi" ]; then
        apply_regdomain
        LAST_REGDOMAIN_IFACE=$_radio_wifi
    fi
    LINK_RFKILL=clear
    if rfkill_blocked "$_radio_wifi"; then
        _rfkill_bin=${RFKILL_BIN:-$(command -v rfkill || true)}
        if [ -n "$_rfkill_bin" ]; then
            bounded 3 "$_rfkill_bin" unblock wifi >/dev/null 2>&1 || true
        fi
        if rfkill_blocked "$_radio_wifi"; then
            LINK_RFKILL=blocked
            log_broker "rfkill-blocked iface=$_radio_wifi"
            write_link_state disconnected 0 INTERFACE_DISABLED
            return 1
        fi
        log_broker "rfkill-unblocked iface=$_radio_wifi"
    fi
    return 0
}

apply_route_metric() {
    # $1 iface, $2 metric. DHCP installs metric 0 for every interface;
    # wired must win over Wi-Fi when both have a default route. Renewal
    # rewrites the route, so the broker reapplies this every cycle.
    _metric_iface=$1
    _metric_value=$2
    [ -n "${IP_BIN:-}" ] || return 0
    _metric_routes=$(/bin/busybox timeout -k 1 3 "$IP_BIN" -4 route show default dev "$_metric_iface" 2>/dev/null || true)
    [ -n "$_metric_routes" ] || return 0
    printf '%s\n' "$_metric_routes" | while IFS= read -r _metric_line; do
        _metric_gw=""
        set -- $_metric_line
        while [ $# -gt 0 ]; do
            if [ "$1" = via ] && [ $# -ge 2 ]; then
                _metric_gw=$2
                break
            fi
            shift
        done
        [ -n "$_metric_gw" ] || continue
        /bin/busybox timeout -k 1 3 "$IP_BIN" route replace default via "$_metric_gw" dev "$_metric_iface" metric "$_metric_value" >/dev/null 2>&1 || true
    done
    return 0
}

prefer_wired_routes() {
    for _prefer_path in "${SYSFS_NET:-/sys/class/net}"/*; do
        [ -e "$_prefer_path" ] || continue
        _prefer_iface=${_prefer_path##*/}
        [ "$_prefer_iface" = lo ] && continue
        if [ -d "$_prefer_path/wireless" ]; then
            apply_route_metric "$_prefer_iface" 600
        else
            _prefer_type=$(bounded 2 /bin/busybox cat "$_prefer_path/type" 2>/dev/null || true)
            [ "$_prefer_type" = 1 ] || continue
            apply_route_metric "$_prefer_iface" 100
        fi
    done
    return 0
}

cleanup() {
    bounded 3 rm -f "$CONTROL" "$REQUEST" "$RESPONSE" "$SCAN_RAW" "$LINK_RAW" \
        "$SAVED_SSID_LINE" "$LINK_STATE" "$CANDIDATE" >/dev/null 2>&1 || true
}

respond() {
    request_id=$1
    outcome=$2
    interface_name=$3
    detail=$4
    temporary=$RESPONSE.tmp.$$
    printf '%s\t%s\t%s\t%s\n' "$request_id" "$outcome" "$interface_name" "$detail" >"$temporary"
    bounded 3 chmod 600 "$temporary" >/dev/null 2>&1 || true
    if ! bounded 3 mv -f "$temporary" "$RESPONSE" >/dev/null 2>&1; then
        log_broker "response-publish-failed outcome=$outcome detail=$detail"
        bounded 3 rm -f "$temporary" >/dev/null 2>&1 || true
    fi
    return 0
}

wake_wifi_adapters() {
    # No radio at all. Two reasons a plugged USB adapter stays invisible:
    # it enumerated as its Windows driver CD-ROM until ejected, or it was
    # already there before anything could load its driver (the kernel only
    # announces a device once, and most dongles use vendor class ff).
    for _usb in "${SYSFS_USB:-/sys/bus/usb/devices}"/*; do
        _usb_id=$(bounded 2 /bin/busybox cat "$_usb/idVendor" 2>/dev/null || true):$(bounded 2 /bin/busybox cat "$_usb/idProduct" 2>/dev/null || true)
        case "$_usb_id" in
            0bda:1a2b|0bda:a192|0e8d:2870|148f:2878)
                for _cd in "$_usb"/*/host*/target*/*/block/sr*; do
                    [ -e "$_cd" ] || continue
                    log_broker "wifi-adapter-mode-switch usb=$_usb_id"
                    bounded 5 "${EJECT_BIN:-eject}" "/dev/${_cd##*/}" >/dev/null 2>&1 || true
                done
                ;;
        esac
        [ -r "$_usb/modalias" ] && [ ! -e "$_usb/driver" ] || continue
        _modalias=$(bounded 2 /bin/busybox cat "$_usb/modalias" 2>/dev/null || true)
        case "$_modalias" in
            usb:*[!A-Za-z0-9:._*-]*) continue ;;
            usb:*) ;;
            *) continue ;;
        esac
        case " ${UNSUPPORTED_USB:-} " in *" $_modalias "*) continue ;; esac
        if ! bounded 10 "${MODPROBE_BIN:-modprobe}" "$_modalias" >/dev/null 2>&1; then
            # Named once: tells which adapter this system has no driver for.
            UNSUPPORTED_USB="${UNSUPPORTED_USB:-} $_modalias"
            log_broker "usb-without-driver $_modalias"
        fi
    done
    return 0
}

ensure_wifi_adapter() {
    # $1 seconds to wait for a woken adapter to register its radio.
    _adapter_wait=$1
    find_wifi_interface >/dev/null && return 0
    wake_wifi_adapters
    while [ "$_adapter_wait" -gt 0 ]; do
        find_wifi_interface >/dev/null && return 0
        /bin/busybox sleep 1
        _adapter_wait=$((_adapter_wait - 1))
        # The switched device is a new one and needs its own driver.
        wake_wifi_adapters
    done
    find_wifi_interface >/dev/null
}

scan_radios() {
    # $1 preferred radio. Which radio is wlan0 changes from boot to boot, so
    # one that hears nothing must not hide another that does.
    SCAN_WIFI=$1
    _scan_ok=1
    for _scan_radio in "$1" $(
        for netpath in "${SYSFS_NET:-/sys/class/net}"/*; do
            [ -d "$netpath/wireless" ] && [ "${netpath##*/}" != "$1" ] && printf '%s\n' "${netpath##*/}"
        done
    ); do
        [ "$_scan_radio" = "$1" ] || ensure_radio_ready "$_scan_radio" || continue
        SCAN_FOUND=0
        capture_scan "$_scan_radio" && _scan_ok=0
        if [ "$SCAN_FOUND" -eq 1 ]; then
            SCAN_WIFI=$_scan_radio
            HEARING_WIFI=$_scan_radio
            return 0
        fi
    done
    return "$_scan_ok"
}

another_radio_than() {
    for _other_path in "${SYSFS_NET:-/sys/class/net}"/*; do
        [ -d "$_other_path/wireless" ] && [ "${_other_path##*/}" != "$1" ] && return 0
    done
    return 1
}

wifi_is_plugged_in() {
    # $1 iface. The firmware marks soldered USB ports "hardwired"; an adapter
    # someone chose to plug in hangs, even behind a hub, from a "hotplug" one.
    _plug_path=$(bounded 2 /bin/busybox readlink -f "${SYSFS_NET:-/sys/class/net}/$1/device" 2>/dev/null || true)
    case "$_plug_path" in */usb[0-9]*/*) ;; *) return 1 ;; esac
    _plug_root=${_plug_path#*/usb[0-9]}
    _plug_root=${_plug_root#*/}
    _plug_root=${_plug_root%%/*}
    [ "$(bounded 2 /bin/busybox cat "${SYSFS_USB:-/sys/bus/usb/devices}/$_plug_root/port/connect_type" 2>/dev/null || true)" != hardwired ]
}

find_wifi_interface() {
    # Best radio wins, not the first enumerated: carrier, operstate,
    # a live IPv4 lease and link signal all count. A dead first adapter
    # must not shadow a working second one.
    _best_wifi=""
    _best_score=-1000
    for netpath in "${SYSFS_NET:-/sys/class/net}"/*; do
        [ -d "$netpath/wireless" ] || continue
        _candidate=${netpath##*/}
        _score=0
        _carrier=$(bounded 2 /bin/busybox cat "$netpath/carrier" 2>/dev/null || true)
        [ "$_carrier" = 1 ] && _score=$((_score + 50))
        _operstate=$(bounded 2 /bin/busybox cat "$netpath/operstate" 2>/dev/null || true)
        [ "$_operstate" = up ] && _score=$((_score + 20))
        if [ -n "${IP_BIN:-}" ] && have_ipv4 "$_candidate"; then
            _score=$((_score + 30))
        fi
        if [ -n "${IW_BIN:-}" ]; then
            _signal=$(/bin/busybox timeout -k 1 3 "$IW_BIN" dev "$_candidate" link 2>/dev/null |
                bounded 3 /bin/busybox awk '/signal:/ {print $2; exit}' || true)
            case "$_signal" in
                -[0-9]*)
                    _signal_score=$((100 + _signal))
                    [ "$_signal_score" -lt 0 ] && _signal_score=0
                    [ "$_signal_score" -gt 60 ] && _signal_score=60
                    _score=$((_score + _signal_score))
                    ;;
            esac
        fi
        # Idle radios used to tie and the first name won. Prefer one that
        # already heard networks, then an adapter someone chose to plug in.
        [ "$_candidate" != "${HEARING_WIFI:-}" ] || _score=$((_score + 10))
        wifi_is_plugged_in "$_candidate" && _score=$((_score + 5))
        # A radio that could not join gives the next attempt to another one
        # (26/12: the notebook's own radio hears the network, never joins it).
        [ "$_candidate" != "${REFUSED_WIFI:-}" ] || _score=$((_score - 40))
        if [ "$_score" -gt "$_best_score" ]; then
            _best_score=$_score
            _best_wifi=$_candidate
        fi
    done
    [ -n "$_best_wifi" ] || return 1
    printf '%s\n' "$_best_wifi"
    return 0
}

capture_saved_ssid() {
    temporary=$SAVED_SSID_LINE.tmp.$$
    : >"$temporary"
    if [ -s "$WPA_CONF" ]; then
        bounded 3 /bin/busybox awk '/^[[:space:]]*ssid=/{print; exit}' \
            "$WPA_CONF" >"$temporary" 2>/dev/null || true
    fi
    bounded 3 chmod 600 "$temporary" >/dev/null 2>&1 || true
    bounded 3 mv -f "$temporary" "$SAVED_SSID_LINE" >/dev/null 2>&1 || true
    return 0
}

capture_link() {
    wifi=$1
    temporary=$LINK_RAW.tmp.$$
    if ! /bin/busybox timeout -k 1 3 "$IW_BIN" dev "$wifi" link >"$temporary" 2>/dev/null; then
        : >"$temporary"
        if [ "${LAST_LINK_REASON:-}" != iw-link-failed ]; then
            log_broker "iw-link-failed iface=$wifi"
            LAST_LINK_REASON=iw-link-failed
        fi
    else
        LAST_LINK_REASON=""
    fi
    bounded 3 chmod 600 "$temporary" >/dev/null 2>&1 || true
    bounded 3 mv -f "$temporary" "$LINK_RAW" >/dev/null 2>&1 || true
    return 0
}

capture_scan() {
    wifi=$1
    temporary=$SCAN_RAW.tmp.$$
    /bin/busybox timeout -k 1 3 "$IP_BIN" link set "$wifi" up >/dev/null 2>&1 || {
        log_broker "scan-link-up-failed iface=$wifi"
        return 1
    }
    /bin/busybox timeout -k 1 15 "$IW_BIN" dev "$wifi" scan >"$temporary" 2>/dev/null || {
        log_broker "scan-failed iface=$wifi"
        bounded 3 rm -f "$temporary" >/dev/null 2>&1 || true
        return 1
    }
    # A transient empty scan (radio busy/associated, driver hiccup) is
    # not proof every network vanished: never overwrite a good list
    # with it. The kept list is replaced by the next non-empty scan.
    if bounded 3 /bin/busybox grep -q '^BSS ' "$temporary" 2>/dev/null; then
        SCAN_FOUND=1
    elif bounded 3 /bin/busybox grep -q '^BSS ' "$SCAN_RAW" 2>/dev/null; then
        log_broker "scan-empty-kept-previous iface=$wifi"
        bounded 3 rm -f "$temporary" >/dev/null 2>&1 || true
        return 0
    fi
    bounded 3 chmod 600 "$temporary" >/dev/null 2>&1 || true
    bounded 3 mv -f "$temporary" "$SCAN_RAW" >/dev/null 2>&1 || return 1
    return 0
}

wpa_ping() {
    /bin/busybox timeout -k 1 3 "$WPA_CLI_BIN" -s "$WPA_CLIENT_DIR" -p "$WPA_CTRL_DIR" -i "$1" ping 2>/dev/null |
        bounded 3 /bin/busybox grep -qx PONG
}

wpa_status() {
    /bin/busybox timeout -k 1 3 "$WPA_CLI_BIN" -s "$WPA_CLIENT_DIR" -p "$WPA_CTRL_DIR" -i "$1" status 2>/dev/null
}

wpa_field() {
    # $1 status text, $2 field name. Shell-only parse: values may contain
    # '=' (an SSID can), so only the first '=' is the separator.
    _field_rest=$1
    while [ -n "$_field_rest" ]; do
        case "$_field_rest" in
            *"
"*)
                _field_line=${_field_rest%%"
"*}
                _field_rest=${_field_rest#*"
"}
                ;;
            *)
                _field_line=$_field_rest
                _field_rest=""
                ;;
        esac
        case "$_field_line" in
            "$2="*)
                printf '%s' "${_field_line#*=}"
                return 0
                ;;
        esac
    done
    return 1
}

expected_ssid_hex_from_conf() {
    # Echo the conf's SSID as lowercase hex, or nothing when it cannot be
    # determined exactly (the SSID check is then skipped, never guessed).
    _expected_line=$(bounded 3 /bin/busybox awk \
        '/^[[:space:]]*ssid=/{print; exit}' "$1" 2>/dev/null || true)
    _expected_value=${_expected_line#*ssid=}
    case "$_expected_value" in
        '"'*)
            _expected_value=${_expected_value#\"}
            _expected_value=${_expected_value%\"}
            case "$_expected_value" in
                *\\*|'') return 0 ;;
            esac
            printf '%s' "$_expected_value" |
                bounded 2 /bin/busybox od -An -tx1 2>/dev/null |
                bounded 2 /bin/busybox tr -d ' \n' 2>/dev/null || true
            ;;
        ''|*[!0-9A-Fa-f]*)
            return 0
            ;;
        *)
            printf '%s' "$_expected_value" |
                bounded 2 /bin/busybox tr 'A-F' 'a-f' 2>/dev/null || true
            ;;
    esac
    return 0
}

ssid_matches_expected() {
    # $1 status text, $2 expected SSID hex (empty = no expectation).
    [ -n "${2:-}" ] || return 0
    _match_ssid=$(wpa_field "$1" ssid || true)
    [ -n "$_match_ssid" ] || return 1
    _match_actual=$(printf '%s' "$_match_ssid" |
        bounded 2 /bin/busybox od -An -tx1 2>/dev/null |
        bounded 2 /bin/busybox tr -d ' \n' 2>/dev/null || true)
    if [ -z "$_match_actual" ]; then
        # Encoding unavailable: skip the check rather than never connect.
        if [ "${SSID_CHECK_WARNED:-0}" -eq 0 ]; then
            log_broker "ssid-check-unavailable"
            SSID_CHECK_WARNED=1
        fi
        return 0
    fi
    [ "$_match_actual" = "$2" ]
}

wpa_completed() {
    # $1 iface, $2 expected SSID hex. COMPLETED on the wrong SSID is not
    # the connection that was asked for.
    _completed_status=$(wpa_status "$1" || true)
    [ "$(wpa_field "$_completed_status" wpa_state || true)" = COMPLETED ] &&
        ssid_matches_expected "$_completed_status" "${2:-}"
}

dhcp_pidfile() {
    # Same pidfile the boot network owner uses: one lease owner per
    # interface across boot and Surface, never two renewing clients.
    printf '%s/ordax-udhcpc-%s.pid' "${DHCP_PID_DIR:-/run}" "$1"
}

udhcpc_pid_is_owner() {
    # $1 pid, $2 iface. Identity is the exact cmdline, not the pid alone:
    # a reused pid must never be signalled or trusted as the lease owner.
    [ -d "/proc/$1" ] || return 1
    _owner_cmd=$(bounded 2 /bin/busybox tr '\0' ' ' \
        <"/proc/$1/cmdline" 2>/dev/null || true)
    case "$_owner_cmd" in
        *udhcpc*"-i $2 "*) return 0 ;;
        *) return 1 ;;
    esac
}

live_udhcpc_pid() {
    # Echoes the pid of the live udhcpc daemon for $1, or nothing. A pidfile
    # naming a dead process, a different program, or another interface's
    # client is stale: it is removed and nothing is echoed. An unreadable
    # or malformed pidfile fails closed (exit 1) so a second client is
    # never started behind an unidentified daemon.
    _live_iface=$1
    case "$_live_iface" in
        ''|*[!A-Za-z0-9_.-]*) return 1 ;;
    esac
    _live_pidfile=$(dhcp_pidfile "$_live_iface")
    [ -s "$_live_pidfile" ] || return 0
    _live_pid=""
    IFS= read -r _live_pid <"$_live_pidfile" || return 1
    case "$_live_pid" in
        ''|*[!0-9]*) return 1 ;;
    esac
    if udhcpc_pid_is_owner "$_live_pid" "$_live_iface"; then
        printf '%s' "$_live_pid"
        return 0
    fi
    bounded 3 rm -f "$_live_pidfile" >/dev/null 2>&1 || true
    return 0
}

stop_udhcpc_client() {
    # Stop the renewing daemon for $1 and prove it is dead before the
    # caller flushes the address or starts a replacement: a late deconfig
    # hook from the old client must never wipe the next lease. Only the
    # identity-proved pid is signalled; TERM first, KILL only after
    # re-proving identity, so a reused pid is never killed.
    _stop_iface=$1
    _stop_pidfile=$(dhcp_pidfile "$_stop_iface")
    [ -s "$_stop_pidfile" ] || return 0
    if ! _stop_pid=$(live_udhcpc_pid "$_stop_iface"); then
        log_broker "dhcp-owner-unavailable iface=$_stop_iface"
        return 1
    fi
    [ -n "$_stop_pid" ] || return 0
    kill -TERM "$_stop_pid" >/dev/null 2>&1 || true
    _stop_remaining=3
    while [ "$_stop_remaining" -gt 0 ] &&
        udhcpc_pid_is_owner "$_stop_pid" "$_stop_iface"; do
        /bin/busybox sleep 1
        _stop_remaining=$((_stop_remaining - 1))
    done
    if udhcpc_pid_is_owner "$_stop_pid" "$_stop_iface"; then
        kill -KILL "$_stop_pid" >/dev/null 2>&1 || true
        _stop_remaining=2
        while [ "$_stop_remaining" -gt 0 ] &&
            udhcpc_pid_is_owner "$_stop_pid" "$_stop_iface"; do
            /bin/busybox sleep 1
            _stop_remaining=$((_stop_remaining - 1))
        done
    fi
    if udhcpc_pid_is_owner "$_stop_pid" "$_stop_iface"; then
        log_broker "dhcp-stop-failed iface=$_stop_iface"
        return 1
    fi
    # Remove the pidfile only if it still names the daemon we stopped; a
    # successor's pidfile is not ours to delete.
    _stop_recorded=""
    IFS= read -r _stop_recorded <"$_stop_pidfile" 2>/dev/null || true
    if [ "$_stop_recorded" = "$_stop_pid" ]; then
        bounded 3 rm -f "$_stop_pidfile" >/dev/null 2>&1 || true
    fi
    return 0
}

stop_wifi() {
    wifi=$1
    # Never kill all supplicants: only the exact network owner's socket
    # for this interface may authorize termination. A stale socket/PID
    # fails closed and preserves the saved network and existing IP.
    _stopw_ping_ok=0
    if wpa_ping "$wifi"; then
        _stopw_ping_ok=1
    elif [ -s "$WPA_PID_FILE" ]; then
        # A process exists but the control channel cannot prove its owner.
        # Do not disrupt a potentially working OOBE connection -- unless
        # the owner is provably stale: its interface is gone (adapter
        # removed) or its control socket vanished. Then terminate that
        # exact PID so a later connect is not blocked forever with
        # network-owner-unavailable.
        owner_pid=""
        IFS= read -r owner_pid <"$WPA_PID_FILE" || true
        case "$owner_pid" in
            ''|*[!0-9]*) log_broker "network-owner-unavailable iface=$wifi"; return 1 ;;
        esac
        if [ -r "/proc/$owner_pid/comm" ] &&
            [ "$(bounded 2 /bin/busybox cat "/proc/$owner_pid/comm" 2>/dev/null || true)" = wpa_supplicant ]; then
            if [ -d "/sys/class/net/$wifi" ] && [ -S "$WPA_CTRL_DIR/$wifi" ]; then
                log_broker "network-owner-unavailable iface=$wifi"
                return 1
            fi
            log_broker "stale-wpa-owner-terminated iface=$wifi"
            kill -TERM "$owner_pid" >/dev/null 2>&1 || true
            remaining=5
            while [ "$remaining" -gt 0 ] && kill -0 "$owner_pid" >/dev/null 2>&1; do
                /bin/busybox sleep 1
                remaining=$((remaining - 1))
            done
            kill -KILL "$owner_pid" >/dev/null 2>&1 || true
            bounded 3 rm -f "$WPA_CTRL_DIR/$wifi" >/dev/null 2>&1 || true
        fi
    fi
    # The renewing DHCP daemon goes before WPA termination and the address
    # flush, and only after the WPA owner was proved terminable: failing
    # closed above leaves a working connection (and its lease) untouched.
    if ! stop_udhcpc_client "$wifi"; then
        return 1
    fi
    if [ "$_stopw_ping_ok" -eq 1 ]; then
        /bin/busybox timeout -k 1 3 "$WPA_CLI_BIN" -s "$WPA_CLIENT_DIR" -p "$WPA_CTRL_DIR" -i "$wifi" terminate >/dev/null 2>&1 || {
            log_broker "wpa-terminate-failed iface=$wifi"
            return 1
        }
        remaining=5
        while [ "$remaining" -gt 0 ]; do
            if ! wpa_ping "$wifi"; then
                break
            fi
            /bin/busybox sleep 1
            remaining=$((remaining - 1))
        done
        if [ "$remaining" -le 0 ]; then
            log_broker "wpa-terminate-timeout iface=$wifi"
            return 1
        fi
    fi
    bounded 3 rm -f "$WPA_PID_FILE" >/dev/null 2>&1 || true
    /bin/busybox timeout -k 1 3 "$IP_BIN" addr flush dev "$wifi" >/dev/null 2>&1 || true
    return 0
}

nudge_wpa() {
    # $1 iface, $2 wpa_state. Push a stuck supplicant instead of polling a
    # state that will never change on its own. Callers bound the rate;
    # this only issues one bounded command.
    case "$2" in
        INTERFACE_DISABLED)
            /bin/busybox timeout -k 1 3 "$IP_BIN" link set "$1" up >/dev/null 2>&1 || true
            /bin/busybox timeout -k 1 3 "$WPA_CLI_BIN" -s "$WPA_CLIENT_DIR" -p "$WPA_CTRL_DIR" -i "$1" reconnect >/dev/null 2>&1 || true
            ;;
        DISCONNECTED|INACTIVE|SCANNING)
            /bin/busybox timeout -k 1 3 "$WPA_CLI_BIN" -s "$WPA_CLIENT_DIR" -p "$WPA_CTRL_DIR" -i "$1" reassociate >/dev/null 2>&1 || true
            ;;
        *)
            return 0
            ;;
    esac
    log_broker "wpa-reassociate iface=$1 state=$2"
    return 0
}

settle_joined_network() {
    # $1 iface, joined with an address. Boot joins the saved network before
    # any request arrives: publish its name, or the panel says "connected"
    # to nothing until someone presses a button.
    if [ ! -s "$LINK_RAW" ]; then
        capture_link "$1"
        capture_saved_ssid
    fi
    # 28/12: joined at 7 s, yet not one packet came back for ~90 s. Until the
    # router answers once, ask it every cycle; still silent on the second,
    # join again, a single time (a router may simply not answer pings).
    [ "${ROUTER_ANSWERED:-0}" -eq 0 ] && [ "${ROUTER_SILENT_CYCLES:-0}" -lt 20 ] || return 0
    # Not every Base ships it; without it there is nothing to conclude.
    _settle_ping=$(command -v ping || true)
    [ -n "$_settle_ping" ] || return 0
    _settle_router=$(bounded 3 "$IP_BIN" -4 route show default dev "$1" 2>/dev/null |
        bounded 3 /bin/busybox awk '$2 == "via" { print $3; exit }' || true)
    case "$_settle_router" in ''|*[!0-9.]*) return 0 ;; esac
    if bounded 4 "$_settle_ping" -c 1 -W 2 "$_settle_router" >/dev/null 2>&1; then
        ROUTER_ANSWERED=1
        log_broker "router-answered iface=$1 uptime=$(bounded 2 /bin/busybox cut -d. -f1 /proc/uptime 2>/dev/null || true)"
        return 0
    fi
    ROUTER_SILENT_CYCLES=$((${ROUTER_SILENT_CYCLES:-0} + 1))
    log_broker "router-silent iface=$1 uptime=$(bounded 2 /bin/busybox cut -d. -f1 /proc/uptime 2>/dev/null || true)"
    [ "$ROUTER_SILENT_CYCLES" -ne 2 ] || nudge_wpa "$1" DISCONNECTED
    return 0
}

wait_for_wifi_link() {
    # $1 iface, $2 expected SSID hex, $3 attempt budget (1s polls).
    wifi=$1
    _wait_expected=${2:-}
    _wait_limit=${3:-${WIFI_HANDSHAKE_ATTEMPTS:-18}}
    wifi_auth_failures=0
    wifi_wait_reason=handshake-timeout
    _wait_attempts=0
    _wait_prev_state=""
    _wait_idle_polls=0
    _wait_nudges=0
    _wait_last_nudge=-10
    _wait_mismatch_logged=0
    while [ "$_wait_attempts" -lt "$_wait_limit" ]; do
        # The single broker must service a queued user request before waiting
        # for an unattended WPA handshake. Never interrupt explicit connect.
        if [ "${AUTO_RECOVERY_ACTIVE:-0}" -eq 1 ] && [ -s "$REQUEST" ]; then
            wifi_wait_reason=yielded-to-request
            return 1
        fi
        _wait_status=$(wpa_status "$wifi" || true)
        _wait_state=$(wpa_field "$_wait_status" wpa_state || true)
        # Association alone is not authentication; DHCP waits for WPA
        # COMPLETED on the expected SSID.
        if [ "$_wait_state" = COMPLETED ]; then
            if ssid_matches_expected "$_wait_status" "$_wait_expected"; then
                wifi_wait_reason=""
                return 0
            fi
            if [ "$_wait_mismatch_logged" -eq 0 ]; then
                log_broker "ssid-mismatch iface=$wifi"
                _wait_mismatch_logged=1
            fi
            wifi_wait_reason=ssid-mismatch
            if [ "$_wait_nudges" -lt 2 ] &&
                [ $((_wait_attempts - _wait_last_nudge)) -ge 4 ]; then
                /bin/busybox timeout -k 1 3 "$WPA_CLI_BIN" -s "$WPA_CLIENT_DIR" -p "$WPA_CTRL_DIR" -i "$wifi" reassociate >/dev/null 2>&1 || true
                log_broker "wpa-reassociate iface=$wifi state=COMPLETED reason=ssid-mismatch"
                _wait_nudges=$((_wait_nudges + 1))
                _wait_last_nudge=$_wait_attempts
            fi
        fi
        # A handshake that drops back to idle/scanning is an authentication
        # rejection. Counting the transitions distinguishes a changed
        # password from an absent AP (which never reaches the handshake).
        case "$_wait_prev_state" in
            4WAY_HANDSHAKE|GROUP_HANDSHAKE)
                case "$_wait_state" in
                    DISCONNECTED|SCANNING|INACTIVE|AUTHENTICATING|ASSOCIATING)
                        wifi_auth_failures=$((wifi_auth_failures + 1))
                        log_broker "wpa-auth-failure iface=$wifi count=$wifi_auth_failures"
                        ;;
                esac
                ;;
        esac
        _wait_prev_state=$_wait_state
        if [ "$wifi_auth_failures" -ge "${AUTH_FAILURE_THRESHOLD:-2}" ]; then
            wifi_wait_reason=authentication-failed
            return 1
        fi
        # Push a supplicant parked in an idle state, bounded: at most two
        # nudges per wait, at least four polls apart, never mid-handshake.
        case "$_wait_state" in
            DISCONNECTED|INACTIVE|SCANNING|INTERFACE_DISABLED)
                _wait_idle_polls=$((_wait_idle_polls + 1))
                if [ "$_wait_idle_polls" -ge 3 ] && [ "$_wait_nudges" -lt 2 ] &&
                    [ $((_wait_attempts - _wait_last_nudge)) -ge 4 ]; then
                    nudge_wpa "$wifi" "$_wait_state"
                    _wait_nudges=$((_wait_nudges + 1))
                    _wait_last_nudge=$_wait_attempts
                    _wait_idle_polls=0
                fi
                ;;
            *)
                _wait_idle_polls=0
                ;;
        esac
        _wait_attempts=$((_wait_attempts + 1))
        /bin/busybox sleep 1
    done
    if [ "$wifi_auth_failures" -gt 0 ]; then
        wifi_wait_reason=authentication-failed
    fi
    return 1
}

have_ipv4() {
    /bin/busybox timeout -k 1 3 "$IP_BIN" -4 -o addr show dev "$1" scope global 2>/dev/null |
        bounded 3 /bin/busybox grep -q ' inet '
}

have_any_ipv4() {
    /bin/busybox timeout -k 1 3 "$IP_BIN" -4 -o addr show scope global 2>/dev/null |
        bounded 3 /bin/busybox grep -q ' inet '
}

# IPv6 is additive and fail-soft: SLAAC (kernel RA handling) may yield a
# global address next to the IPv4 lease, but no IPv6 state ever gates the
# IPv4 connection path. DHCPv6 is not started: no udhcpc6 applet is
# guaranteed in the rootfs and the v4 lease script must not see v6 env.
have_ipv6() {
    /bin/busybox timeout -k 1 3 "$IP_BIN" -6 -o addr show dev "$1" scope global 2>/dev/null |
        bounded 3 /bin/busybox grep -q ' inet6 '
}

have_any_ipv6() {
    /bin/busybox timeout -k 1 3 "$IP_BIN" -6 -o addr show scope global 2>/dev/null |
        bounded 3 /bin/busybox grep -q ' inet6 '
}

enable_ipv6_slaac() {
    _v6_conf=${IPV6_CONF_ROOT:-/proc/sys/net/ipv6/conf}/$1
    [ -d "$_v6_conf" ] || return 0
    # Order matters: re-enabling IPv6 reinitializes addrconf, so
    # disable_ipv6 goes first or the accept_ra/autoconf writes before
    # it are lost. accept_ra=2 (not 1) keeps SLAAC working when
    # container networking turned forwarding on, which otherwise makes
    # the kernel ignore router advertisements on a host interface.
    # Callers enable SLAAC before link-up so the link-up router
    # solicitation is not missed and SLAAC does not wait for the next
    # periodic RA.
    printf '0\n' >"$_v6_conf/disable_ipv6" 2>/dev/null || true
    printf '2\n' >"$_v6_conf/accept_ra" 2>/dev/null || true
    printf '1\n' >"$_v6_conf/autoconf" 2>/dev/null || true
    return 0
}

try_dhcp() {
    # One renewing daemon owns the lease for this interface. A one-shot
    # client would leave a lease that is never renewed and silently goes
    # stale at expiry; a second client behind a live daemon would run its
    # deconfig hook over the current lease.
    _dhcp_iface=$1
    _dhcp_pidfile=$(dhcp_pidfile "$_dhcp_iface")
    enable_ipv6_slaac "$_dhcp_iface"
    /bin/busybox timeout -k 1 3 "$IP_BIN" link set "$_dhcp_iface" up >/dev/null 2>&1 || {
        log_broker "link-up-failed iface=$_dhcp_iface"
        return 1
    }
    [ -x "$DHCP_SCRIPT" ] || {
        log_broker "dhcp-runtime-unavailable iface=$_dhcp_iface"
        return 1
    }
    if _dhcp_live_pid=$(live_udhcpc_pid "$_dhcp_iface"); then
        if [ -n "$_dhcp_live_pid" ]; then
            # Reuse the live owner; only wait (bounded) for its lease.
            _dhcp_waited=0
            while [ "$_dhcp_waited" -lt "${DHCP_WAIT_SECONDS:-8}" ]; do
                have_ipv4 "$_dhcp_iface" && return 0
                udhcpc_pid_is_owner "$_dhcp_live_pid" "$_dhcp_iface" || break
                /bin/busybox sleep 1
                _dhcp_waited=$((_dhcp_waited + 1))
            done
            have_ipv4 "$_dhcp_iface" && return 0
            if udhcpc_pid_is_owner "$_dhcp_live_pid" "$_dhcp_iface"; then
                log_broker "dhcp-daemon-no-lease iface=$_dhcp_iface"
                return 1
            fi
            # The owner died while waiting; fall through and start its
            # replacement (the pidfile is now stale and gets cleaned).
            bounded 3 rm -f "$_dhcp_pidfile" >/dev/null 2>&1 || true
        fi
    else
        log_broker "dhcp-owner-unavailable iface=$_dhcp_iface"
        return 1
    fi
    # No -q: udhcpc daemonizes after the first lease and keeps renewing
    # (bound/renew/deconfig hooks in the DHCP script). -n exits if the
    # first lease cannot be obtained; the timeout bounds that wait. The
    # startup deconfig hook only runs here, where no live owner exists.
    if ! /bin/busybox timeout -k 1 "${DHCP_WAIT_SECONDS:-8}" "$UDHCPC_BIN" -n -t 2 -T 2 -i "$_dhcp_iface" -s "$DHCP_SCRIPT" -p "$_dhcp_pidfile" >/dev/null 2>&1; then
        # A lease plus a live daemon is success even if the foreground
        # parent was cut off by the timeout while daemonizing.
        if have_ipv4 "$_dhcp_iface" &&
            [ -n "$(live_udhcpc_pid "$_dhcp_iface" 2>/dev/null || true)" ]; then
            return 0
        fi
        # No lease and no live renewer: a leftover address from the
        # previous lease must not keep advertising as current.
        /bin/busybox timeout -k 1 3 "$IP_BIN" addr flush dev "$_dhcp_iface" >/dev/null 2>&1 || true
        log_broker "dhcp-failed iface=$_dhcp_iface"
        return 1
    fi
    have_ipv4 "$_dhcp_iface" || {
        log_broker "dhcp-failed iface=$_dhcp_iface"
        return 1
    }
    if [ -z "$(live_udhcpc_pid "$_dhcp_iface" 2>/dev/null || true)" ]; then
        # Lease obtained but no renewer survived: keep the working address
        # and let the recovery loop adopt a daemon instead of tearing the
        # connection down over a hypothetical.
        log_broker "dhcp-daemon-not-running iface=$_dhcp_iface"
    fi
    return 0
}

# One live network broker restores either a wired/USB-tether lease or saved
# Wi-Fi. Dev Base boot only initializes hardware; the Surface must not require
# the interactive first-use script to acquire Ethernet on a later boot.
restore_wired_network_if_needed() {
    prefer_wired_routes
    # An existing address without a live daemon is an orphan lease: it is
    # never renewed. Adopt a daemon on the wired interface holding it
    # instead of returning early forever. A Wi-Fi address is owned by the
    # Wi-Fi path and never triggers wired DHCP.
    _wired_orphan=""
    for netpath in "${SYSFS_NET:-/sys/class/net}"/*; do
        [ -e "$netpath" ] || continue
        iface=${netpath##*/}
        [ "$iface" = lo ] && continue
        [ -d "$netpath/wireless" ] && continue
        net_type=$(bounded 2 /bin/busybox cat "$netpath/type" 2>/dev/null || true)
        [ "$net_type" = 1 ] || continue
        have_ipv4 "$iface" || continue
        if [ -n "$(live_udhcpc_pid "$iface" 2>/dev/null || true)" ]; then
            LAST_WIRED_REASON=""
            WIRED_DHCP_BACKOFF_IFACE=""
            WIRED_DHCP_BACKOFF_CYCLES=0
            return 0
        fi
        _wired_orphan=$iface
    done
    if [ -n "$_wired_orphan" ]; then
        # Adopting starts a DHCP client whose deconfig hook rewrites the
        # resolver; never do that for a cable that is no longer plugged in
        # while another interface is carrying the working connection.
        /bin/busybox timeout -k 1 3 "$IP_BIN" link set "$_wired_orphan" up >/dev/null 2>&1 || true
        _wired_carrier=$(bounded 2 /bin/busybox cat "${SYSFS_NET:-/sys/class/net}/$_wired_orphan/carrier" 2>/dev/null || true)
        if [ "$_wired_carrier" != 1 ]; then
            if [ "${LAST_WIRED_REASON:-}" != wired-orphan-no-carrier ]; then
                log_broker "wired-orphan-no-carrier iface=$_wired_orphan"
                LAST_WIRED_REASON=wired-orphan-no-carrier
            fi
            have_any_ipv4 && return 0
            return 1
        fi
        if try_dhcp "$_wired_orphan"; then
            log_broker "wired-dhcp-adopted iface=$_wired_orphan"
            LAST_WIRED_REASON=""
            sync_runtime_resolver
            return 0
        fi
        if [ "${LAST_WIRED_REASON:-}" != wired-dhcp-adoption-failed ]; then
            log_broker "wired-dhcp-adoption-failed iface=$_wired_orphan"
            LAST_WIRED_REASON=wired-dhcp-adoption-failed
        fi
        return 1
    fi
    # Hotplug: a cable plugged in while Wi-Fi already carries an IPv4
    # lease must still acquire its own lease so the wired route metric
    # can win. Returning early on any IPv4 (the old behaviour) stranded
    # Ethernet/USB-tether until Wi-Fi dropped. Only physical interfaces
    # (a device symlink: PCI/USB/virtio) are candidates here, so a
    # container bridge/veth appearing with carrier never triggers DHCP
    # or steals the default route from the working connection.
    for netpath in "${SYSFS_NET:-/sys/class/net}"/*; do
        [ -e "$netpath" ] || continue
        iface=${netpath##*/}
        [ "$iface" = lo ] && continue
        [ -d "$netpath/wireless" ] && continue
        [ -e "$netpath/device" ] || continue
        net_type=$(bounded 2 /bin/busybox cat "$netpath/type" 2>/dev/null || true)
        [ "$net_type" = 1 ] || continue
        have_ipv4 "$iface" && continue
        # A DOWN Ethernet device may report no readable carrier until it is
        # administratively UP. Probe the actual link before deciding to skip
        # DHCP, without touching Wi-Fi or non-Ethernet interfaces.
        /bin/busybox timeout -k 1 3 "$IP_BIN" link set "$iface" up >/dev/null 2>&1 || continue
        if [ -r "$netpath/carrier" ]; then
            carrier=$(bounded 2 /bin/busybox cat "$netpath/carrier" 2>/dev/null || true)
            [ "$carrier" = 1 ] || continue
        fi
        if [ "$iface" = "${WIRED_DHCP_BACKOFF_IFACE:-}" ] &&
           [ "${WIRED_DHCP_BACKOFF_CYCLES:-0}" -gt 0 ]; then
            WIRED_DHCP_BACKOFF_CYCLES=$((WIRED_DHCP_BACKOFF_CYCLES - 1))
            continue
        fi
        if try_dhcp "$iface"; then
            # The Native chroot keeps its own resolver snapshot. A wired
            # reconnection must refresh it just like a Wi-Fi reconnection.
            LAST_WIRED_REASON=""
            WIRED_DHCP_BACKOFF_IFACE=""
            WIRED_DHCP_BACKOFF_CYCLES=0
            prefer_wired_routes
            sync_runtime_resolver
            return 0
        fi
        WIRED_DHCP_BACKOFF_IFACE=$iface
        WIRED_DHCP_BACKOFF_CYCLES=4
        if [ "${LAST_WIRED_REASON:-}" != wired-dhcp-failed ]; then
            log_broker "wired-dhcp-failed iface=$iface"
            LAST_WIRED_REASON=wired-dhcp-failed
        fi
    done
    # No wired lease acquired: success only when some interface (Wi-Fi)
    # is already carrying IPv4; otherwise the caller keeps recovering.
    have_any_ipv4 && return 0
    return 1
}

host_resolver_token() {
    # Content of the host resolver as a change token (bounded read; the
    # file is small and atomically replaced by the DHCP hook). Empty when
    # unreadable, which never triggers a re-sync on its own.
    [ -n "$RESOLVER_HOST_FILE" ] && [ -r "$RESOLVER_HOST_FILE" ] || return 0
    bounded 2 cat "$RESOLVER_HOST_FILE" 2>/dev/null || true
}

sync_runtime_resolver() {
    if [ -n "$RESOLVER_SYNC_SCRIPT" ] && [ -n "$RESOLVER_ROOT" ]; then
        if [ -f "$RESOLVER_SYNC_SCRIPT" ] && [ ! -L "$RESOLVER_SYNC_SCRIPT" ]; then
            bounded 10 /bin/sh "$RESOLVER_SYNC_SCRIPT" "$RESOLVER_ROOT" "$RESOLVER_LOG" \
                "$RESOLVER_HOST_FILE" ||
                log_broker "host network available but Native DNS sync failed"
        else
            log_broker "signed resolver sync helper unavailable"
        fi
        LAST_RESOLVER_SYNC_TOKEN=$(host_resolver_token)
    fi
    return 0
}

resync_guest_dns_if_host_changed() {
    # udhcpc bound/renew rewrites the host resolver autonomously -- lease
    # renewal, a router handing out new DNS, or waking after suspend on a
    # different network -- with no broker connect event at all. Without
    # this, the guest snapshot keeps the previous network's DNS forever:
    # host tools resolve while Surface apps point at a dead or foreign
    # nameserver. Re-sync only on content change; resolver_sync itself
    # keeps owner custom DNS and the last known-good guest DNS intact, so
    # a stub-only or empty host resolver never poisons the guest.
    [ -n "$RESOLVER_SYNC_SCRIPT" ] && [ -n "$RESOLVER_ROOT" ] || return 0
    _resolver_token_now=$(host_resolver_token)
    [ -n "$_resolver_token_now" ] || return 0
    if [ -z "$LAST_RESOLVER_SYNC_TOKEN" ]; then
        LAST_RESOLVER_SYNC_TOKEN=$_resolver_token_now
        return 0
    fi
    [ "$_resolver_token_now" = "$LAST_RESOLVER_SYNC_TOKEN" ] && return 0
    log_broker "guest-dns-resync reason=host-resolver-changed"
    sync_runtime_resolver
}

connect_conf() {
    # $1 iface, $2 conf, $3 optional handshake attempt budget.
    wifi=$1
    conf=$2
    connect_failure_reason=authentication-failed
    [ -s "$conf" ] || return 1
    # A missing canonical DHCP component must not tear down an already
    # authenticated WPA session. Check before stopping the current owner.
    if [ ! -x "$DHCP_SCRIPT" ] || [ ! -x "$DHCP_NETBOX" ]; then
        connect_failure_reason=dhcp-runtime-unavailable
        log_broker "dhcp-runtime-unavailable iface=$wifi"
        return 1
    fi
    _connect_expected=$(expected_ssid_hex_from_conf "$conf")
    if ! stop_wifi "$wifi"; then
        connect_failure_reason=network-owner-unavailable
        return 1
    fi
    if ! bounded 3 mkdir -p "$WPA_CTRL_DIR" >/dev/null 2>&1 ||
        ! bounded 3 chmod 700 "$WPA_CTRL_DIR" >/dev/null 2>&1; then
        connect_failure_reason=supplicant-start-failed
        log_broker "supplicant-start-failed iface=$wifi reason=ctrl-dir"
        return 1
    fi
    if ! /bin/busybox timeout -k 1 5 "$WPA_BIN" -B -P"$WPA_PID_FILE" -O"$WPA_CTRL_DIR" -i "$wifi" -c "$conf" >/dev/null 2>&1; then
        connect_failure_reason=supplicant-start-failed
        log_broker "supplicant-start-failed iface=$wifi"
        stop_wifi "$wifi" || true
        return 1
    fi
    if ! wait_for_wifi_link "$wifi" "$_connect_expected" "${3:-${WIFI_HANDSHAKE_ATTEMPTS:-18}}"; then
        connect_failure_reason=authentication-failed
        log_broker "connect-failed iface=$wifi reason=$wifi_wait_reason auth_failures=$wifi_auth_failures"
        REFUSED_WIFI=$wifi
        case "$wifi_wait_reason" in
            authentication-failed|ssid-mismatch|handshake-timeout)
                write_link_state "$wifi_wait_reason" "$wifi_auth_failures" ""
                ;;
        esac
        stop_wifi "$wifi" || true
        return 1
    fi
    # On post-boot Wi-Fi connections, DHCP changes the host resolver after
    # Native WebKit has already copied its startup DNS configuration. Update
    # the SAME runtime resolver immediately, without restarting or simulating
    # an Account provider.
    if ! try_dhcp "$wifi"; then
        # DHCP may time out because the WPA association disappeared during
        # lease acquisition. Do not misdiagnose a lost wireless link as a
        # DHCP-server failure (same rule as the canonical first-run CLI).
        if wpa_completed "$wifi" "$_connect_expected"; then
            connect_failure_reason=dhcp-failed
            write_link_state dhcp-failed 0 COMPLETED
        else
            connect_failure_reason=authentication-failed
            write_link_state authentication-failed "$wifi_auth_failures" ""
        fi
        log_broker "connect-failed iface=$wifi reason=$connect_failure_reason"
        stop_wifi "$wifi" || true
        return 1
    fi
    apply_route_metric "$wifi" 600
    prefer_wired_routes
    connect_failure_reason=""
    REFUSED_WIFI=""
    AUTO_AUTH_FAILURES=0
    AUTO_AUTH_BACKOFF_CYCLES=0
    write_link_state connected 0 COMPLETED
    sync_runtime_resolver
    return 0
}

restore_saved_network() {
    # $1 iface, $2 optional handshake attempt budget.
    [ -s "$WPA_CONF" ] && [ ! -L "$WPA_CONF" ] || return 1
    connect_conf "$1" "$WPA_CONF" "${2:-}"
}

# The existing Surface IPC broker is the only reconnection scheduler.
# First Run may already own a WPA supplicant and an IP; preserve its session.
restore_saved_network_if_needed() {
    [ "$WIFI_TOOLS_READY" -eq 1 ] || return 1
    if [ -e "$AUTO_CONNECT_PAUSED" ] || [ "${RUNTIME_PAUSED:-0}" -eq 1 ]; then
        return 0
    fi
    [ -s "$WPA_CONF" ] && [ ! -L "$WPA_CONF" ] || return 1
    wifi=$(find_wifi_interface) || return 1
    ensure_radio_ready "$wifi" || return 1
    if wpa_ping "$wifi"; then
        _restore_status=$(wpa_status "$wifi" || true)
        _restore_state=$(wpa_field "$_restore_status" wpa_state || true)
        _restore_expected=$(expected_ssid_hex_from_conf "$WPA_CONF")
        if [ "$_restore_state" = COMPLETED ]; then
            if ! ssid_matches_expected "$_restore_status" "$_restore_expected"; then
                # Connected, but not to the saved network. Unattended
                # recovery never tears a working session down; an explicit
                # reconnect asks for the saved network by name.
                if [ "${AUTO_RECOVERY_ACTIVE:-0}" -eq 1 ]; then
                    log_auto_reason "ssid-mismatch iface=$wifi"
                    write_link_state ssid-mismatch 0 COMPLETED
                    return 1
                fi
                if restore_saved_network "$wifi"; then
                    return 0
                fi
                return 1
            fi
            AUTO_AUTH_FAILURES=0
            AUTO_PREV_WPA_STATE=COMPLETED
            STUCK_WIFI_CYCLES=0
            if have_ipv4 "$wifi" &&
                [ -n "$(live_udhcpc_pid "$wifi" 2>/dev/null || true)" ]; then
                clear_auto_reason
                write_link_state connected 0 COMPLETED
                sync_runtime_resolver
                settle_joined_network "$wifi"
                return 0
            fi
            # No address, or an orphan lease with no renewing daemon:
            # (re)attach the single DHCP owner.
            if try_dhcp "$wifi"; then
                clear_auto_reason
                write_link_state connected 0 COMPLETED
                sync_runtime_resolver
                return 0
            fi
            log_auto_reason "dhcp-failed iface=$wifi"
            write_link_state dhcp-failed 0 COMPLETED
            connect_failure_reason=dhcp-failed
            return 1
        fi
        # WPA itself handles link loss and re-association. Never kill its
        # running session during an incomplete handshake; push it when it
        # is parked idle, and count handshake drops across cycles so a
        # changed password is surfaced instead of retried silently forever.
        case "${AUTO_PREV_WPA_STATE:-}" in
            4WAY_HANDSHAKE|GROUP_HANDSHAKE)
                case "$_restore_state" in
                    DISCONNECTED|SCANNING|INACTIVE|AUTHENTICATING|ASSOCIATING)
                        AUTO_AUTH_FAILURES=$((${AUTO_AUTH_FAILURES:-0} + 1))
                        ;;
                esac
                ;;
        esac
        AUTO_PREV_WPA_STATE=$_restore_state
        if [ "${AUTO_AUTH_FAILURES:-0}" -ge "${AUTH_FAILURE_THRESHOLD:-2}" ]; then
            log_auto_reason "authentication-failed iface=$wifi auth_failures=$AUTO_AUTH_FAILURES"
            write_link_state authentication-failed "$AUTO_AUTH_FAILURES" "$_restore_state"
            connect_failure_reason=authentication-failed
        else
            log_auto_reason "connecting iface=$wifi wpa_state=${_restore_state:-unknown}"
            write_link_state connecting "${AUTO_AUTH_FAILURES:-0}" "$_restore_state"
            connect_failure_reason=reconnect-failed
        fi
        # About a minute without joining: let another radio try, if there is one.
        STUCK_WIFI_CYCLES=$((${STUCK_WIFI_CYCLES:-0} + 1))
        if [ "$STUCK_WIFI_CYCLES" -ge 4 ] && another_radio_than "$wifi"; then
            STUCK_WIFI_CYCLES=0
            REFUSED_WIFI=$wifi
            log_broker "wifi-radio-switched-away iface=$wifi"
            stop_wifi "$wifi" || true
            return 1
        fi
        # Bounded push: once per recovery cycle normally, every fourth
        # cycle once authentication is being rejected, so a wrong saved
        # password cannot hammer the AP into a lockout.
        AUTO_NUDGE_CYCLE=$((${AUTO_NUDGE_CYCLE:-0} + 1))
        if [ "${AUTO_AUTH_FAILURES:-0}" -lt "${AUTH_FAILURE_THRESHOLD:-2}" ] ||
            [ $((AUTO_NUDGE_CYCLE % 4)) -eq 0 ]; then
            nudge_wpa "$wifi" "$_restore_state"
        fi
        return 1
    fi
    # No supplicant: full restore, with backoff after repeated unattended
    # authentication failures. An explicit reconnect never backs off.
    if [ "${AUTO_RECOVERY_ACTIVE:-0}" -eq 1 ] &&
        [ "${AUTO_AUTH_BACKOFF_CYCLES:-0}" -gt 0 ]; then
        AUTO_AUTH_BACKOFF_CYCLES=$((AUTO_AUTH_BACKOFF_CYCLES - 1))
        log_auto_reason "authentication-failed iface=$wifi auth_failures=${AUTO_AUTH_FAILURES:-0} backing-off"
        return 1
    fi
    if restore_saved_network "$wifi"; then
        clear_auto_reason
        return 0
    fi
    if [ "$wifi_wait_reason" = authentication-failed ]; then
        AUTO_AUTH_FAILURES=$wifi_auth_failures
        if [ "${AUTO_RECOVERY_ACTIVE:-0}" -eq 1 ]; then
            AUTO_AUTH_BACKOFF_CYCLES=3
        fi
    fi
    log_auto_reason "restore-failed iface=$wifi reason=${connect_failure_reason:-unknown}"
    return 1
}

# Keep the one existing reconnect scheduler, but do not let its unattended
# WPA handshake starve a queued first-use status/scan/connect request. The
# Native host owns REQUEST lifecycle; the broker only checks its presence.
auto_restore_saved_network_if_needed() {
    AUTO_RECOVERY_ACTIVE=1
    if [ ! -s "$REQUEST" ]; then
        restore_saved_network_if_needed || true
    fi
    AUTO_RECOVERY_ACTIVE=0
    return 0
}

refresh_link_state() {
    # Publish the current bounded state for status/scan replies. The
    # response envelope detail stays the action token; this file is where
    # a rejected saved password becomes visible between connect attempts.
    _refresh_wifi=$1
    # Re-read rfkill at publish time: LINK_RFKILL is only set by
    # ensure_radio_ready, so a block appearing (or clearing) after that
    # check would otherwise vanish from / stick in every refresh.
    if rfkill_blocked "$_refresh_wifi"; then
        LINK_RFKILL=blocked
    else
        LINK_RFKILL=clear
    fi
    if wpa_ping "$_refresh_wifi"; then
        _refresh_status=$(wpa_status "$_refresh_wifi" || true)
        _refresh_state=$(wpa_field "$_refresh_status" wpa_state || true)
        _refresh_carrier=$(bounded 2 /bin/busybox cat \
            "${SYSFS_NET:-/sys/class/net}/$_refresh_wifi/carrier" 2>/dev/null || true)
        if [ "$_refresh_state" = COMPLETED ] && [ "$_refresh_carrier" = 0 ]; then
            # Carrier down wins over a stale COMPLETED capture.
            write_link_state disconnected 0 DISCONNECTED
        elif [ "$_refresh_state" = COMPLETED ]; then
            _refresh_expected=$(expected_ssid_hex_from_conf "$WPA_CONF")
            if ssid_matches_expected "$_refresh_status" "$_refresh_expected"; then
                write_link_state connected 0 COMPLETED
            else
                write_link_state ssid-mismatch 0 COMPLETED
            fi
        elif [ "${AUTO_AUTH_FAILURES:-0}" -ge "${AUTH_FAILURE_THRESHOLD:-2}" ]; then
            write_link_state authentication-failed "$AUTO_AUTH_FAILURES" "$_refresh_state"
        else
            write_link_state connecting "${AUTO_AUTH_FAILURES:-0}" "$_refresh_state"
        fi
    elif [ -e "$AUTO_CONNECT_PAUSED" ] || [ "${RUNTIME_PAUSED:-0}" -eq 1 ]; then
        write_link_state paused 0 ""
    else
        write_link_state disconnected 0 ""
    fi
    return 0
}

valid_hex() {
    value=$1
    min_length=$2
    max_length=$3
    length=${#value}
    [ "$length" -ge "$min_length" ] 2>/dev/null || return 1
    [ "$length" -le "$max_length" ] 2>/dev/null || return 1
    [ $((length % 2)) -eq 0 ] || return 1
    case "$value" in
        *[!0-9A-Fa-f]*|'') return 1 ;;
    esac
    return 0
}

scan_key_mgmt_for_ssid() {
    # $1 SSID hex. Prints sae, transition or psk when the last iw scan
    # (SCAN_RAW) shows that SSID's RSN/WPA authentication suites; prints
    # nothing when unknown (no scan or hidden SSID), and the caller then
    # keeps the plain PSK candidate. SSID text is compared in awk via
    # the environment so no SSID reaches the log or argv. iw escapes
    # every non-printable SSID byte (UTF-8 bytes, the backslash itself)
    # as literal \xNN text in the scan, so the awk side decodes those
    # escapes back to bytes before comparing: comparing the escaped
    # text against the real SSID never matched, and an accented WPA3
    # network silently degraded to the plain PSK candidate.
    [ -s "$SCAN_RAW" ] || return 0
    _scan_rest=$1
    _scan_ssid=""
    while [ "${#_scan_rest}" -ge 2 ]; do
        _scan_pair=$(printf '%.2s' "$_scan_rest")
        _scan_rest=${_scan_rest#??}
        case "$_scan_pair" in
            *[!0-9A-Fa-f]*) return 0 ;;
        esac
        _scan_ssid=$_scan_ssid$(printf "\\$(printf '%03o' "$((0x$_scan_pair))")")
    done
    [ -n "$_scan_ssid" ] || return 0
    # LC_ALL=C pins byte semantics: SSIDs are byte strings, and a
    # UTF-8-locale awk would render sprintf("%c", byte) as the UTF-8
    # encoding of that codepoint instead of the raw byte, corrupting
    # every decoded non-ASCII byte before the comparison.
    ORDAX_SCAN_TARGET_SSID=$_scan_ssid LC_ALL=C bounded 3 /bin/busybox awk '
        function hexval(c) {
            return index("0123456789abcdef", tolower(c)) - 1
        }
        function decode_escaped(s,   out, i, c, hi, lo) {
            out = ""
            for (i = 1; i <= length(s); i++) {
                c = substr(s, i, 1)
                hi = -1
                lo = -1
                if (c == "\\" && substr(s, i + 1, 1) == "x") {
                    hi = hexval(substr(s, i + 2, 1))
                    lo = hexval(substr(s, i + 3, 1))
                }
                if (hi >= 0 && lo >= 0) {
                    out = out sprintf("%c", hi * 16 + lo)
                    i += 3
                } else {
                    out = out c
                }
            }
            return out
        }
        function flush() {
            if (ssid == target && (sae || psk)) {
                found = (sae && psk) ? "transition" : (sae ? "sae" : "psk")
            }
            ssid = ""; sae = 0; psk = 0
        }
        BEGIN { target = ENVIRON["ORDAX_SCAN_TARGET_SSID"] }
        /^BSS / { flush(); next }
        /^[[:space:]]*SSID: / {
            line = $0
            sub(/^[[:space:]]*SSID: /, "", line)
            ssid = decode_escaped(line)
            next
        }
        /Authentication suites:/ {
            if ($0 ~ /(^| )SAE( |$)/) sae = 1
            if ($0 ~ /(^| )PSK( |$)/) psk = 1
            next
        }
        END { flush(); if (found) print found }
    ' "$SCAN_RAW" 2>/dev/null || true
    return 0
}

sae_password_escaped() {
    # $1 passphrase hex (from the 0600 request file). Prints the decoded
    # passphrase escaped for a quoted wpa_supplicant value. Builtin
    # printf only: the passphrase never reaches argv or the log.
    _sae_rest=$1
    _sae_out=""
    while [ "${#_sae_rest}" -ge 2 ]; do
        _sae_pair=$(printf '%.2s' "$_sae_rest")
        _sae_rest=${_sae_rest#??}
        case "$_sae_pair" in
            22) _sae_out=$_sae_out'\"' ;;
            5c) _sae_out=$_sae_out'\\' ;;
            *) _sae_out=$_sae_out$(printf "\\$(printf '%03o' "$((0x$_sae_pair))")") ;;
        esac
    done
    printf '%s' "$_sae_out"
}

write_wpa_candidate() {
    # $1 SSID hex, $2 derived PSK hex (empty = open), $3 key mgmt mode:
    # sae, transition, psk or open; $4 passphrase hex (may be empty).
    # Neither PSK nor passphrase is ever logged. SAE-only derives its
    # PMK from the original passphrase, so the SAE candidate carries
    # sae_password=; PSK and transition keep the derived raw PSK. A
    # refused SAE attempt still falls back to a plain PSK candidate.
    {
        printf 'ctrl_interface=%s\n' "$WPA_CTRL_DIR"
        printf 'update_config=0\n'
        printf 'network={\n'
        printf '    ssid=%s\n' "$1"
        printf '    scan_ssid=1\n'
        case "$3" in
            open)
                printf '    key_mgmt=NONE\n'
                ;;
            sae)
                printf '    key_mgmt=SAE\n'
                printf '    ieee80211w=2\n'
                if [ -n "${4:-}" ]; then
                    printf '    sae_password="%s"\n' "$(sae_password_escaped "$4")"
                else
                    printf '    psk=%s\n' "$2"
                fi
                ;;
            transition)
                printf '    key_mgmt=WPA-PSK SAE\n'
                printf '    ieee80211w=1\n'
                printf '    psk=%s\n' "$2"
                ;;
            *)
                printf '    psk=%s\n' "$2"
                ;;
        esac
        printf '}\n'
    } >"$CANDIDATE"
    bounded 3 chmod 600 "$CANDIDATE" >/dev/null 2>&1 || true
    return 0
}

handle_request() {
    request_id=""
    action=""
    IFS= read -r request_id <"$REQUEST" 2>/dev/null || {
        respond unknown error "" invalid-request
        return 0
    }
    action=$(bounded 3 /bin/busybox sed -n '2p' "$REQUEST" 2>/dev/null || true)
    case "$request_id" in
        ''|*[!A-Za-z0-9._:-]*) respond unknown error "" invalid-request; return 0 ;;
    esac

    [ "$WIFI_TOOLS_READY" -eq 1 ] || {
        respond "$request_id" error "" wifi-tools-unavailable
        return 0
    }
    [ "$action" != scan ] || ensure_wifi_adapter 6 || true
    wifi=$(find_wifi_interface || true)
    if [ -z "$wifi" ]; then
        # Adapter removed/absent: status must publish disconnected now,
        # not error out and leave the UI showing the stale connection.
        if [ "$action" = status ]; then
            : >"$LINK_RAW.tmp.$$" && bounded 3 chmod 600 "$LINK_RAW.tmp.$$" >/dev/null 2>&1 &&
                bounded 3 mv -f "$LINK_RAW.tmp.$$" "$LINK_RAW" >/dev/null 2>&1 || true
            capture_saved_ssid
            write_link_state no-wifi-interface 0 ""
            respond "$request_id" ok "" status
        else
            respond "$request_id" error "" no-wifi-interface
        fi
        return 0
    fi

    ensure_radio_ready "$wifi" || true
    case "$action" in
        status)
            capture_link "$wifi"
            capture_saved_ssid
            refresh_link_state "$wifi"
            respond "$request_id" ok "$wifi" status
            ;;
        scan)
            if scan_radios "$wifi"; then
                wifi=$SCAN_WIFI
                capture_link "$wifi"
                capture_saved_ssid
                refresh_link_state "$wifi"
                respond "$request_id" ok "$wifi" scanned
            else
                capture_link "$wifi"
                capture_saved_ssid
                refresh_link_state "$wifi"
                respond "$request_id" error "$wifi" scan-failed
            fi
            ;;
        connect)
            ssid_hex=$(bounded 3 /bin/busybox sed -n '3p' "$REQUEST" 2>/dev/null || true)
            psk_hex=$(bounded 3 /bin/busybox sed -n '4p' "$REQUEST" 2>/dev/null || true)
            # Line 6: passphrase hex for SAE-only (0600 request file,
            # never logged). Absent on older requests = empty.
            passphrase_hex=$(bounded 3 /bin/busybox sed -n '6p' "$REQUEST" 2>/dev/null || true)
            # Empty PSK line = open network (key_mgmt=NONE). scan_ssid=1
            # always, so hidden SSIDs connect; anti-hammering unchanged.
            if ! valid_hex "$ssid_hex" 2 64 ||
               { [ -n "$psk_hex" ] && ! valid_hex "$psk_hex" 64 64; } ||
               { [ -n "$passphrase_hex" ] && ! valid_hex "$passphrase_hex" 16 126; }; then
                respond "$request_id" error "$wifi" invalid-credentials
                return 0
            fi
            # WPA3 from the last scan: SAE-only and WPA2/WPA3 transition
            # APs get an SAE candidate; unknown/PSK keeps today's plain
            # candidate. A refused SAE attempt retries once as PSK below.
            key_mgmt_mode=psk
            if [ -z "$psk_hex" ]; then
                key_mgmt_mode=open
            else
                case "$(scan_key_mgmt_for_ssid "$ssid_hex")" in
                    sae) key_mgmt_mode=sae ;;
                    transition) key_mgmt_mode=transition ;;
                esac
            fi
            write_wpa_candidate "$ssid_hex" "$psk_hex" "$key_mgmt_mode" "$passphrase_hex"

            # Remember what a failed attempt must restore: the previous
            # saved network counts only when it was actually connected or
            # auto-connect was not paused by the user.
            previous_saved=0
            [ -s "$WPA_CONF" ] && [ ! -L "$WPA_CONF" ] && previous_saved=1
            previous_connected=0
            if wpa_completed "$wifi" ""; then
                previous_connected=1
            fi
            previous_paused=0
            if [ -e "$AUTO_CONNECT_PAUSED" ] || [ "${RUNTIME_PAUSED:-0}" -eq 1 ]; then
                previous_paused=1
            fi

            candidate_connected=0
            if connect_conf "$wifi" "$CANDIDATE"; then
                candidate_connected=1
            elif [ "$key_mgmt_mode" = sae ] || [ "$key_mgmt_mode" = transition ]; then
                # Fail-soft: supplicant without SAE (or SAE refusing the
                # derived raw PSK) must not strand a network that plain
                # WPA-PSK can still join, e.g. transition APs.
                log_broker "sae-candidate-refused iface=$wifi mode=$key_mgmt_mode fallback=psk"
                write_wpa_candidate "$ssid_hex" "$psk_hex" psk "$passphrase_hex"
                if connect_conf "$wifi" "$CANDIDATE"; then
                    candidate_connected=1
                fi
            fi
            if [ "$candidate_connected" -eq 1 ]; then
                # Candidate is chmod 0600 before same-directory rename.
                # Persist the file and its directory before reporting success.
                if ! bounded 5 mv -f "$CANDIDATE" "$WPA_CONF" >/dev/null 2>&1 ||
                   ! bounded 5 rm -f "$AUTO_CONNECT_PAUSED" >/dev/null 2>&1 ||
                   ! bounded "${STATE_SYNC_SECONDS:-30}" /bin/busybox sync >/dev/null 2>&1; then
                    log_broker "credential-save-failed iface=$wifi"
                    respond "$request_id" error "$wifi" credential-save-failed
                    return 0
                fi
                RUNTIME_PAUSED=0
                capture_link "$wifi"
                capture_saved_ssid
                respond "$request_id" ok "$wifi" connected
            else
                # Keep this attempt's reason even if restoring a saved network
                # changes the broker's shared connection state.
                failure_reason=$connect_failure_reason
                [ -n "$failure_reason" ] || failure_reason=connect-failed
                bounded 3 rm -f "$CANDIDATE" >/dev/null 2>&1 || true
                # Non-destructive connect: restore the previous network
                # before replying and report both outcomes in the existing
                # detail field as "<reason>+<previous-result>". The restore
                # budget is reduced so the whole action stays inside the
                # Native host's connect timeout; if it still cannot finish,
                # the recovery loop keeps trying the saved network.
                restore_result=previous-none
                case "$failure_reason" in
                    network-owner-unavailable|dhcp-runtime-unavailable)
                        # The attempt never tore the previous session down.
                        if [ "$previous_connected" -eq 1 ]; then
                            restore_result=previous-preserved
                        fi
                        ;;
                    *)
                        if [ "$previous_saved" -eq 1 ] &&
                            { [ "$previous_connected" -eq 1 ] || [ "$previous_paused" -eq 0 ]; }; then
                            saved_dhcp_wait=${DHCP_WAIT_SECONDS:-8}
                            DHCP_WAIT_SECONDS=4
                            if restore_saved_network "$wifi" 8; then
                                restore_result=previous-restored
                            else
                                restore_result=previous-restore-failed
                            fi
                            DHCP_WAIT_SECONDS=$saved_dhcp_wait
                        elif [ "$previous_saved" -eq 1 ]; then
                            restore_result=previous-paused
                        fi
                        ;;
                esac
                failure_reason="$failure_reason+$restore_result"
                log_broker "connect-result iface=$wifi detail=$failure_reason"
                capture_link "$wifi"
                capture_saved_ssid
                respond "$request_id" error "$wifi" "$failure_reason"
            fi
            ;;
        disconnect)
            # Stop first, record the durable pause only after the stop is
            # confirmed. Writing the pause first would strand the user:
            # a failed stop would leave auto-connect disabled while the
            # network they asked to leave keeps running (or vice versa).
            # Keep the saved credential so later Reconnect needs no password.
            if ! stop_wifi "$wifi"; then
                log_broker "disconnect-failed iface=$wifi reason=network-owner-unavailable"
                capture_link "$wifi"
                capture_saved_ssid
                respond "$request_id" error "$wifi" network-owner-unavailable
                return 0
            fi
            # Runtime pause covers this broker's lifetime even if the
            # durable receipt below fails; the error reply tells the user
            # the pause may not survive a reboot.
            RUNTIME_PAUSED=1
            pause_tmp=$AUTO_CONNECT_PAUSED.tmp.$$
            if ! : >"$pause_tmp" || ! bounded 5 chmod 600 "$pause_tmp" >/dev/null 2>&1 ||
               ! bounded 5 mv -f "$pause_tmp" "$AUTO_CONNECT_PAUSED" >/dev/null 2>&1 ||
               ! bounded 10 /bin/busybox sync >/dev/null 2>&1; then
                bounded 3 rm -f "$pause_tmp" >/dev/null 2>&1 || true
                log_broker "disconnect-state-failed iface=$wifi"
                capture_link "$wifi"
                capture_saved_ssid
                respond "$request_id" error "$wifi" disconnect-state-failed
                return 0
            fi
            write_link_state paused 0 ""
            capture_link "$wifi"
            capture_saved_ssid
            respond "$request_id" ok "$wifi" disconnected
            ;;
        forget)
            if ! stop_wifi "$wifi"; then
                respond "$request_id" error "$wifi" network-owner-unavailable
                return 0
            fi
            bounded 5 rm -f "$WPA_CONF" "$AUTO_CONNECT_PAUSED" >/dev/null 2>&1 || true
            if ! bounded 10 /bin/busybox sync >/dev/null 2>&1; then
                respond "$request_id" error "$wifi" credential-delete-failed
                return 0
            fi
            RUNTIME_PAUSED=0
            AUTO_AUTH_FAILURES=0
            AUTO_AUTH_BACKOFF_CYCLES=0
            write_link_state disconnected 0 ""
            capture_link "$wifi"
            capture_saved_ssid
            respond "$request_id" ok "$wifi" forgotten
            ;;
        reconnect)
            # Without an actual saved credential, there is nothing to restore.
            # Do not unpause the network or read an unset failure reason:
            # under set -u that would terminate the single Wi-Fi broker.
            if [ ! -s "$WPA_CONF" ] || [ -L "$WPA_CONF" ]; then
                respond "$request_id" error "$wifi" saved-network-unavailable
                return 0
            fi
            if ! bounded 5 rm -f "$AUTO_CONNECT_PAUSED" >/dev/null 2>&1 ||
                ! bounded 10 /bin/busybox sync >/dev/null 2>&1; then
                respond "$request_id" error "$wifi" reconnect-state-failed
                return 0
            fi
            RUNTIME_PAUSED=0
            AUTO_AUTH_BACKOFF_CYCLES=0
            connect_failure_reason=reconnect-failed
            if restore_saved_network_if_needed; then
                capture_link "$wifi"
                capture_saved_ssid
                respond "$request_id" ok "$wifi" reconnected
            else
                capture_link "$wifi"
                capture_saved_ssid
                respond "$request_id" error "$wifi" "${connect_failure_reason:-reconnect-failed}"
            fi
            ;;
        *)
            respond "$request_id" error "$wifi" unsupported-action
            ;;
    esac
}

# --- broker main ---

umask 077
bounded 5 mkdir -p "$STATE_DIR" "$SESSION_DIR" || {
    echo "ordax-network-broker: state/session directories unavailable" >&2
    exit 1
}
bounded 5 chmod 700 "$STATE_DIR" "$SESSION_DIR" || {
    echo "ordax-network-broker: state/session directories unavailable" >&2
    exit 1
}

IP_BIN=$(command -v ip || true)
IW_BIN=$(command -v iw || true)
WPA_BIN=$(command -v wpa_supplicant || true)
WPA_CLI_BIN=$(command -v wpa_cli || true)
UDHCPC_BIN=$(command -v udhcpc || true)
# The Base owns one DHCP lease/route/DNS implementation. Never fall back to
# BusyBox's build-dependent default.script for Surface Wi-Fi or wired renewal.
DHCP_SCRIPT=/ordax/bootstrap/network/udhcpc.script
DHCP_NETBOX=/ordax/bootstrap/network/bin/netbox

[ -n "$IP_BIN" ] && [ -n "$UDHCPC_BIN" ] || {
    echo "ordax-network-broker: IP/DHCP host tools are unavailable" >&2
    exit 1
}
WIFI_TOOLS_READY=0
if [ -n "$IW_BIN" ] && [ -n "$WPA_BIN" ] && [ -n "$WPA_CLI_BIN" ]; then
    WIFI_TOOLS_READY=1
fi

trap cleanup EXIT
trap 'exit 0' HUP INT TERM

bounded 3 rm -f "$CONTROL" "$REQUEST" "$RESPONSE" "$SCAN_RAW" "$LINK_RAW" \
    "$SAVED_SSID_LINE" "$LINK_STATE" "$CANDIDATE" >/dev/null 2>&1 || true
bounded 3 mkfifo "$CONTROL" || {
    echo "ordax-network-broker: control FIFO unavailable" >&2
    exit 1
}
bounded 3 chmod 600 "$CONTROL" || {
    echo "ordax-network-broker: control FIFO unavailable" >&2
    exit 1
}

exec 9<>"$CONTROL"
# One reload per broker lifecycle, before any saved-WPA auto-restoration or
# user-facing native Wi-Fi request. Then apply the owner regdomain (BR).
reload_regulatory_db_after_rootfs
apply_regdomain
# Boot and reconnect reuse this IPC owner, never a parallel WPA daemon.
# Recovery failures log their bounded reason (rate-limited inside) instead
# of disappearing into /dev/null.
restore_wired_network_if_needed || true
ensure_wifi_adapter 3 || true
auto_restore_saved_network_if_needed
sync_runtime_resolver
while :; do
    signal=""
    if IFS= read -r -t "$RECONNECT_INTERVAL" signal <&9; then
        [ "$signal" = request ] && handle_request
    else
        restore_wired_network_if_needed || true
        ensure_wifi_adapter 0 || true
        auto_restore_saved_network_if_needed
        resync_guest_dns_if_host_changed || true
    fi
done

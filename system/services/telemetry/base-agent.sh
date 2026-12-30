#!/bin/sh
set -eu

PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
export PATH

WORKTREE=${ORDAX_WORKTREE:-/workspace/ordax}
STATE_DIR=${ORDAX_STATE_DIR:-/state/ordax}
TELEMETRY_DIR=$STATE_DIR/telemetry
CONFIG_FILE=$TELEMETRY_DIR/relay.json
DEVICE_ID_FILE=$STATE_DIR/native-state/telemetry-device-id
PID_FILE=$TELEMETRY_DIR/agent.pid
LAST_RESULT_FILE=$TELEMETRY_DIR/last-result
UPDATE_STATE=/run/ordax-update/state.json
HEALTH_FILE=/run/ordax-update/healthy-sha
SURFACE_HEARTBEAT_FILE=/run/ordax-update/surface-heartbeat.json
CLIENT_DIAGNOSTIC_FILE=$STATE_DIR/native-state/client-diagnostic.json
REJECTED_FILE=$STATE_DIR/rejected-commit
LAST_APPLIED_SHA_FILE=$STATE_DIR/last-applied-sha
LAST_APPLIED_AT_FILE=$STATE_DIR/last-applied-at
RESCUE_ACTION_FILE=$STATE_DIR/rescue/last-action
POWER_LAST_REQUEST_FILE=$STATE_DIR/power/last-request
BOOT_ID_FILE=/run/ordax-update/base-boot-id
BASE_OWNER_STATUS_FILE=$STATE_DIR/base-update/owner-status.json
GIT_BIN=${ORDAX_GIT_BIN:-/usr/bin/git}
DISTRIBUTION_PROFILE=${ORDAX_DISTRIBUTION_PROFILE:-owner-development}
SOURCE_SHA_HINT=${ORDAX_SOURCE_SHA:-}
# The static host base has no TLS client (its BusyBox wget rejects https).
# The verified graphical runtime carries curl and its own CA bundle.
SURFACE_RUNTIME_ROOT=${ORDAX_SURFACE_RUNTIME_ROOT:-/run/ordax/runtime/native-surface/rootfs}
CHROOT_BIN=${ORDAX_CHROOT_BIN:-/bin/busybox}

mkdir -p "$TELEMETRY_DIR" "$STATE_DIR/native-state"
chmod 700 "$TELEMETRY_DIR" "$STATE_DIR/native-state"
umask 077

is_pid() {
    case "${1:-}" in
        ''|*[!0-9]*) return 1 ;;
    esac
    [ "$1" -gt 1 ] 2>/dev/null
}

is_sha() {
    value=${1:-}
    [ "${#value}" -eq 40 ] || return 1
    case "$value" in
        ''|*[!0-9a-f]*) return 1 ;;
    esac
    return 0
}

is_sha256() {
    value=${1:-}
    [ "${#value}" -eq 64 ] || return 1
    case "$value" in
        ''|*[!0-9a-f]*) return 1 ;;
    esac
    return 0
}

read_first_line() {
    path=$1
    value=""
    if [ -s "$path" ]; then
        IFS= read -r value <"$path" || true
    fi
    printf '%s' "$value"
}

json_field() {
    field=$1
    path=$2
    [ -s "$path" ] || return 0
    /bin/busybox sed -n "s/.*\\\"$field\\\":\\\"\\([^\\\"]*\\)\\\".*/\\1/p" "$path" 2>/dev/null | /bin/busybox head -n 1
}

json_number_field() {
    field=$1
    path=$2
    [ -s "$path" ] || return 0
    /bin/busybox sed -n "s/.*\\\"$field\\\":\\([0-9][0-9]*\\).*/\\1/p" "$path" 2>/dev/null | /bin/busybox head -n 1
}

json_boolean_field() {
    field=$1
    path=$2
    [ -s "$path" ] || return 0
    /bin/busybox sed -n "s/.*\\\"$field\\\":\\(true\\|false\\).*/\\1/p" "$path" 2>/dev/null | /bin/busybox head -n 1
}

config_string() {
    field=$1
    /bin/busybox sed -n "s/^[[:space:]]*\\\"$field\\\":[[:space:]]*\\\"\\([^\\\"]*\\)\\\".*/\\1/p" "$CONFIG_FILE" 2>/dev/null | /bin/busybox head -n 1
}

config_number() {
    field=$1
    /bin/busybox sed -n "s/^[[:space:]]*\\\"$field\\\":[[:space:]]*\\([0-9][0-9]*\\).*/\\1/p" "$CONFIG_FILE" 2>/dev/null | /bin/busybox head -n 1
}

ensure_device_id() {
    current=$(read_first_line "$DEVICE_ID_FILE")
    case "$current" in
        ordax-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f])
            printf '%s' "$current"
            return 0
            ;;
    esac

    uuid=$(read_first_line /proc/sys/kernel/random/uuid)
    compact=$(printf "%s" "$uuid" | /bin/busybox tr -d "-" | /bin/busybox tr "A-F" "a-f")
    case "$compact" in
        [0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]) ;;
        *) return 1 ;;
    esac
    current=ordax-$compact
    temporary=$DEVICE_ID_FILE.tmp.base
    printf '%s\n' "$current" >"$temporary"
    /bin/busybox mv -f "$temporary" "$DEVICE_ID_FILE"
    printf '%s' "$current"
}

normalize_status() {
    value=${1:-}
    case "$value" in
        ''|*[!a-z0-9-]*) printf '' ;;
        *) printf '%s' "$value" ;;
    esac
}

normalize_apply_mode() {
    case "${1:-}" in
        initial|none|reload|surface-restart|supervisor-restart) printf "%s" "$1" ;;
        *) printf '' ;;
    esac
}

normalize_boolean() {
    case "${1:-}" in
        true|false) printf '%s' "$1" ;;
        *) printf 'false' ;;
    esac
}

read_rescue_state() {
    generation=""
    action=none
    if [ -s "$RESCUE_ACTION_FILE" ]; then
        IFS=" " read -r generation action <"$RESCUE_ACTION_FILE" || true
    fi
    case "$generation" in
        ''|*[!0-9]*) generation='' ;;
    esac
    case "$action" in
        noop|clear-rejected|retry-main) ;;
        *) action=none ;;
    esac
}

write_result() {
    value=$1
    # Same verdict as before: rewriting it only wears the stick.
    [ "$(read_first_line "$LAST_RESULT_FILE")" != "$value" ] || return 0
    temporary=$LAST_RESULT_FILE.tmp
    printf '%s\n' "$value" >"$temporary"
    /bin/busybox mv -f "$temporary" "$LAST_RESULT_FILE"
}

tls_client_available() {
    [ -x "$SURFACE_RUNTIME_ROOT/usr/bin/curl" ]
}

# HTTPS only, certificate always validated, no redirects. The body goes
# through stdin so device state never shows up in the process list.
post_payload() {
    printf '%s' "$payload" | "$CHROOT_BIN" chroot "$SURFACE_RUNTIME_ROOT" \
        /usr/bin/curl --disable --silent --fail --proto '=https' \
        --max-time "$timeout" --output /dev/null \
        --header "Content-Type: application/json" \
        --header "Accept: application/json" \
        --header "apikey: $publishable_key" \
        --data-binary @- "$endpoint" >/dev/null 2>&1
}

existing_pid=$(read_first_line "$PID_FILE")
if is_pid "$existing_pid" && [ "$existing_pid" != "$$" ] && [ -d "/proc/$existing_pid" ]; then
    exit 0
fi
printf '%s\n' "$$" >"$PID_FILE"

cleanup() {
    current=$(read_first_line "$PID_FILE")
    [ "$current" = "$$" ] && rm -f "$PID_FILE"
}
trap cleanup EXIT HUP INT TERM

# At boot the desktop reads the whole engine from the same stick: Git and TLS
# wait for the first healthy screen, up to 90 s. A broken Surface only delays
# this agent, never stops it.
first_screen_wait=0
[ "$DISTRIBUTION_PROFILE" != owner-development ] || first_screen_wait=90
while [ "$first_screen_wait" -gt 0 ] && [ -d /run/ordax-surface ] && [ ! -s /run/ordax-update/healthy-sha ]; do
    /bin/busybox sleep 1 </dev/null >/dev/null 2>&1
    first_screen_wait=$((first_screen_wait - 1))
done

while :; do
    endpoint=$(config_string endpoint)
    publishable_key=$(config_string publishableKey)
    interval=$(config_number intervalSeconds)
    timeout=$(config_number timeoutSeconds)

    case "$endpoint" in
        https://*) ;;
        *) endpoint='' ;;
    esac
    case "$publishable_key" in
        sb_publishable_*) ;;
        *) publishable_key='' ;;
    esac
    case "$interval" in
        ''|*[!0-9]*) interval=30 ;;
    esac
    [ "$interval" -ge 15 ] 2>/dev/null || interval=30
    [ "$interval" -le 3600 ] 2>/dev/null || interval=30
    case "$timeout" in
        ''|*[!0-9]*) timeout=4 ;;
    esac
    [ "$timeout" -ge 1 ] 2>/dev/null || timeout=4
    [ "$timeout" -le 15 ] 2>/dev/null || timeout=4

    if [ -n "$endpoint" ] && [ -n "$publishable_key" ]; then
        device_root=$(ensure_device_id || true)
        source_sha=""
        if [ -n "$device_root" ]; then
            case "$DISTRIBUTION_PROFILE" in
                stable-mvp)
                    is_sha "$SOURCE_SHA_HINT" && source_sha=$SOURCE_SHA_HINT
                    ;;
                owner-development)
                    if [ -x "$GIT_BIN" ] && [ -d "$WORKTREE/.git" ]; then
                        candidate=$("$GIT_BIN" -C "$WORKTREE" rev-parse HEAD 2>/dev/null || true)
                        is_sha "$candidate" && source_sha=$candidate
                    fi
                    ;;
            esac
        fi

        update_status=$(normalize_status "$(json_field status "$UPDATE_STATE")")
        target_sha=$(json_field targetSha "$UPDATE_STATE")
        is_sha "$target_sha" || target_sha=""
        runtime_surface_sha=$(json_field runtimeSurfaceSha "$UPDATE_STATE")
        is_sha "$runtime_surface_sha" || runtime_surface_sha=""
        delivery_number=$(json_number_field deliveryNumber "$UPDATE_STATE")
        case "$delivery_number" in ''|*[!0-9]*) delivery_number=0 ;; esac
        [ "$delivery_number" -le 10000000 ] 2>/dev/null || delivery_number=0
        boot_refresh_required=$(json_boolean_field bootRefreshRequired "$UPDATE_STATE")
        case "$boot_refresh_required" in
            true|false) ;;
            *) boot_refresh_required=false ;;
        esac
        phase=$(json_field phase "$UPDATE_STATE")
        case "$phase" in
            idle|checking|fetching|validating|activating|health-wait|rollback|blocked|error) ;;
            *) phase="" ;;
        esac
        apply_mode=$(normalize_apply_mode "$(json_field applyMode "$UPDATE_STATE")")
        supervisor_checked_at=$(json_field checkedAt "$UPDATE_STATE")
        [ "${#supervisor_checked_at}" -le 64 ] || supervisor_checked_at=""
        supervisor_state_epoch=$(/bin/busybox stat -c %Y "$UPDATE_STATE" 2>/dev/null || true)
        case "$supervisor_state_epoch" in
            ''|*[!0-9]*) supervisor_state_epoch=null ;;
        esac
        surface_source_sha=$(json_field sourceSha "$SURFACE_HEARTBEAT_FILE")
        is_sha "$surface_source_sha" || surface_source_sha=""
        surface_heartbeat_epoch=$(/bin/busybox stat -c %Y "$SURFACE_HEARTBEAT_FILE" 2>/dev/null || true)
        case "$surface_heartbeat_epoch" in
            ''|*[!0-9]*) surface_heartbeat_epoch=null ;;
        esac
        surface_state=unknown
        if [ -n "$surface_source_sha" ] && [ "$surface_heartbeat_epoch" != null ]; then
            now_epoch=$(/bin/busybox date +%s 2>/dev/null || true)
            case "$now_epoch" in
                ''|*[!0-9]*) ;;
                *)
                    surface_age=$((now_epoch - surface_heartbeat_epoch))
                    if [ "$surface_age" -ge 0 ] 2>/dev/null && [ "$surface_age" -le 60 ] 2>/dev/null; then
                        surface_state=running
                    else
                        surface_state=stopped
                    fi
                    ;;
            esac
        fi
        attempt_id=$(json_field attemptId "$UPDATE_STATE")
        [ "${#attempt_id}" -le 96 ] || attempt_id=""
        last_error=$(json_field lastError "$UPDATE_STATE")
        [ "${#last_error}" -le 1024 ] || last_error=""
        rejected_sha=$(read_first_line "$REJECTED_FILE")
        is_sha "$rejected_sha" || rejected_sha=""
        healthy_sha=$(read_first_line "$HEALTH_FILE")
        is_sha "$healthy_sha" || healthy_sha=""
        last_applied_sha=$(read_first_line "$LAST_APPLIED_SHA_FILE")
        is_sha "$last_applied_sha" || last_applied_sha=""
        last_applied_at=$(read_first_line "$LAST_APPLIED_AT_FILE")
        [ "${#last_applied_at}" -le 64 ] || last_applied_at=""
        staged_release_sha=$(json_field stagedReleaseSha "$UPDATE_STATE")
        is_sha "$staged_release_sha" || staged_release_sha=""
        last_apply_duration=$(json_number_field lastApplyDurationSeconds "$UPDATE_STATE")
        case "$last_apply_duration" in ''|*[!0-9]*) last_apply_duration=0 ;; esac
        [ "$last_apply_duration" -le 3600 ] 2>/dev/null || last_apply_duration=0
        last_stage_duration=$(json_number_field lastStageDurationSeconds "$UPDATE_STATE")
        case "$last_stage_duration" in ''|*[!0-9]*) last_stage_duration=0 ;; esac
        [ "$last_stage_duration" -le 3600 ] 2>/dev/null || last_stage_duration=0
        boot_id=$(read_first_line "$BOOT_ID_FILE")

        base_owner_status=$(normalize_status "$(json_field status "$BASE_OWNER_STATUS_FILE")")
        base_owner_phase=$(normalize_status "$(json_field phase "$BASE_OWNER_STATUS_FILE")")
        base_owner_blocker=$(normalize_status "$(json_field blocker "$BASE_OWNER_STATUS_FILE")")
        release_agent_refresh_state=$(normalize_status "$(json_field releaseAgentRefreshState "$BASE_OWNER_STATUS_FILE")")
        release_agent_sha256=$(json_field releaseAgentSha256 "$BASE_OWNER_STATUS_FILE")
        is_sha256 "$release_agent_sha256" || release_agent_sha256=""
        trust_enrollment_state=$(normalize_status "$(json_field trustEnrollmentState "$BASE_OWNER_STATUS_FILE")")
        release_materialization_state=$(normalize_status "$(json_field releaseMaterializationState "$BASE_OWNER_STATUS_FILE")")
        materialized_release_sha=$(json_field materializedReleaseSha "$BASE_OWNER_STATUS_FILE")
        is_sha "$materialized_release_sha" || materialized_release_sha=""

        canonical_trust_pinned=$(normalize_boolean "$(json_boolean_field canonicalTrustPinned "$BASE_OWNER_STATUS_FILE")")
        physical_trust_enrolled=$(normalize_boolean "$(json_boolean_field physicalTrustEnrolled "$BASE_OWNER_STATUS_FILE")")
        signed_release_materialized=$(normalize_boolean "$(json_boolean_field signedReleaseMaterialized "$BASE_OWNER_STATUS_FILE")")
        kernel_staged=$(normalize_boolean "$(json_boolean_field kernelStaged "$BASE_OWNER_STATUS_FILE")")
        candidate_armed=$(normalize_boolean "$(json_boolean_field candidateArmed "$BASE_OWNER_STATUS_FILE")")
        reboot_requested=$(normalize_boolean "$(json_boolean_field rebootRequested "$BASE_OWNER_STATUS_FILE")")
        promotion_attempted=$(normalize_boolean "$(json_boolean_field promotionAttempted "$BASE_OWNER_STATUS_FILE")")

        last_power_action=""
        last_power_request_boot_id=""
        last_power_request_epoch=null
        last_power_request_status=""
        last_power_request_crossed_boot=false
        if [ -s "$POWER_LAST_REQUEST_FILE" ]; then
            IFS="|" read -r last_power_action last_power_request_boot_id last_power_request_epoch last_power_request_status <"$POWER_LAST_REQUEST_FILE" || true
            case "$last_power_action" in
                restart|shutdown) ;;
                *) last_power_action="" ;;
            esac
            case "$last_power_request_boot_id" in
                ''|*[!0-9a-f]*) last_power_request_boot_id="" ;;
            esac
            [ "${#last_power_request_boot_id}" -le 128 ] || last_power_request_boot_id=""
            case "$last_power_request_epoch" in
                ''|*[!0-9]*) last_power_request_epoch=null ;;
            esac
            case "$last_power_request_status" in
                pending|stopping|syncing|rebooting|powering-off|failed) ;;
                *) last_power_request_status="" ;;
            esac
            case "$last_power_request_status" in
                pending|stopping|syncing|rebooting|powering-off) power_request_in_progress=true ;;
                *) power_request_in_progress=false ;;
            esac
            if [ "$power_request_in_progress" = "true" ] &&
               [ -n "$last_power_request_boot_id" ] &&
               [ -n "$boot_id" ] &&
               [ "$last_power_request_boot_id" != "$boot_id" ]; then
                last_power_request_crossed_boot=true
            fi
        fi

        power_supply_class_available=false
        battery_detected=false
        kernel_sysrq_restart_available=false
        [ -w /proc/sysrq-trigger ] && kernel_sysrq_restart_available=true
        if [ -d /sys/class/power_supply ]; then
            power_supply_class_available=true
            for supply_path in /sys/class/power_supply/*; do
                [ -d "$supply_path" ] || continue
                supply_type=$(read_first_line "$supply_path/type")
                [ "$supply_type" = "Battery" ] || continue
                present=$(read_first_line "$supply_path/present")
                [ "$present" = "0" ] && continue
                battery_detected=true
                break
            done
        fi

        client_diagnostic_sha=$(json_field sourceSha "$CLIENT_DIAGNOSTIC_FILE")
        is_sha "$client_diagnostic_sha" || client_diagnostic_sha=""
        client_diagnostic_stage=$(json_field stage "$CLIENT_DIAGNOSTIC_FILE")
        case "$client_diagnostic_stage" in
            ''|*[!a-z0-9.-]*) client_diagnostic_stage="" ;;
        esac
        [ "${#client_diagnostic_stage}" -le 64 ] || client_diagnostic_stage=""
        client_diagnostic_name=$(json_field errorName "$CLIENT_DIAGNOSTIC_FILE")
        case "$client_diagnostic_name" in
            ''|*[!A-Za-z0-9]*) client_diagnostic_name="" ;;
        esac
        [ "${#client_diagnostic_name}" -le 64 ] || client_diagnostic_name=""
        client_diagnostic_source=$(json_field source "$CLIENT_DIAGNOSTIC_FILE")
        case "$client_diagnostic_source" in
            ''|*[!A-Za-z0-9_.:-]*) client_diagnostic_source="" ;;
        esac
        [ "${#client_diagnostic_source}" -le 96 ] || client_diagnostic_source=""
        client_diagnostic_epoch=$(json_number_field observedEpoch "$CLIENT_DIAGNOSTIC_FILE")
        case "$client_diagnostic_epoch" in
            ''|*[!0-9]*) client_diagnostic_epoch=null ;;
        esac

        read_rescue_state

        if [ -n "$device_root" ]; then
            device_id=$device_root:base
            rescue_generation_json=null
            [ -n "$generation" ] && rescue_generation_json=$generation
            payload=$(printf '{"deviceId":"%s","sourceSha":"%s","runtimeSurfaceSha":"%s","deliveryNumber":%s,"bootRefreshRequired":%s,"targetSha":"%s","remoteSha":"","updateStatus":"%s","phase":"%s","applyMode":"%s","supervisorCheckedAt":"%s","supervisorStateEpoch":%s,"surfaceSourceSha":"%s","surfaceHeartbeatEpoch":%s,"attemptId":"%s","rejectedSha":"%s","healthySha":"%s","lastAppliedSha":"%s","lastAppliedAt":"%s","stagedReleaseSha":"%s","lastApplyDurationSeconds":%s,"lastStageDurationSeconds":%s,"rescueGeneration":%s,"rescueAction":"%s","surfaceState":"%s","bootId":"%s","lastError":"%s","baseOwnerStatus":"%s","baseOwnerPhase":"%s","baseOwnerBlocker":"%s","releaseAgentRefreshState":"%s","releaseAgentSha256":"%s","canonicalTrustPinned":%s,"physicalTrustEnrolled":%s,"trustEnrollmentState":"%s","signedReleaseMaterialized":%s,"materializedReleaseSha":"%s","releaseMaterializationState":"%s","kernelStaged":%s,"candidateArmed":%s,"rebootRequested":%s,"promotionAttempted":%s,"lastPowerAction":"%s","lastPowerRequestBootId":"%s","lastPowerRequestEpoch":%s,"lastPowerRequestStatus":"%s","lastPowerRequestCrossedBoot":%s,"powerSupplyClassAvailable":%s,"batteryDetected":%s,"kernelSysrqRestartAvailable":%s,"clientDiagnosticSha":"%s","clientDiagnosticStage":"%s","clientDiagnosticName":"%s","clientDiagnosticSource":"%s","clientDiagnosticEpoch":%s,"relayVersion":4}' "$device_id" "$source_sha" "$runtime_surface_sha" "$delivery_number" "$boot_refresh_required" "$target_sha" "$update_status" "$phase" "$apply_mode" "$supervisor_checked_at" "$supervisor_state_epoch" "$surface_source_sha" "$surface_heartbeat_epoch" "$attempt_id" "$rejected_sha" "$healthy_sha" "$last_applied_sha" "$last_applied_at" "$staged_release_sha" "$last_apply_duration" "$last_stage_duration" "$rescue_generation_json" "$action" "$surface_state" "$boot_id" "$last_error" "$base_owner_status" "$base_owner_phase" "$base_owner_blocker" "$release_agent_refresh_state" "$release_agent_sha256" "$canonical_trust_pinned" "$physical_trust_enrolled" "$trust_enrollment_state" "$signed_release_materialized" "$materialized_release_sha" "$release_materialization_state" "$kernel_staged" "$candidate_armed" "$reboot_requested" "$promotion_attempted" "$last_power_action" "$last_power_request_boot_id" "$last_power_request_epoch" "$last_power_request_status" "$last_power_request_crossed_boot" "$power_supply_class_available" "$battery_detected" "$kernel_sysrq_restart_available" "$client_diagnostic_sha" "$client_diagnostic_stage" "$client_diagnostic_name" "$client_diagnostic_source" "$client_diagnostic_epoch")

            if ! tls_client_available; then
                # Before the graphical runtime mounts (or without it) nothing
                # can be sent; look again soon instead of a full interval.
                write_result "no-tls-client"
                [ "$interval" -le 30 ] || interval=30
            elif post_payload; then
                write_result "ok"
            else
                write_result "offline"
            fi
        fi
    fi

    # A delayed child can outlive this agent if the Guardian terminates its
    # parent during shutdown. Never inherit rootfs-backed launcher log FDs.
    /bin/busybox sleep "$interval" </dev/null >/dev/null 2>&1
done

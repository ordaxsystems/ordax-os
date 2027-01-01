#!/bin/sh
set -eu

RUNTIME_ROOT=${ORDAX_BASE_RUNTIME_ROOT:-}
HOST_REPO_ROOT=${ORDAX_BASE_HOST_REPO_ROOT:-}
DISTRIBUTION_PROFILE=${ORDAX_BASE_DISTRIBUTION_PROFILE:-owner-development}
SOURCE_SHA_HINT=${ORDAX_BASE_SOURCE_SHA:-}
HOST_STATE_ROOT=${ORDAX_BASE_HOST_STATE_ROOT:-/state/ordax}
INTERVAL=${ORDAX_BASE_INTERVAL_SECONDS:-30}
MOUNTINFO_FILE=${ORDAX_BASE_MOUNTINFO_FILE:-/proc/self/mountinfo}
MOUNT_STAGE_HOST=${ORDAX_BASE_MOUNT_STAGE_ROOT:-/run/ordax-base-owner}
PHYSICAL_MOUNT_HOST=
PHYSICAL_BIND_HOST=
PHYSICAL_MOUNT_CHROOT=/mnt/ordax-device
OWNER_STATE_CHROOT=
OWNER_BASE_ROOT_CHROOT=
PHYSICAL_ROOT_SOURCE=
VOLATILE_DIR=${ORDAX_BASE_VOLATILE_DIR:-/run/ordax-base-update}
ESP_DISCOVERY_FILE=$HOST_STATE_ROOT/base-update/esp-discovery.json
ESP_READONLY_PREFLIGHT_FILE=$HOST_STATE_ROOT/base-update/esp-readonly-preflight.json
ESP_READONLY_PREFLIGHT_SHA_FILE=$HOST_STATE_ROOT/base-update/esp-readonly-preflight-sha
ESP_READONLY_MOUNT_ROOT=${ORDAX_BASE_ESP_READONLY_MOUNT_ROOT:-/run/ordax-base-owner/esp-readonly}
ESP_STAGE_MOUNT_ROOT=${ORDAX_BASE_ESP_STAGE_MOUNT_ROOT:-/run/ordax-base-owner/esp-stage}
DEV_BASE_REQUEST_FILE=$HOST_STATE_ROOT/dev-base-request-sha
DEV_BASE_READY_FILE=$HOST_STATE_ROOT/dev-base-ready-sha
DEV_BASE_RESOLUTION_FILE=$HOST_STATE_ROOT/base-update/dev-base-resolution.json
DEV_BASE_RECHECK_FILE=$HOST_STATE_ROOT/base-update/dev-base-recheck
DEV_BASE_FETCHING_FILE=$HOST_STATE_ROOT/dev-base-fetching-sha
DEV_BASE_STAGED_FILE=$HOST_STATE_ROOT/base-update/dev-base-staged-sha
DEV_BASE_STAGE_RESULT_FILE=$HOST_STATE_ROOT/base-update/dev-base-stage-result.json
DEV_BASE_STAGE_LOG=$HOST_STATE_ROOT/base-update/dev-physical-stage.log
DEV_BASE_ACTIVATION_READINESS_FILE=$HOST_STATE_ROOT/base-update/dev-base-activation-readiness.json
DEV_BASE_ACTIVATION_READINESS_SHA_FILE=$HOST_STATE_ROOT/base-update/dev-base-activation-readiness-sha
ESP_ACTIVATION_READINESS_MOUNT_ROOT=${ORDAX_BASE_ESP_ACTIVATION_READINESS_MOUNT_ROOT:-/run/ordax-base-owner/esp-activation-readiness}
DEV_BASE_ACTIVATION_READINESS_LOG=$HOST_STATE_ROOT/base-update/dev-activation-readiness.log
EFIVARFS_PREFLIGHT_FILE=$HOST_STATE_ROOT/base-update/efivarfs-preflight.json
EFIVARFS_PREFLIGHT_LOG=$HOST_STATE_ROOT/base-update/efivarfs-preflight.log
DEV_BASE_PROMOTED_FILE=$HOST_STATE_ROOT/base-update/dev-base-promoted-sha
DEV_BASE_PROMOTION_RESULT_FILE=$HOST_STATE_ROOT/base-update/dev-base-promotion-result.json
DEV_BASE_PROMOTION_LOG=$HOST_STATE_ROOT/base-update/dev-postboot-promotion.log
ESP_PROMOTION_MOUNT_ROOT=${ORDAX_BASE_ESP_PROMOTION_MOUNT_ROOT:-/run/ordax-base-owner/esp-promotion}
DEV_BASE_CONFIRMED_FILE=$HOST_STATE_ROOT/base-update/dev-base-confirmed-sha
DEV_BASE_CONFIRMATION_RESULT_FILE=$HOST_STATE_ROOT/base-update/dev-base-confirmation-result.json
DEV_BASE_CONFIRMATION_LOG=$HOST_STATE_ROOT/base-update/dev-postboot-confirmation.log
ESP_CONFIRMATION_MOUNT_ROOT=${ORDAX_BASE_ESP_CONFIRMATION_MOUNT_ROOT:-/run/ordax-base-owner/esp-confirmation}
DEV_BASE_LOG=$HOST_STATE_ROOT/base-update/dev-channel.log
DEV_VERSIONS_DIR=/versions
ROOT_MOUNTINFO=/proc/self/mountinfo
OWNER_BOOT_ARMED_FILE=$HOST_STATE_ROOT/base-update/owner-boot-armed-sha
OWNER_BOOT_RETRY_FILE=$HOST_STATE_ROOT/base-update/owner-boot-retry
OWNER_BOOT_LOG=$HOST_STATE_ROOT/base-update/owner-boot.log
OWNER_BOOT_MOUNT_ROOT=/run/ordax-base-owner/esp-owner-boot
DEV_BASE_SURFACE_RUNTIME_FILE=$HOST_STATE_ROOT/base-update/dev-base-surface-runtime-sha
DEV_BASE_SURFACE_RUNTIME_LOG=$HOST_STATE_ROOT/base-update/dev-surface-runtime-install.log
AURA_WORKER_PID=
AURA_FIRST_RUN_RECEIPT=$HOST_STATE_ROOT/native-state/first-run.json
PREPARE_BLOCKER=
LOG_PREFIX=ordax-base-update-agent

case "$INTERVAL" in
    ''|*[!0-9]*) INTERVAL=30 ;;
esac
[ "$INTERVAL" -ge 15 ] 2>/dev/null || INTERVAL=15

log() {
    printf '%s: %s\n' "$LOG_PREFIX" "$*" >&2
}

is_sha() {
    sha_value=${1:-}
    [ "${#sha_value}" -eq 40 ] || return 1
    case "$sha_value" in
        ''|*[!0-9a-f]*) return 1 ;;
    esac
    return 0
}

read_state_value() {
    path=$1
    [ -s "$path" ] || return 0
    /bin/busybox head -n 1 "$path" 2>/dev/null || true
}

write_state_value() {
    path=$1
    value=$2
    directory=${path%/*}
    temporary=$path.tmp.$$
    /bin/busybox mkdir -p "$directory" || return 1
    printf '%s\n' "$value" >"$temporary" || return 1
    /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
    /bin/busybox mv -f "$temporary" "$path"
}

seed_root_subpath() {
    value=$1
    case "$value" in
        */versions/*)
            suffix=${value##*/versions/}
            prefix=${value%/versions/*}
            if is_sha "$suffix"; then
                if [ -n "$prefix" ]; then
                    printf '%s' "$prefix"
                else
                    printf '%s' "/"
                fi
                return 0
            fi
            ;;
    esac
    printf '%s' "$value"
}

write_preflight_status() {
    blocker=${1:-physical-root-unavailable}
    case "$blocker" in
        runtime-unavailable|owner-source-unavailable|repo-bind-unavailable|root-mount-unavailable|root-subpath-unsafe|root-filesystem-unsupported|root-source-unsafe|mount-stage-conflict|mount-stage-failed|physical-mountpoint-conflict|physical-mount-failed|physical-bind-conflict|physical-bind-failed|development-state-missing|development-state-unsafe)
            ;;
        *) blocker=physical-root-unavailable ;;
    esac

    status_dir=$HOST_STATE_ROOT/base-update
    /bin/busybox mkdir -p "$status_dir" 2>/dev/null || return 0
    temporary=$status_dir/.owner-status.json.preflight.$$
    printf '{"$schema":"ordax.base-update-owner-status/1","status":"blocked","phase":"physical-root-preflight","sourceSha":null,"pendingBootRefreshSha":null,"releaseAgentRefreshState":"blocked","releaseAgentSha256":null,"canonicalTrustPinned":false,"physicalTrustEnrolled":false,"trustEnrollmentState":"blocked","signedReleaseMaterialized":false,"materializedReleaseSha":null,"releaseMaterializationState":"blocked","kernelStaged":false,"candidateArmed":false,"rebootRequested":false,"promotionAttempted":false,"blocker":"%s"}\n' "$blocker" \
        >"$temporary" 2>/dev/null || {
            /bin/busybox rm -f "$temporary" >/dev/null 2>&1 || true
            return 0
        }
    /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
    /bin/busybox mv -f "$temporary" "$status_dir/owner-status.json" >/dev/null 2>&1 || {
        /bin/busybox rm -f "$temporary" >/dev/null 2>&1 || true
    }
}

[ -n "$RUNTIME_ROOT" ] || {
    log "ORDAX_BASE_RUNTIME_ROOT is empty"
    exit 1
}
[ -n "$HOST_REPO_ROOT" ] || {
    log "ORDAX_BASE_HOST_REPO_ROOT is empty"
    exit 1
}

root_mount_record() {
    /bin/busybox awk '
        $5 == "/" {
            for (i = 6; i <= NF; i++) {
                if ($i == "-") {
                    print $4 "|" $(i + 1) "|" $(i + 2)
                    exit
                }
            }
        }
    ' "$MOUNTINFO_FILE" 2>/dev/null
}

mount_record_for() {
    target=$1
    /bin/busybox awk -v target="$target" '
        $5 == target {
            for (i = 6; i <= NF; i++) {
                if ($i == "-") {
                    print $4 "|" $(i + 1) "|" $(i + 2)
                    exit
                }
            }
        }
    ' "$MOUNTINFO_FILE" 2>/dev/null
}

safe_root_subpath() {
    value=${1:-}
    case "$value" in
        /*) ;;
        *) return 1 ;;
    esac
    case "$value" in
        *'..'*|*'\\'*|*[!A-Za-z0-9_./-]*) return 1 ;;
    esac
    return 0
}

safe_block_source() {
    value=${1:-}
    case "$value" in
        /dev/*) ;;
        *) return 1 ;;
    esac
    case "$value" in
        *'\\'*|*[!A-Za-z0-9_./:+-]*) return 1 ;;
    esac
    return 0
}

ensure_mount_stage() {
    /bin/busybox mkdir -p "$MOUNT_STAGE_HOST" || {
        PREPARE_BLOCKER=mount-stage-failed
        return 1
    }
    stage_record=$(mount_record_for "$MOUNT_STAGE_HOST")
    if [ -n "$stage_record" ]; then
        stage_root=""
        stage_fstype=""
        stage_source=""
        old_ifs=$IFS
        IFS='|'
        read -r stage_root stage_fstype stage_source <<EOF
$stage_record
EOF
        IFS=$old_ifs
        if [ "$stage_root" != "/" ] ||
           [ "$stage_fstype" != "tmpfs" ] ||
           [ "$stage_source" != "tmpfs" ]; then
            PREPARE_BLOCKER=mount-stage-conflict
            log "base-update mount staging path is occupied unexpectedly"
            return 1
        fi
        return 0
    fi

    if ! /bin/busybox mount -t tmpfs -o mode=0700,size=1m tmpfs "$MOUNT_STAGE_HOST"; then
        PREPARE_BLOCKER=mount-stage-failed
        log "cannot create isolated base-update mount staging tmpfs"
        return 1
    fi
    stage_record=$(mount_record_for "$MOUNT_STAGE_HOST")
    [ -n "$stage_record" ] || {
        PREPARE_BLOCKER=mount-stage-failed
        log "base-update mount staging tmpfs was not observable"
        return 1
    }
    return 0
}

prepare_physical_root() {
    PREPARE_BLOCKER=
    record=$(root_mount_record)
    [ -n "$record" ] || {
        PREPARE_BLOCKER=root-mount-unavailable
        log "cannot identify development root mount"
        return 1
    }

    root_subpath=""
    root_fstype=""
    root_source=""
    old_ifs=$IFS
    IFS='|'
    read -r root_subpath root_fstype root_source <<EOF
$record
EOF
    IFS=$old_ifs

    safe_root_subpath "$root_subpath" || {
        PREPARE_BLOCKER=root-subpath-unsafe
        log "development root subpath is unsafe"
        return 1
    }
    [ "$root_fstype" = "ext4" ] || {
        PREPARE_BLOCKER=root-filesystem-unsupported
        log "development root filesystem is not ext4"
        return 1
    }
    safe_block_source "$root_source" || {
        PREPARE_BLOCKER=root-source-unsafe
        log "development root block source is unsafe"
        return 1
    }

    ensure_mount_stage || return 1

    PHYSICAL_MOUNT_HOST=$MOUNT_STAGE_HOST/physical
    /bin/busybox mkdir -p "$PHYSICAL_MOUNT_HOST" || {
        PREPARE_BLOCKER=physical-mount-failed
        return 1
    }

    mounted=$(mount_record_for "$PHYSICAL_MOUNT_HOST")
    if [ -n "$mounted" ]; then
        mounted_root=""
        mounted_fstype=""
        mounted_source=""
        old_ifs=$IFS
        IFS='|'
        read -r mounted_root mounted_fstype mounted_source <<EOF
$mounted
EOF
        IFS=$old_ifs
        if [ "$mounted_root" != "/" ] ||
           [ "$mounted_fstype" != "ext4" ] ||
           [ "$mounted_source" != "$root_source" ]; then
            PREPARE_BLOCKER=physical-mountpoint-conflict
            log "physical root mountpoint is occupied by an unexpected filesystem"
            return 1
        fi
    else
        if ! /bin/busybox mount -t ext4 -o rw "$root_source" "$PHYSICAL_MOUNT_HOST"; then
            PREPARE_BLOCKER=physical-mount-failed
            log "cannot mount full ORDAX filesystem root"
            return 1
        fi
        mounted=$(mount_record_for "$PHYSICAL_MOUNT_HOST")
        [ -n "$mounted" ] || {
            PREPARE_BLOCKER=physical-mount-failed
            log "physical root mount was not observable after mount"
            return 1
        }
    fi

    PHYSICAL_BIND_HOST=$RUNTIME_ROOT$PHYSICAL_MOUNT_CHROOT
    /bin/busybox mkdir -p "$PHYSICAL_BIND_HOST" || {
        PREPARE_BLOCKER=physical-bind-failed
        return 1
    }
    bound=$(mount_record_for "$PHYSICAL_BIND_HOST")
    if [ -n "$bound" ]; then
        bound_root=""
        bound_fstype=""
        bound_source=""
        old_ifs=$IFS
        IFS='|'
        read -r bound_root bound_fstype bound_source <<EOF
$bound
EOF
        IFS=$old_ifs
        if [ "$bound_root" != "/" ] ||
           [ "$bound_fstype" != "ext4" ] ||
           [ "$bound_source" != "$root_source" ]; then
            PREPARE_BLOCKER=physical-bind-conflict
            log "physical ORDAX chroot bind is occupied unexpectedly"
            return 1
        fi
    else
        if ! /bin/busybox mount -o bind "$PHYSICAL_MOUNT_HOST" "$PHYSICAL_BIND_HOST"; then
            PREPARE_BLOCKER=physical-bind-failed
            log "cannot bind physical ORDAX root into graphical runtime"
            return 1
        fi
        bound=$(mount_record_for "$PHYSICAL_BIND_HOST")
        [ -n "$bound" ] || {
            PREPARE_BLOCKER=physical-bind-failed
            log "physical ORDAX chroot bind was not observable"
            return 1
        }
    fi

    seed_subpath=$(seed_root_subpath "$root_subpath")
    safe_root_subpath "$seed_subpath" || {
        PREPARE_BLOCKER=root-subpath-unsafe
        log "development seed root subpath is unsafe"
        return 1
    }

    host_state=$PHYSICAL_MOUNT_HOST$seed_subpath/state/ordax
    if [ ! -d "$host_state" ] || [ -L "$host_state" ]; then
        PREPARE_BLOCKER=development-state-missing
        log "development state alias is unavailable inside physical seed Base"
        return 1
    fi
    if [ -L "$PHYSICAL_MOUNT_HOST$seed_subpath/state" ]; then
        PREPARE_BLOCKER=development-state-unsafe
        log "development state parent is unsafe"
        return 1
    fi

    OWNER_STATE_CHROOT=$PHYSICAL_MOUNT_CHROOT$seed_subpath/state/ordax
    OWNER_BASE_ROOT_CHROOT=$PHYSICAL_MOUNT_CHROOT$seed_subpath
    PHYSICAL_ROOT_SOURCE=$root_source
    return 0
}

# Evidence is recomputed every pass in RAM; the stick sees only real changes.
publish_if_changed() {
    fresh=$1
    published=$2
    if [ -f "$published" ] && [ ! -L "$published" ] &&
       /bin/busybox cmp -s "$fresh" "$published"; then
        /bin/busybox rm -f "$fresh" >/dev/null 2>&1 || true
        return 0
    fi
    # Another filesystem: copy beside the target first, then rename.
    beside=$(/bin/busybox mktemp "${published%/*}/.publish.XXXXXX") || return 1
    if /bin/busybox cp "$fresh" "$beside" &&
       /bin/busybox chmod 600 "$beside" &&
       /bin/busybox mv -f "$beside" "$published"; then
        /bin/busybox rm -f "$fresh" >/dev/null 2>&1 || true
        return 0
    fi
    /bin/busybox rm -f "$fresh" "$beside" >/dev/null 2>&1 || true
    return 1
}

discover_esp_read_only() {
    discovery=/srv/ordax-system/services/base-update/esp_discovery.py
    [ -n "$PHYSICAL_ROOT_SOURCE" ] || {
        /bin/busybox rm -f "$ESP_DISCOVERY_FILE" >/dev/null 2>&1 || true
        return 0
    }
    [ -f "$RUNTIME_ROOT$discovery" ] || {
        /bin/busybox rm -f "$ESP_DISCOVERY_FILE" >/dev/null 2>&1 || true
        return 0
    }

    directory=${ESP_DISCOVERY_FILE%/*}
    /bin/busybox mkdir -p "$directory" "$VOLATILE_DIR" >/dev/null 2>&1 || return 0
    temporary=$(/bin/busybox mktemp "$VOLATILE_DIR/.esp-discovery.XXXXXX") || return 0

    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$discovery" --root-source "$PHYSICAL_ROOT_SOURCE" >"$temporary" 2>/dev/null
    then
        publish_if_changed "$temporary" "$ESP_DISCOVERY_FILE" || true
    else
        /bin/busybox rm -f "$temporary" "$ESP_DISCOVERY_FILE" >/dev/null 2>&1 || true
    fi
    return 0
}

prepare_efivarfs_preflight_evidence() {
    helper=/srv/ordax-system/services/base-update/efivarfs_preflight.py
    [ -f "$RUNTIME_ROOT$helper" ] || {
        /bin/busybox rm -f "$EFIVARFS_PREFLIGHT_FILE" >/dev/null 2>&1 || true
        return 0
    }

    directory=${EFIVARFS_PREFLIGHT_FILE%/*}
    /bin/busybox mkdir -p "$directory" "$VOLATILE_DIR" >/dev/null 2>&1 || return 0
    temporary=$(/bin/busybox mktemp "$VOLATILE_DIR/.efivarfs-preflight.XXXXXX") || return 0
    /bin/busybox mkdir -p "${EFIVARFS_PREFLIGHT_LOG%/*}" >/dev/null 2>&1 || true

    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$helper" \
        >"$temporary" 2>>"$EFIVARFS_PREFLIGHT_LOG"
    then
        if /bin/busybox grep -Fq '"status": "valid"' "$temporary" &&
           /bin/busybox grep -Fq '"uefi_boot_environment_present": true' "$temporary" &&
           /bin/busybox grep -Fq '"writable_mount": true' "$temporary" &&
           /bin/busybox grep -Fq '"direct_mountpoint": true' "$temporary" &&
           /bin/busybox grep -Fq '"probe_only": true' "$temporary" &&
           /bin/busybox grep -Fq '"write_authorized": false' "$temporary" &&
           /bin/busybox grep -Fq '"activation_authorized": false' "$temporary" &&
           /bin/busybox grep -Fq '"variable_written": false' "$temporary" &&
           /bin/busybox grep -Fq '"reboot_requested": false' "$temporary"
        then
            # Recheck the real mount each pass so a lost/readonly efivarfs still
            # invalidates old evidence. Only persist a changed valid receipt;
            # rewriting and logging identical evidence every 30s burns flash.
            if [ -f "$EFIVARFS_PREFLIGHT_FILE" ] &&
               [ ! -L "$EFIVARFS_PREFLIGHT_FILE" ] &&
               /bin/busybox cmp -s "$temporary" "$EFIVARFS_PREFLIGHT_FILE"; then
                /bin/busybox rm -f "$temporary" >/dev/null 2>&1 || true
                return 0
            fi
            if publish_if_changed "$temporary" "$EFIVARFS_PREFLIGHT_FILE"; then
                log "real efivarfs preflight evidence recorded without activation authorization"
                return 0
            fi
        fi
        log "efivarfs preflight evidence validation failed; activation remains disabled"
    else
        log "efivarfs preflight unavailable on this boot; activation remains disabled"
    fi

    /bin/busybox rm -f "$temporary" "$EFIVARFS_PREFLIGHT_FILE" >/dev/null 2>&1 || true
    return 0
}

# Readonly Base transfer is allowed only from the same removable disk as the
# verified running ext4 root. Reuse OS ESP identity discovery for partition 3;
# never search by label alone, and never treat the exFAT manifest as authority.
OWNER_USB_MEDIA_MOUNTED=0
OWNER_USB_MEDIA_CHROOT=/mnt/ordax-owner-usb-data
OWNER_USB_MEDIA_HOST=
OWNER_USB_MEDIA_ROOT=

mount_owner_usb_base_media() {
    [ "$DISTRIBUTION_PROFILE" = owner-development ] || return 1
    [ -n "$PHYSICAL_ROOT_SOURCE" ] && [ -n "$RUNTIME_ROOT" ] || return 1
    discovery=/srv/ordax-system/services/base-update/esp_discovery.py
    [ -f "$RUNTIME_ROOT$discovery" ] || return 1
    receipt=$MOUNT_STAGE_HOST/.owner-usb-data-device.$$
    if ! /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$discovery" \
        --kind owner-data --root-source "$PHYSICAL_ROOT_SOURCE" >"$receipt" 2>>"$DEV_BASE_LOG"; then
        /bin/busybox rm -f "$receipt"
        return 1
    fi
    [ -s "$receipt" ] || { /bin/busybox rm -f "$receipt"; return 1; }
    data_device=$(/bin/busybox sed -n 's/^[[:space:]]*"data_device": "\(\/dev\/[A-Za-z0-9_.+-]*\)",[[:space:]]*$/\1/p' "$receipt")
    /bin/busybox rm -f "$receipt"
    safe_block_source "$data_device" || return 1
    # A sysfs sibling proves physical identity, not its filesystem. Validate
    # the actual on-disk signature and label before mounting. Do not depend on
    # optional udev /dev/disk/by-label links or trust a standalone label.
    data_identity=$(/bin/busybox blkid "$data_device" 2>>"$DEV_BASE_LOG") || {
        log "Owner USB DATA on-disk identity unavailable"
        return 1
    }
    case "$data_identity" in
        *' LABEL="ORDAX-DATA"'*) ;;
        *) log "Owner USB DATA filesystem label mismatch"; return 1 ;;
    esac
    case "$data_identity" in
        *' TYPE="exfat"'*) ;;
        *) log "Owner USB DATA filesystem type mismatch"; return 1 ;;
    esac
    OWNER_USB_MEDIA_HOST=$RUNTIME_ROOT$OWNER_USB_MEDIA_CHROOT
    [ ! -L "$OWNER_USB_MEDIA_HOST" ] || return 1
    /bin/busybox mkdir -p "$OWNER_USB_MEDIA_HOST" || return 1
    [ -z "$(mount_record_for "$OWNER_USB_MEDIA_HOST")" ] || return 1
    if ! /bin/busybox mount -t exfat -o ro,nosuid,nodev,noexec "$data_device" "$OWNER_USB_MEDIA_HOST" 2>>"$DEV_BASE_LOG"; then
        return 1
    fi
    OWNER_USB_MEDIA_MOUNTED=1
    record=$(mount_record_for "$OWNER_USB_MEDIA_HOST")
    record_root=""
    record_fstype=""
    record_source=""
    old_ifs=$IFS
    IFS='|'
    read -r record_root record_fstype record_source <<EOF
$record
EOF
    IFS=$old_ifs
    if [ "$record_root" != "/" ] || [ "$record_fstype" != exfat ] ||
       [ "$record_source" != "$data_device" ]; then
        log "Owner USB Base media mount source differs from verified physical disk"
        return 1
    fi
    mount_options=$(/bin/busybox awk -v target="$OWNER_USB_MEDIA_HOST" '$5 == target { print $6; exit }' "$MOUNTINFO_FILE")
    for required in ro nosuid nodev noexec; do
        case ",$mount_options," in
            *,"$required",*) ;;
            *) log "Owner USB Base mount is missing $required"; return 1 ;;
        esac
    done
    OWNER_USB_MEDIA_ROOT=$OWNER_USB_MEDIA_CHROOT/.ordax/updates/owner-base
    [ -d "$RUNTIME_ROOT$OWNER_USB_MEDIA_ROOT" ] &&
    [ ! -L "$RUNTIME_ROOT$OWNER_USB_MEDIA_ROOT" ]
}

unmount_owner_usb_base_media() {
    [ "$OWNER_USB_MEDIA_MOUNTED" -eq 1 ] || return 0
    if ! /bin/busybox umount "$OWNER_USB_MEDIA_HOST" 2>>"$DEV_BASE_LOG"; then
        log "Owner USB Base media did not unmount cleanly; refusing candidate receipt"
        return 1
    fi
    OWNER_USB_MEDIA_MOUNTED=0
    OWNER_USB_MEDIA_ROOT=
    return 0
}

# "latest-published" means the Base this device asked for was not built yet and
# an older one was taken meanwhile. Ask again every half hour, metadata only,
# until the right one is out; otherwise the device settles for the old Base.
dev_base_better_published() {
    /bin/busybox grep -q '"relation": *"latest-published"' "$DEV_BASE_RESOLUTION_FILE" 2>/dev/null || return 1
    [ -z "$(/bin/busybox find "$DEV_BASE_RECHECK_FILE" -mmin -30 2>/dev/null)" ] || return 1
    write_state_value "$DEV_BASE_RECHECK_FILE" "$1" || return 1
    better=$(/bin/busybox chroot "$RUNTIME_ROOT" \
        /usr/bin/python3 /srv/ordax-system/services/base-update/dev_channel.py \
        --source-commit "$1" --compatible-worktree /srv/ordax-repo --resolve-only 2>>"$DEV_BASE_LOG" |
        /bin/busybox sed -n 's/.*"source_commit": "\([0-9a-f]\{40\}\)".*/\1/p')
    is_sha "$better" && [ "$better" != "$2" ] || return 1
    log "a better development Base was published: $better (had $2, requested $1)"
}

prepare_dev_base_candidate() {
    request_sha=$(read_state_value "$DEV_BASE_REQUEST_FILE")
    if [ -z "$request_sha" ]; then
        # The Supervisor drops its request once a receipt answers it. Withdraw
        # the receipt of a stand-in Base and it asks again on its next poll.
        ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")
        ready_request_sha=$(/bin/busybox sed -n '2p' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
        if is_sha "$ready_sha" && is_sha "$ready_request_sha" &&
           dev_base_better_published "$ready_request_sha" "$ready_sha"; then
            /bin/busybox rm -f "$DEV_BASE_READY_FILE"
        fi
        return 0
    fi
    if ! is_sha "$request_sha"; then
        log "ignoring invalid development Base request identity"
        /bin/busybox rm -f "$DEV_BASE_FETCHING_FILE" >/dev/null 2>&1 || true
        return 0
    fi

    ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")
    ready_request_sha=$(/bin/busybox sed -n '2p' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
    ready_lines=$(/bin/busybox awk 'END { print NR }' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
    if [ "$ready_lines" = 2 ] && is_sha "$ready_sha" &&
       is_sha "$ready_request_sha" && [ "$ready_request_sha" = "$request_sha" ]; then
        /bin/busybox rm -f "$DEV_BASE_FETCHING_FILE" >/dev/null 2>&1 || true
        return 0
    fi

    channel=/srv/ordax-system/services/base-update/dev_channel.py
    if [ ! -f "$RUNTIME_ROOT$channel" ]; then
        log "development Base channel source is unavailable in replaceable runtime"
        return 0
    fi
    [ -n "$OWNER_STATE_CHROOT" ] && [ -n "$OWNER_BASE_ROOT_CHROOT" ] || return 0

    destination=$OWNER_STATE_CHROOT/base-update/dev-candidates
    version_root=$OWNER_BASE_ROOT_CHROOT/versions
    /bin/busybox mkdir -p "${DEV_BASE_LOG%/*}" >/dev/null 2>&1 || return 0
    # An imported candidate is only a byte cache. The OS release channel
    # still has to authenticate its exact published manifest before use.
    media_arg=
    if mount_owner_usb_base_media; then
        media_arg=--usb-media-root=$OWNER_USB_MEDIA_ROOT
    elif ! unmount_owner_usb_base_media; then
        log "Owner USB Base media teardown failed; no candidate will be prepared"
        return 0
    fi
    write_state_value "$DEV_BASE_FETCHING_FILE" "$request_sha" || {
        unmount_owner_usb_base_media || true
        return 0
    }
    temporary=$(/bin/busybox mktemp "$HOST_STATE_ROOT/.dev-base-ready.XXXXXX") || {
        unmount_owner_usb_base_media || true
        /bin/busybox rm -f "$DEV_BASE_FETCHING_FILE" >/dev/null 2>&1 || true
        return 0
    }

    if /bin/busybox chroot "$RUNTIME_ROOT" \
        /usr/bin/python3 "$channel" \
        --source-commit "$request_sha" \
        --compatible-worktree /srv/ordax-repo \
        --destination-root "$destination" \
        --version-root "$version_root" \
        $media_arg \
        --ready-pair \
        >"$temporary" 2>>"$DEV_BASE_LOG"
    then
        if ! unmount_owner_usb_base_media; then
            /bin/busybox rm -f "$temporary" "$DEV_BASE_FETCHING_FILE"
            return 0
        fi
        artifact_sha=$(read_state_value "$temporary")
        resolved_request=$(/bin/busybox sed -n '2p' "$temporary")
        receipt_lines=$(/bin/busybox awk 'END { print NR }' "$temporary")
        if is_sha "$artifact_sha" &&
           [ "$receipt_lines" = 2 ] && [ "$resolved_request" = "$request_sha" ] &&
           [ "$(read_state_value "$DEV_BASE_REQUEST_FILE")" = "$request_sha" ]; then
            # Atomic receipt binds the actual immutable Base to the request.
            # Only Supervisor clears/supersedes its request, never this worker.
            /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
            if /bin/busybox mv -f "$temporary" "$DEV_BASE_READY_FILE"; then
                log "development Base candidate and versioned rootfs ready: $artifact_sha (requested $request_sha)"
            fi
        else
            log "development Base acquisition receipt invalid or superseded; current runtime remains active"
        fi
    else
        rc=$?
        unmount_owner_usb_base_media || {
            /bin/busybox rm -f "$temporary" "$DEV_BASE_FETCHING_FILE"
            return 0
        }
        if [ "$rc" -eq 2 ]; then
            log "development Base candidate not published yet for $request_sha; request remains armed"
        else
            log "development Base candidate preparation failed for $request_sha; current runtime remains active"
        fi
    fi
    /bin/busybox rm -f "$temporary" "$DEV_BASE_FETCHING_FILE" >/dev/null 2>&1 || true
    return 0
}

prepare_esp_readonly_preflight() {
    ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")
    if ! is_sha "$ready_sha"; then
        /bin/busybox rm -f "$ESP_READONLY_PREFLIGHT_FILE" "$ESP_READONLY_PREFLIGHT_SHA_FILE" >/dev/null 2>&1 || true
        return 0
    fi

    cached_sha=$(read_state_value "$ESP_READONLY_PREFLIGHT_SHA_FILE")
    if [ "$cached_sha" = "$ready_sha" ] && [ -s "$ESP_READONLY_PREFLIGHT_FILE" ]; then
        return 0
    fi

    helper=/srv/ordax-system/services/base-update/esp_readonly.py
    [ -n "$PHYSICAL_ROOT_SOURCE" ] && [ -f "$RUNTIME_ROOT$helper" ] || {
        /bin/busybox rm -f "$ESP_READONLY_PREFLIGHT_FILE" "$ESP_READONLY_PREFLIGHT_SHA_FILE" >/dev/null 2>&1 || true
        return 0
    }

    directory=${ESP_READONLY_PREFLIGHT_FILE%/*}
    /bin/busybox mkdir -p "$directory" >/dev/null 2>&1 || return 0
    temporary=$(/bin/busybox mktemp "$directory/.esp-readonly-preflight.XXXXXX") || return 0

    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$helper" \
        --root-source "$PHYSICAL_ROOT_SOURCE" \
        --mount-root "$ESP_READONLY_MOUNT_ROOT" \
        >"$temporary" 2>/dev/null
    then
        /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
        if /bin/busybox mv -f "$temporary" "$ESP_READONLY_PREFLIGHT_FILE"; then
            write_state_value "$ESP_READONLY_PREFLIGHT_SHA_FILE" "$ready_sha" || {
                /bin/busybox rm -f "$ESP_READONLY_PREFLIGHT_FILE" "$ESP_READONLY_PREFLIGHT_SHA_FILE" >/dev/null 2>&1 || true
            }
        else
            /bin/busybox rm -f "$temporary" "$ESP_READONLY_PREFLIGHT_FILE" "$ESP_READONLY_PREFLIGHT_SHA_FILE" >/dev/null 2>&1 || true
        fi
    else
        /bin/busybox rm -f "$temporary" "$ESP_READONLY_PREFLIGHT_FILE" "$ESP_READONLY_PREFLIGHT_SHA_FILE" >/dev/null 2>&1 || true
    fi
    return 0
}

prepare_dev_base_physical_stage() {
    ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")
    if ! is_sha "$ready_sha"; then
        /bin/busybox rm -f "$DEV_BASE_STAGED_FILE" "$DEV_BASE_STAGE_RESULT_FILE" >/dev/null 2>&1 || true
        return 0
    fi

    # Only stage the verified artifact associated with the pending request.
    # The physical helper reproves compatibility against the current checkout.
    ready_request_sha=$(/bin/busybox sed -n '2p' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
    ready_lines=$(/bin/busybox awk 'END { print NR }' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
    [ "$ready_lines" = 2 ] || return 0
    is_sha "$ready_request_sha" || return 0
    [ "$(read_state_value "$HOST_STATE_ROOT/boot-refresh-required")" = "$ready_request_sha" ] || return 0

    preflight_sha=$(read_state_value "$ESP_READONLY_PREFLIGHT_SHA_FILE")
    if [ "$preflight_sha" != "$ready_sha" ] || [ ! -s "$ESP_READONLY_PREFLIGHT_FILE" ]; then
        return 0
    fi

    staged_sha=$(read_state_value "$DEV_BASE_STAGED_FILE")
    if [ "$staged_sha" = "$ready_sha" ] && [ -s "$DEV_BASE_STAGE_RESULT_FILE" ]; then
        return 0
    fi

    helper=/srv/ordax-system/services/base-update/dev_physical_stage.py
    [ -n "$PHYSICAL_ROOT_SOURCE" ] &&
    [ -n "$OWNER_STATE_CHROOT" ] &&
    [ -n "$OWNER_BASE_ROOT_CHROOT" ] &&
    [ -f "$RUNTIME_ROOT$helper" ] || return 0

    candidate_root=$OWNER_STATE_CHROOT/base-update/dev-candidates
    version_root=$OWNER_BASE_ROOT_CHROOT/versions
    directory=${DEV_BASE_STAGE_RESULT_FILE%/*}
    /bin/busybox mkdir -p "$directory" >/dev/null 2>&1 || return 0
    temporary=$(/bin/busybox mktemp "$directory/.dev-base-stage.XXXXXX") || return 0

    /bin/busybox mkdir -p "${DEV_BASE_STAGE_LOG%/*}" >/dev/null 2>&1 || true
    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$helper" \
        --repo-root /srv/ordax-repo \
        --root-source "$PHYSICAL_ROOT_SOURCE" \
        --candidate-root "$candidate_root" \
        --version-root "$version_root" \
        --source-commit "$ready_sha" \
        --requested-source-commit "$ready_request_sha" \
        --mount-root "$ESP_STAGE_MOUNT_ROOT" \
        >"$temporary" 2>>"$DEV_BASE_STAGE_LOG"
    then
        if /bin/busybox grep -Fq "\"source_commit\": \"$ready_sha\"" "$temporary" &&
           /bin/busybox grep -Fq '"activation_performed": false' "$temporary" &&
           /bin/busybox grep -Fq '"efi_variable_written": false' "$temporary" &&
           /bin/busybox grep -Fq '"reboot_requested": false' "$temporary"
        then
            /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
            if /bin/busybox mv -f "$temporary" "$DEV_BASE_STAGE_RESULT_FILE"; then
                if write_state_value "$DEV_BASE_STAGED_FILE" "$ready_sha"; then
                    log "development Base staged in inactive ESP slot: $ready_sha"
                    return 0
                fi
            fi
        fi
        log "development Base stage result validation failed for $ready_sha"
    else
        log "development Base physical staging failed for $ready_sha; current boot remains unchanged"
    fi

    /bin/busybox rm -f "$temporary" "$DEV_BASE_STAGED_FILE" "$DEV_BASE_STAGE_RESULT_FILE" >/dev/null 2>&1 || true
    return 0
}

prepare_dev_base_activation_readiness() {
    ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")
    staged_sha=$(read_state_value "$DEV_BASE_STAGED_FILE")
    if ! is_sha "$ready_sha" || [ "$staged_sha" != "$ready_sha" ]; then
        /bin/busybox rm -f "$DEV_BASE_ACTIVATION_READINESS_FILE" "$DEV_BASE_ACTIVATION_READINESS_SHA_FILE" >/dev/null 2>&1 || true
        return 0
    fi

    [ -s "$DEV_BASE_STAGE_RESULT_FILE" ] || {
        /bin/busybox rm -f "$DEV_BASE_ACTIVATION_READINESS_FILE" "$DEV_BASE_ACTIVATION_READINESS_SHA_FILE" >/dev/null 2>&1 || true
        return 0
    }

    cached_sha=$(read_state_value "$DEV_BASE_ACTIVATION_READINESS_SHA_FILE")
    if [ "$cached_sha" = "$ready_sha" ] && [ -s "$DEV_BASE_ACTIVATION_READINESS_FILE" ]; then
        return 0
    fi

    helper=/srv/ordax-system/services/base-update/dev_activation_readiness.py
    [ -n "$PHYSICAL_ROOT_SOURCE" ] &&
    [ -n "$OWNER_STATE_CHROOT" ] &&
    [ -n "$OWNER_BASE_ROOT_CHROOT" ] &&
    [ -f "$RUNTIME_ROOT$helper" ] || return 0

    candidate_root=$OWNER_STATE_CHROOT/base-update/dev-candidates
    version_root=$OWNER_BASE_ROOT_CHROOT/versions
    staged_sha_file=$OWNER_STATE_CHROOT/base-update/dev-base-staged-sha
    stage_result_file=$OWNER_STATE_CHROOT/base-update/dev-base-stage-result.json
    directory=${DEV_BASE_ACTIVATION_READINESS_FILE%/*}
    /bin/busybox mkdir -p "$directory" >/dev/null 2>&1 || return 0
    temporary=$(/bin/busybox mktemp "$directory/.dev-base-activation-readiness.XXXXXX") || return 0
    /bin/busybox mkdir -p "${DEV_BASE_ACTIVATION_READINESS_LOG%/*}" >/dev/null 2>&1 || true

    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$helper" \
        --root-source "$PHYSICAL_ROOT_SOURCE" \
        --candidate-root "$candidate_root" \
        --version-root "$version_root" \
        --source-commit "$ready_sha" \
        --staged-sha-file "$staged_sha_file" \
        --stage-result-file "$stage_result_file" \
        --mount-root "$ESP_ACTIVATION_READINESS_MOUNT_ROOT" \
        >"$temporary" 2>>"$DEV_BASE_ACTIVATION_READINESS_LOG"
    then
        if /bin/busybox grep -Fq "\"source_commit\": \"$ready_sha\"" "$temporary" &&
           /bin/busybox grep -Fq '"ready_for_activation_gate": true' "$temporary" &&
           /bin/busybox grep -Fq '"activation_authorized": false' "$temporary" &&
           /bin/busybox grep -Fq '"runtime_activation_wiring_enabled": false' "$temporary" &&
           /bin/busybox grep -Fq '"efi_variable_written": false' "$temporary" &&
           /bin/busybox grep -Fq '"reboot_requested": false' "$temporary"
        then
            /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
            if /bin/busybox mv -f "$temporary" "$DEV_BASE_ACTIVATION_READINESS_FILE"; then
                if write_state_value "$DEV_BASE_ACTIVATION_READINESS_SHA_FILE" "$ready_sha"; then
                    log "development Base activation readiness verified without authorization: $ready_sha"
                    return 0
                fi
            fi
        fi
        log "development Base activation readiness result validation failed for $ready_sha"
    else
        log "development Base activation readiness failed for $ready_sha; current boot remains unchanged"
    fi

    /bin/busybox rm -f "$temporary" "$DEV_BASE_ACTIVATION_READINESS_FILE" "$DEV_BASE_ACTIVATION_READINESS_SHA_FILE" >/dev/null 2>&1 || true
    return 0
}

# Activation-time Surface runtime install: the promoted Base candidate cache
# already holds the verified /5 EROFS, but the initramfs mounts the offline
# copy in state. Install image+pin from the promoted artifact so the next
# boot mounts the runtime that matches the promoted Base. Fail-soft with a
# named log: a runtime install failure never bricks or rolls back promotion;
# the marker is only written on success, so the next agent cycle retries.
install_dev_surface_runtime() {
    artifact_sha=$1
    is_sha "$artifact_sha" || return 0
    [ "$(read_state_value "$DEV_BASE_SURFACE_RUNTIME_FILE")" = "$artifact_sha" ] && return 0
    channel=/srv/ordax-system/services/base-update/dev_channel.py
    [ -n "$OWNER_STATE_CHROOT" ] && [ -f "$RUNTIME_ROOT$channel" ] || {
        log "surface-runtime-install skipped for $artifact_sha: channel or state unavailable; promotion unchanged"
        return 0
    }
    /bin/busybox mkdir -p "${DEV_BASE_SURFACE_RUNTIME_LOG%/*}" >/dev/null 2>&1 || true
    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$channel" \
        --install-surface-runtime-only \
        --source-commit "$artifact_sha" \
        --destination-root "$OWNER_STATE_CHROOT/base-update/dev-candidates" \
        --state-root "$OWNER_STATE_CHROOT" \
        >>"$DEV_BASE_SURFACE_RUNTIME_LOG" 2>&1
    then
        if write_state_value "$DEV_BASE_SURFACE_RUNTIME_FILE" "$artifact_sha"; then
            log "surface-runtime-install done for promoted Base: $artifact_sha"
        else
            log "surface-runtime-install marker failed for $artifact_sha; will retry"
        fi
    else
        log "surface-runtime-install failed for $artifact_sha; promotion unchanged, will retry (see dev-surface-runtime-install.log)"
    fi
    return 0
}

# The Owner image boots ordax-dev.conf, which the A/B helpers above refuse
# ("current entry is missing"): the new kernel became ready and never ran.
# Here it is asked for on the next start only, once per Base, and becomes the
# default after that start reached a healthy desktop. See dev_owner_boot.py.
prepare_dev_base_owner_boot() {
    [ ! -s "$ESP_READONLY_PREFLIGHT_FILE" ] || return 0
    ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")
    ready_request_sha=$(/bin/busybox sed -n '2p' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
    is_sha "$ready_sha" && is_sha "$ready_request_sha" || return 0
    [ "$(read_state_value "$HOST_STATE_ROOT/boot-refresh-required")" = "$ready_request_sha" ] || return 0

    if /bin/busybox grep -q "ordax.base_candidate=$ready_sha" /proc/cmdline 2>/dev/null; then
        action=promote
        is_sha "$(read_state_value /run/ordax-update/healthy-sha)" && [ -s /run/ordax-update/surface-heartbeat.json ] || return 0
    elif /bin/busybox grep -q 'ordax.base_candidate=' /proc/cmdline 2>/dev/null; then
        return 0
    else
        action=stage
        # One trial per Base: if it did not hold, the device stays as it was.
        [ "$(read_state_value "$OWNER_BOOT_ARMED_FILE")" != "$ready_sha" ] || return 0
    fi
    [ -z "$(/bin/busybox find "$OWNER_BOOT_RETRY_FILE" -mmin -30 2>/dev/null)" ] || return 0

    helper=/srv/ordax-system/services/base-update/dev_owner_boot.py
    [ -n "$PHYSICAL_ROOT_SOURCE" ] && [ -n "$OWNER_STATE_CHROOT" ] && [ -f "$RUNTIME_ROOT$helper" ] || return 0
    temporary=$(/bin/busybox mktemp "$HOST_STATE_ROOT/base-update/.owner-boot.XXXXXX") || return 0
    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$helper" "$action" \
        --root-source "$PHYSICAL_ROOT_SOURCE" \
        --candidate-root "$OWNER_STATE_CHROOT/base-update/dev-candidates" \
        --source-commit "$ready_sha" \
        --requested-source-commit "$ready_request_sha" \
        --mount-root "$OWNER_BOOT_MOUNT_ROOT" \
        >"$temporary" 2>>"$OWNER_BOOT_LOG"
    then
        /bin/busybox rm -f "$OWNER_BOOT_RETRY_FILE"
        if [ "$action" = stage ]; then
            write_state_value "$OWNER_BOOT_ARMED_FILE" "$ready_sha" &&
                log "development Base will be tried once on the next start: $ready_sha"
        else
            /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
            receipt=$DEV_BASE_PROMOTED_FILE.tmp.$$
            if /bin/busybox mv -f "$temporary" "$DEV_BASE_PROMOTION_RESULT_FILE" &&
               printf '%s\n%s\n' "$ready_sha" "$ready_request_sha" >"$receipt" &&
               /bin/busybox mv -f "$receipt" "$DEV_BASE_PROMOTED_FILE"; then
                log "development Base started well and is now the default: $ready_sha"
                install_dev_surface_runtime "$ready_sha"
            fi
        fi
    else
        write_state_value "$OWNER_BOOT_RETRY_FILE" "$ready_sha" || true
        log "development Base owner boot $action failed for $ready_sha; the default start is unchanged (see owner-boot.log)"
    fi
    /bin/busybox rm -f "$temporary" >/dev/null 2>&1 || true
    return 0
}

# Every Base leaves its download and its files behind, 800 MB together, and the
# next one needs the same again. What stays: the files of both start slots, of
# the Base that is running and of each one a receipt names, and the downloads
# the receipts name. One at a time, after the work of this round.
prune_dev_bases() {
    [ ! -e "$DEV_BASE_FETCHING_FILE" ] || return 0
    prune_running=$(/bin/busybox awk '$5 == "/" { n = split($4, part, "/"); print part[n]; exit }' "$ROOT_MOUNTINFO" 2>/dev/null || true)
    is_sha "$prune_running" && [ -d "$DEV_VERSIONS_DIR/$prune_running" ] || return 0
    prune_receipts=" $prune_running $(/bin/busybox cat "$HOST_STATE_ROOT"/*-sha "$HOST_STATE_ROOT"/base-update/*-sha "$HOST_STATE_ROOT/boot-refresh-required" 2>/dev/null | /bin/busybox tr '\n' ' ') "
    prune_slots=" $(/bin/busybox cat "$HOST_STATE_ROOT"/base-update/rootfs/slot-* 2>/dev/null | /bin/busybox tr '\n' ' ') "
    for prune_base in "$HOST_STATE_ROOT"/base-update/dev-candidates/* "$DEV_VERSIONS_DIR"/*; do
        prune_sha=${prune_base##*/}
        is_sha "$prune_sha" && [ -d "$prune_base" ] && [ ! -L "$prune_base" ] || continue
        case "$prune_receipts" in *" $prune_sha "*) continue ;; esac
        case "$prune_base:$prune_slots" in "$DEV_VERSIONS_DIR"/*:*" $prune_sha "*) continue ;; esac
        /bin/busybox rm -rf "$prune_base" && log "old development Base removed: $prune_base"
        return 0
    done
    return 0
}

prepare_dev_base_postboot_promotion() {
    staged_sha=$(read_state_value "$DEV_BASE_STAGED_FILE")
    readiness_sha=$(read_state_value "$DEV_BASE_ACTIVATION_READINESS_SHA_FILE")
    if ! is_sha "$staged_sha" || [ "$readiness_sha" != "$staged_sha" ]; then
        return 0
    fi
    [ -s "$DEV_BASE_ACTIVATION_READINESS_FILE" ] || return 0

    /bin/busybox grep -q 'ordax.base_candidate=' /proc/cmdline 2>/dev/null || return 0
    /bin/busybox grep -q 'ordax.base_slot=' /proc/cmdline 2>/dev/null || return 0
    is_sha "$source_sha" || return 0

    ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")
    [ "$ready_sha" = "$staged_sha" ] || return 0
    ready_request_sha=$(/bin/busybox sed -n '2p' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
    ready_lines=$(/bin/busybox awk 'END { print NR }' "$DEV_BASE_READY_FILE" 2>/dev/null || true)
    [ "$ready_lines" = 2 ] || return 0
    is_sha "$ready_request_sha" || return 0
    [ "$(read_state_value "$HOST_STATE_ROOT/boot-refresh-required")" = "$ready_request_sha" ] || return 0
    promoted_sha=$(read_state_value "$DEV_BASE_PROMOTED_FILE")
    promoted_request_sha=$(/bin/busybox sed -n '2p' "$DEV_BASE_PROMOTED_FILE" 2>/dev/null || true)
    if [ "$promoted_sha" = "$staged_sha" ] &&
       [ "$promoted_request_sha" = "$ready_request_sha" ] && [ -s "$DEV_BASE_PROMOTION_RESULT_FILE" ]; then
        install_dev_surface_runtime "$staged_sha"
        return 0
    fi

    helper=/srv/ordax-system/services/base-update/dev_postboot_promote.py
    [ -n "$PHYSICAL_ROOT_SOURCE" ] &&
    [ -n "$OWNER_STATE_CHROOT" ] &&
    [ -f "$RUNTIME_ROOT$helper" ] || return 0

    base_heartbeat=$OWNER_STATE_CHROOT/base-update/base-heartbeat.json
    surface_heartbeat=/run/ordax-update/surface-heartbeat.json
    [ -s "$base_heartbeat" ] &&
    [ -s "$RUNTIME_ROOT$surface_heartbeat" ] &&
    [ -s "$RUNTIME_ROOT/run/ordax-update/base-boot-id" ] &&
    [ -s "$RUNTIME_ROOT/run/ordax-update/healthy-sha" ] || return 0

    directory=${DEV_BASE_PROMOTION_RESULT_FILE%/*}
    /bin/busybox mkdir -p "$directory" >/dev/null 2>&1 || return 0
    temporary=$(/bin/busybox mktemp "$directory/.dev-base-promotion.XXXXXX") || return 0
    /bin/busybox mkdir -p "${DEV_BASE_PROMOTION_LOG%/*}" >/dev/null 2>&1 || true

    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$helper" \
        --root-source "$PHYSICAL_ROOT_SOURCE" \
        --esp-mount-root "$ESP_PROMOTION_MOUNT_ROOT" \
        --state-root "$OWNER_STATE_CHROOT" \
        --cmdline /proc/cmdline \
        --boot-id /run/ordax-update/base-boot-id \
        --base-heartbeat "$base_heartbeat" \
        --surface-heartbeat "$surface_heartbeat" \
        --healthy-sha /run/ordax-update/healthy-sha \
        --source-sha "$source_sha" \
        --expected-release-sha "$staged_sha" \
        --owner-worktree /srv/ordax-repo \
        --requested-source-sha "$ready_request_sha" \
        >"$temporary" 2>>"$DEV_BASE_PROMOTION_LOG"
    then
        if /bin/busybox grep -Fq "\"source_commit\": \"$staged_sha\"" "$temporary" &&
           /bin/busybox grep -Fq "\"requested_source_commit\": \"$ready_request_sha\"" "$temporary" &&
           /bin/busybox grep -Fq '"status": "promoted"' "$temporary" &&
           /bin/busybox grep -Fq '"health_verified": true' "$temporary" &&
           /bin/busybox grep -Fq '"postflight_verified": true' "$temporary" &&
           /bin/busybox grep -Fq '"reboot_requested": false' "$temporary" &&
           /bin/busybox grep -Fq '"efi_variable_written": false' "$temporary"
        then
            /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
            if /bin/busybox mv -f "$temporary" "$DEV_BASE_PROMOTION_RESULT_FILE"; then
                # Publish the artifact/request pair only after postflight.
                # Supervisor, the request owner, clears the matching marker.
                promotion_receipt=$DEV_BASE_PROMOTED_FILE.tmp.$$
                if printf '%s\n%s\n' "$staged_sha" "$ready_request_sha" >"$promotion_receipt" &&
                   /bin/busybox chmod 600 "$promotion_receipt" &&
                   /bin/busybox mv -f "$promotion_receipt" "$DEV_BASE_PROMOTED_FILE"; then
                    log "development Base healthy candidate promoted: $staged_sha"
                    install_dev_surface_runtime "$staged_sha"
                    return 0
                fi
                /bin/busybox rm -f "$promotion_receipt" >/dev/null 2>&1 || true
            fi
        fi
        log "development Base promotion result validation failed for $staged_sha"
    else
        rc=$?
        if [ "$rc" -ne 2 ]; then
            log "development Base postboot promotion not ready for $staged_sha; current boot remains unchanged"
        fi
    fi

    /bin/busybox rm -f "$temporary" >/dev/null 2>&1 || true
    return 0
}

# Post-promotion confirmation is the mirror image of the promotion
# above: it runs only on a later, normal boot of the promoted slot. A
# boot carrying candidate identity is a trial -- promoted, never
# confirmed -- and a boot without slot identity has nothing to confirm.
# The durable active-slot record is the only expectation; once its
# release carries a confirmation receipt, later cycles stay out of the
# ESP entirely. Without this wiring the counted entry promotion commits
# would spend its tries unconfirmed and revert on its own.
prepare_dev_base_postboot_confirmation() {
    if /bin/busybox grep -q 'ordax.base_candidate=' /proc/cmdline 2>/dev/null; then
        return 0
    fi
    /bin/busybox grep -q 'ordax.base_slot=' /proc/cmdline 2>/dev/null || return 0
    [ -n "$OWNER_STATE_CHROOT" ] || return 0

    active_record=$OWNER_STATE_CHROOT/base/active-slot.json
    [ -s "$active_record" ] && [ ! -L "$active_record" ] || return 0
    record_release=$(/bin/busybox sed -n 's/.*"releaseSha":"\([0-9a-f]\{40\}\)".*/\1/p' "$active_record" 2>/dev/null || true)
    is_sha "$record_release" || return 0
    [ "$(read_state_value "$DEV_BASE_CONFIRMED_FILE")" = "$record_release" ] && return 0

    helper=/srv/ordax-system/services/base-update/dev_postboot_confirm.py
    [ -n "$PHYSICAL_ROOT_SOURCE" ] &&
    [ -f "$RUNTIME_ROOT$helper" ] || return 0

    base_heartbeat=$OWNER_STATE_CHROOT/base-update/base-heartbeat.json
    surface_heartbeat=/run/ordax-update/surface-heartbeat.json
    [ -s "$base_heartbeat" ] &&
    [ -s "$RUNTIME_ROOT$surface_heartbeat" ] &&
    [ -s "$RUNTIME_ROOT/run/ordax-update/base-boot-id" ] || return 0

    directory=${DEV_BASE_CONFIRMATION_RESULT_FILE%/*}
    /bin/busybox mkdir -p "$directory" >/dev/null 2>&1 || return 0
    temporary=$(/bin/busybox mktemp "$directory/.dev-base-confirmation.XXXXXX") || return 0
    /bin/busybox mkdir -p "${DEV_BASE_CONFIRMATION_LOG%/*}" >/dev/null 2>&1 || true

    if /bin/busybox chroot "$RUNTIME_ROOT" /usr/bin/python3 "$helper" \
        --root-source "$PHYSICAL_ROOT_SOURCE" \
        --esp-mount-root "$ESP_CONFIRMATION_MOUNT_ROOT" \
        --state-root "$OWNER_STATE_CHROOT" \
        --cmdline /proc/cmdline \
        --boot-id /run/ordax-update/base-boot-id \
        --base-heartbeat "$base_heartbeat" \
        --surface-heartbeat "$surface_heartbeat" \
        >"$temporary" 2>>"$DEV_BASE_CONFIRMATION_LOG"
    then
        if /bin/busybox grep -Fq "\"release_sha\": \"$record_release\"" "$temporary" &&
           /bin/busybox grep -Fq '"health_verified": true' "$temporary" &&
           /bin/busybox grep -Fq '"postflight_verified": true' "$temporary" &&
           /bin/busybox grep -Fq '"reboot_requested": false' "$temporary" &&
           /bin/busybox grep -Fq '"efi_variable_written": false' "$temporary" &&
           { /bin/busybox grep -Fq '"status": "confirmed"' "$temporary" ||
             /bin/busybox grep -Fq '"status": "not-required"' "$temporary"; }
        then
            /bin/busybox chmod 600 "$temporary" >/dev/null 2>&1 || true
            if /bin/busybox mv -f "$temporary" "$DEV_BASE_CONFIRMATION_RESULT_FILE"; then
                if write_state_value "$DEV_BASE_CONFIRMED_FILE" "$record_release"; then
                    log "development Base postboot confirmation recorded: $record_release"
                    return 0
                fi
            fi
        fi
        log "development Base confirmation result validation failed for $record_release"
    else
        rc=$?
        if [ "$rc" -ne 2 ]; then
            log "development Base postboot confirmation not ready for $record_release; counted entry remains armed"
        fi
    fi

    /bin/busybox rm -f "$temporary" >/dev/null 2>&1 || true
    return 0
}

# Optional Aura download remains a child of the EXISTING Base Update agent,
# never a competing updater. Termination is forwarded to the Python worker,
# which terminates its signed release-agent subprocess as well.
stop_aura_worker() {
    [ -n "$AURA_WORKER_PID" ] || return 0
    if kill -0 "$AURA_WORKER_PID" 2>/dev/null; then
        kill "$AURA_WORKER_PID" 2>/dev/null || true
        # Python's SIGTERM handler terminates the signed transfer's process
        # group (with a five-second graceful deadline). Do not wait forever
        # in the boot-critical owner if that handler itself becomes stuck.
        aura_stop_ticks=0
        while kill -0 "$AURA_WORKER_PID" 2>/dev/null &&
              [ "$aura_stop_ticks" -lt 8 ]; do
            # kill -0 succeeds for an exited, unreaped child too. Do not
            # delay ESP work or send SIGKILL to a zombie; reap it below.
            aura_process_state=$(/bin/busybox awk '{print $3}' "/proc/$AURA_WORKER_PID/stat" 2>/dev/null || true)
            case "$aura_process_state" in Z|X) break ;; esac
            /bin/busybox sleep 1
            aura_stop_ticks=$((aura_stop_ticks + 1))
        done
        aura_process_state=$(/bin/busybox awk '{print $3}' "/proc/$AURA_WORKER_PID/stat" 2>/dev/null || true)
        case "$aura_process_state" in
            Z|X) ;;
            *) kill -KILL "$AURA_WORKER_PID" 2>/dev/null || true ;;
        esac
    fi
    wait "$AURA_WORKER_PID" 2>/dev/null || true
    AURA_WORKER_PID=
}

launch_optional_aura_worker() {
    [ "$DISTRIBUTION_PROFILE" = owner-development ] || return 0
    if [ -n "$AURA_WORKER_PID" ]; then
        if kill -0 "$AURA_WORKER_PID" 2>/dev/null; then
            return 0
        fi
        wait "$AURA_WORKER_PID" 2>/dev/null || true
        AURA_WORKER_PID=
    fi
    # The model needs about 1 GB of RAM beside the desktop. On a small computer
    # the 568 MiB download would only wear the stick for an AI that cannot run.
    /bin/busybox awk '/^MemTotal:/ { exit !($2 >= 6000000) }' "${ORDAX_MEMINFO:-/proc/meminfo}" || return 0
    # Fast preflight only. The worker rechecks the durable First Run receipt,
    # Base pending marker, physical trust and exact release-agent hash itself.
    [ -f "$AURA_FIRST_RUN_RECEIPT" ] && [ ! -L "$AURA_FIRST_RUN_RECEIPT" ] || return 0
    /bin/busybox grep -q '"completed"[[:space:]]*:[[:space:]]*true' "$AURA_FIRST_RUN_RECEIPT" || return 0
    [ ! -e "$HOST_STATE_ROOT/boot-refresh-required" ] &&
        [ ! -L "$HOST_STATE_ROOT/boot-refresh-required" ] || return 0
    ORDAX_BASE_DISTRIBUTION_PROFILE=owner-development \
        /bin/busybox chroot "$RUNTIME_ROOT" \
        /usr/bin/python3 /srv/ordax-system/services/base-update/orchestrator.py \
        --acquire-aura-only \
        --repo-root /srv/ordax-repo \
        --state-root "$OWNER_STATE_CHROOT" \
        --physical-root "$PHYSICAL_MOUNT_CHROOT" \
        >/dev/null 2>&1 &
    AURA_WORKER_PID=$!
}

# Base/ESP update always owns priority over optional model acquisition.
# The same durable boot-refresh marker governs this decision both before
# critical staging and after it. Unsafe marker paths also fail closed.
base_update_priority_pending() {
    [ -e "$HOST_STATE_ROOT/boot-refresh-required" ] ||
        [ -L "$HOST_STATE_ROOT/boot-refresh-required" ]
}

reconcile_optional_aura_worker() {
    if [ "$DISTRIBUTION_PROFILE" != owner-development ] ||
       base_update_priority_pending; then
        stop_aura_worker
        return 0
    fi
    launch_optional_aura_worker
}

trap stop_aura_worker EXIT
trap 'stop_aura_worker; exit 143' TERM
trap 'stop_aura_worker; exit 130' INT
trap 'stop_aura_worker; exit 129' HUP

# On two slow cores this owner competes with the first page load (24 s instead
# of 8 s, LOG-A143). Nothing here is urgent: let the desktop appear first.
SURFACE_HEARTBEAT_FILE=${ORDAX_SURFACE_HEARTBEAT_FILE:-/run/ordax-update/surface-heartbeat.json}
desktop_wait=${ORDAX_BASE_DESKTOP_WAIT_SECONDS:-120}
while [ "$desktop_wait" -gt 0 ] && [ ! -s "$SURFACE_HEARTBEAT_FILE" ]; do
    /bin/busybox sleep 2 </dev/null >/dev/null 2>&1
    desktop_wait=$((desktop_wait - 2))
done

# At boot the desktop reads the whole engine from the same stick: Git and TLS
# wait for the first healthy screen, up to 90 s. A broken Surface only delays
# this agent, never stops it.
first_screen_wait=90
while [ "$first_screen_wait" -gt 0 ] && [ -d /run/ordax-surface ] && [ ! -s /run/ordax-update/healthy-sha ]; do
    /bin/busybox sleep 1 </dev/null >/dev/null 2>&1
    first_screen_wait=$((first_screen_wait - 1))
done

while :; do
    if [ ! -x "$RUNTIME_ROOT/usr/bin/python3" ]; then
        write_preflight_status runtime-unavailable
    elif [ ! -f "$RUNTIME_ROOT/srv/ordax-system/services/base-update/orchestrator.py" ]; then
        write_preflight_status owner-source-unavailable
    elif [ ! -d "$RUNTIME_ROOT/srv/ordax-repo" ]; then
        write_preflight_status repo-bind-unavailable
    elif prepare_physical_root; then
        source_sha=""
        case "$DISTRIBUTION_PROFILE" in
            stable-mvp)
                if is_sha "$SOURCE_SHA_HINT"; then
                    source_sha=$SOURCE_SHA_HINT
                fi
                ;;
            owner-development)
                if [ -x /usr/bin/git ]; then
                    source_sha=$(/usr/bin/git -C "$HOST_REPO_ROOT" rev-parse HEAD 2>/dev/null || true)
                fi
                is_sha "$source_sha" || source_sha=""
                ;;
            *)
                source_sha=""
                ;;
        esac

        # If a Base candidate is armed, free the optional download's I/O
        # budget before entering the critical physical/ESP update transaction.
        if base_update_priority_pending; then
            stop_aura_worker
        fi
        ORDAX_BASE_SOURCE_SHA="$source_sha" \
        ORDAX_BASE_DISTRIBUTION_PROFILE="$DISTRIBUTION_PROFILE" \
            /bin/busybox chroot "$RUNTIME_ROOT" \
            /usr/bin/python3 /srv/ordax-system/services/base-update/orchestrator.py \
            --repo-root /srv/ordax-repo \
            --state-root "$OWNER_STATE_CHROOT" \
            --physical-root "$PHYSICAL_MOUNT_CHROOT" \
            >/dev/null 2>&1 || true
        # Never compete with the critical ESP staging and recovery sequence.
        # Optional download starts only after all synchronous owner work.
        discover_esp_read_only
        prepare_efivarfs_preflight_evidence
        if [ "$DISTRIBUTION_PROFILE" = "owner-development" ]; then
            prepare_dev_base_candidate
            prepare_esp_readonly_preflight
            prepare_dev_base_physical_stage
            prepare_dev_base_activation_readiness
            prepare_dev_base_owner_boot
            prepare_dev_base_postboot_promotion
            prepare_dev_base_postboot_confirmation
            prune_dev_bases
        fi
        reconcile_optional_aura_worker
    else
        # Do not retain a worker tied to an unavailable physical root.
        stop_aura_worker
        write_preflight_status "${PREPARE_BLOCKER:-physical-root-unavailable}"
    fi

    # A delayed child can outlive this agent if the Guardian terminates its
    # parent during shutdown. Never inherit rootfs-backed launcher log FDs.
    /bin/busybox sleep "$INTERVAL" </dev/null >/dev/null 2>&1
done

#!/bin/sh
set -eu

PATH=/sbin:/bin:/usr/sbin:/usr/bin
export PATH

ESP_MOUNT=/ordax-esp
DATA_MOUNT=/ordax-data
STATE_MOUNT=/state
CAPSULE_MOUNT=/bootstrap-capsule
BASE_MOUNT=/base-lower
RELEASE_MOUNT=/release-lower
NEWROOT=/newroot

CAPSULE_IMAGE="$ESP_MOUNT/ordax/bootstrap/bootstrap.erofs"
TRUST_ANCHOR="$ESP_MOUNT/ordax/bootstrap/trust/release-ed25519.json"
STATE_IMAGE="$DATA_MOUNT/.ordax/state/persistent-state.img"
STABLE_BASE_IMAGE="$DATA_MOUNT/.ordax/base/stable-base.erofs"
PORTABLE_ROOT="$DATA_MOUNT/.ordax"

SURFACE_RUNTIME_LOWER=/run/ordax/lower/surface-runtime
SURFACE_RUNTIME_UPPER=/run/ordax/runtime/native-surface/upper
SURFACE_RUNTIME_WORK=/run/ordax/runtime/native-surface/work
SURFACE_RUNTIME_ROOT=/run/ordax/runtime/native-surface/rootfs
AI_RUNTIME_ROOT=/run/ordax/runtime/local-ai
RUNTIME_STATE_HELPER=/run/ordax/bootstrap-tools/ordax-portable-state
RUNTIME_BOOT_STATUS_HELPER=/run/ordax/bootstrap-tools/ordax-boot-status

# PID 1 recovery must survive the recovery shell itself exiting (for example,
# when /dev/console is unavailable or the shell cannot acquire its tty). Never
# let a child-shell failure return from this loop and kill the kernel's init.
recovery_shell_loop() {
    recovery_reason=$1
    trap - EXIT
    while :; do
        if [ -c /dev/console ]; then
            if /bin/busybox sh -i </dev/console >/dev/console 2>&1; then
                recovery_status=0
            else
                recovery_status=$?
            fi
        else
            if /bin/busybox sh -i; then
                recovery_status=0
            else
                recovery_status=$?
            fi
        fi
        echo "ordax-portable-init: recovery shell exited status=$recovery_status; PID1 remains alive ($recovery_reason)" > /dev/console 2>&1 || true
        /bin/busybox sleep 1 || :
    done
}

rescue() {
    recovery_reason=$*
    echo "ordax-portable-init: abrindo shell local de recuperacao somente leitura stage=${BOOT_STAGE:-unknown}: $recovery_reason" > /dev/console 2>&1 || true
    echo "Sem rede ou alteracao automatica neste caminho de recuperacao." > /dev/console 2>&1 || true
    recovery_shell_loop "$recovery_reason"
}

# Any unexpected completion is fatal to normal boot, including status zero:
# PID 1 must transition to a persistent recovery loop rather than exit.
pid1_exit_guard() {
    status=$?
    trap - EXIT
    echo "ordax-portable-init: unexpected PID1 exit status=$status stage=${BOOT_STAGE:-unknown}; entering recovery shell" > /dev/console 2>&1 || true
    recovery_shell_loop "unexpected PID1 exit status=$status stage=${BOOT_STAGE:-unknown}"
}
trap pid1_exit_guard EXIT
BOOT_STAGE=initramfs-mountpoint-setup

is_sha() {
    value=${1:-}
    [ "${#value}" -eq 40 ] || return 1
    case "$value" in
        ''|*[!0-9a-f]*) return 1 ;;
    esac
}

is_sha256() {
    value=${1:-}
    [ "${#value}" -eq 64 ] || return 1
    case "$value" in
        ''|*[!0-9a-f]*) return 1 ;;
    esac
}

mkdir -p \
    /proc /sys /dev /run \
    "$ESP_MOUNT" "$DATA_MOUNT" "$STATE_MOUNT" "$CAPSULE_MOUNT" \
    "$BASE_MOUNT" "$RELEASE_MOUNT" "$NEWROOT" ||
    rescue "cannot create initramfs mountpoint directories"
mount -t proc proc /proc || rescue "cannot mount /proc"
mount -t sysfs sysfs /sys || rescue "cannot mount /sys"
mount -t devtmpfs devtmpfs /dev || rescue "cannot mount /dev"
mount -t tmpfs -o mode=0755 tmpfs /run || rescue "cannot mount /run"
# The tmpfs hides the archive's run/resolv.conf backing file, leaving
# etc/resolv.conf -> ../run/resolv.conf dangling until DHCP writes it.
# Recreate it empty; /run is moved into the Stable root at handoff.
# printf, never `: > file`: a redirection error on the special builtin
# `:` exits the shell before rescue can run.
printf '' >/run/resolv.conf || rescue "cannot create resolver backing file"
/bin/busybox chmod 0644 /run/resolv.conf ||
    rescue "cannot set resolver backing file mode"

mkdir -p /run/ordax/bootstrap-tools ||
    rescue "cannot create runtime bootstrap-tools directory"
/bin/busybox cp /sbin/ordax-portable-state "$RUNTIME_STATE_HELPER" ||
    rescue "cannot retain portable activation helper"
/bin/busybox chmod 0555 "$RUNTIME_STATE_HELPER" ||
    rescue "cannot protect portable activation helper"
/bin/busybox cp /sbin/ordax-boot-status "$RUNTIME_BOOT_STATUS_HELPER" ||
    rescue "cannot retain canonical boot-status helper across switch_root"
/bin/busybox chmod 0555 "$RUNTIME_BOOT_STATUS_HELPER" ||
    rescue "cannot protect canonical boot-status helper"
# Discover both portable volumes together. Filesystem LABEL alone is not a
# unique device identity: cloned media must never silently mix ESP and DATA.
# sys_block/dev_root are explicit so the same code can be tested with fixtures.
resolve_portable_devices() {
    sys_block=$1
    dev_root=$2
    # POSIX shell positional parameters provide 12 bounded attempts without
    # arithmetic expansion in the fixed BusyBox PID1.
    set -- 1 2 3 4 5 6 7 8 9 10 11 12
    while [ "$#" -gt 0 ]; do
        esp_count=0
        data_count=0
        esp_disk=
        data_disk=
        esp_found=
        data_found=
        for disk in "$sys_block"/*; do
            [ -d "$disk" ] || continue
            for partition in "$disk"/*; do
                [ -f "$partition/partition" ] || continue
                device="$dev_root/${partition##*/}"
                [ -e "$device" ] || continue
                metadata="$(blkid "$device" 2>/dev/null || true)"
                case " $metadata " in
                    *' LABEL="ORDAX-ESP"'*)
                        [ "$esp_count" -eq 0 ] || return 2
                        esp_count=1
                        esp_disk=$disk
                        esp_found=$device
                        ;;
                esac
                case " $metadata " in
                    *' LABEL="ORDAX-DATA"'*)
                        [ "$data_count" -eq 0 ] || return 2
                        data_count=1
                        data_disk=$disk
                        data_found=$device
                        ;;
                esac
            done
        done
        # Duplicates or labels on different disks are not a safe boot target.
        [ "$esp_count" -le 1 ] && [ "$data_count" -le 1 ] || return 2
        if [ "$esp_count" -eq 1 ] && [ "$data_count" -eq 1 ]; then
            [ "$esp_disk" = "$data_disk" ] || return 2
            ESP_DEVICE=$esp_found
            DATA_DEVICE=$data_found
            return 0
        fi
        shift
        [ "$#" -gt 0 ] || break
        sleep 1
    done
    return 1
}

BOOT_STAGE=portable-device-discovery
resolve_portable_devices /sys/block /dev ||
    rescue "missing, duplicated, or mismatched ORDAX-ESP/ORDAX-DATA volumes"
BOOT_STAGE=esp-read-only-mount
mount -t vfat -o ro,nodev,nosuid "$ESP_DEVICE" "$ESP_MOUNT" ||
    rescue "cannot mount ORDAX-ESP read-only"

BOOT_STAGE=bootstrap-capsule-verification
/sbin/ordax-portable-capsule-verify verify ||
    rescue "bootstrap capsule does not match the fixed initramfs pin"
/sbin/ordax-portable-mount mount-capsule "$CAPSULE_IMAGE" "$CAPSULE_MOUNT" ||
    rescue "cannot mount verified bootstrap capsule"

RECOVERY_MODE=0
case " $(cat /proc/cmdline 2>/dev/null || true) " in
    *" ordax.mode=recovery "*) RECOVERY_MODE=1 ;;
esac

case "$RECOVERY_MODE" in
    1)
        mount -t exfat -o ro,nodev,nosuid "$DATA_DEVICE" "$DATA_MOUNT" ||
            rescue "nao foi possivel montar ORDAX-DATA somente leitura para recuperacao"
        rescue "modo de recuperacao portable-v2 solicitado"
        ;;
esac

BOOT_STAGE=ordax-data-mount
mount -t exfat -o rw,nodev,nosuid "$DATA_DEVICE" "$DATA_MOUNT" ||
    rescue "cannot mount ORDAX-DATA"

/sbin/ordax-portable-base-verify verify ||
    rescue "Stable Base does not match the fixed initramfs pin"

BOOT_STAGE=persistent-state-mount
STATE_LOOP_RECORD="$(/sbin/ordax-portable-mount mount-state "$STATE_IMAGE" "$STATE_MOUNT")" ||
    rescue "cannot mount persistent ext4 state"
case "$STATE_LOOP_RECORD" in
    ORDAX_PORTABLE_STATE_LOOP=/dev/loop[0-9]*)
        STATE_LOOP=${STATE_LOOP_RECORD#ORDAX_PORTABLE_STATE_LOOP=}
        ;;
    *) rescue "portable state mount did not return an exact loop device" ;;
esac
/sbin/ordax-boot-status "$STATE_LOOP_RECORD" || true
if ! /sbin/ordax-grow-ext4 --grow-state-image "$STATE_IMAGE" "$DATA_MOUNT" "$STATE_LOOP" "$STATE_MOUNT"; then
    mount -o remount,ro "$STATE_MOUNT" ||
        rescue "cannot remount persistent state read-only after growth failure"
    rescue "persistent-state image growth failed; state is now read-only"
fi

AGENT="$CAPSULE_MOUNT/bootstrap/release-acquisition/ordax-release-agent"
cat "$AGENT" >/dev/null 2>&1 ||
    rescue "release agent is missing from verified capsule"
cat "$TRUST_ANCHOR" >/dev/null 2>&1 ||
    rescue "bootstrap-owned release trust anchor is missing"

SELECTED_SLOT=
SELECTED_COMMIT=
SELECTED_MANIFEST_SCHEMA=
SELECTED_SURFACE_RUNTIME_SHA256=
SELECTED_AI_RUNTIME_SHA256=
AI_RUNTIME_READY=0

verify_selected_release() {
    slot=$1
    commit=$2
    is_sha "$commit" || return 1

    if "$AGENT" verify-portable-v4-exact \
        --trust "$TRUST_ANCHOR" \
        --root "$PORTABLE_ROOT" \
        --expected-commit "$commit" \
        >"/run/portable-release-verify.json" 2>/dev/null; then
        runtime_ref="$PORTABLE_ROOT/releases/$commit/surface-runtime.sha256"
        runtime_sha="$(cat "$runtime_ref" 2>/dev/null || true)"
        is_sha256 "$runtime_sha" || return 1
        runtime_image="$PORTABLE_ROOT/runtimes/sha256/$runtime_sha/native-surface-runtime.erofs"
        [ -f "$runtime_image" ] || return 1

        ai_ref="$PORTABLE_ROOT/releases/$commit/local-ai-runtime.sha256"
        ai_sha="$(cat "$ai_ref" 2>/dev/null || true)"
        is_sha256 "$ai_sha" || return 1
        ai_image="$PORTABLE_ROOT/ai-runtimes/sha256/$ai_sha/local-ai-runtime.erofs"
        [ -f "$ai_image" ] || return 1

        SELECTED_SLOT=$slot
        SELECTED_COMMIT=$commit
        SELECTED_MANIFEST_SCHEMA=4
        SELECTED_SURFACE_RUNTIME_SHA256=$runtime_sha
        SELECTED_AI_RUNTIME_SHA256=$ai_sha
        return 0
    fi

    if "$AGENT" verify-portable-v3-exact \
        --trust "$TRUST_ANCHOR" \
        --root "$PORTABLE_ROOT" \
        --expected-commit "$commit" \
        >"/run/portable-release-verify.json" 2>/dev/null; then
        runtime_ref="$PORTABLE_ROOT/releases/$commit/surface-runtime.sha256"
        runtime_sha="$(cat "$runtime_ref" 2>/dev/null || true)"
        is_sha256 "$runtime_sha" || return 1
        runtime_image="$PORTABLE_ROOT/runtimes/sha256/$runtime_sha/native-surface-runtime.erofs"
        [ -f "$runtime_image" ] || return 1

        SELECTED_SLOT=$slot
        SELECTED_COMMIT=$commit
        SELECTED_MANIFEST_SCHEMA=3
        SELECTED_SURFACE_RUNTIME_SHA256=$runtime_sha
        SELECTED_AI_RUNTIME_SHA256=
        return 0
    fi

    if "$AGENT" verify-portable-exact \
        --trust "$TRUST_ANCHOR" \
        --root "$PORTABLE_ROOT" \
        --expected-commit "$commit" \
        >"/run/portable-release-verify.json" 2>/dev/null; then
        SELECTED_SLOT=$slot
        SELECTED_COMMIT=$commit
        SELECTED_MANIFEST_SCHEMA=2
        SELECTED_SURFACE_RUNTIME_SHA256=
        SELECTED_AI_RUNTIME_SHA256=
        return 0
    fi

    return 1
}

select_verified_release() {
    selection="$(/sbin/ordax-portable-state select-boot "$STATE_MOUNT" "$PORTABLE_ROOT" 2>/dev/null || true)"
    set -- $selection
    slot=${1:-}
    commit=${2:-}
    extra=${3:-}
    [ -z "$extra" ] || return 1
    case "$slot" in
        current|known-good|candidate) ;;
        *) return 1 ;;
    esac
    is_sha "$commit" || return 1

    if verify_selected_release "$slot" "$commit"; then
        return 0
    fi

    if [ "$slot" = "candidate" ]; then
        /sbin/ordax-portable-state rollback \
            "$STATE_MOUNT" "$PORTABLE_ROOT" "$commit" >/dev/null 2>&1 ||
            return 1

        selection="$(/sbin/ordax-portable-state select-boot "$STATE_MOUNT" "$PORTABLE_ROOT" 2>/dev/null || true)"
        set -- $selection
        slot=${1:-}
        commit=${2:-}
        extra=${3:-}
        [ -z "$extra" ] || return 1
        case "$slot" in
            current|known-good) ;;
            *) return 1 ;;
        esac
        is_sha "$commit" || return 1
        if verify_selected_release "$slot" "$commit"; then
            return 0
        fi
    fi

    # State selection alone does not attest the release bytes. An invalid
    # current must not prevent the separate known-good slot from being
    # resolved and verified offline. No slot is retargeted by this fallback.
    [ "$slot" = "current" ] || return 1
    fallback_commit="$(/sbin/ordax-portable-state resolve \
        "$STATE_MOUNT" "$PORTABLE_ROOT" known-good 2>/dev/null)" || return 1
    is_sha "$fallback_commit" || return 1
    [ "$fallback_commit" != "$commit" ] || return 1
    verify_selected_release known-good "$fallback_commit"
}
BOOT_STAGE=release-selection-and-verification
select_verified_release ||
    rescue "no candidate/current/known-good release is safely selectable and exactly verified"

# select-boot may durably arm the one-shot attempt or persist fallback cleanup
# inside the ext4 state image, which itself is a file on ORDAX-DATA. Flush the
# outer filesystem before advertising the selection as QEMU-proof durable.
sync || rescue "cannot durably flush portable activation state"
/sbin/ordax-boot-status "ORDAX_PORTABLE_ACTIVATION_STATE_DURABLE=YES" || true

if [ "$SELECTED_MANIFEST_SCHEMA" = "3" ] || [ "$SELECTED_MANIFEST_SCHEMA" = "4" ]; then
    SURFACE_RUNTIME_IMAGE="$PORTABLE_ROOT/runtimes/sha256/$SELECTED_SURFACE_RUNTIME_SHA256/native-surface-runtime.erofs"
    mkdir -p \
        "$SURFACE_RUNTIME_LOWER" \
        "$SURFACE_RUNTIME_UPPER" \
        "$SURFACE_RUNTIME_WORK" \
        "$SURFACE_RUNTIME_ROOT" ||
        rescue "cannot create Surface runtime mountpoint directories"
    /sbin/ordax-portable-mount mount-surface-runtime \
        "$SURFACE_RUNTIME_IMAGE" \
        "$SURFACE_RUNTIME_LOWER" \
        "$SURFACE_RUNTIME_UPPER" \
        "$SURFACE_RUNTIME_WORK" \
        "$SURFACE_RUNTIME_ROOT" ||
        rescue "cannot compose exactly verified Surface runtime"
fi

if [ "$SELECTED_MANIFEST_SCHEMA" = "4" ]; then
    AI_RUNTIME_IMAGE="$PORTABLE_ROOT/ai-runtimes/sha256/$SELECTED_AI_RUNTIME_SHA256/local-ai-runtime.erofs"
    mkdir -p "$AI_RUNTIME_ROOT" ||
        rescue "cannot create local AI runtime mountpoint"
    if /sbin/ordax-portable-mount mount-ai-runtime \
        "$AI_RUNTIME_IMAGE" \
        "$AI_RUNTIME_ROOT"; then
        AI_RUNTIME_READY=1
    else
        AI_RUNTIME_READY=0
        echo "ordax-portable-init: verified local AI payload could not be mounted; continuing with Intelligence degraded" >&2
    fi
fi

BOOT_STAGE=stable-base-composition
mkdir -p "$BASE_MOUNT" "$NEWROOT" "$RELEASE_MOUNT" ||
    rescue "cannot create Stable Base composition mountpoints"
/sbin/ordax-portable-mount mount-base \
    "$STABLE_BASE_IMAGE" "$STATE_MOUNT" "$BASE_MOUNT" "$NEWROOT" ||
    rescue "cannot compose verified Stable Base runtime"

mkdir -p "$NEWROOT/system" ||
    rescue "cannot create product system mountpoint"
/sbin/ordax-portable-mount mount-system \
    "$PORTABLE_ROOT/releases/$SELECTED_COMMIT/system.erofs" \
    "$RELEASE_MOUNT" \
    "$NEWROOT/system" ||
    rescue "cannot mount exactly verified product system release"

mkdir -p \
    "$NEWROOT/proc" \
    "$NEWROOT/sys" \
    "$NEWROOT/dev" \
    "$NEWROOT/run" \
    "$NEWROOT/state" \
    "$NEWROOT/ordax-data" \
    "$NEWROOT/ordax-esp" \
    "$NEWROOT/ordax/bootstrap" ||
    rescue "cannot create Stable Base handoff mountpoints"

BOOT_STAGE=mount-handoff
mount --move /run "$NEWROOT/run" ||
    rescue "cannot move /run into Stable Base"

mkdir -p \
    "$NEWROOT/run/ordax/lower/base" \
    "$NEWROOT/run/ordax/lower/release" \
    "$NEWROOT/run/ordax/lower/capsule" ||
    rescue "cannot create Stable Base lower mountpoints"

mount --move "$BASE_MOUNT" "$NEWROOT/run/ordax/lower/base" ||
    rescue "cannot retain Stable Base lower mount"
mount --move "$RELEASE_MOUNT" "$NEWROOT/run/ordax/lower/release" ||
    rescue "cannot retain product release lower mount"
mount --move "$CAPSULE_MOUNT" "$NEWROOT/run/ordax/lower/capsule" ||
    rescue "cannot retain bootstrap capsule lower mount"

mount -o bind,ro "$NEWROOT/run/ordax/lower/capsule/bootstrap" "$NEWROOT/ordax/bootstrap" ||
    rescue "cannot expose verified bootstrap support tree"
mount -o remount,bind,ro,nodev,nosuid "$NEWROOT/ordax/bootstrap" ||
    rescue "cannot enforce read-only bootstrap support tree"

mount --move "$STATE_MOUNT" "$NEWROOT/state" ||
    rescue "cannot move persistent state into Stable Base"
mount --move "$DATA_MOUNT" "$NEWROOT/ordax-data" ||
    rescue "cannot move ORDAX-DATA into Stable Base"
mount --move "$ESP_MOUNT" "$NEWROOT/ordax-esp" ||
    rescue "cannot move ORDAX-ESP into Stable Base"
mount --move /proc "$NEWROOT/proc" || rescue "cannot move /proc"
mount --move /sys "$NEWROOT/sys" || rescue "cannot move /sys"

export ORDAX_DISTRIBUTION_PROFILE=stable-mvp
export ORDAX_PRODUCT_MODE=usb
export ORDAX_STABLE_LAYOUT=portable-v2
export ORDAX_SOURCE_SHA="$SELECTED_COMMIT"
export ORDAX_BOOT_SLOT="$SELECTED_SLOT"
export ORDAX_RELEASE_MANIFEST_SCHEMA="$SELECTED_MANIFEST_SCHEMA"
export ORDAX_PORTABLE_STATE_HELPER="$RUNTIME_STATE_HELPER"
export ORDAX_PORTABLE_STATE_ROOT=/state
export ORDAX_PORTABLE_ROOT=/ordax-data/.ordax

if [ "$SELECTED_MANIFEST_SCHEMA" = "3" ] || [ "$SELECTED_MANIFEST_SCHEMA" = "4" ]; then
    export ORDAX_SURFACE_RUNTIME_MODE=verified-erofs-overlay
    export ORDAX_SURFACE_RUNTIME_ROOT=/run/ordax/runtime/native-surface/rootfs
    export ORDAX_SURFACE_RUNTIME_SHA256="$SELECTED_SURFACE_RUNTIME_SHA256"
fi

if [ "$SELECTED_MANIFEST_SCHEMA" = "4" ] && [ "$AI_RUNTIME_READY" -eq 1 ]; then
    export ORDAX_LOCAL_AI_RUNTIME_MODE=verified-erofs-read-only
    export ORDAX_LOCAL_AI_RUNTIME_ROOT=/run/ordax/runtime/local-ai
    export ORDAX_LOCAL_AI_RUNTIME_SHA256="$SELECTED_AI_RUNTIME_SHA256"
fi

/sbin/ordax-boot-status "ORDAX_PORTABLE_V2_HANDOFF=VERIFIED" || true
/sbin/ordax-boot-status "ORDAX_PORTABLE_V2_SLOT=$SELECTED_SLOT" || true
/sbin/ordax-boot-status "ORDAX_PORTABLE_V2_SOURCE_SHA=$SELECTED_COMMIT" || true
/sbin/ordax-boot-status "ORDAX_PORTABLE_RELEASE_MANIFEST_SCHEMA=$SELECTED_MANIFEST_SCHEMA" || true
if [ "$SELECTED_MANIFEST_SCHEMA" = "3" ] || [ "$SELECTED_MANIFEST_SCHEMA" = "4" ]; then
    /sbin/ordax-boot-status "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED" || true
    /sbin/ordax-boot-status "ORDAX_SURFACE_RUNTIME_SHA256=$SELECTED_SURFACE_RUNTIME_SHA256" || true
fi
if [ "$SELECTED_MANIFEST_SCHEMA" = "4" ]; then
    if [ "$AI_RUNTIME_READY" -eq 1 ]; then
        /sbin/ordax-boot-status "ORDAX_LOCAL_AI_RUNTIME_HANDOFF=VERIFIED" || true
        /sbin/ordax-boot-status "ORDAX_LOCAL_AI_RUNTIME_SHA256=$SELECTED_AI_RUNTIME_SHA256" || true
    else
        /sbin/ordax-boot-status "ORDAX_LOCAL_AI_RUNTIME_HANDOFF=DEGRADED" || true
    fi
fi

# Keep the initramfs devtmpfs mounted at /dev until Portable PID1 has
# emitted every handoff marker. Move that same devtmpfs into
# Stable Base only after marker publication, so both PID1s can write the
# physical and serial console devices under the same devtmpfs.
mount --move /dev "$NEWROOT/dev" || rescue "cannot move /dev"

BOOT_STAGE=switch-root
# BusyBox switch_root requires PID 1; a child invocation is rejected. If the
# exec itself fails, the EXIT guard reports stage=switch-root and recovers.
exec /bin/busybox switch_root "$NEWROOT" /sbin/ordax-stable-init

#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  -h|--help)
    echo 'usage: prove-rootfs-selector.sh'
    echo 'No arguments or environment required; must run as root inside a disposable CI runner.'
    exit 0
    ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEV_INIT="$ROOT/bootstrap/dev-base/ordax-dev-init"
SOURCE_SHA="1111111111111111111111111111111111111111"

if [[ "${EUID}" -ne 0 ]]; then
  echo "rootfs-selector-proof: must run as root inside a disposable CI runner" >&2
  exit 2
fi

for command in busybox chroot mount timeout unshare; do
  command -v "$command" >/dev/null 2>&1 || {
    echo "rootfs-selector-proof: missing command: $command" >&2
    exit 2
  }
done

BUSYBOX="$(command -v busybox)"
TMP="$(mktemp -d)"
cleanup() {
  rm -rf "$TMP"
}
trap cleanup EXIT

write_file() {
  local path=$1
  local mode=$2
  shift 2
  mkdir -p "$(dirname "$path")"
  printf '%s\n' "$@" >"$path"
  chmod "$mode" "$path"
}

install_busybox_root() {
  local root=$1
  mkdir -p \
    "$root/bin" \
    "$root/sbin" \
    "$root/usr/bin" \
    "$root/usr/local/bin" \
    "$root/state/ordax" \
    "$root/state/network" \
    "$root/workspace/ordax/system" \
    "$root/home" \
    "$root/proc" \
    "$root/sys" \
    "$root/dev" \
    "$root/run" \
    "$root/tmp" \
    "$root/root" \
    "$root/versions"
  cp "$BUSYBOX" "$root/bin/busybox"
  cp "$BUSYBOX" "$root/bin/sh"
  for applet in cat chmod dirname mkdir mv sleep; do
    cp "$BUSYBOX" "$root/bin/$applet"
  done
  chmod 0755 "$root/bin/"*
}

install_seed_root() {
  local seed=$1
  local cmdline=$2
  install_busybox_root "$seed"
  cp "$DEV_INIT" "$seed/sbin/ordax-dev-init"
  chmod 0755 "$seed/sbin/ordax-dev-init"
  # switch_root requires a regular /init in the old root (initramfs
  # sanity check). It is never executed by this proof; the init under
  # test is /sbin/ordax-dev-init.
  cp "$ROOT/bootstrap/initramfs/root/init" "$seed/init"
  chmod 0755 "$seed/init"
  printf '%s\n' "$cmdline" >"$seed/run/cmdline"
  mkdir -p "$seed/workspace/ordax/.git"
  write_file "$seed/workspace/ordax/system/entrypoint" 0755 \
    '#!/bin/sh' \
    "printf '%s\\n' seed-entrypoint"
  printf '%s\n' shared-state >"$seed/state/ordax/shared-state-proof"
}

install_candidate_root() {
  local root=$1
  local marker=$2
  install_busybox_root "$root"
  printf '%s\n' "$marker" >"$root/.ordax-rootfs-commit"
  cp "$DEV_INIT" "$root/sbin/ordax-dev-init"
  chmod 0755 "$root/sbin/ordax-dev-init"

  write_file "$root/usr/bin/git" 0755 \
    '#!/bin/sh' \
    'case "$*" in' \
    "  *\"rev-parse HEAD\"*) printf '%s\\n' '$SOURCE_SHA' ;;" \
    '  *"status --porcelain"*) exit 0 ;;' \
    '  *) exit 0 ;;' \
    'esac'

  write_file "$root/usr/local/bin/ordax-network" 0755 \
    '#!/bin/sh' \
    'exit 0'
  write_file "$root/usr/local/bin/ordax-pull" 0755 \
    '#!/bin/sh' \
    'exit 1'
  write_file "$root/usr/local/bin/ordax-rollback" 0755 \
    '#!/bin/sh' \
    'exit 1'

  # A verified candidate must call the local runtime directly. No network or
  # Git pull is necessary for the initial Surface handoff.
  write_file "$root/usr/local/bin/ordax-run" 0755 \
    '#!/bin/sh' \
    "printf '%s\\n' ORDAX_GRAPHICAL_AUTOSTART_PROVED" \
    'exit 0'
}

run_isolated_init() {
  local seed=$1
  local sha=$2
  timeout 15s unshare --mount --pid --fork bash -euo pipefail -c '
    seed=$1
    sha=$2
    stage="$seed.stage"
    mkdir -p "$stage"
    mount --make-rprivate /
    # switch_root requires the old root to be ramfs/tmpfs and the new
    # root to be on a different filesystem. Stage the host-built tree,
    # mount a tmpfs over the seed, copy the tree into it, and bind the
    # durable subtrees back from the host so their contents survive the
    # namespace (and switch_root delete_contents, which skips other
    # filesystems) and stay readable from the host afterwards.
    mount --bind "$seed" "$stage"
    mount -t tmpfs tmpfs "$seed"
    cp -a "$stage/." "$seed/"
    mount --bind "$stage/state" "$seed/state"
    mount --bind "$stage/workspace" "$seed/workspace"
    mount --bind "$stage/versions/$sha" "$seed/versions/$sha"
    # No self-bind of $seed onto itself here: $seed is already a mount
    # point (the tmpfs above), and a non-recursive bind would cover it
    # with a fresh mount whose children do not include the durable
    # sub-mounts above, hiding them from the chroot and making the
    # candidate look like it is on the same filesystem as /.
    exec chroot "$seed" /bin/busybox env -i \
      PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
      HOME=/root \
      ORDAX_WORKTREE=/workspace/ordax \
      ORDAX_WORKSPACE_DIR=/workspace \
      ORDAX_STATE_DIR=/state/ordax \
      ORDAX_NETWORK_STATE_DIR=/state/network \
      ORDAX_BIN_DIR=/usr/local/bin \
      ORDAX_DEV_VERSION_ROOT=/versions \
      ORDAX_CMDLINE_FILE=/run/cmdline \
      ORDAX_MAINTENANCE_ONCE=1 \
      /sbin/ordax-dev-init </dev/null
  ' proof "$seed" "$sha"
}

SUCCESS_SEED="$TMP/success-seed"
install_seed_root \
  "$SUCCESS_SEED" \
  "quiet ordax.mode=normal ordax.base_slot=b ordax.base_candidate=$SOURCE_SHA"
install_candidate_root "$SUCCESS_SEED/versions/$SOURCE_SHA" "$SOURCE_SHA"

success_output="$(run_isolated_init "$SUCCESS_SEED" "$SOURCE_SHA" 2>&1)"
printf '%s\n' "$success_output"
grep -Fq "Base candidata $SOURCE_SHA preparada no slot b; iniciando ensaio unico." <<<"$success_output"
grep -Fxq "Checkout local verificado: $SOURCE_SHA" <<<"$success_output"
grep -Fxq 'OrdaX: iniciando a Surface local sem internet...' <<<"$success_output"
grep -Fxq 'ORDAX_GRAPHICAL_AUTOSTART_PROVED' <<<"$success_output"
test "$(cat "$SUCCESS_SEED/state/ordax/base-update/rootfs/slot-b")" = "$SOURCE_SHA"
test -f "$SUCCESS_SEED/state/ordax/boot-last.tsv"
grep -Fq "fast-graphical" "$SUCCESS_SEED/state/ordax/boot-last.tsv"

FAIL_SEED="$TMP/failure-seed"
install_seed_root \
  "$FAIL_SEED" \
  "quiet ordax.mode=normal ordax.base_slot=b ordax.base_candidate=$SOURCE_SHA"
install_candidate_root "$FAIL_SEED/versions/$SOURCE_SHA" "2222222222222222222222222222222222222222"

set +e
failure_output="$(run_isolated_init "$FAIL_SEED" "$SOURCE_SHA" 2>&1)"
failure_rc=$?
set -e
printf '%s\n' "$failure_output"

if [[ "$failure_rc" -eq 0 ]]; then
  echo "rootfs-selector-proof: invalid candidate unexpectedly booted" >&2
  exit 1
fi
if [[ "$failure_rc" -eq 124 ]]; then
  echo "rootfs-selector-proof: invalid candidate did not terminate inside bounded namespace" >&2
  exit 1
fi
grep -Fq 'Falha ao ativar Base candidata: rootfs exato nao esta materializado' <<<"$failure_output"
if grep -Fq 'OrdaX Dev pronto.' <<<"$failure_output"; then
  echo "rootfs-selector-proof: invalid candidate reached Dev console" >&2
  exit 1
fi
test ! -e "$FAIL_SEED/state/ordax/base-update/rootfs/slot-b"

echo "ROOTFS_SELECTOR_DISPOSABLE_PROOF=PASS"
echo "ROOTFS_SELECTOR_INVALID_CANDIDATE_REJECTED=PASS"

#!/usr/bin/env bash
set -euo pipefail
export LC_ALL=C

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
HELPER="${1:-$ROOT/out/initramfs-work/ordax-grow-ext4}"
PROOF="${2:-$ROOT/out/initramfs-proof/state-image-growth-runtime-proof.json}"
DATA_MOUNT="/ordax-data"
STATE_MOUNT="/state"
STATE_IMAGE="/ordax-data/.ordax/state/persistent-state.img"
RESERVE_BYTES=$((512 * 1024 * 1024))
MIN_CHUNK_BYTES=$((64 * 1024 * 1024))
MAX_CHUNK_BYTES=$((256 * 1024 * 1024))
WORK="$(mktemp -d "$ROOT/out/state-image-growth-proof.XXXXXX")"
DATA_IMAGE="$WORK/data.exfat"
ORACLE_IMAGE="$WORK/oracle.img"
WRONG_IMAGE="$WORK/wrong.img"
ORACLE_MOUNT="$WORK/oracle-mount"
DATA_LOOP=""
STATE_LOOP=""
ORACLE_LOOP=""
WRONG_LOOP=""
INSTALLED_HELPER=0

if [[ ! -f "$HELPER" || -L "$HELPER" || ! -x "$HELPER" ]]; then
  echo "state-image-growth-proof: helper is missing, unsafe, or not executable: $HELPER" >&2
  exit 1
fi
HELPER_SHA256="$(sha256sum "$HELPER" | awk '{print $1}')"
for command in sudo losetup mkfs.exfat mkfs.ext4 dumpe2fs resize2fs mount umount mountpoint df sha256sum readelf awk grep sed python3 truncate stat tee sync cmp; do
  command -v "$command" >/dev/null 2>&1 || {
    echo "state-image-growth-proof: required command missing: $command" >&2
    exit 1
  }
done
if readelf -l "$HELPER" | grep -q 'Requesting program interpreter'; then
  echo "state-image-growth-proof: helper must be statically linked" >&2
  exit 1
fi
if mountpoint -q "$DATA_MOUNT" || mountpoint -q "$STATE_MOUNT"; then
  echo "state-image-growth-proof: fixed test mountpoints are already mounted" >&2
  exit 1
fi
sudo mkdir -p "$DATA_MOUNT" "$STATE_MOUNT" "$ORACLE_MOUNT" "$(dirname "$PROOF")"
if [[ -e /sbin/ordax-grow-ext4 || -L /sbin/ordax-grow-ext4 ]]; then
  if [[ -L /sbin/ordax-grow-ext4 ]] || ! cmp -s "$HELPER" /sbin/ordax-grow-ext4; then
    echo "state-image-growth-proof: refusing to overwrite a different /sbin/ordax-grow-ext4" >&2
    exit 1
  fi
else
  sudo install -m 0755 "$HELPER" /sbin/ordax-grow-ext4
  INSTALLED_HELPER=1
fi

cleanup() {
  set +e
  if mountpoint -q "$STATE_MOUNT"; then sudo umount "$STATE_MOUNT"; fi
  if mountpoint -q "$ORACLE_MOUNT"; then sudo umount "$ORACLE_MOUNT"; fi
  for loop in "$WRONG_LOOP" "$ORACLE_LOOP" "$STATE_LOOP"; do
    if [[ -n "$loop" ]]; then sudo losetup -d "$loop" >/dev/null 2>&1 || true; fi
  done
  if mountpoint -q "$DATA_MOUNT"; then sudo umount "$DATA_MOUNT"; fi
  if [[ -n "$DATA_LOOP" ]]; then sudo losetup -d "$DATA_LOOP" >/dev/null 2>&1 || true; fi
  if (( INSTALLED_HELPER )); then sudo rm -f /sbin/ordax-grow-ext4; fi
  rm -rf "$WORK"
}
trap cleanup EXIT

# The outer filesystem is a disposable regular image, never a physical device.
truncate -s 1536M "$DATA_IMAGE"
DATA_LOOP="$(sudo losetup --find --show "$DATA_IMAGE")"
sudo mkfs.exfat -L ORDAX-DATA "$DATA_LOOP"
sudo mount -t exfat "$DATA_LOOP" "$DATA_MOUNT"
sudo mkdir -p "$DATA_MOUNT/.ordax/state"
sudo truncate -s 256M "$STATE_IMAGE"
sudo mkfs.ext4 -q -F -m 0 -L ORDAX-STATE "$STATE_IMAGE"
STATE_LOOP="$(sudo losetup --find --show "$STATE_IMAGE")"
sudo mount -t ext4 -o rw "$STATE_LOOP" "$STATE_MOUNT"
printf 'portable-state-growth-preserved\n' | sudo tee "$STATE_MOUNT/growth-marker.txt" >/dev/null
sudo sync

ext4_block_count() {
  sudo dumpe2fs -h "$1" 2>/dev/null | awk '$1 == "Block" && $2 == "count:" {print $3; exit}'
}
free_bytes() {
  df -B1 --output=avail "$DATA_MOUNT" | tail -n 1 | tr -d ' '
}

BEFORE_SIZE="$(sudo stat -c %s "$STATE_IMAGE")"
BEFORE_BLOCKS="$(ext4_block_count "$STATE_LOOP")"
FREE_BEFORE="$(free_bytes)"
GROW_OUTPUT="$(sudo "$HELPER" --grow-state-image "$STATE_IMAGE" "$DATA_MOUNT" "$STATE_LOOP" "$STATE_MOUNT")"
if ! grep -Fq 'ORDAX_STATE_IMAGE_GROWTH=PASS' <<<"$GROW_OUTPUT" ||
   ! grep -Fq 'ORDAX_EXT4_GROWTH=PASS' <<<"$GROW_OUTPUT"; then
  echo "state-image-growth-proof: first invocation did not grow file and ext4" >&2
  echo "$GROW_OUTPUT" >&2
  exit 1
fi
AFTER_SIZE="$(sudo stat -c %s "$STATE_IMAGE")"
AFTER_BLOCKS="$(ext4_block_count "$STATE_LOOP")"
HELPER_FINAL_BLOCKS="$(sed -n 's/.* final_blocks=\([0-9][0-9]*\).*/\1/p' <<<"$GROW_OUTPUT")"
if (( AFTER_SIZE - BEFORE_SIZE < MIN_CHUNK_BYTES || AFTER_SIZE - BEFORE_SIZE > MAX_CHUNK_BYTES )); then
  echo "state-image-growth-proof: file growth was not within the configured bounds" >&2
  exit 1
fi
if [[ -z "$HELPER_FINAL_BLOCKS" || "$HELPER_FINAL_BLOCKS" != "$AFTER_BLOCKS" ]] ||
   (( AFTER_BLOCKS <= BEFORE_BLOCKS )); then
  echo "state-image-growth-proof: ext4 primary superblock does not confirm growth" >&2
  echo "$GROW_OUTPUT" >&2
  exit 1
fi
if [[ "$(sudo cat "$STATE_MOUNT/growth-marker.txt")" != "portable-state-growth-preserved" ]]; then
  echo "state-image-growth-proof: existing ext4 file contents changed" >&2
  exit 1
fi
FREE_AFTER_GROW="$(free_bytes)"
if (( FREE_AFTER_GROW < RESERVE_BYTES )); then
  echo "state-image-growth-proof: first growth consumed the required free-space reserve" >&2
  exit 1
fi

# Upstream resize2fs is an independent oracle on identical ext4 geometry.
truncate -s 512M "$ORACLE_IMAGE"
sudo mkfs.ext4 -q -F -m 0 -b 4096 "$ORACLE_IMAGE" 65536
ORACLE_LOOP="$(sudo losetup --find --show "$ORACLE_IMAGE")"
sudo mount -t ext4 -o rw "$ORACLE_LOOP" "$ORACLE_MOUNT"
sudo resize2fs "$ORACLE_LOOP" >/dev/null
ORACLE_BLOCKS="$(ext4_block_count "$ORACLE_LOOP")"
sudo umount "$ORACLE_MOUNT"
if [[ "$AFTER_BLOCKS" != "$ORACLE_BLOCKS" ]]; then
  echo "state-image-growth-proof: kernel online growth differs from resize2fs oracle" >&2
  echo "ordax_blocks=$AFTER_BLOCKS resize2fs_blocks=$ORACLE_BLOCKS" >&2
  exit 1
fi

# Leave less than the minimum chunk above the reserve; the next boot check
# must not alter the file length.
FREE_NOW="$(free_bytes)"
TARGET_FREE=$((RESERVE_BYTES + 32 * 1024 * 1024))
if (( FREE_NOW <= TARGET_FREE + MIN_CHUNK_BYTES )); then
  echo "state-image-growth-proof: fixture lacks space for no-growth reserve case" >&2
  exit 1
fi
FILL_BYTES=$((FREE_NOW - TARGET_FREE))
FILL_UNIT="$(stat -f -c %S "$DATA_MOUNT")"
FILL_BYTES=$((FILL_BYTES / FILL_UNIT * FILL_UNIT))
FILLER="$DATA_MOUNT/.ordax/proof-reserve.bin"
sudo python3 - "$FILLER" "$FILL_BYTES" <<'PY'
import os, sys
path, size = sys.argv[1], int(sys.argv[2])
fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
zero = bytes(1024 * 1024)
offset = 0
try:
    while offset < size:
        chunk = zero[:min(len(zero), size - offset)]
        written = os.pwrite(fd, chunk, offset)
        if written <= 0:
            raise OSError("short write while filling disposable reserve fixture")
        offset += written
    os.ftruncate(fd, size)
    os.fsync(fd)
finally:
    os.close(fd)
PY
sudo sync
FREE_AFTER_FILL="$(free_bytes)"
if (( FREE_AFTER_FILL < RESERVE_BYTES || FREE_AFTER_FILL >= RESERVE_BYTES + MIN_CHUNK_BYTES )); then
  echo "state-image-growth-proof: reserve fixture did not land below the minimum chunk" >&2
  echo "free_after_fill=$FREE_AFTER_FILL" >&2
  exit 1
fi
SIZE_BEFORE_NO_GROW="$(sudo stat -c %s "$STATE_IMAGE")"
NO_GROW_OUTPUT="$(sudo "$HELPER" --grow-state-image "$STATE_IMAGE" "$DATA_MOUNT" "$STATE_LOOP" "$STATE_MOUNT")"
SIZE_AFTER_NO_GROW="$(sudo stat -c %s "$STATE_IMAGE")"
if ! grep -Fq 'ORDAX_STATE_IMAGE_GROWTH=NOT_NEEDED' <<<"$NO_GROW_OUTPUT" ||
   [[ "$SIZE_BEFORE_NO_GROW" != "$SIZE_AFTER_NO_GROW" ]]; then
  echo "state-image-growth-proof: below-minimum headroom changed the image" >&2
  echo "$NO_GROW_OUTPUT" >&2
  exit 1
fi

# A loop backed by another ext4 file must be rejected before touching state.
sudo umount "$STATE_MOUNT"
sudo losetup -d "$STATE_LOOP"
STATE_LOOP=""
truncate -s 256M "$WRONG_IMAGE"
sudo mkfs.ext4 -q -F -m 0 "$WRONG_IMAGE"
WRONG_LOOP="$(sudo losetup --find --show "$WRONG_IMAGE")"
sudo mount -t ext4 -o rw "$WRONG_LOOP" "$STATE_MOUNT"
STATE_SIZE_BEFORE_MISMATCH="$(sudo stat -c %s "$STATE_IMAGE")"
set +e
MISMATCH_OUTPUT="$(sudo "$HELPER" --grow-state-image "$STATE_IMAGE" "$DATA_MOUNT" "$WRONG_LOOP" "$STATE_MOUNT" 2>&1)"
MISMATCH_RC=$?
set -e
STATE_SIZE_AFTER_MISMATCH="$(sudo stat -c %s "$STATE_IMAGE")"
if (( MISMATCH_RC == 0 )) ||
   ! grep -Fq 'loop is not the exact writable persistent-state image' <<<"$MISMATCH_OUTPUT" ||
   [[ "$STATE_SIZE_BEFORE_MISMATCH" != "$STATE_SIZE_AFTER_MISMATCH" ]]; then
  echo "state-image-growth-proof: wrong loop backing identity was not rejected safely" >&2
  echo "$MISMATCH_OUTPUT" >&2
  exit 1
fi
sudo umount "$STATE_MOUNT"
sudo losetup -d "$WRONG_LOOP"
WRONG_LOOP=""
STATE_LOOP="$(sudo losetup --find --show "$STATE_IMAGE")"
sudo mount -t ext4 -o ro "$STATE_LOOP" "$STATE_MOUNT"
if [[ "$(sudo cat "$STATE_MOUNT/growth-marker.txt")" != "portable-state-growth-preserved" ]]; then
  echo "state-image-growth-proof: mismatch rejection damaged existing state" >&2
  exit 1
fi

SOURCE_COMMIT="${ORDAX_SOURCE_COMMIT:-${GITHUB_SHA:-unknown}}"
cat >"$PROOF" <<EOF
{
  "\$schema": "prototype-ordax.portable-state-image-growth-runtime-proof/1",
  "status": "pass",
  "source_commit": "$SOURCE_COMMIT",
  "helper_sha256": "$HELPER_SHA256",
  "fixture": {
    "outer_filesystem": "exfat",
    "inner_filesystem": "ext4",
    "initial_image_bytes": $BEFORE_SIZE,
    "grown_image_bytes": $AFTER_SIZE,
    "grown_chunk_bytes": $((AFTER_SIZE - BEFORE_SIZE)),
    "initial_ext4_blocks": $BEFORE_BLOCKS,
    "final_ext4_blocks": $AFTER_BLOCKS,
    "resize2fs_oracle_blocks": $ORACLE_BLOCKS,
    "free_bytes_before": $FREE_BEFORE,
    "free_bytes_after_growth": $FREE_AFTER_GROW,
    "free_bytes_after_reserve_fixture": $FREE_AFTER_FILL,
    "reserve_bytes": $RESERVE_BYTES
  },
  "checks": {
    "bounded_preallocated_file_growth": true,
    "free_space_reserve_preserved": true,
    "loop_capacity_matches_file_length": true,
    "online_ext4_growth_matches_resize2fs": true,
    "existing_ext4_contents_preserved": true,
    "below_minimum_headroom_is_noop": true,
    "wrong_loop_backing_identity_rejected": true,
    "mismatch_rejection_preserves_image": true
  },
  "physical_write_authorized": false,
  "physical_hardware_proven": false
}
EOF
python3 -m json.tool "$PROOF" >/dev/null
printf '%s\n' "$GROW_OUTPUT"
printf '%s\n' "$NO_GROW_OUTPUT"
printf 'ORDAX_STATE_IMAGE_GROWTH_RUNTIME_PROOF=PASS proof=%s\n' "$PROOF"

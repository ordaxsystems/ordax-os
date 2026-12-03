# Portable persistent-state image growth

Status: RUNTIME GROWTH + QEMU UEFI PROOF PASS — FAILURE-INJECTION REVIEW AND PHYSICAL GATES PENDING

Machine-readable architecture authority:
- `docs/contracts/storage-architecture.json`
- `docs/contracts/portable-usb-v2.json`

## Scope

This contract describes growth of the existing
`ORDAX-DATA/.ordax/state/persistent-state.img` ext4 filesystem image.
It does not resize the GPT partition or the exFAT filesystem. ORDAX-DATA
already consumes the remaining usable device capacity; exFAT remains the
cross-platform byte store and is never used as an OverlayFS upper filesystem.

The only writable state owner remains the ext4 image mounted through the
Portable mount helper. This operation is part of the existing Portable
initramfs path; it is not a writer, installer, updater, or additional product.

## Required order

1. Discover and mount the unique matching ORDAX-ESP and ORDAX-DATA on the
   same parent disk. Recovery mode mounts data read-only and exits before
   any growth operation.
2. Open the fixed state-image path beneath the verified ORDAX-DATA mount
   without following symlinks. Require a regular, single-link file on the
   expected exFAT mount, and verify ext4 superblock identity and health.
3. Determine usable ORDAX-DATA free bytes using filesystem-reported capacity.
   Preserve the 512 MiB free-space reserve and account for exFAT allocation
   granularity. Never consume the reserve.
4. Select a bounded growth chunk of at most 256 MiB and at least 64 MiB after
   allocation-unit rounding. The chosen new file length must be strictly
   greater than the current length and no greater than available bytes less
   the reserve. If headroom is below the minimum chunk, leave the image size
   unchanged and continue to reconcile ext4 capacity.
5. Preallocate the bounded tail with `posix_fallocate` where supported.
   If exFAT reports that preallocation is unsupported, extend the file and
   explicitly write zero-filled chunks across the new range so no sparse
   holes remain. Sync the image and outer filesystem, verify exact size, and
   re-check the reserve after allocation; roll back the file length if the
   reserve would be consumed. Never replace or recreate the existing image.
6. Verify the active loop binding with `LOOP_GET_STATUS64` against the
   image's device/inode, zero offset and unlimited size. Refresh capacity
   with `LOOP_SET_CAPACITY` and require the exposed bytes to equal the exact
   backing-file length before resizing ext4.
7. Resize the mounted ext4 filesystem online to the verified loop capacity
   using the kernel ext4 resize interface already used by the canonical
   initramfs helper. Require ext4 health, correct mount/device identity, and
   a read-write mount. Do not use a shell resize utility in PID 1.
8. Sync the ext4 filesystem and outer exFAT filesystem. Re-read the ext4
   superblock and loop capacity. Require monotonic filesystem growth, no
   overrun, and only the documented ext4 final-group tail allowance.
9. Emit `ORDAX_STATE_IMAGE_GROWTH` with previous/new image bytes, allocated
   chunk, free bytes and reserve; the canonical ext4 helper emits previous
   and final ext4 blocks. On any growth/resize error, remount state read-only
   and enter the local recovery shell without changing activation metadata.
10. Never invoke growth during recovery. Corrupt or ambiguous state must enter
    read-only recovery, not auto-repair.

## Safety invariants

- No GPT or exFAT resize.
- No physical-device path input; only the verified mount and fixed internal
  file path are accepted.
- No symlink, hardlink, non-regular file, unexpected mount, or loop backing
  identity is accepted.
- No growth while mounted read-only, during recovery, or with ext4 error flags.
- No truncation, replacement, sparse-hole punching, or whole-image copy.
- Existing current, known-good, candidate and rejected metadata is preserved.
- A failed attempt never marks a new release current or changes trust state.
- Repeated boots are idempotent: once free-space headroom is consumed or the
  configured maximum is reached, subsequent attempts do not alter the image.
- All arithmetic is overflow-checked and values are bounded to signed
  `off_t`, kernel loop capacity, and ext4 block-count limits.
- The growth chunk and safety reserve are contract constants, not inferred
  from untrusted free-space values alone.

## Proof requirements

A disposable regular RAW image only, with real GPT + FAT32 + exFAT + ext4
image, must cover:

- smaller/equal/larger capacity and chunk-bound behavior;
- reserve preservation when disk is almost full;
- successful file growth and online ext4 growth;
- exact loop backing-file identity and refreshed capacity;
- file contents and activation metadata preserved across growth;
- repeat invocation produces no further changes when no headroom remains;
- injected failures before file extension, after file extension, after loop
  refresh, during ext4 resize, and during sync;
- ext4 error flag, unclean filesystem, read-only mount, wrong mount,
  symlink/hardlink, wrong loop backing file, duplicate labels, and cross-disk
  ESP/DATA all fail closed;
- recovery mode performs no writes and no growth;
- source and result hashes, sizes, filesystem geometry, and free-space reserve
  are recorded in a proof receipt.

The runtime proof must compare the result against a disposable twin grown with
the pinned upstream `resize2fs` oracle, preserving existing file contents.
QEMU boot proof remains a separate gate. UEFI and physical notebook/USB
homologation remain independent gates.

## Explicit non-goals

- No OrdaX USB writer or installer.
- No release publication or canonical private signing-key operation.
- No physical device writes.
- No Secure Boot or physical boot claim.
- No exFAT resizing or partition resizing.
- No Creator code, workflow, contract, or tool is reintroduced.

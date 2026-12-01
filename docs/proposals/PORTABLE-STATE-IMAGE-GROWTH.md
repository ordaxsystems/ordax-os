# Portable persistent-state image growth

Status: DESIGN CONTRACT — IMPLEMENTATION NOT YET ENABLED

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
   Preserve a fixed minimum free-space reserve and account for allocation
   granularity and metadata overhead. Never consume the reserve.
4. Select a bounded growth chunk. The chosen new file length must be strictly
   greater than the current length, no greater than current length plus the
   configured chunk, and no greater than available bytes less the reserve.
   If the headroom is below the minimum chunk, do nothing successfully.
5. Extend the file without replacing it, sync the parent filesystem, and
   verify its exact new size. Do not truncate or recreate the existing image.
6. Refresh the exact loop binding for this file (or detach and reattach only
   after the ext4 mount has been cleanly unmounted). Verify the loop backing
   file identity and exposed capacity before resizing ext4.
7. Resize the mounted ext4 filesystem online to the verified loop capacity
   using the kernel ext4 resize interface already used by the canonical
   initramfs helper. Require ext4 health, correct mount/device identity, and
   a read-write mount. Do not use a shell resize utility in PID 1.
8. Sync the ext4 filesystem and outer exFAT filesystem. Re-read the ext4
   superblock and loop capacity. Require monotonic filesystem growth, no
   overrun, and only the documented ext4 final-group tail allowance.
9. Emit machine-readable markers with previous/new image bytes, previous/new
   ext4 blocks, reserve bytes, and result. Errors must leave the existing
   image and activation metadata intact; normal boot may continue with the
   previous valid capacity only when the filesystem remains healthy.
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

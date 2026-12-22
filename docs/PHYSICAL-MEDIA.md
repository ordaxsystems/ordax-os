# Physical Media Contracts

Status: BOOTSTRAP AND STORAGE-LAYOUT REFERENCES — PHYSICAL WRITER RETIRED

> Channel: bootstrap seed / storage contracts. Artifact: seed proof + layout contracts. Allowed claim: layout/proof only; not allowed: distribution writer/installer. Neighbours: [MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md) · [USB-DEV-IMAGE](USB-DEV-IMAGE.md) · [ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md) · [CURRENT-STATE](CURRENT-STATE.md).

Long-term storage authority: `docs/contracts/storage-architecture.json` and `docs/STORAGE-ARCHITECTURE.md`.

This document describes the current bootstrap seed and the transitional physical proof. It **does not define one permanent partition layout for every OrdaX installation**.

## Current responsibilities

1. **Bootstrap seed proof** — capacity-independent source image used to prove boot artifacts and release acquisition.
2. **Durable storage-layout contracts** — intended portable and installed-system layouts, which do not imply that a physical writer or installer exists.

The Creator and its physical writer were retired by ADR-032. This document describes layout contracts and non-destructive proofs only; no OrdaX **distribution** product currently writes installation media. Named exception outside this document: the owner-dev disposable-disk executor (`system/surface/runtime/owner_disk_installer.py`, see [ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md)) writes an image to a disposable disk with explicit phrase+token+readback — it is not a distribution writer/installer, but it is an existing destructive surface and must not be hidden by an unqualified "no writer" claim. The Owner Development image itself is flashed with an external tool (Rufus DD, see [USB-DEV-IMAGE](USB-DEV-IMAGE.md)).

On-device recovery of a damaged bootstrap root is a separate flow, documented in `bootstrap/recovery/README.md`: `bootstrap/recovery/guided-recovery` runs a fail-closed state machine (detect, read-only diagnosis, backup verified by re-read hash onto distinct media, explicit typed consent, materialization only through `ordax-release-agent --local-bundle`, then readback), reached from the recovery entrypoint or with the `ordax.recovery=guided` kernel token. It never writes the damaged device and never activates or promotes a release; promotion remains owned by the base-update flow.

## 1. Bootstrap seed proof

`docs/contracts/physical-media.json` remains the byte-level bootstrap seed/proof contract:

```text
1. ORDAX-ESP  FAT32
2. ORDAX      EXT4
```

This two-partition shape is intentionally retained while the existing bootstrap and recovery chain are being proven. It is **not** the final portable USB architecture and it is **not** the native SSD/HDD architecture.

The 512 MiB RAW capacity used by disposable CI proofs is test capacity only. It is not a product disk-size policy.

The logical bootstrap layout currently used by the proof remains:

```text
/ordax/bootstrap
/ordax/releases/<commit>
/ordax/current
/ordax/state
/ordax/home
```

No historical `ORDAX-HOME` or `ORDAX-PLATFORM` physical partition is reintroduced by this compatibility proof.

## 2. Retired physical USB preparation

The former three-partition USB preparation path was retired by ADR-032. Its layout and receipts remain historical evidence only; the old media contract, writer and install flow are no longer active. There is no supported OrdaX **distribution** USB writer today (owner-dev executor exception above).

## 3. Durable storage profiles

### Portable USB target

Long-term target:

```text
GPT
├─ ORDAX-ESP   FAT32
└─ ORDAX-DATA  exFAT, all remaining usable capacity
```

There is no fixed physical `ORDAX` system partition.

The immutable compressed system is stored as versioned image files under the shared data capacity, and Linux-native persistent writable state is stored in a growable filesystem image rather than using exFAT directly as an OverlayFS upper layer.

Conceptually:

```text
ORDAX-DATA/
├─ user files...
└─ .ordax/
   ├─ releases/<version>.erofs
   └─ state/persistent-state.img   # ext4 inside
```

This allows future OrdaX releases, applications and persistence to consume real free space without repartitioning the USB.

### Native SSD / NVMe / HDD target

Long-term target:

```text
GPT
├─ ORDAX-ESP   FAT32, boot + minimal signed recovery
└─ ORDAX-POOL  LUKS2 -> Btrfs, all remaining install-target capacity
```

System deployments, applications, machine state and user data share one Btrfs capacity pool and are separated logically by subvolumes/deployment boundaries rather than hard partition sizes.

The installed system therefore does not reserve a fixed `/home`, fixed application partition or physical A/B root slots by default.

## Why the bootstrap seed is allowed to differ

The bootstrap seed is an implementation artifact, not source authority for product storage policy.

Keeping its current geometry temporarily allows us to diagnose the real-hardware boot chain without simultaneously changing partition count, root discovery, boot assets, filesystem semantics and persistent-state design.

Once the existing physical boot proof is healthy, migration to the final portable layout can be performed behind a new contract major and regression gates.

## Disposable proof

Non-destructive storage proofs may use regular sparse RAW files and contract-driven test tooling. They validate partition tables, filesystems and byte integrity without opening a physical disk. These proofs do not create an installation image and never authorize a physical write.

## 4. Portable USB v2 disposable proof

The durable portable profile now has its own **non-destructive storage proof contract** at `docs/contracts/portable-usb-v2.json`.

The proof target is:

```text
regular sparse RAW file
 -> GPT
    -> ORDAX-ESP   FAT32  512 MiB
    -> ORDAX-DATA  exFAT  remaining usable capacity
       -> .ordax/releases/proof-system.erofs
       -> .ordax/state/persistent-state.img   # ext4 image
       -> ordinary user-visible files
```

The disposable v2 proof is governed by `docs/contracts/portable-usb-v2.json`; it can validate FAT32/exFAT, a test EROFS release image and an ext4 persistent-state image in a regular RAW file, then re-mount the data partition read-only and re-verify contained bytes. It does not use or require a Creator Core.

This proof is not a physical writer and does not install OrdaX on a USB. After ADR-032 there is no active transitional writer. Status update: beyond the storage proof, a downloadable Portable v2 raw candidate exists from manual `portable-v2-qemu-boot-proof.yml` runs and the handoff is implemented in source with QEMU/OVMF proof (see [USB-DEV-IMAGE](USB-DEV-IMAGE.md) and [MINIMAL-USB-BOOTSTRAP](MINIMAL-USB-BOOTSTRAP.md)); it is not the default `/init`, has no physical proof, and `bootable_proven:false` in the contract — do not promote the claim. A future full image must still pass boot, readback and recovery validation before it can be distributed. CI may use host loop devices over disposable RAW files, never physical target devices.

## Physical-write safety — future requirement only

No active OrdaX **distribution** physical writer exists after ADR-032 (the owner-dev disposable-disk executor is the named exception above, governed by its own document). The following requirements apply only if a future distribution decision explicitly reintroduces a single writer; they are not an available distribution operation today.

Every future destructive path must continue to:

1. independently identify the selected target disk rather than trusting a drive letter;
2. reject the Windows/system disk and ambiguous targets;
3. bind confirmation to the exact re-enumerated physical-device identity;
4. map mounted volumes to physical-disk extents;
5. reject target volumes that span another physical disk;
6. lock and dismount target-owned volumes before raw writes;
7. keep the managed volume lease alive for the destructive operation;
8. require an elevated Windows process for the privileged helper;
9. validate the exact source artifact and target storage profile before opening the disk for write;
10. write only the regions authorized by the selected profile;
11. flush and read back the controlled written regions;
12. create/format any post-write user-data filesystem only after the raw system regions verify;
13. re-enumerate the resulting disk and validate its final geometry/filesystem labels;
14. report success only after all required verification has completed.

No public/distribution OrdaX writer or installer exists after ADR-032. Build/channel trust and signed-release verification remain independent from any future external image-writing operation.

## Performance rule

Whole-device zero streaming and whole-device readback are forbidden when most of the target capacity is intentionally user/free capacity.

For portable USB, the design must minimize random writes and write amplification. Any future installation design for SSD/HDD must be proposed separately and must not assume removable-media characteristics. No native-disk **distribution** installer is active (owner-dev disposable-disk executor: see above).

## Durable rule

`physical-media.json` describes only the bootstrap seed. `portable-usb-v2.json` and `storage-architecture.json` describe the intended product storage layout; neither supplies a physical writer.

If a future implementation tries to infer the final SSD/HDD or portable USB layout from the old two-partition bootstrap seed, that implementation is wrong and must fail architecture regression tests.

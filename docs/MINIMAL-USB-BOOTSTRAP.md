> **Active-code audit — 26 November 2026 (Owner DEV, not Stable):**
>
> - The runnable Owner DEV bootstrap is `bootstrap/initramfs/root/init` plus
>   `bootstrap/dev-base/ordax-pull` and `system/supervisor`. A Wi-Fi link
>   does not prove Git HTTPS, candidate acquisition or boot activation.
> - Creator and its physical writer were retired by ADR-032. No OrdaX
>   **distribution** application currently prepares or writes a USB
>   (update after this audit: the named exception is the owner-dev
>   disposable-disk executor in [ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md);
>   the Owner Dev image is flashed externally via Rufus DD, see
>   [USB-DEV-IMAGE](USB-DEV-IMAGE.md)). The two-partition
>   `ordax-bootstrap-seed.raw.gz` is only a bootstrap input, not a complete
>   installation image and not ready for distribution through Rufus.
> - The former three-partition Owner DEV preparation flow is retired.
>   Portable USB v2 remains a storage-layout contract and disposable proof
>   target, not an implemented distribution physical writer (update after
>   this audit: a downloadable QEMU candidate now exists, see
>   [USB-DEV-IMAGE](USB-DEV-IMAGE.md), still `bootable_proven:false` and
>   with no physical-boot claim).
> - The canonical Pull uses atomic checkout exchange with a transaction
>   witness. Obsolete two-rename checkout recovery is **not** a fallback:
>   retired trees without a current transaction are preserved and blocked,
>   never auto-reactivated. Explicit maintenance may inspect them offline.
> - Validate on physical notebook before asserting the Pull works: capture
>   `ordax-diagnose`, source SHA, Git failure category, free space, Pull
>   result and Supervisor health. No boot/kernel rebuild is necessary for
>   documentation and script-only diagnostic changes.
>
# Minimal USB Bootstrap

Status: CANONICAL FOR PROTOTYPE

> Channel: bootstrap seed (not the Owner Dev image). Artifact: `ordax-bootstrap-seed` seed. Allowed claim: bootstrap/acquisition design; not allowed: complete installation or distribution image. Neighbours: [USB-DEV-IMAGE](USB-DEV-IMAGE.md) · [PHYSICAL-MEDIA](PHYSICAL-MEDIA.md) · [DEV-USB-GIT](DEV-USB-GIT.md) · [CURRENT-STATE](CURRENT-STATE.md).

**Current-main vs target architecture (13/11/2026):** PR #2243 is integrated. Owner/Development and Stable Base production now use the canonical Buildroot/musl owner; the retired Alpine/APK builders and dynamic package-manager path must not be restored. This document still distinguishes transitional physical layouts from the durable Portable v2 target, and none of those source changes alone authorizes Stable promotion or physical USB writes.

## Goal

The bootstrap seed contains only the minimum trusted substrate required to boot and reach the selected acquisition mechanism. It is not a preinstalled copy of the complete OrdaX product.

The active source supports Owner/Development Git-first acquisition and canonical signed-release acquisition. Neither path provides a public physical-media writer or a complete user-facing USB installer today.

There are two supported acquisition profiles:

- owner/development Git-first: network -> Git -> partial+sparse checkout of `ordax-os/main` -> verify/materialize exact external component locks -> `system/entrypoint`;
- canonical signed release: network -> signed release acquisition -> verification -> immutable activation.

The profiles share the same **OS composition authority** (`ordax-os/main`) and the same principle: ordinary OS/runtime changes must not require reflashing the USB. External Surface/Intelligence/app source retains its own canonical owner and enters a candidate only through exact verified locks/artifacts.

## Physical layout model

Three contracts coexist during migration and must not be confused.

### Capacity-independent bootstrap seed — transitional source artifact

```text
ORDAX-ESP
ORDAX
```

Exactly two seed partitions.

The seed is capacity-independent and remains the source object described by `docs/contracts/physical-media.json`. It is retained while the existing boot chain is proven; it is **not** the durable MVP product layout.

### Retired three-partition physical preparation

The former Creator-based three-partition preparation path and its media contract were retired by ADR-032. The layout remains only in historical evidence; it is not an active writer, supported installation target or Stable/MVP delivery format.

### Durable Stable/MVP USB target — v2

The durable product bootstrap is governed separately by `docs/contracts/portable-bootstrap-v2.json`. Unlike the transitional network-first seed, the **MVP product USB is offline-capable on first boot**: a future complete image must contain one signed/verified `system.erofs` release on `ORDAX-DATA` and initialize the ext4 state image so `current` and `known-good` point to that exact release.

This does not preinstall the full product on the ESP. `ORDAX-ESP` remains boot/bootstrap-only. The product release stays under `ORDAX-DATA/.ordax/releases/`.


```text
ORDAX-ESP   FAT32
ORDAX-DATA  exFAT
```

Exactly two physical product partitions. There is no fixed physical `ORDAX` system partition.

```text
ORDAX-DATA/
├─ user files...
└─ .ordax/
   ├─ releases/<version>.erofs
   └─ state/persistent-state.img   # ext4 inside
```

The intended portable USB v2 storage layout is described by `docs/contracts/portable-usb-v2.json`, backed by `docs/contracts/storage-architecture.json`. These contracts do not provide a writer or installation application.

The v2 storage proof is intentionally non-destructive. Creator retirement removed the transitional physical writer; no physical profile is currently writable by an OrdaX **distribution** installer (named exception: the owner-dev disposable-disk executor in [ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md); the Owner Dev image is flashed externally via Rufus DD, see [USB-DEV-IMAGE](USB-DEV-IMAGE.md)). A future complete image must pass storage, boot/initramfs, recovery and physical-media readback gates before distribution.

### Artifact map — seed × Owner Dev image × Portable v2 × ARM64 image

Same-looking two-partition layouts carry opposite contents; do not confuse them. This table is the canonical artifact map; [USB-DEV-IMAGE](USB-DEV-IMAGE.md) keeps only a summary and links here — update this table first when sizes/claims change:

| Artifact | Size / ESP | Seeded content | Channel | Allowed claim |
|---|---|---|---|---|
| Bootstrap seed (this doc) | capacity-independent; ESP 256 MiB; disposable proof 512 MiB | No Surface, no preseeded checkout (`/workspace/ordax/` created at runtime) | bootstrap/acquisition | bootstrap input only, not an installation |
| Owner Development image ([USB-DEV-IMAGE](USB-DEV-IMAGE.md)) | 4 GB decimal; ESP 256 MiB | Clean `main` checkout, Base slot A, Surface runtime EROFS (~1 GiB), first-run seeded `completed`, seeded agent credentials | owner-dev-usb, Rufus DD, unsigned | internal dev candidate; current candidate physical boot pending gate #1932 |
| Portable v2 candidate | 3 GiB target; ESP 512 MiB | `ORDAX-DATA` exFAT + release/state images | candidate, QEMU/OVMF proof | `bootable_proven:false`; no physical claim |
| ARM64 dispatch image ([ARM64-AND-DISK-INSTALLER](ARM64-AND-DISK-INSTALLER.md)) | ESP 256 MiB + ext4 512 MiB intentionally empty | No rootfs/Surface arm64 | `planned`, dispatch-only build/smoke | `boot_proven:false`; no support claim |

## Bootstrap seed payload

### ORDAX-ESP

Only boot-critical material:

```text
UEFI bootloader
loader configuration
verified kernel
verified initramfs
recovery entry when required
```

### ORDAX main partition

Common roots are limited to bootstrap/runtime state. The exact payload depends on the acquisition profile.

Owner/development Git-first base:

```text
/ordax/dev-base/            # minimal runtime substrate
  shell/libc/libs
  selected drivers/modules
  selected firmware
  network tools
  CA certificates
  Git
  no runtime package manager       # Buildroot/musl payload is immutable

/workspace/ordax/           # created at runtime, persistent, not preseeded
/state/ordax/               # Git state + replaceable runtimes after switch_root
```

The Owner/Development base is not package-managed at runtime. Replaceable Surface/Intelligence/app payloads enter through their verified source locks, signed/component channels or the existing Supervisor transaction; the Base itself does not acquire Alpine/APK packages after boot.

Canonical signed-release base:

```text
/ordax/bootstrap/
  network/
  release-acquisition/
  recovery/

/ordax/releases/            # initially empty
/ordax/current              # unset until first release is verified
/ordax/state/               # empty/minimal runtime root
/ordax/home/                # user-data root
```

## Explicitly absent from the seed

```text
normal full Surface/runtime preinstall = NO
normal apps preinstall = NO
high-level services = NO
stable device identity service = NO
Remote Core = NO
Control Plane = NO
SSH = NO
complete repository checkout = NO
build toolchain = NO
WSL/QEMU payload = NO
legacy repository dump = NO
```

A tiny local status/recovery presentation is allowed only if required to show network, acquisition, verification or failure state.

## Owner/development Git-first boot

```text
UEFI
 -> kernel/initramfs
 -> mount LABEL=ORDAX
 -> switch_root to development base
 -> selected drivers/firmware
 -> network
 -> Git
 -> partial+sparse clone of ordax-os/main when checkout is absent
 -> otherwise git pull --ff-only
 -> verify/materialize direct external component revisions required by the composition
 -> /workspace/ordax/system/entrypoint
 -> pulled system may materialize a replaceable runtime under /state
 -> OrdaX
```

Current checkout policy:

```text
REMOTE=origin expected repository only
BRANCH=main expected branch only
LOCAL_MODIFICATIONS=BLOCK_PULL
CLONE_FILTER=blob:none
SPARSE_CHECKOUT=/system/ + /bootstrap/base-update/ + selected update/trust contracts
PERSISTENT_CHECKOUT=YES
ROLLBACK_PIN_SURVIVES_REBOOT=YES
EXPLICIT_ORDAX_PULL_RELEASES_PIN=YES
```

A valid local checkout may boot when the network is unavailable. A rollback is sticky across reboot and must not be silently advanced by boot-time synchronization. A runtime already materialized under `/state` is reusable offline; network is needed only for its first acquisition or a version change that requires new package bytes.

## Canonical signed-release first boot

### Current transitional path

This remains network-first and exists for the current hardware proof. It is not the final Stable/MVP first-boot UX.

```text
UEFI
 -> kernel/initramfs
 -> mount ORDAX ext4
 -> minimal bootstrap
 -> network when no known-good release exists
 -> acquire release envelope/artifacts over HTTPS
 -> verify integrity/authenticity
 -> materialize /ordax/releases/<commit>
 -> atomically activate /ordax/current
 -> launch OrdaX
```

### Durable portable-v2 target

The final MVP path removes the physical `ORDAX` partition. The source-controlled Portable v2 candidate handoff now follows:

```text
UEFI
 -> kernel/initramfs with exFAT + EROFS + loop + ext4 + OverlayFS built in
 -> mount ORDAX-DATA
 -> resolve verified current/known-good release image
 -> attach immutable EROFS release
 -> attach Linux-native ext4 persistent-state image
 -> compose writable runtime without using exFAT as OverlayFS upper
 -> launch verified OrdaX release
```

Activation metadata for the durable USB is intentionally **not** stored as a symlink or mutable pointer directly on exFAT. The fixed ext4 persistent-state image owns `current`, `known-good`, `candidate` and the activation transaction. This keeps Linux activation/rollback state on a Linux-native filesystem with atomic replacement and fsync semantics, while exFAT remains a byte store for immutable releases and user-visible files.

The repository now also has a disposable **mount-handoff proof** for this graph. It re-verifies a signed portable release offline, mounts the real EROFS system tree read-only, mounts the ext4 persistent-state image, composes an OverlayFS runtime system view and proves persistent writes do not mutate EROFS.

The Portable v2 handoff is now implemented in source as a candidate path: the fixed initramfs includes the loop/exFAT/EROFS/ext4/OverlayFS prerequisites, capsule/Base verification, transactional candidate/current/known-good selection, exact signed release verification and `switch_root` into the Stable Base. The older known-good disposable lifecycle evidence remains release-manifest v3 compatibility proof. The current Stable/MVP release shape is release-manifest v4: after exact verification it resolves the content-addressed `local-ai-runtime.erofs`, mounts it read-only under `/run/ordax/runtime/local-ai`, and starts the loopback backend when available; local-AI failure degrades Intelligence instead of blocking boot. Signed/materialized v4 disposable boot plus fallback are now PASS_CI in both direct-kernel QEMU and non-Secure-Boot OVMF/UEFI. The v3 proofs remain compatibility/baseline evidence rather than being relabeled as the current MVP release. This is still **not** a physical Stable/MVP proof: the candidate is not the default `/init`, no authorized physical boot entry or public apply path exists, the canonical public trust is pinned, and Secure Boot/real USB boot remain pending.

Remote access is not needed for either Stable/MVP path.

## After acquisition

Owner/development:

```text
NETWORK_REQUIRED_FOR_VALID_LOCAL_CHECKOUT_BOOT=NO
LOCAL_CHECKOUT_PRESERVED=YES
ROLLBACK_LOCAL=YES
NORMAL_SYSTEM_CHANGE_REQUIRES_REFLASH=NO
```

Canonical release:

```text
NETWORK_REQUIRED_FOR_KNOWN_GOOD_BOOT=NO
KNOWN_GOOD_RELEASE_PRESERVED=YES
ROLLBACK_LOCAL=YES
NORMAL_SYSTEM_CHANGE_REQUIRES_REFLASH=NO
```

Network/Git are required to acquire new development source or new release bytes, not to boot an already valid local state.

## Development model

Owner/development USB:

```text
system/Surface/app/native-host change
 -> Git push main
 -> ordax-pull
 -> ordax-run
 -> pulled code may provision/update replaceable runtime state
 -> no USB reflash

boot/kernel/initramfs/dev-base hardware support change
 -> separately built base candidate
 -> repository-delivered base-update control stages inactive slot
 -> next boot activates candidate
 -> manual USB reflash only when the bootstrap itself cannot recover/update
```

Canonical release:

```text
system/Surface/app change
 -> Git push
 -> CI builds signed release/delta
 -> updater acquires
 -> verify + activate
 -> no USB reflash
```

## Source/media relationship

Everything needed to reproduce the bootstrap is represented in this repository through source, manifests, configuration, provenance and build recipes. The running development checkout intentionally materializes only the product runtime plus the small base-update control plane; large boot artifacts are built from repository source and delivered as base candidates rather than compiled on the notebook.

Private/runtime data is not committed to public Git. The USB is never source authority.

The transitional bootstrap verifies its stored signed envelope, exact artifact
bytes and materialized release tree before executing the offline `current`.
It reuses the canonical `ordax-release-agent activate-exact` owner for the
selected SHA and rechecks the current identity after verification. If the
verifier is missing, the bytes do not verify or the identity changes, it
enters recovery rather than executing an unverified local entrypoint.
This transitional verification does not prove or authorize physical USB boot.

## Trust boundary

Owner/Development may use explicitly marked ephemeral prototype trust for development-source provenance. This does not satisfy canonical release trust and must never be promoted as such.

The user-controlled release signing ceremony and canonical public-anchor promotion are complete. Release acquisition remains fail-closed to that pinned trust; this does not authorize physical USB writing or claim a Stable/MVP hardware proof.

## Prototype rules

```text
GIT_MAIN_IS_SOURCE_AUTHORITY=YES
BOOTSTRAP_SEED_PARTITIONS=2
PREPARED_USB_WRITER=NONE
MVP_TARGET_LAYOUT_PARTITIONS=2
MVP_TARGET_DISTRIBUTION_IMAGE=NOT_IMPLEMENTED
MVP_TARGET_PORTABLE_LAYOUT=ORDAX-ESP+ORDAX-DATA
MVP_TARGET_BOOT_HANDOFF_IMPLEMENTED=YES_CANDIDATE
MVP_TARGET_PHYSICAL_BOOT_PROVEN=NO
MVP_TARGET_PUBLIC_PHYSICAL_APPLY=NO
SEPARATE_HOME_PARTITION=NO
REMOTE_CONTROL_PRESEEDED=NO
SSH_PRESEEDED=NO
FULL_SYSTEM_PRESEEDED=NO
COMPLETE_SOURCE_CHECKOUT_PRESEEDED=NO
BUILD_TOOLCHAIN_PRESEEDED=NO
REFLASH_FOR_NORMAL_SYSTEM_CHANGES=NO
```

If a future requirement proves that device identity, Remote Core or Control Plane is necessary, it must be introduced deliberately through an architectural decision rather than added preemptively.


### Portable v2 bootstrap capsule candidate

The durable USB now has a deterministic bootstrap-capsule candidate at `/ordax/bootstrap/bootstrap.erofs`.

The capsule is deliberately small: the static release agent, local recovery entrypoint and official release-channel pointer. It excludes Surface, normal apps, user data, Git, build tools and every private signing key. The canonical public release trust anchor remains a separate bootstrap-owned object.

CI builds the EROFS capsule twice from normalized tar metadata and requires byte-identical output plus EROFS integrity verification. The candidate initramfs composition now pins the exact capsule SHA-256, and the candidate PID1 verifies and mounts the capsule read-only before continuing. Disposable QEMU media stages those bytes on the ESP. This still does **not** mean a product USB has been physically promoted: canonical trust is pinned, while authorized physical ESP materialization/public apply and real-hardware Stable/MVP boot remain independent pending gates.


### Portable-v2 candidate PID1

The fixed initramfs now carries an isolated candidate orchestrator at `/sbin/ordax-portable-init`. It is **not** the default `/init`, and no authorized physical systemd-boot entry points to it. The disposable UEFI proof uses a dedicated loader entry only inside its test media; that does not authorize or prove a real USB boot.

The candidate path is intended only for disposable boot proof through `rdinit=/sbin/ordax-portable-init`. It mounts the ESP read-only, verifies the bootstrap capsule against the initramfs-owned hash, mounts `ORDAX-DATA`, verifies the pinned Stable Base, attaches the ext4 state image, and then evaluates boot slots in this order:

```text
armed candidate (one attempt only)
 -> exact signed offline verification
 -> on failure, reject candidate durably and return to prior slot
current
 -> exact signed offline verification
 -> if invalid, resolve known-good without retargeting slots
known-good
 -> separate exact signed offline verification
 -> if none verifies, enter read-only recovery
```

A structurally incomplete candidate is rejected by the activation-state
owner without discarding a valid previous release. Malformed transaction or
slot identities remain fail-closed. Selection alone cannot authorize boot;
every selected copy must independently pass the canonical exact verifier.

Only after a release passes exact signature/hash verification does the candidate compose the Stable Base overlay, bind the verified `system/` subtree read-only, move all required mounts under the new root and invoke `switch_root` into `ordax-stable-init`.

This does not claim a physically bootable MVP yet. The candidate chain has passed disposable direct-kernel QEMU and non-Secure-Boot OVMF/systemd-boot proof, and canonical public trust is pinned; public physical apply, real USB boot and Secure Boot remain open. The transitional Owner/Development `/init` remains the only boot path physically proven on the target notebook — that is a **historical** proof on that notebook; the **current named candidate** still awaits its physical proof gate (#1932, with named SHA), which is what [USB-DEV-IMAGE](USB-DEV-IMAGE.md) means by "not yet proven".


### Pinned portable-v2 initramfs composition proof

CI proves that one **real bootstrap capsule** and one **real Stable Base** built from the exact source identity are both cryptographically pinned into the same deterministic initramfs candidate before either artifact is trusted by the Portable PID1.

The proof builds the capsule from the exact static release agent, builds the Stable Base from exact-source kernel modules, passes both EROFS artifacts into `bootstrap/initramfs/build.py`, and verifies that the resulting provenance and in-archive SHA-256 check files match the real bytes.

The two fixed-path verification helpers are then exercised in an isolated initramfs root: exact artifacts must pass and single-byte-tampered copies must fail. This proof does not change the default `/init`, does not promote `ordax-portable-init`, does not boot QEMU and does not authorize physical media. Those remain later gates.


### Portable v2 direct-kernel QEMU gate

After the exact-artifact pin composition gate, the next disposable boot proof uses QEMU with the exact OrdaX kernel plus the pinned initramfs candidate and a sparse regular guest disk containing the **final two-partition layout**:

```text
ORDAX-ESP  FAT32
ORDAX-DATA exFAT
```

The disk contains the verified bootstrap capsule and bootstrap-owned CI trust on the ESP, plus the real Stable Base, ext4 persistent-state image and one signed `release-manifest/2` EROFS product release on ORDAX-DATA. The ext4 state owns `current` and `known-good`.

This gate invokes the candidate PID1 explicitly with `rdinit=/sbin/ordax-portable-init`, disables guest networking and requires both the portable PID1 handoff marker and the Stable Base handoff marker. It proves the durable runtime chain without silently changing the default boot path.

This direct-kernel sub-proof is not itself a UEFI proof. A separate UEFI/OVMF gate exercises systemd-boot; neither disposable proof establishes Secure Boot, an authorized public physical boot entry or real USB hardware.

### Portable v2 UEFI/QEMU gate

After the direct-kernel candidate proof, the same disposable final-layout disk is staged with the pinned `systemd-boot` candidate at the standard fallback path `EFI/BOOT/BOOTX64.EFI`, the exact kernel/initramfs and dedicated portable-v2 loader entries. QEMU then boots it through non-Secure-Boot OVMF with networking disabled.

The disposable UEFI workflow has exercised the firmware -> systemd-boot -> exact kernel/initramfs -> Portable PID1 -> Stable Base chain with networking disabled. It does **not** prove Secure Boot, physical USB boot or public promotion. No OrdaX physical-media apply (promotion) path exists after ADR-032; this is about promotion, not the owner-dev disposable-disk writer named above.

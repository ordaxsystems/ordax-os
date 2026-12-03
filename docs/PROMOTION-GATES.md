# Promotion Gates

Status: CANONICAL FOR PROTOTYPE

This repository remains a prototype until every required canonical product gate below is closed with reproducible evidence. A green CI candidate never implicitly authorizes physical-media mutation. Owner/Development evidence is recorded explicitly where it exists, but it must not be reinterpreted as Stable/MVP release proof.

## Gate 0 - Repository foundation

Required:

```text
AGENTS_CONTRACT=PASS
ARCHITECTURE_CONTRACT=PASS
BUILD_AUTONOMY_CONTRACT=PASS
PRODUCT_MODES_CONTRACT=PASS
MINIMAL_USB_CONTRACT=PASS
HOST_INDEPENDENCE_CONTRACT=PASS
PHYSICAL_MEDIA_CONTRACT=PASS
DEVELOPMENT_WORKFLOW=PASS
MIGRATION_LEDGER=PASS
```

Remote control is not a promotion prerequisite unless a later ADR makes it a supported product requirement.

## Gate 1 - Autonomous reproducible build foundation

Required:

```text
CODEX_REQUIRED=NO
LOCAL_DEVELOPER_TOOLCHAIN_REQUIRED=NO
MANUAL_KERNEL_BUILD_REQUIRED=NO
REPOSITORY_BUILD_RECIPE=PASS
UPSTREAM_SOURCE_HASH_VERIFY=PASS
ARTIFACT_PROVENANCE=PASS
ARTIFACT_SHA256=PASS
PORTABLE_BUILD_ENTRYPOINT=PASS
PINNED_BUILD_ENVIRONMENT=PASS
KERNEL_REPEAT_DIGEST_PROOF=PASS
KERNEL_BUILD_ENVIRONMENT_PROMOTABLE=YES
PHYSICAL_KERNEL_AUTHORIZED=NO
```

The historical kernel 6.6.52 environment was pinned by OCI manifest digest, APT snapshot, exact package versions and CA-bundle digest in `docs/contracts/kernel-build-environment.json`. Two independent builds proved identical config, modules and bzImage SHA-256 values **for that historical source**. The signed kernel 6.6.158 adds `gpg` and `gpg-agent` to the same snapshot. Its **independent current-source** repeat proof passed in [run 38094493855](https://github.com/ordaxsystems/ordax-os/actions/runs/38094493855): matching config, kernel and modules digests with authenticated OpenPGP identity. The exact measured results are bound to `repeat_proof` in the canonical environment contract; historical 6.6.52 observations remain separate. No physical write gate is implied. `PHYSICAL_KERNEL_AUTHORIZED=NO` remains a separate physical-media decision and is not changed by reproducibility proof.

## Gate 2 - Reproducible minimal bootstrap source

Current state:

```text
BOOTSTRAP_SOURCE=PASS
MINIMAL_BOOTSTRAP_MANIFEST=PASS_CANONICAL_BYTES_RESOLVED
KERNEL_PROVENANCE=PASS_PINNED_REPEAT_PROOF
INITRAMFS_PROVENANCE=PASS
RELEASE_CHANNEL=PASS
RELEASE_TRUST_POLICY=PASS
RELEASE_TRUST_KEY_MATERIAL=GENERATED_LOCAL_RECOVERY_VERIFIED
RELEASE_TRUST_RECOVERY=PASS_CRYPTOGRAPHIC_OPERATOR
RELEASE_TRUST_LOCAL_ENCRYPTED_BACKUP_COPY=PASS_BYTE_IDENTICAL
RELEASE_TRUST_EXTERNAL_OFFLINE_BACKUP=DEFERRED_BEFORE_BROAD_DISTRIBUTION
REAL_PUBLIC_TRUST_ANCHOR=PASS_PINNED
PRIVATE_SIGNING_KEY_IN_GIT=NO
PRIVATE_SIGNING_KEY_IN_USB=NO
FULL_SYSTEM_PRESEEDED=NO
SURFACE_PRESEEDED=NO
NORMAL_APPS_PRESEEDED=NO
REMOTE_CORE_PRESEEDED=NO
CONTROL_PLANE_PRESEEDED=NO
SSH_PRESEEDED=NO
COMPLETE_SOURCE_PRESEEDED=NO
BUILD_TOOLCHAIN_PRESEEDED=NO
WSL_REQUIRED=NO
QEMU_REQUIRED=NO
```

The trust custody/recovery/rotation policy is defined in `docs/contracts/release-trust-policy.json`; the actual canonical public trust artifact is now pinned and bound into the minimal bootstrap.

The signed trust-transition protocol is implemented and CI-proven as a separate forward-resilience boundary. The cryptographic recovery proof and canonical public-anchor promotion are complete for the first controlled prototype. Independent off-device backup custody is still deferred and remains required before broad public distribution. None of these facts authorizes a physical write; production rotation also remains blocked until stateful device activation and effective-trust selection exist.

## Gate 3 - Two-partition bootstrap-seed provisioning in disposable media

```text
DISPOSABLE_GPT=PASS
PARTITION_COUNT=2
SEPARATE_HOME_PARTITION=NO
FILESYSTEMS=FAT32,EXT4
FILESYSTEM_LABELS=PASS
POST_MATERIALIZATION_HASH_VERIFY=PASS
RAW_PARTITION_BYTES_VERIFY=PASS
PROVISION_VERIFY=PASS
PHYSICAL_WRITE_AUTHORIZED=NO
```

This gate is proven against the capacity-independent **bootstrap seed** through an ephemeral regular RAW representation, exact source artifact staging, GPT/filesystem creation and byte/hash readback. It validates the two-partition bootstrap input only; it does not describe or provide the future complete distribution image and does not authorize a physical write. The former three-partition prepared-media contract and writer were retired under ADR-032; the Portable v2 layout remains an architecture contract and disposable proof target, not an active installation format.

## Gate 4 - Boot artifact and bootstrap proof

Current source/CI and Owner/Development state:

```text
UEFI_BOOT_CONTRACT=PASS
BOOTSTRAP_ENTRY=PASS
NETWORK_BOOTSTRAP_BUILD=PASS
RELEASE_ACQUISITION_ENTRY=PASS
RELEASE_CHANNEL_VALIDATION=PASS
RELEASE_AGENT_SAFE_MATERIALIZATION=PASS
SYSTEM_ENTRYPOINT=PASS
SURFACE_BOOTSTRAP_RUNTIME=PASS
REAL_SYSTEM_BUNDLE=PASS
RELEASE_TRUST_VALIDATION_WITH_EPHEMERAL_CI_KEY=PASS
RELEASE_TRUST_VALIDATION_WITH_CANONICAL_KEY=PENDING
PORTABLE_V4_QEMU_UEFI_BOOT_PROOF=PASS_CI_NON_PHYSICAL
DEVELOPMENT_PHYSICAL_KERNEL_BOOT=PASS_PHYSICAL_DEVELOPMENT_USB
CANONICAL_PHYSICAL_KERNEL_BOOT_PRE_HARDENING=PASS_PHYSICAL_STABLE_MVP_USB
CANONICAL_PHYSICAL_KERNEL_BOOT_CURRENT_MAIN=PENDING_PHYSICAL_RETEST
LEGACY_MEDIA_DEPENDENCY=NO
EMULATOR_SPECIFIC_DEPENDENCY=NO
REMOTE_CONTROL_DEPENDENCY=NO
```

The Owner/Development USB physically boots the pinned kernel path on the target notebook. The first governed Stable/MVP USB also reached real UEFI/kernel boot before the post-boot hardening merged in PR #588. That is valid historical Stable/MVP evidence, but it does not prove the current hardened `main` bytes. The canonical current-main kernel/boot gate therefore remains pending a non-destructive physical retest of a separately authorized future candidate; CI OVMF proof does not substitute for that retest.

## Gate 5 - Host independence and retirement of the OrdaX writer

The OrdaX Creator product, Windows installer, Core, disk-target discovery and physical writer were retired by ADR-032. No replacement OrdaX writer or installer is active.

```text
CREATOR_PRODUCT=RETIRED_ADR_032
CREATOR_CORE=REMOVED_FROM_ACTIVE_SOURCE
ORDAX_PHYSICAL_USB_WRITER=NONE
ORDAX_NATIVE_DISK_INSTALLER=NONE
HOST_POLICY_FORKS=NO
END_USER_KERNEL_TOOLCHAIN_REQUIRED=NO
PHYSICAL_WRITE_AUTHORIZED=NO
```

The existing OS build, boot and release owners remain independent of any media-writing utility. The external writer proposed for a future complete image (Rufus or an equivalent image-writing utility) will only copy the official image bytes to the target selected by the user. It will not become an OrdaX release authority, trust authority, source owner, updater or runtime dependency.

## Gate 6 - Complete official image and external USB distribution

**DEFERRED — NO COMPLETE IMAGE OR ORDA X WRITER AVAILABLE**

The current bootstrap seed is not a full OS installation image. The previous Creator-prepared three-partition USB and its 17-artifact materialization flow are retired. The source-controlled Portable v2/QEMU handoff remains a non-destructive boot/storage candidate; it is not a physically promoted image and does not authorize a USB write.

Product/source requirements that remain applicable to Stable/MVP are independent of the media writer:

```text
INTELLIGENCE_REAL_SYSTEM_CONSUMER=REQUIRED
LOCAL_SESSION_LOCK_POLICY=REQUIRED
LOCAL_SESSION_LOCK_IMPLEMENTATION=REQUIRED
OOBE_PERSISTENCE=REQUIRED
OOBE_LOCALE_COVERAGE=REQUIRED_OR_EXPLICITLY_REDUCED
FILES_DAILY_OPERATIONS=REQUIRED
DIAGNOSTICS_RECOVERY_PRESENTATION=REQUIRED
SUPPORTED_HARDWARE_MATRIX=REQUIRED
SIGNED_RELEASE_V4_WITH_LOCAL_AI=REQUIRED
```

The future distribution contract is documented only in `docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md`. Before an image can be announced or supplied for Rufus, the OS must produce one complete, deterministic and signed image containing the boot layout, exact verified release and initial persistent state. It must pass capacity-safe layout/expansion, manifest/hash binding, disposable-media readback, UEFI boot, first-run health, offline reboot and recovery.

Current distribution state:

```text
CANONICAL_RELEASE_TRUST=PASS_CANONICAL_PUBLIC_ANCHOR_PINNED
COMPLETE_OFFICIAL_IMAGE_AVAILABLE=NO
OFFICIAL_IMAGE_BUILD_AND_PUBLICATION=NOT_IMPLEMENTED
EXTERNAL_WRITER_TARGET=RUFUS_AFTER_IMAGE_VALIDATION
ORDAX_PHYSICAL_WRITER=NONE
ORDAX_NATIVE_INSTALLER=NONE
PUBLIC_PHYSICAL_APPLY=NO
PHYSICAL_WRITE_AUTHORIZED=NO
```

The previous controlled Stable/MVP USB write and its 17/17 artifact readback and pre-hardening UEFI boot remain historical evidence. They do not authorize a new write and do not prove the current hardened `main`. The canonical current-main hardware retest remains a separate pending gate below.

No CI build, QEMU proof, signed release, historical writer receipt or documentation change authorizes a physical operation. The OS release trust, image integrity, target choice and physical writing remain separate responsibilities; the external writer must never be embedded into or reimplemented by OrdaX.

## Gate 7 - Physical notebook bootstrap

Owner/Development, the pre-hardening Stable/MVP proof and the current hardened Stable/MVP source are separate evidence scopes:

```text
DEVELOPMENT_NOTEBOOK_UEFI_BOOT=PASS_PHYSICAL_DEVELOPMENT_USB
CANONICAL_NOTEBOOK_UEFI_BOOT_PRE_HARDENING=PASS_PHYSICAL_STABLE_MVP_USB
CANONICAL_NOTEBOOK_UEFI_BOOT_CURRENT_MAIN=PENDING_PHYSICAL_RETEST
DEVELOPMENT_NETWORK_READY=PASS_PHYSICAL_DEVELOPMENT_USB
CANONICAL_NETWORK_READY=PENDING_PHYSICAL
DEVELOPMENT_GIT_MAIN_REACHABLE=PASS_PHYSICAL_DEVELOPMENT_USB
CANONICAL_RELEASE_CHANNEL_REACHABLE=PENDING_PHYSICAL
CANONICAL_RELEASE_SIGNATURE_VERIFY=PENDING_CANONICAL_TRUST_AND_PHYSICAL
DEVELOPMENT_RESCUE_PATH=PASS_PHYSICAL_DEVELOPMENT_USB
CANONICAL_RECOVERY_PATH=PENDING_PHYSICAL
SSH_REQUIRED=NO
REMOTE_CORE_REQUIRED=NO
CONTROL_PLANE_REQUIRED=NO
```

The target notebook has already booted both the Owner/Development USB and the first governed Stable/MVP USB through real UEFI. The Stable/MVP pass exposed the gaps addressed by PR #588, including physical Wi-Fi readiness, launch/window behavior, first-run layout and production boot presentation. Those observations are retained as pre-hardening product evidence only. Because #588 changes the candidate bytes and boot/runtime behavior, the current `main` still requires a separately authorized physical retest before `CANONICAL_NOTEBOOK_UEFI_BOOT_CURRENT_MAIN`, graphical mode, network readiness, cold-health, recovery or rollback can be promoted.

### Portable v4 canonical bundle reproof — independent/minimal — 2026-12-02

On exact source commit 7edc5c0693222d43a40dbf3538df8b9f91803042, the canonical Portable Release Image Candidate and the Portable/QEMU consumer now produce byte-identical `system.tar` and `system.erofs` after QEMU was aligned with the canonical same-commit Intelligence composition. The [profile-specific reproof record](evidence/portable-v4-qemu-bundle-reproof-2026-12-02.md) binds image run 47002184331 and QEMU run 47002176244.

`system.tar` SHA-256: `8bbfc9ace4af6e3917ce67968db28453882e176228dd9eab4217fe4ea926fdee` (1,087 entries); `system.erofs` SHA-256: `50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727` (6,750,208 bytes). QEMU PID1, v4-to-v3 one-shot fallback, invalid-Ed25519 rollback/read-only rescue, and OVMF/systemd-boot UEFI all passed. Previous source for the one-shot test was the exact PR-base/main merge-base `951eedc3868a1901a7b9a8ea282bd8aed1f679a3`.

**Scope:** this specific QEMU run used the `independent/minimal` Buildroot profile. It is not the `stable-mvp` base proof and does not establish Secure Boot, physical boot, cold-health, physical rollback, canonical signing/publication, or permission to write media. The separate explicit `stable-mvp` run remains tracked independently.


### Portable v4 Stable/MVP reproof — explicit Buildroot profile — 2026-12-02

The exact OS source commit 7edc5c0693222d43a40dbf3538df8b9f91803042 now has a completed explicit independent/stable-mvp QEMU/UEFI proof in [run 47006293142](https://github.com/ordaxsystems/ordax-os/actions/runs/47006293142), artifact 15674752399 (ZIP SHA-256 c949e03aeea3082e1fc0da884fa83520b4b3404af9fa9c98065fd70da9c4ce65). The profile rebuilt the Stable Buildroot base for the current source commit because the component cache had no hit; the verified receipt states reused=false and provenance_rewritten=false. The new Stable Base EROFS is 93,454,336 bytes with SHA-256 38d1f015cb8e1cadf960fa91bd3f715e0bb215e324d7c5ce1abb6aa067d53e34; its original provenance is now bound to the same exact OS commit used for integration.

The same QEMU artifact proves current-slot PID1 boot, the armed v4-to-v3 one-shot failure fallback, invalid-Ed25519 rejection with durable rollback/read-only rescue, and OVMF/systemd-boot UEFI. The QEMU system.tar and system.erofs match byte-for-byte the canonical same-commit Portable Release Image Candidate from run 47002184331: tar SHA-256 8bbfc9ace4af6e3917ce67968db28453882e176228dd9eab4217fe4ea926fdee (1,087 entries) and EROFS SHA-256 50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727 (6,750,208 bytes). This closes the historical QEMU-vs-canonical-image composition mismatch for the exact candidate source commit. The detailed base provenance, receipts and all proof boundaries are in [the Stable/MVP reproof record](evidence/stable-mvp-buildroot-qemu-reproof-2026-12-02.md); the separate independent/minimal proof remains in its own record.

The previous Stable/MVP component remains historical evidence: it was built from 40648486811bd587b2060d639429f4c8196f02b6, then reused by fingerprint for integration commit ef5d4cfa78c01a4224f81746b060a753b6e739ad. Its old EROFS digest is retained in the earlier record; the new build does not rewrite or claim byte identity with that historical component. The new receipt verifies its own exact source commit and hardware/module inputs.

These remain non-physical candidate proofs. secure_boot_proven=false, physical_usb_boot_proven=false, physical_write_authorized=false, public_physical_promotion_allowed=false, and physical_target_device_touched=false. Canonical private-key signing, public publication/materialization, cold-health commit, physical offline boot/recovery/rollback and physical notebook retest remain separate open gates. No USB write was performed or authorized.

### Independent Buildroot Owner/DEV and Stable/MVP evidence — 2026-12-02

The exact source/integration commit ef5d4cfa78c01a4224f81746b060a753b6e739ad now has a successful Owner/Development Buildroot rootfs proof, real Dev Channel consumer validation, measured compressed transport/materialization, and disposable QEMU persistence/recovery proof. The profile-specific evidence is recorded in evidence/owner-development-rootfs-build-2026-12-02.md (Owner run 46991281124, artifact 15668177366) and evidence/stable-mvp-buildroot-qemu-candidate-2026-12-02.md (Stable/MVP run 46991372232, artifact 15668207498).

The Owner rootfs is 57,978,880 bytes; the canonical compressed download is 24,552,080 bytes (57.65% smaller). The production Dev Channel consumer extracted and verified the candidate. The measured additional allocation for download plus staging, while retaining the previous rollback slot, was 83,640,976 bytes on the CI host filesystem. This is not a target-device allocation measurement.

The Owner QEMU run completed first boot, persistent-state second boot, and corrupt-base fail-closed recovery (boot_count=3). A separate Stable/MVP run 46991372232, artifact 15668207498, also completed the three disposable QEMU scenarios. Its Stable Base bytes were reused from verified cache: producer provenance remains bound to build commit 40648486811bd587b2060d639429f4c8196f02b6, while the reuse receipt binds the unchanged component to integration commit ef5d4cfa78c01a4224f81746b060a753b6e739ad.

These are source/CI candidate proofs only. Both QEMU result receipts explicitly keep official Portable v2 equivalence and physical boot false; Stable promotion and physical artifact authorization remain false. They do not prove signed release materialization, target-device allocation/performance, Secure Boot, cold-health, offline physical boot, physical rollback, or authorize USB writes.


### Canonical v4 signing-request scope — 2026-12-02

The checked-in `canonical-v4-signing-request-active.json` and `canonical-v4-publication-request.json` are still bound to the frozen source `03f88eeaf382a59aaefbcf4943d0639d2730741b` and tag `ordax-stable-v4-03f88eeaf382a59aaefbcf4943d0639d2730741b`. Their declared states are `pending-public-assembly` and `pending-explicit-https-publication`; the associated canonical release proof is also for that exact historical source. They are **not** signing/publication requests for the current branch tip `bd08442d06b93d503bcd5b3951d70f0b66b6c57a` or the current code candidate `7edc5c0693222d43a40dbf3538df8b9f91803042`. The bytes also differ: the historical signed proof records `system.erofs` SHA-256 `c17a19d68f02b1f00228707fa991af32e2d63ff6f40dc3ea798a675c6a261145` (7,520,256 bytes), while the current unsigned image candidate is `50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727` (6,750,208 bytes).

This separation is enforced by the workflows: the signed-handoff proof requires the active request source commit and `release-candidate/<sha>` ref to equal the requested frozen source, and verifies operator artifact run SHA/ref; verified publication requires the publication request and active signing request to carry the same source SHA and release tag. A mismatch is a fail-closed rejection. The old request must therefore be preserved as evidence for its own commit, not edited in place or reused for a newer candidate.

For a future current-source release, the new immutable request must be reconstructed from fresh system, Surface and Local AI operator artifacts for one frozen exact commit using `tools/release-operator/build_canonical_v4_request.py`, reviewed through the existing request workflow, and signed only by the external canonical key holder. The current Portable/QEMU reproof artifacts remain unsigned candidates; this section does not authorize signing, HTTPS publication, activation or physical media writes.


## Gate 8 - First canonical network release acquisition and activation

Required:

```text
FIRST_RELEASE_ACQUIRED_AFTER_BOOT=PENDING
RELEASE_MATERIALIZE=PASS_IN_AGENT_TESTS
RELEASE_INTEGRITY=PASS_IN_AGENT_TESTS
ATOMIC_ACTIVATION=PASS_IN_AGENT_TESTS
PORTABLE_V3_ONE_SHOT_ACTIVATION=PASS_CI_DISPOSABLE_FAILURE_FALLBACK
PORTABLE_V3_REJECTED_SHA_PERSISTENCE=PASS_CI_DISPOSABLE_ONE_SHOT
KNOWN_GOOD_PERSISTED=PENDING_PHYSICAL
KNOWN_GOOD_OFFLINE_BOOT=PENDING_PHYSICAL
ROLLBACK=PENDING_PHYSICAL
COLD_HEALTH_COMMIT_PROOF=REQUIRES_PHYSICAL_STABLE_MVP_NO_SYNTHETIC_CI
```

A Stable/MVP release must be tied to an exact source commit and authenticated before activation. The current Portable Stable/MVP path is `release-manifest/4`: the supervisor inspects the signed manifest schema, selects exact v4 materialization/verification, arms the ext4 one-shot candidate, reboots, and commits `current/known-good` only after cold Surface health. A pre-v4 device may still consume v3 during the compatibility window, but once a verified v4 boot is current, a remote v3 manifest is rejected as a schema downgrade. The v4 direct-kernel + OVMF/UEFI handoff with Local AI is PASS_CI. The older v3 disposable proofs remain compatibility/baseline evidence: source `c8c8fe526d03ced7630420cd116dd954b08ef03a` / run `35598937763` proved exact-main current-slot boot, and source `837a99733654943f08a400d6cc3fb28bf84605f8` / run `35607396175` proved the armed one-shot **failure path**: one candidate boot, exact fallback to the previous release on the second boot, persisted `rejected=candidate`, and removal of `candidate` plus `activation-transaction.json`. These CI proofs deliberately do **not** prove cold-health commit, physical `KNOWN_GOOD`, physical `ROLLBACK`, physical USB boot or Secure Boot; those remain separate gates. Cold-health must not be closed by a synthetic CI acknowledgement: the product health path requires the real Cage/Wayland/WebKit/seatd Surface runtime plus the native host heartbeat/health SHA handshake, so the healthy-promotion gate remains a Stable/MVP physical proof. The Owner/Development Git checkout/update path is deliberately not counted as completion of this canonical release gate.

## Gate 9 - Single-source Surface across Web and native

```text
ONE_SURFACE_SOURCE=ARCHITECTURE_PASS
SYSTEM_TO_SURFACE_HANDOFF=PASS
BOOTSTRAP_SURFACE_RUNTIME=PASS
UI_FORKS=NO_BY_CONTRACT
WEB_MODE=PASS_SOURCE_BROWSER_CANDIDATE
NATIVE_GRAPHICAL_MODE=PASS_PHYSICAL_DEVELOPMENT_USB
SAME_COMMIT_VISUAL_CHANGE=PASS_PHYSICAL_DEVELOPMENT_USB
MVP_SURFACE_SMOKE_HARNESS=PASS_SOURCE
MVP_SURFACE_SMOKE_PHYSICAL=PENDING
CANONICAL_STABLE_GRAPHICAL_MODE=PENDING
CAPABILITY_ADAPTER_BOUNDARY=PASS_BY_CONTRACT
```

The Web candidate is exercised against the shared Surface graph, and the Owner/Development USB has physically rendered that shared graphical source with keyboard/mouse interaction on the target notebook. A live-safe UI change and its cleanup were both pulled and visibly applied without reboot on the same notebook, closing the development same-source/same-session visual-change proof. The read-only MVP Surface smoke harness is source-controlled and CI-tested with bounded baseline/after collection, a machine-readable `tour-template`, comparison recomputation and a `finalize` step that fails closed unless all 12 required tour items are PASS and the supplied comparison matches a fresh recomputation. The running Surface publishes a private ephemeral runtime-proof context; the harness resolver now accepts only the verified EROFS/overlay root: `owner-development + verified-erofs-overlay + development` or `stable-mvp + verified-erofs-overlay + canonical-stable-mvp`. Both contexts require the exact runtime SHA-256; Owner/Development evidence remains development-scoped and cannot promote Stable. Stable/MVP no longer requires or mounts a Git repository into the graphical runtime. The automatic smoke also includes configured/applied physical keyboard layout with a same-session stability check. The actual canonical notebook session remains pending, so `MVP_SURFACE_SMOKE_PHYSICAL=PENDING` is still correct. None of these facts substitutes for first canonical Stable/MVP graphical boot proof.

## Gate 10 - Git-driven live incremental development

Current Owner/Development state, with Stable/MVP kept separate:

```text
EDIT_SOURCE=PASS_PHYSICAL_DEVELOPMENT_USB
AFFECTED_TEST=PASS_REPOSITORY
WEB_PREVIEW=PASS_SOURCE_BROWSER_CANDIDATE
GIT_PUSH=PASS
CI_AFFECTED_ARTIFACT_BUILD=PASS_PARTIAL
DEVELOPMENT_DEVICE_GIT_HOT_UPDATE=PASS_PHYSICAL_DEVELOPMENT_USB
DEVELOPMENT_HEALTH_READINESS=PASS_PHYSICAL_DEVELOPMENT_USB
STABLE_DEVICE_RELEASE_OR_DELTA_UPDATE=PASS_SOURCE_PORTABLE_V4_LIFECYCLE_WITH_V3_FALLBACK_BASELINE_PENDING_COLD_HEALTH_AND_PHYSICAL
STABLE_HEALTH_READINESS=PASS_SOURCE_PORTABLE_COLD_HEALTH_MAIN_PENDING_PHYSICAL
FULL_IMAGE_REBUILD_REQUIRED_FOR_NORMAL_SYSTEM_CHANGES=NO
USB_REFLASH_REQUIRED_FOR_NORMAL_SYSTEM_CHANGES=NO
ROUTINE_REBOOT_REQUIRED_FOR_LIVE_SAFE_CHANGES=NO
SSH_REQUIRED=NO
REMOTE_CONTROL_REQUIRED=NO
CODEX_REQUIRED=NO
```

The target Owner/Development notebook has already completed the end-to-end `main -> Git update -> Surface reload -> visible change` round trip and later returned to the original UI through a second live-safe update. Guardian/supervisor health and valid-candidate preflight were also physically exercised. This closes the Git-first **development** loop; it does not make Git an acceptable Stable/MVP user update channel. Stable/MVP release/delta acquisition and its production health/rollback path remain separate pending gates.

## Gate 11 - User continuity Web -> OrdaX OS booted from USB

```text
ACCOUNT_CONTINUITY=CONTRACT_DEFINED
SYNC_POLICY=CONTRACT_DEFINED
WEB_TO_USB_CONTINUITY=PENDING
DEVICE_SECRETS_STAY_LOCAL=PASS_BY_CONTRACT
```

## Gate 12 - Recovery after failure

Agent/unit/disposable tests already prove multiple fail-closed release cases. The bounded Owner/Development rescue/guardian path is also physically proven, but canonical release recovery remains pending. Final canonical evidence includes:

```text
DEVELOPMENT_RESCUE_RECOVERY=PASS_PHYSICAL_DEVELOPMENT_USB
BOOTSTRAP_RECOVERY_WITHOUT_FIRST_RELEASE=PENDING_PHYSICAL
KNOWN_GOOD_PRESERVED=PASS_IN_AGENT_TESTS
OFFLINE_BOOT=PENDING_PHYSICAL
INTERRUPTED_UPDATE_SAFE=PASS_IN_AGENT_TESTS
RELEASE_INTEGRITY_FAIL_CLOSED=PASS
RELEASE_SIGNATURE_FAIL_CLOSED=PASS
```

The physically proven development rescue path is target-bound and deliberately bounded; it is not a generic remote shell and does not close Stable/MVP offline boot, first-release recovery or canonical rollback proof.

## Optional future remote-management gate

Only if Remote Core or another remote-management feature is later adopted as a supported product capability should it receive its own security, authorization and recovery gates. It is intentionally not part of the bootstrap or daily-development critical path.

## Promotion decision

Only after the applicable canonical Gates 0-12 pass may the repository be declared a successor candidate. Owner/Development `PASS_PHYSICAL_DEVELOPMENT_USB` evidence reduces bring-up uncertainty but never substitutes for canonical trust, Stable/MVP media, canonical update/recovery or public-write authorization. In particular, the existence of a tagged unbound native raw-disk backend does not authorize physical mutation. No physical write is permitted while canonical release trust, canonical-trust media proof, public apply reachability, physical artifact authorization or explicit destructive authorization remain open.
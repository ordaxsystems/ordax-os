# Promotion Gates

Status: CANONICAL FOR PROTOTYPE

This repository remains a prototype until every required canonical product gate below is closed with reproducible evidence. A green CI candidate never implicitly authorizes physical-media mutation. Owner/Development evidence is recorded explicitly where it exists, but it must not be reinterpreted as Stable/MVP release proof.

**Authority and freshness.** This document is promotion *policy* plus observed gate state; it is not a receipt. A `PASS`/`PENDING` flag below only promotes a gate when it is backed by a dated receipt or machine-readable contract at the exact revision being promoted (see `docs/CURRENT-STATE.md` and `docs/README.md`). A flag without a traceable receipt, date or source revision must be revalidated against its owning contract/evidence before use and never promotes a gate by itself. When this text conflicts with code, contracts or receipts at the exact revision, the owning contract/receipt prevails and this document must be corrected in the same change.

**Evidence templates (discovery only).** Blank per-gate evidence molds live in [`docs/evidence-templates/`](evidence-templates/) (`gate-<issue>.md`); copy a mold to record a gate run, never fill the mold itself. Templates are not authority and not proof: a filled, dated receipt at the exact revision is what counts, per the paragraph above.

**Channels, not a single queue.** Gates are grouped by the channel they actually block (transversal, Owner/Development USB, canonical Stable/MVP USB, and Web/account continuity). A channel is not blocked by another channel's gate unless a real dependency is stated; Owner/Development proof never substitutes for canonical Stable/MVP proof, and vice versa. "Stable/MVP" and "prototype" are the historical names used by the current contracts until an owner decision migrates them. Desktop/Windows promotion is not covered by these gates; its boundary is the `windows-desktop` profile in `docs/contracts/distribution-profiles.json` and its own owners.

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
MAIN_BRANCH_PROTECTION=PENDING_ISSUE_2011
```

`MAIN_BRANCH_PROTECTION` stays pending until the `main` branch-protection ruleset/required checks exist and are proven in the hosting provider (issue #2011); a candidate promoted from an unprotected `main` does not inherit the contract `PASS` flags above. Revalidate this flag against the provider state at promotion time; this document is not that proof.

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

This gate is proven against the capacity-independent **bootstrap seed** through an ephemeral regular RAW representation, exact source artifact staging, GPT/filesystem creation and byte/hash readback. It validates the two-partition bootstrap input only; it does not describe or provide the future complete distribution image and does not authorize a physical write. The former three-partition prepared-media contract and writer were retired under ADR-032; the Portable v2 layout remains an architecture contract and disposable proof target, not an active installation format. Partition count/geometry authority lives in the physical contracts for each distinct artifact, not in this summary: the bootstrap seed (`docs/contracts/minimal-bootstrap.json`, `docs/PHYSICAL-MEDIA.md`), the Owner/Development image (`docs/USB-DEV-IMAGE.md`, `docs/contracts/owner-usb-dev-image.json`) and Portable v2 (`docs/contracts/portable-usb-v2.json`) are different artifacts even when a layout also has two partitions; do not copy geometry between them.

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
SECURE_BOOT=NOT_CLAIMED_PENDING_EVIDENCE_OR_EXPLICIT_POLICY
LEGACY_MEDIA_DEPENDENCY=NO
EMULATOR_SPECIFIC_DEPENDENCY=NO
REMOTE_CONTROL_DEPENDENCY=NO
```

The Owner/Development USB physically boots the pinned kernel path on the target notebook. The first governed Stable/MVP USB also reached real UEFI/kernel boot before the post-boot hardening merged in PR #588. That is valid historical Stable/MVP evidence, but it does not prove the current hardened `main` bytes. The canonical current-main kernel/boot gate therefore remains pending a non-destructive physical retest of a separately authorized future candidate; CI OVMF proof does not substitute for that retest. UEFI boot proof above does not distinguish Secure Boot on/off and does not claim it: no current OrdaX image is signed for Secure Boot (`docs/SECURE-BOOT.md`), so `SECURE_BOOT` remains not claimed pending independent evidence or an explicit owner support policy that does not overclaim it.

Trust-scope note: Gate 2/Gate 6 record the canonical public anchor as pinned and `AGENTS.md` records the full-bootstrap canonical-trust proof and the signed/materialized v4 release, while `RELEASE_TRUST_VALIDATION_WITH_CANONICAL_KEY=PENDING` above and `CANONICAL_RELEASE_SIGNATURE_VERIFY=PENDING_CANONICAL_TRUST_AND_PHYSICAL` in Gate 7 remain pending. Until the trust owner records which scope the Gate 4 flag covers (CI canonical validation vs. physical canonical verification) with its receipt, neither flag is promoted by the anchor/v4 facts alone; this stays fail-closed.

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

**DEFERRED FOR STABLE/PUBLIC — NO COMPLETE OFFICIAL IMAGE OR ORDAX WRITER AVAILABLE**

This deferral is scoped to the canonical Stable/public channel. The Owner/Development image documented in `docs/USB-DEV-IMAGE.md` exists as an owner tool; it is not a complete official image, not a public release and does not close this gate.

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
SHOWCASE_PROFILES_SMOKE=PENDING_PHYSICAL_ISSUE_807
RELEASE_COMPLIANCE=PENDING_BEFORE_FIRST_PUBLIC_RELEASE
```

`REQUIRED` above is a policy requirement, not observed state: each item still needs its owning contract/receipt and state recorded by its owner before promotion (for example `SUPPORTED_HARDWARE_MATRIX` has no state/owner recorded in this document). The Profiles showcase physical smoke (Pizzaria/3D-printing profiles) remains pending in issue #807. First-public-release compliance (license notices, source-compliance material and software inventory/SBOM) is a separate fail-closed gate owned by `docs/RELEASE-COMPLIANCE.md` (`REQUIRED BEFORE FIRST PUBLIC RELEASE`); closing Gates 0-12 does not waive it.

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

The Web candidate is exercised against the shared Surface graph, and the Owner/Development USB has physically rendered that shared graphical source with keyboard/mouse interaction on the target notebook. A live-safe UI change and its cleanup were both pulled and visibly applied without reboot on the same notebook, closing the development same-source/same-session visual-change proof. The read-only MVP Surface smoke harness is source-controlled and CI-tested with bounded baseline/after collection, a machine-readable `tour-template`, comparison recomputation and a `finalize` step that fails closed unless all 12 required tour items are PASS and the supplied comparison matches a fresh recomputation. The running Surface publishes a private ephemeral runtime-proof context; the harness resolver now accepts only the verified EROFS/overlay root: `owner-development + verified-erofs-overlay + development` or `stable-mvp + verified-erofs-overlay + canonical-stable-mvp`. Both contexts require the exact runtime SHA-256; Owner/Development evidence remains development-scoped and cannot promote Stable. Stable/MVP no longer requires or mounts a Git repository into the graphical runtime. The automatic smoke also includes configured/applied physical keyboard layout with a same-session stability check. The actual canonical notebook session remains pending, so `MVP_SURFACE_SMOKE_PHYSICAL=PENDING` is still correct. None of these facts substitutes for first canonical Stable/MVP graphical boot proof. The development physical `PASS` flags above are historical, dated evidence for the Owner/Development channel only; current graphical stability remains subject to the open blockers #2613 (intermittent WebKitWebProcess segfault; boot-loop/graphical matrix), #2032 (stale Supervisor polling after First Run; fresh witness) and #1932 (offline First Run plus sustained boot on real hardware). None of those issues is closed by the historical `PASS` flags in this gate.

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

The target Owner/Development notebook has already completed the end-to-end `main -> Git update -> Surface reload -> visible change` round trip and later returned to the original UI through a second live-safe update. Guardian/supervisor health and valid-candidate preflight were also physically exercised. This closes the Git-first **development** loop; it does not make Git an acceptable Stable/MVP user update channel. Stable/MVP release/delta acquisition and its production health/rollback path remain separate pending gates. Likewise, this historical development loop does not close the open Owner/Development stability blockers #2613, #2032 or #1932 (see Gate 9); each needs its own fresh physical evidence.

## Gate 11 - User continuity Web -> OrdaX OS booted from USB

```text
ACCOUNT_CONTINUITY=CONTRACT_DEFINED
SYNC_POLICY=CONTRACT_DEFINED
WEB_TO_USB_CONTINUITY=PENDING
REAL_SIGNUP_LOGIN=PENDING_ISSUE_805
ACCOUNT_CLOUD_E2E=PENDING_ISSUE_974
DEVICE_SECRETS_STAY_LOCAL=PASS_BY_CONTRACT
```

`CONTRACT_DEFINED` is not functional proof. Real signup/login (#805) and Account Cloud readiness (auth/sync/storage/quota, #974) are open blockers owned by the Web/account channel, and proven account functionality is a precondition for canonical Stable acceptance; OAuth/MCP consent and account-MCP ownership are tracked by their own owners/issues. State for this gate lives with those owners; this section only records that the contract alone does not promote continuity.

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

Promotion is decided per channel: only after the gates applicable to that channel (transversal gates plus that channel's own gates among Gates 0-12, each backed by dated receipts at the exact revision) pass may that channel be declared a successor/release candidate. No channel waits on another channel's gate without a stated real dependency, and first-public-release compliance (`docs/RELEASE-COMPLIANCE.md`) and the Secure Boot evidence-or-explicit-policy decision remain required before a first public Stable release. Owner/Development `PASS_PHYSICAL_DEVELOPMENT_USB` evidence reduces bring-up uncertainty but never substitutes for canonical trust, Stable/MVP media, canonical update/recovery or public-write authorization. In particular, the existence of a tagged unbound native raw-disk backend does not authorize physical mutation. No physical write is permitted while canonical release trust, canonical-trust media proof, public apply reachability, physical artifact authorization or explicit destructive authorization remain open.
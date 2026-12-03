# Portable v4 canonical bundle and QEMU reproof — 2026-12-02

**Source commit:** `7edc5c0693222d43a40dbf3538df8b9f91803042`.

**Profile in this record:** `independent/minimal`. This proof must not be relabeled as `stable-mvp`.

## Canonical image candidate

Workflow run: [Portable Release Image Candidate](https://github.com/ordaxsystems/ordax-os/actions/runs/47002184331), job `portable-release-image` completed successfully.

- Proof artifact ID: `15669223466`; ZIP SHA-256: `838bcafb8a79d8625c375017dc3df8d770a528002438902f2381451f98a6cfe0`.
- Operator system artifact ID: `15669792606`; ZIP SHA-256: `4f4607da2cc62f9cc2b89baedd5c0237bdd3d99339c08f6f3c62f908a5848e60`.
- `system.tar`: 10,315,264 bytes, 1,087 entries, 9,506,558 extracted bytes; SHA-256 `8bbfc9ace4af6e3917ce67968db28453882e176228dd9eab4217fe4ea926fdee`.
- `system.erofs`: 6,750,208 bytes; SHA-256 `50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727`.
- EROFS build repeated byte-identically inside the image workflow; verify status `candidate-verified`.
- Same-commit Intelligence receipt records 17 source files, source root `system/intelligence`, source SHA-256 `d5214a6fc7137d4f57956b01f27c84359b165f843bd74a4939c55eb7da5b61aa`. No engine/model is embedded by the source-composition action.
- Signing, publication, activation and physical apply remain false.

Both artifacts were downloaded and their ZIP digests recomputed locally; the hashes matched GitHub's artifact digests.

## Portable/QEMU proof

Workflow run: [Portable v2 QEMU Boot Proof](https://github.com/ordaxsystems/ordax-os/actions/runs/47002176244), both impact and `qemu-portable-v2` jobs completed successfully.

- Proof artifact ID: `15672700578`; ZIP SHA-256: `266672dc5981f8adc21c4419142dee50669eaa393d8e48f6c6a887f9fe093f76`; 51,344 bytes.
- The proof ZIP was downloaded and its digest recomputed locally; it matched GitHub's digest.
- The QEMU candidate's `metadata/release-image.json` contains the same `system.tar` SHA-256, size, entry count, extracted bytes, and `system.erofs` SHA-256/size as the canonical image workflow above. This is the post-remediation cross-workflow byte-identity proof.
- QEMU profile: `independent/minimal`; Stable Base candidate SHA-256 `0535f1cc5c1a005338461c112c9e4c59047072aaae963b680db55a91d4e8fe90`. Do not treat this base digest as the Stable/MVP Buildroot profile.
- Kernel SHA-256 `16d1b7a190d7a11f748aa65fa7f6e940a0e7f5c79641f38bb2c98354918ec87f`; capsule SHA-256 `37d1ebe25c61dca6203b919bf3650a3d7a1adfe3afc9462a736b60050bbcd028`; initramfs SHA-256 `2e9eea938f9d54cfffe37d9624ccc743e5c45cc6484407e459789db111b1426d`; Surface runtime SHA-256 `021101527124ab5569c7ad3d9c138aa0a191a91d8b98cf5fa56d67c887484603`; Local AI SHA-256 `6fc19f2a61b67c104019681f15926c59e8b2a8d31b62ce065a9f286484f318e5`.
- Direct-kernel PID1 boot: pass; Surface handoff, Local AI handoff and backend start markers present. First boot did not require network.
- One-shot v4-to-v3 failure fallback: pass. Candidate `7edc5c0693222d43a40dbf3538df8b9f91803042` booted once; previous `951eedc3868a1901a7b9a8ea282bd8aed1f679a3` booted on fallback. The candidate was persisted as rejected, `current/known-good` returned to previous, and candidate/activation transaction files were removed. The previous commit is the exact PR base / `origin/main` merge-base used for this manual dispatch.
- Invalid Ed25519 candidate: pass. The invalid candidate was rejected; previous signed release selected twice; rollback state persisted; read-only, network-disabled rescue entered; disposable guest disk destroyed.
- OVMF + systemd-boot UEFI boot: pass, with the same disk and manifest v4. This is emulated UEFI only; firmware reports `ovmf-non-secure-boot-ci-only`.
- The proof receipts explicitly keep `secure_boot_proven=false`, `physical_usb_boot_proven=false`, `physical_write_authorized=false`, `public_physical_promotion_allowed=false`, and `physical_target_device_touched=false`. Cold-health commit is not proven.

## Interpretation

The historical QEMU-vs-canonical-image bundle mismatch recorded for commit `ef5d4cfa78c01a4224f81746b060a753b6e739ad` is resolved for commit `7edc5c0693222d43a40dbf3538df8b9f91803042`: the canonical QEMU and release-image workflows now assemble the same Surface + same-commit Intelligence bundle and produced byte-identical tar/EROFS outputs.

This record proves `independent/minimal` candidate integration only. The separate explicit `independent/stable-mvp` proof for the same source commit has now also passed and is recorded in [the Stable/MVP reproof record](stable-mvp-buildroot-qemu-reproof-2026-12-02.md). The two profiles remain separately identified; the Stable Base digest must not be inferred from the minimal-profile receipt. Neither run closes canonical signing, public release materialization, Secure Boot, physical USB boot, physical rollback/offline recovery, cold-health, target-device allocation/performance, or physical write authorization.

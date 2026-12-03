# Stable/MVP Buildroot and Portable v4 QEMU/UEFI reproof — 2026-12-02

**Exact OS source commit:** `7edc5c0693222d43a40dbf3538df8b9f91803042`.

**Profile:** `independent/stable-mvp`. This is the explicit Stable/MVP candidate profile, not the `minimal` proof recorded separately in `portable-v4-qemu-bundle-reproof-2026-12-02.md`.

## Workflow and artifact

- Workflow: [Portable v2 QEMU Boot Proof — stable-mvp](https://github.com/ordaxsystems/ordax-os/actions/runs/47006293142).
- Both jobs completed successfully: `Portable v2 QEMU Impact` and `qemu-portable-v2`.
- Proof artifact ID: `15674752399`; ZIP size: 54,328 bytes; SHA-256: `c949e03aeea3082e1fc0da884fa83520b4b3404af9fa9c98065fd70da9c4ce65`.
- The ZIP was downloaded and its SHA-256 recomputed locally; it matches the GitHub artifact digest.
- The QEMU run's exact previous source for one-shot fallback was `951eedc3868a1901a7b9a8ea282bd8aed1f679a3`, the PR-base / `origin/main` merge-base selected by workflow dispatch.

## Stable Buildroot base

The run performed a fresh, pinned `stable-mvp` Buildroot build for the exact current OS source commit. The component cache had a miss; canonical Buildroot source/package downloads were restored, then the rootfs was rebuilt and verified. The subsequent component receipt was verified and cached for future reuse.

- Base profile: `stable-mvp`; base build source commit and integration commit: `7edc5c0693222d43a40dbf3538df8b9f91803042`.
- Buildroot source archive SHA-256: `87aaca4164ea9d5c8085854953018263f7963f07c22e73a2a2185cc98c581c34`.
- Stable defconfig SHA-256: `3798e3da3fd991ebd98fcc22a1b5ee4adc2b2ce923bf3412612c4ad010976787`.
- Wi-Fi hardware fragment SHA-256: `4d5887ad84aa98bcfc21dafc38576825915de3a083b0dc717e56c992dc00b796`.
- Portable handoff BusyBox fragment SHA-256: `3153f71a0cdd09c57043d0aabc94a42047448efd26a892e1f2e896298e347e68`.
- Stable `independent-base.erofs`: 93,454,336 bytes; SHA-256 `38d1f015cb8e1cadf960fa91bd3f715e0bb215e324d7c5ce1abb6aa067d53e34`.
- `rootfs.tar`: 180,439,040 bytes; SHA-256 `8581ea1d7b56e6bdfd1972146fa5bc188cdf346ad65da486427d3eccb7df215b`.
- `rootfs.cpio.gz`: 70,221,267 bytes; SHA-256 `c41354d2e560d8fc5e336bc91f30dec1f1499e6b86b8b04e7706e9967217dd18`.
- Component input fingerprint: `1afa631eec51e4c21c7b641f5de1405ad351137deb5c2968e52da7473d23b1c1`.
- Cache/build receipts: `base_cache_reused=false`, `reused=false`, `provenance_rewritten=false`, `status=verified`. Build provenance remains tied to the exact source commit.
- The previous Stable/MVP artifact (build source `40648486811bd587b2060d639429f4c8196f02b6`) had EROFS SHA-256 `1ab90dfea8e8da8f9e6c923d0821b1334cb8f5ce966c6b790fc802544fb56269`, with the same EROFS byte length. That historical digest is retained in the earlier proof. The current base was rebuilt and has a different digest; no cross-commit byte-identity claim is made.

## Kernel modules and firmware binding

- Kernel: Linux `6.6.158`; vmlinuz SHA-256 `16d1b7a190d7a11f748aa65fa7f6e940a0e7f5c79641f38bb2c98354918ec87f`.
- Kernel modules archive SHA-256: `b8c23a0c04672191a7855249956e0a12f8989ac9b2a5bc9c68f6ccc873f5c81d`.
- The Stable profile selected 13 modules for the declared Wi-Fi dependency closure, including `iwlwifi`, `iwlmvm`, `rtl8xxxu`, `mt76x2u` and `ath9k_htc`, with their dependency closure.
- Firmware coverage and rootfs/module parity receipts were regenerated/verified for this base. Firmware coverage digest: `aed4d83c459a40a613e1de2d6575920c597839ed5bc75e8bf569fa4b5b4c5def`; module-selection digest: `b7ab98200509140c98e331039d1ea0cc291d5fcca896d1bd28d5f8180944fdcb`; module-parity digest: `5be0d0163c08db3f0666ffffc407860ede134a105878a7ba110bcec4f7952f52`.
- The receipts leave `physical_support_claimed=false`; module/firmware presence is parity evidence, not certification of a physical adapter or target device.

## Portable v4 system-bundle identity

The Stable/MVP QEMU artifact and canonical Portable Release Image Candidate both use the same same-commit Surface and Intelligence composition and report identical bundle bytes:

- `system.tar`: SHA-256 `8bbfc9ace4af6e3917ce67968db28453882e176228dd9eab4217fe4ea926fdee`, 10,315,264 bytes, 1,087 entries, 9,506,558 extracted bytes.
- `system.erofs`: SHA-256 `50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727`, 6,750,208 bytes.
- Canonical image workflow: [run 47002184331](https://github.com/ordaxsystems/ordax-os/actions/runs/47002184331), proof artifact `15669223466`, operator artifact `15669792606`.
- Surface source composition: 174 tracked files from the same OS commit; visual source SHA-256 `7944bf422d652acd3a4da1453843e4997b58b7e01d2151d25ef7aafef85d9e98`.
- Intelligence source composition: 17 files; source SHA-256 `d5214a6fc7137d4f57956b01f27c84359b165f843bd74a4939c55eb7da5b61aa`. Engine/model inclusion, activation and physical apply remained false in the composition receipt.
- This re-proves the post-remediation byte identity for both `independent/minimal` and `independent/stable-mvp` QEMU profiles. The system bundle is common; the Stable Buildroot base remains a separate, profile-specific EROFS.

## QEMU and UEFI proof results

All scenarios below passed on disposable QEMU storage, with networking disabled:

1. Direct-kernel PID1 boot with the exact Stable base, kernel, capsule, initramfs, Surface runtime and Local AI runtime; Local AI backend start marker was observed. First boot did not require network.
2. Armed Portable v4 candidate booted once; failure fallback booted the exact prior v3 source `951eedc3868a1901a7b9a8ea282bd8aed1f679a3` once; rejection persisted; `current/known-good` returned to previous; candidate and activation transaction files were removed.
3. Invalid Ed25519 candidate was rejected; the previous signed release was selected twice; rollback persisted; explicit rescue mounted read-only with no network; disposable guest disk was destroyed.
4. OVMF loaded the pinned systemd-boot Portable chain from the same two-partition disk and manifest v4. The UEFI proof reports `qemu_uefi_boot_proven=true`.

Key image digests bound by the proof:
- Stable base: `38d1f015cb8e1cadf960fa91bd3f715e0bb215e324d7c5ce1abb6aa067d53e34`.
- Kernel: `16d1b7a190d7a11f748aa65fa7f6e940a0e7f5c79641f38bb2c98354918ec87f`.
- Capsule: `37d1ebe25c61dca6203b919bf3650a3d7a1adfe3afc9462a736b60050bbcd028`.
- Initramfs: `9455b587f036631fc8de85acbe44e40157732df384bd60f9258545fda20e90a0`.
- Surface runtime: `021101527124ab5569c7ad3d9c138aa0a191a91d8b98cf5fa56d67c887484603`.
- Local AI runtime: `6fc19f2a61b67c104019681f15926c59e8b2a8d31b62ce065a9f286484f318e5`.
- systemd-boot: `17041f6bcdae189a11880c5926d052f60b289dc2ed16b0c9e7aa681bdb592d03`.

## Promotion and physical boundary

All proofs are CI candidate proofs only. They do not prove canonical private-key signing, public release publication/materialization, Secure Boot, physical USB boot, target-device allocation/performance, physical offline boot, physical rollback/recovery, or cold-health commit. The receipts explicitly keep `secure_boot_proven=false`, `physical_usb_boot_proven=false`, `physical_write_authorized=false`, `public_physical_promotion_allowed=false`, and `physical_target_device_touched=false`. No USB write was performed or authorized.

**Conclusion:** the exact current Stable/MVP Buildroot base now has a fresh, provenance-bound build and successful Portable v4 direct-kernel, one-shot rollback, invalid-signature recovery and OVMF/systemd-boot CI proofs. The former QEMU-vs-canonical-image bundle mismatch is resolved for this exact source commit. Stable promotion remains blocked by canonical signing/materialization and all physical/cold-health gates.

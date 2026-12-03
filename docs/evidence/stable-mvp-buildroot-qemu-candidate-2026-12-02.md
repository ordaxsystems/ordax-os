# Stable/MVP Buildroot base candidate and QEMU proof — 2026-12-02

**Result:** PASS for the Stable/MVP independent-base candidate component integration and three QEMU boots (first, persistent restart, corrupt-base recovery). **Not promotable.** This is not a signed Portable v4 release, physical boot, cold-health promotion, Secure Boot proof or USB authorization.

## Exact integration source and CI receipt

- Repository: `ordaxsystems/ordax-os`
- Integration source commit: `ef5d4cfa78c01a4224f81746b060a753b6e739ad`
- Workflow: [Independent Base Experiment — stable-mvp](https://github.com/ordaxsystems/ordax-os/actions/runs/46991372232)
- Job: `buildroot-qemu`, completed successfully.
- Candidate artifact ID: `15668207498`
- Candidate artifact name: `ordax-independent-base-stable-mvp-46991372232`
- Candidate ZIP bytes: 145,405,063
- Candidate ZIP SHA-256: `00bea60c6d878da6dff534ac425fda92aee7e9dfa2b0f153da07d6ef7db5bea5`
- Candidate artifact expiry: 2026-12-09T23:55:40Z
- Reusable Stable component cache artifact ID: `15667972791`, ZIP bytes 217,003,775, SHA-256 `04b225afb894affa8ff08a18e0ce0c8ec4b6b1b350bb9467405361d4092bf73f`, expires 2026-12-09T23:54:59Z.
- Both ZIP digests were downloaded/recomputed locally and match the GitHub digests.

## Buildroot component provenance and reuse semantics

The workflow did not compile the Stable rootfs again in this run: it restored a previously verified component by exact input fingerprint and successfully revalidated its provenance and artifact hashes. This is the intended immutable component-reuse path, not a failed build.

- Profile: `stable-mvp`
- Stable component: `independent-base-stable`
- Component build source commit: `40648486811bd587b2060d639429f4c8196f02b6`
- Current integration source commit: `ef5d4cfa78c01a4224f81746b060a753b6e739ad`
- Component input fingerprint: `e0ad81eac88d653f38f38d1bf0818797afd79b72f846c3bf2f429502d998bddd`
- Component receipt: `status=verified`, `reused=true`, `provenance_rewritten=false`.
- Buildroot source archive SHA-256: `87aaca4164ea9d5c8085854953018263f7963f07c22e73a2a2185cc98c581c34`
- Kernel source version: `6.6.158`; kernel artifact SHA-256: `16d1b7a190d7a11f748aa65fa7f6e940a0e7f5c79641f38bb2c98354918ec87f`.
- Kernel component reuse is independently verified: build source `8f656eb97a0cecca142bbb229776dae7d4b610cd`, current integration source `ef5d4cfa…`, input fingerprint `57edf487607af5760560d9700543142aed81b45f91a0c1a59811ef7554963cf4`, `reused=true`, `status=verified`.

The stable component retains its original provenance; the current OS commit is bound by the separate integration receipt. Do not rewrite the historical component source commit to the integration commit.

## Stable candidate artifacts

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| `independent-base.erofs` | 93,454,336 | `1ab90dfea8e8da8f9e6c923d0821b1334cb8f5ce966c6b790fc80254450bf56269` |
| `rootfs.tar` | 180,439,040 | `6c3233f6b673d72cf60688ec576526442d1018c7614bef7a83331b3f0b50fb84` |
| `rootfs.cpio.gz` | 70,222,178 | `3f1711b0d4ba996960b2f281aee6541d9f7544d821d10a07cd06c52a1a112f90` |
| Kernel `vmlinuz-6.6.158` | 10,576,896 | `16d1b7a190d7a11f748aa65fa7f6e940a0e7f5c79641f38bb2c98354918ec87f` |
| Kernel modules archive | 4,638,720 | `b8c23a0c04672191a7855249956e0a12f8989ac9b2a5bc9c68f6ccc873f5c81d` |

The EROFS is immutable under disposable QEMU COW; its host SHA-256 remained unchanged after the run. The userspace ELF closure examined six files, all static with no dynamic dependencies or program interpreters. The selected kernel closure contains 13 modules. The kernel-module parity receipt lists 159 firmware files and explicitly leaves `physical_support_claimed=false`; these counts are inventory/parity evidence, not device certification.

## QEMU integration result

The candidate was run with a 768 MiB guest in three modes:

1. First boot: read-only EROFS, DHCP, ext4 state created, loopback configured, boot pass. Wall time 10.032 s; guest observation at 6.03 s: 200,628 KiB memory used, 56 processes, CPU busy sample 81%.
2. Second boot: read-only EROFS, DHCP, persistent state retained, loopback configured, boot pass. Wall time 10.398 s; guest observation at 6.06 s: 200,336 KiB memory used, 56 processes, CPU busy sample 80%.
3. Corrupt-base boot: recovery selected EROFS and emitted `ORDAX_INDEPENDENT_PROMOTABLE=NO`. Wall time 8.529 s.

All QEMU exits were zero. The result is `status=pass`, but `direct_kernel_boot_only=true`, `official_portable_v2_equivalence=false`, `physical_boot_proven=false`, and `stable_promotion_authorized=false`. These timings and resource observations are from QEMU, not the target notebook.

## Promotion boundaries

The Buildroot provenance says `status=candidate-build-only`, `signed_release_equivalence_proven=false`, `qemu_boot_proven=false` at the component level (the three-boot result belongs to the separate integration receipt), and `physical_artifact_authorized=false`.

This proof does **not** establish:
- a fresh Buildroot recompilation for the current integration commit (the prior verified component was reused by fingerprint);
- byte-equivalence with the official signed Portable v4 system bundle;
- canonical release signature/envelope, public publication or materialization;
- UEFI/physical USB boot, cold-health, physical rollback/recovery, Secure Boot or hardware support claims.

**Conclusion:** the Stable/MVP profile has a verified, fingerprint-reused Buildroot base and successful QEMU state/recovery integration for the current OS revision. It remains a candidate component. Signed Stable v4 equivalence and all hardware promotion gates stay open.

# Portable v4 system bundle alignment — 2026-12-02

**Status:** HISTORICAL DIVERGENCE FOUND; QEMU WORKFLOW REMEDIATION IMPLEMENTED LOCALLY; POST-REMEDIATION CI PROOF PENDING.

Source commit under review: `ef5d4cfa78c01a4224f81746b060a753b6e739ad`.

## Evidence compared

The QEMU proof and the Portable Release Image Candidate workflow (whose contract scope is mvp-portable-usb-v2-candidate-proof-only) both ran against the same OS commit, but they assembled different release roots. The latter is a V2 candidate bridge: its contract explicitly keeps the Portable boot handoff disconnected, publication disabled and physical writes unauthorized; it is not the signed Stable v4 release.

| Property | QEMU candidate proof | Portable Release Image Candidate (V2 bridge) |
|---|---:|---:|
| Workflow run | `46817071299` | `46994299815` |
| Proof/operator artifact | `15573024987` | proof `15664858922`; operator `15665048684` |
| system.tar SHA-256 | `5b2c066860a78c928f461a0c6a723a3513aa5b36e50520436ce744fce07f8198` | `b23dd4f4649ac027a49e7685e71f5046fe4d901b2d35a64b52d4f7347ffdef91` |
| system.tar bytes | 10,313,728 | 10,315,264 |
| Entries | 1,086 | 1,087 |
| Extracted bytes | 9,506,010 | 9,506,558 |
| system.erofs SHA-256 | `571d85ba3a3a3c3c0a1caebaf278b94e86eb3953ef5cc251046502d03b995e2c` | `9f101d7e56f542b774c2d9d65741eaa05c391e4ae0648cfd85b6b4f181002d2b` |
| system.erofs bytes | 6,750,208 | 6,750,208 |

Both builds were deterministic inside their own workflow. Their output images are **not byte-identical across workflows**.

## Exact cause

The QEMU workflow ran `.github/actions/assemble-surface` and passed `assembled-source` directly to `tools/release-bundle`.

The canonical image workflow runs the same Surface action, then `.github/actions/assemble-intelligence`, which verifies and writes `system/intelligence/source-provenance.json`, then packages `assembled-intelligence`.

The absent receipt is exactly 548 bytes and is the only content difference established by the entry count / extracted-byte comparison: one missing entry, +548 extracted bytes in the canonical tar. The tar archive size differs by 1,536 bytes because of tar block padding. The two EROFS images happen to have equal length but different contents.

This is a release-composition mismatch, not an EROFS non-determinism issue.

## Remediation made in the local checkout

`.github/workflows/portable-v2-qemu-boot-proof.yml` now:
- includes the Intelligence assembly action, source, contract and release-image contract in both push and pull-request path filters;
- invokes `.github/actions/assemble-intelligence` after Surface assembly;
- passes `assembled-intelligence` to the canonical release-bundle builder;
- requires exactly one `system/intelligence/source-provenance.json` entry;
- verifies repository, exact source commit, source root, and that activation/physical apply remain unauthorized;
- emits `QEMU_INTELLIGENCE_SOURCE_SAME_COMMIT=PASS`.

`tests/test_portable_v2_qemu_boot_proof_contract.py` now guards the composition and receipt check. The QEMU and UEFI evidence contracts record that their historical artifact predates this alignment. The historical artifact hashes are preserved; no past proof has been rewritten as if it had included the receipt.

## What remains unproven

The remediation is only in the local uncommitted checkout. The current GitHub runs above used the prior remote commit and therefore do not validate it. A new exact-commit QEMU workflow run is required after this change is committed/pushed. It must show the in-bundle Intelligence receipt and byte-identical `system.tar` / `system.erofs` against the canonical release-image workflow before signed Stable v4 handoff.

This note does not authorize signing, publication, activation, USB writes or physical promotion. Secure Boot, physical boot, cold-health and physical rollback remain separate gates.

# bootstrap/ — map and status

This directory holds the pre-release boot and first-acquisition layer: the
initramfs entrypoint, the verified-release acquisition agent, the base
producers for each channel, and their proof scripts. It is a map, not an
authority: the contract of record for each subtree is its own `source.json`
(where one exists) and its own README (where one exists). Nothing in this
file promotes any subtree.

## Status honesty

Most of this tree is explicitly **candidate, not promotable**. The declared
statuses at the time of writing include
`buildroot-candidate-not-promotable` (`stable-base/source.json`, with
`physical_boot_proven: false` and three open promotion blockers),
`experimental-not-promotable` (`independent-base/source.json`),
`candidate-not-promotable` (`surface-runtime/source.json`),
`candidate-build-defined` (`network/source.json`) and
`source-candidate-not-built-not-activatable`
(`windows-compat-runtime/source.json`). Do not read the presence of build or
proof scripts here as a Stable or physical-boot claim; promotion requires
the blockers in each `source.json` to close, including physical proof.

Known open trust item: the Owner Git manifest v2 signature is **not yet
verified** — `dev-base/ordax-owner-usb-git` accepts it as transport and
reports `signature_status=unverified` (see the comment in that file). It
confers no activation authority, but it must not be described as verified.

## Root files

- `entrypoint` — initramfs entrypoint. Boots the already-selected release
  only after exact offline verification by the release agent; otherwise
  brings up minimum network for first acquisition. On failure it hands off
  to `recovery/entrypoint`, and if that is unavailable it falls back to an
  initramfs shell (see the threat-model comment in the file: physical
  possession of the boot medium implies shell access in that fallback).
- `pinned_busybox.py` — pinned BusyBox acquisition helper.

## Subtrees

| Subtree | Contents (by inspection) | README | source.json |
|---|---|---|---|
| `arch/` | Architecture profiles (x86_64/arm64) and arm64 smoke/image helpers; arm64 is `planned`, guarded against premature claims | – | – |
| `base/` | Firmware policy and Stable runtime layout helpers | – | – |
| `base-update/` | Stage/plan/promote/confirm for base updates, plus `prove_*.sh` staging and activation proofs | – | – |
| `boot-splash/` | Boot splash preparation, framebuffer splash C source, asset lock and versioned media | yes | – |
| `config/` | Product mode and release-envelope channel pointer (the pointer is not an authority; see its README) | yes | – |
| `dev/` | Dev entrypoint | – | – |
| `dev-base/` | Owner Dev channel runtime: init, network, pull/commit/rollback, Owner USB Git import (see the unverified-signature note above) | – | – |
| `independent-base/` | Buildroot-based independent base producer and portable boot proof | yes | yes |
| `initramfs/` | Initramfs producer, portable state/mount C sources and QEMU recovery proofs | – | yes |
| `kernel/` | Pinned kernel producer, candidate pipeline and reproducibility verification | – | yes |
| `local-ai-runtime/` | Local AI runtime build and stream proof | – | – |
| `native-initramfs/` | Native-disk initramfs producer and runtime proof | – | yes |
| `network/` | Minimum network bring-up for first acquisition; Wi-Fi is out of bootstrap scope (`wifi_in_bootstrap: false`) | yes | yes |
| `portable-v2/` | Portable capsule and QEMU/UEFI boot proofs | – | – |
| `recovery/` | Guided recovery entrypoint and state machine | yes | – |
| `release-acquisition/` | Go release-acquisition/verifier agent (`ordax-release-agent`) with in-tree Go tests | yes | – |
| `stable-base/` | Stable base init and its promotion contract/blockers | – | yes |
| `surface-runtime/` | Surface runtime producer and package configs | – | yes |
| `trust/` | Release trust anchor and its handling rules (private key material stays out of the repo) | yes | – |
| `windows-compat-runtime/` | Windows-compat runtime source candidate (not built, not activatable) | – | yes |

## Toolchain notes

- `release-acquisition/go.mod` declares `go 1.27.0`; some CI workflows pin
  `go-version: '1.27.1'`, while others resolve Go via a matrix or
  `go-version-file`. Until a single pin is chosen, treat the workflow
  toolchain as the tested one and the `go.mod` line as the minimum.
- Python producers use `#!/usr/bin/env python3` with no version pin in this
  tree; compatibility currently depends on the runner image.

## Gaps this map does not close

13 of 20 subtrees have no README and 12 of 20 have no `source.json`
(`dev-base/`, `base-update/` and `portable-v2/` are the largest without
either). Adding those contracts is tracked separately; this file only makes
the asymmetry visible. Test coverage is also uneven across subtrees and is
not measured by a coverage gate.

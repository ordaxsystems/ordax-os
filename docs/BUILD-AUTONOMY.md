# Build Autonomy

Status: CANONICAL FOR PROTOTYPE
Revisado em: 2026-12-21 (auditoria documental; revisão documental, sem execução de código/CI).
Não prova: imagem oficial assinada, escrita física em USB ou boot em hardware (ver limites ADR-032 no texto).

## Goal

The OrdaX prototype must be buildable, testable and publishable from repository source without requiring Codex, WSL, QEMU, a developer workstation toolchain, or manual one-off build knowledge.

Codex may assist as an optional engineering partner. It is never a build owner, source authority, release authority, or prerequisite for producing OrdaX artifacts.

## Core contract

```text
CODEX_REQUIRED=NO
LOCAL_DEVELOPER_TOOLCHAIN_REQUIRED=NO
WSL_REQUIRED=NO
QEMU_REQUIRED=NO
MANUAL_KERNEL_BUILD_REQUIRED=NO
REPOSITORY_RECIPE_REQUIRED=YES
REPRODUCIBLE_CI_BUILD_REQUIRED=YES
ARTIFACT_PROVENANCE_REQUIRED=YES
ARTIFACT_SHA256_REQUIRED=YES
```

Each repository owner owns its own source and recipes. In this contract, `ordax-os/main` is the authority for **OS-owned source, Native composition and OS build recipes**; external components retain their canonical owners and enter a candidate through exact verified direct-dependency contracts/locks. CI is an execution environment, not a second source authority.

## Build chain

Target flow:

```text
source commit
 -> repository build recipe
 -> pinned build environment
 -> dependency/source hash verification
 -> build affected artifact
 -> tests/verification
 -> provenance manifest
 -> SHA-256
 -> immutable CI artifact/release candidate
```

A person or AI must not need to remember undocumented commands to reproduce an artifact.

## Kernel

The kernel is not a special manual exception.

The repository must contain or identify:

- exact kernel version;
- official source location/identity;
- expected source archive SHA-256;
- canonical OrdaX kernel config;
- canonical patch set, if any;
- pinned compiler/toolchain environment;
- deterministic build entrypoint;
- expected output names;
- module/firmware packaging rules;
- tests and boot evidence;
- generated provenance manifest.

The developer host does not compile the kernel as a prerequisite. A repository CI runner executes the canonical recipe in a pinned environment.

The active release identity and upstream archive hash are read exclusively from
`bootstrap/kernel/source.json`. The build-autonomy contract references that
source instead of copying its version or checksum. Historical build observations
remain immutable evidence, not another active version authority.

## Pinned build environment

Build tooling must be represented declaratively and pinned strongly enough to avoid "works only on that machine" behavior.

Preferred model:

```text
repository source
 + pinned OCI/container build environment by immutable digest
 + pinned upstream source checksums
 + versioned build scripts/config
```

GitHub Actions is the current automation executor because this repository is hosted on GitHub. The architecture must not depend on GitHub Actions-specific behavior: the same build entrypoint should be runnable by another standards-compatible CI/container executor later.

Linux-based CI may be used to compile the Linux kernel. This is an implementation environment, not a requirement that the OrdaX developer own or configure a Linux/WSL workstation.

## Artifact graph

The build graph is dependency-driven rather than one monolithic pipeline. Canonical classes are:

```text
kernel
initramfs
minimal-bootstrap
shared-system-bundle
public-site
web-client
mobile-client
desktop-client
native-system-release
manifests
```

The composed product graph may feed several delivery modes, but those delivery artifacts remain independently selectable. “One product” does not require one Git repository or identical HEADs; each candidate records compatible component provenance. The public product portal is also a separate artifact: a change under `sites/public/` must not rebuild the kernel, bootstrap, shared system bundle or product clients. A shared Surface change may legitimately rebuild all applicable product modes; it must not rebuild the kernel. A mobile-adapter-only change must not rebuild unrelated Web/Desktop/native targets. A kernel change may rebuild the dependent bootstrap, but not client modes.

`docs/contracts/build-autonomy.json` version 2 records the dependency relationships and the following scaling rules:

- affected-build selection follows the artifact dependency graph;
- CI path filters are only an optimization and never become dependency authority;
- shared contract changes trigger cross-mode validation;
- unrelated rebuilds are architectural regressions, not an accepted cost of growth;
- missing a required dependent build is also an architectural regression;
- dependency cycles are forbidden;
- new artifact classes require a provenance owner;
- caches may accelerate a verified build but may not replace verification.

The Independent Surface EROFS cache uses a content-addressed **semantic build
fingerprint v2**. It hashes the Surface builder and graphical defconfig in full,
plus the exact Buildroot tarball version/URL/SHA-256 and Linux **headers version**
from their canonical source contracts. Unrelated network/Wi-Fi profiles,
kernel archive signature metadata and Base rollout flags do not change the
compiled WebKit runtime, and therefore no longer invalidate that EROFS cache.
Changing the actual Buildroot archive, kernel header version, graphical config,
or builder implementation invalidates it. The source contracts must still be
present, canonical and parseable; a cache hit is never permission to skip
artifact SHA-256, provenance or QEMU/physical release gates. The producer
environment identity remains pinned and separately checked.

The canonical producer tries the exact GitHub cache, R2 and a verified artifact
from a trusted producer run before compiling. The GitHub artifact handoff can
cross hosted runner image versions. Verification and durable publication use the
fingerprint recorded by the original producer. The fast cache is populated only
when its lookup fingerprint matches the verified artifact.

On a miss, the default hosted runner compiles with a bounded build and reuses
cached downloads and compiler results. Its Buildroot output tree is disposable.
A configured persistent Linux producer on canonical main retains the verified
Buildroot output tree per fingerprint and can resume unfinished packages. Public
PRs use hosted runners. The producer logs compiler cache hit and miss counters
before and after compilation.

The Creator application, media Core and physical writer were retired by ADR-032. No Creator-specific CI producer, release channel, packaging job, or rolling USB freshness check remains active.

Owner/Development Git Pull continues only on media that already exist. The installed ordax-pull updates the canonical checkout and hands health, activation and rollback to the existing Supervisor. It does not create new media or depend on a Windows installer.

The first-media distribution direction is one complete, reproducible, signed official image written by an external utility such as Rufus. It is not implemented yet. The one structural proposal is docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md. The bootstrap seed and disposable RAW/QEMU tests are not a full distribution image.

Portable/QEMU CI remains a non-destructive proof of the source-owned boot handoff. No impact classifier may treat it as proof of physical USB installation or physical media authorization.

This lets future targets and features be added without turning every commit into a kernel/full-product rebuild. The `public-site` artifact is built by `site/scripts/build.py` from `site/public/` (per its contract in `docs/contracts/public-site.json`; there is no `tools/public-site/build.py`); it is intentionally distinct from the `web-client` product mode.

## Native system release assembly

The `native-system-release` is not identical to a raw copy of the shared `system/` tree. Some privileged Native capabilities require prebuilt host executables that browsers and shared JavaScript must never implement directly.

Those binaries are assembled through the repository-owned recipe:

```text
tools/native-release-assembly/build.py
```

The recipe copies the canonical shared `system/` source into an isolated temporary tree, cross-compiles only explicitly contracted Native helper packages, records their hashes/provenance, and hands the staged tree to the existing deterministic release bundler. No generated helper is committed into `system/`, no compiler is required on the end-user device, and no helper escapes the signed `system.tar` release boundary.

## Release provenance

Every boot-critical generated artifact must have machine-readable provenance containing at least:

```text
source_commit
recipe_version_or_path
upstream_source_identity
upstream_source_sha256
toolchain_identity
build_environment_identity
artifact_sha256
build_timestamp_or_reproducible_epoch
```

Where reproducible byte-for-byte builds are practical, they are preferred and should be tested. Where they are not yet byte-reproducible, provenance and integrity must still be explicit.

## ChatGPT / AI operating model

Any capable repository agent should be able to:

```text
read canonical docs
 -> edit source/config/build recipes
 -> commit/push main
 -> observe CI
 -> inspect failures
 -> correct source
 -> validate produced artifacts and hashes
```

No step in this loop may require Codex specifically.

Codex can still be useful for optional parallel review, hardware-local investigation, or a second opinion. Results from Codex become evidence only after they are represented or verified through canonical repository contracts.

## Physical boundary

Repository/CI autonomy does not mean a cloud agent can physically press keys, change firmware settings, or write a USB attached to a user's computer without an authorized device-side/host-side tool.

No OrdaX physical-media writer or installer exists after ADR-032. A future complete image may be written with an external tool only after the OS release pipeline proves the full signed image, readback, boot and recovery.

Therefore:

```text
SOURCE_AND_BUILD_AUTONOMY=YES
CODEX_DEPENDENCY=NO
USER_LOCAL_BUILD_DEPENDENCY=NO
PHYSICAL_DEVICE_ACTION_STILL_REQUIRES_AUTHORIZED_LOCAL_EXECUTION=YES
```

## Failure rule

If CI is unavailable, source must remain reproducible from the versioned build recipe in another compatible container executor. CI availability must not redefine source truth.

## Direct dependency and transitive composition

- A producer builds and validates its own artifact/source.
- A composition owner selects the exact compatible revision or verified artifact of its direct dependency.
- A downstream delivery owner consumes the composed candidate and provenance instead of reopening all transitive source dependencies.
- An unchanged upstream artifact is reused by identity/hash. Rebuilding it only because another repository changed is not valid work.
- A Surface-only change does not compile kernel/USB. OS adoption of a new Surface revision runs applicable composition gates. Desktop packaging runs when a new Desktop candidate is requested.

## Desktop/Web independent of physical image distribution (2026-11-30)

This is an artifact and release gate boundary, not a product fork:

- **Desktop Windows:** Electron/NSIS remains owned by desktop/. Desktop consumes exact, provenance-bearing OS composition from the same commit. It never builds a USB image, Buildroot, kernel or initramfs for a Windows-only change.
- **OrdaX Web:** system/composition/web/ consumes the canonical Surface Web/Chromium source. It does not consume OS boot artifacts or a physical installation image. Shared Account/Platform semantics remain authoritative; no shadow backend is allowed.
- **OS Native runtime / USB boot:** system/composition/native/, adapters/native and adapters/web remain OS runtime owners. Changes to them require their current source/contract tests and applicable disposable boot proof. No physical writer or Creator proof exists after ADR-032.
- **CI ownership:** docs/contracts/build-autonomy.json#client_build_independence and the current independent Surface/Site impact tools define the client-only skip rules. The retired tools/ci/creator_owner_impact.py and the relevant client/Portable impact tests are not active authorities. Unknown or mixed changes remain fail-closed and must not skip relevant owner tests.

The OS owns runtime composition and release assembly. A signed runtime release is not a Native disk installer or a USB image. Distribution media remains deferred by ADR-032 and the single image + Rufus proposal.

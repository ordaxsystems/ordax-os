# CI — canonical Surface build/cache contract

Status: ONE PRODUCER, SOURCE-VERIFIED CONSUMERS
Revisado em: 2026-12-21 (auditoria documental; revisão documental, sem execução de código/CI).
Não prova: reuso de objeto em cache/R2, imagem de distribuição completa, escrita USB ou boot em hardware.

## Ownership

`bootstrap/surface-runtime/` is the only producer of the verified Surface EROFS. The exact source identity is computed by `tools/ci/independent_surface_component_cache.py` from the builder, Buildroot source/configuration, kernel headers and pinned environment.

The canonical producer workflow is `.github/workflows/independent-surface-runtime.yml`. Both it (on `main`) and `dev-base-channel.yml` compile through `.github/workflows/surface-compile-attempt.yml`. The artifact is consumed only after its SHA-256, source commit, provenance and manifest are checked by the receiving OS build/proof.

## Cache policy

1. Try the exact GitHub cache fingerprint first.
2. Reuse an immutable R2 object only when its fingerprint and SHA-256 match.
3. Reuse a verified artifact from the canonical producer run when it binds the exact producer commit.
4. Build only on a cache miss or when the fingerprint changes.
5. Never restore by a loose prefix or re-label an artifact from another source commit.

The producer builds in a bounded environment, restores the original Buildroot configuration, emits provenance and verifies the resulting EROFS before publishing. Cache hits do not skip verification.

## A cold build spans several jobs

A cold Surface (host and target LLVM, then WebKitGTK) needs more than six hours on a hosted runner, the limit of one job. `surface-compile-attempt.yml` is one bounded attempt; callers chain two or three. Rules:

- Every attempt compiles in the same absolute workspace, `$RUNNER_TEMP/ordax-independent-surface-build`. Absolute paths reach the compiler, so a random workspace turns every restored object into a miss.
- An attempt that runs out of the builder's own time budget saves its compiler cache and reports `ready=false`; the next one continues. Any other failure stops the chain.
- The compiler cache is saved for unfinished builds, and once (`-complete`) for a finished one. It is capped at 3 GiB. It speeds up compilation and never vouches for artifact bytes.
- The Base job only restores and verifies. It never compiles the Surface.

The kernel configuration, patches and modules are not Surface inputs. The kernel **version** is: Buildroot builds the toolchain against that version's headers.

A push that changes no Base bytes still publishes when `main` owes one (a failed or replaced earlier run). `tools/ci/dev_base_publication_debt.py` asks the resolver the devices use.

## Symbol sidecar (optional evidence)

The shipped EROFS keeps the Buildroot default stripped libraries; the defconfig is never switched to a debug/strip-off profile for diagnostics, because that would change the artifact the gates prove. When the producer build is invoked with `build.py build --symbol-sidecar`, the builder additionally retains the unstripped copies of the crash-relevant libraries (WebKitGTK, JavaScriptCore, Mesa, libstdc++) from the same build's staging tree as `surface-symbol-sidecar.tar` plus a `surface-symbol-sidecar.json` manifest, each library verified by GNU build-id against the stripped bytes that shipped and keyed to the provenance `rootfs_tar_sha256` and image digest. The cache manifest binds the sidecar digests under the component's input fingerprint when one is present; a component without a sidecar keeps exactly its historical shape, the strict artifact set remains {EROFS, provenance.json}, and no consumer is required to fetch the sidecar. It exists so a core dump rescued from a proof guest can be symbolicated host-side; it is evidence, never part of the image or of any verdict.

## Consumers

The Surface artifact may be consumed by:
- the Native system release pipeline;
- the Portable v2 disposable QEMU/UEFI proof;
- other OS-owned composition steps that pin the exact verified source artifact.

No Creator or physical-media producer consumes this artifact. The retired Creator workflow is not a producer, consumer or cache owner.

## CI impact

Changes to the Surface builder, graphical defconfig, Buildroot source pin, kernel-header version or producer environment invalidate the Surface cache and require the producer gate. Documentation or unrelated UI-only edits do not rebuild Surface.

Portable/QEMU impact remains governed by its own classifier. An artifact from this cache is not proof of a complete distribution image, physical USB write, hardware boot or recovery. Those gates remain deferred by ADR-032.

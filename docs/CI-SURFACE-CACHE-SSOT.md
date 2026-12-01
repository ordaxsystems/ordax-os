# CI — canonical Surface build/cache contract

Status: ONE PRODUCER, SOURCE-VERIFIED CONSUMERS

## Ownership

bootstrap/surface-runtime is the only producer of the verified Surface EROFS. The exact source identity is computed by tools/ci/independent_surface_component_cache.py from the builder, Buildroot source/configuration, kernel headers and pinned environment.

The canonical producer workflow is .github/workflows/independent-surface-runtime.yml. The artifact is consumed only after its SHA-256, source commit, provenance and manifest are checked by the receiving OS build/proof.

## Cache policy

1. Try the exact GitHub cache fingerprint first.
2. Reuse an immutable R2 object only when its fingerprint and SHA-256 match.
3. Reuse a verified artifact from the canonical producer run when it binds the exact producer commit.
4. Build only on a cache miss or when the fingerprint changes.
5. Never restore by a loose prefix or re-label an artifact from another source commit.

The producer builds in a bounded environment, restores the original Buildroot configuration, emits provenance and verifies the resulting EROFS before publishing. Cache hits do not skip verification.

## Consumers

The Surface artifact may be consumed by:
- the Native system release pipeline;
- the Portable v2 disposable QEMU/UEFI proof;
- other OS-owned composition steps that pin the exact verified source artifact.

No Creator or physical-media producer consumes this artifact. The retired Creator workflow is not a producer, consumer or cache owner.

## CI impact

Changes to the Surface builder, graphical defconfig, Buildroot source pin, kernel-header version or producer environment invalidate the Surface cache and require the producer gate. Documentation or unrelated UI-only edits do not rebuild Surface.

Portable/QEMU impact remains governed by its own classifier. An artifact from this cache is not proof of a complete distribution image, physical USB write, hardware boot or recovery. Those gates remain deferred by ADR-032.

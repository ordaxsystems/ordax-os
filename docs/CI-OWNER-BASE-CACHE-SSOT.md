# Owner/Development Base — verified component cache

Status: SOURCE/BUILD CACHE POLICY FOR EXISTING DEVELOPMENT RUNTIME
Revisado em: 2026-12-21 (auditoria documental; revisão documental, sem execução de código/CI).
Não prova: cache hit/miss, imagem USB, boot físico ou qualquer gate de CI executado.

## Single technical owner

- Producer: `bootstrap/independent-base/build.py --profile owner-development`.
- Source inputs/fingerprint: `tools/ci/portable_component_cache.py`, component `independent-base-owner`.
- Consumers: `.github/workflows/independent-base-experiment.yml` and `.github/workflows/dev-base-channel.yml`.
- One cache key: `ordax-portable-component-v1-<runner.os>-<runner.arch>-independent-base-owner-<fingerprint>`.
- Cache is exact-key only. No restore-keys fallthrough to other inputs or the minimal profile.
- The fingerprint includes Owner helpers, firmware/modules installer, kernel build and Kconfig, Buildroot configuration/scripts, upstream pins and the pinned execution environment.

## Acceptance on a cache hit

1. Restore only the complete artifact set with its original provenance.
2. Re-run `bootstrap/independent-base/build.py verify` against the current checkout.
3. Re-run `tools/ci/portable_component_cache.py verify --component independent-base-owner`.
4. Verify source commit, integration commit, hashes, profile and immutable producer provenance.
5. Continue through the applicable QEMU, first/second boot, rollback and signature gates. Cache reuse never skips functional validation.

## Miss or corruption

- Exact cache miss: Buildroot runs, produces provenance for the current commit, and is verified before save.
- Invalid cache content/manifest/profile/fingerprint: fail closed.
- Logs report cache hit/miss and the reason for a miss.
- Documentation and test-only changes do not participate in the Base fingerprint; changes to installed scripts, toolchain/kernel/Kconfig, modules, firmware and build profile do.

The separate Surface EROFS cache is defined by `docs/CI-SURFACE-CACHE-SSOT.md`. This document does not add a second owner for that artifact.

No cache or workflow in this document produces, writes or publishes a USB installation image. The initial official-image + external-writer path remains deferred by ADR-032.

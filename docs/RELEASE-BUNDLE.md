# Release Bundle Contract

Status: CANONICAL TOOLING CONTRACT — V1 LEGACY + PORTABLE V4 MVP PATH; RELEASE PUBLICATION STILL EXPLICIT

OrdaX release acquisition v1 consumes exactly one signed artifact:

```text
system.tar
```

The archive materializes the normal post-bootstrap system under:

```text
/ordax/releases/<commit>/system/
```

The bootstrap activates that immutable release through `/ordax/current` only after the signed manifest, artifact hash, archive structure and materialized tree pass verification.

## Bundle source contract

The bundler receives a source root containing `system/` and emits a new `system.tar`. For the Native product release, that source root is prepared by `tools/native-release-assembly/build.py`: it starts from the canonical shared `system/` source and injects only explicitly contracted, prebuilt Native release tools plus their provenance. The bundler itself remains platform-neutral and does not compile or invent Native content.

### Same-commit Surface assembly (canonical source)

The visual UI and Workspace are tracked in `ordaxsystems/ordax-os/main` under
`system/surface/ui/` and `system/surface/workspace/`. The contract
[`docs/contracts/surface-source.json`](contracts/surface-source.json) enforces
`same-commit` and `tracked-git-blobs-only`.

`tools/surface-source/assemble.py` verifies and stages committed visual blobs from
the **same OS Git revision**, writing the Surface provenance receipt. The result
feeds the existing release-bundle, Native and portable EROFS builders. No
external clone, independent Surface pin or parallel publisher is introduced.

Staging does not authorize activation: signature, integrity, health, rollback,
promotion and physical-write gates remain unchanged.

Required:

- `system/` is a real directory with mode `0755`;
- `system/entrypoint` exists, is a non-empty regular file and has mode `0755`;
- directories are `0755`;
- regular files are `0644` or `0755`;
- symlinks, hardlinks, devices and other special file types are forbidden;
- the output archive cannot be created inside the source `system/` tree;
- existing output is never overwritten.

The release acquisition agent independently enforces the same runtime safety boundary when extracting the archive. The bundler does not replace device-side verification.

## Determinism

`tools/release-bundle` normalizes archive metadata so identical input bytes, paths and modes produce byte-identical output:

- lexical path order;
- uid/gid `0`;
- empty user/group names;
- timestamp fixed to Unix epoch;
- no host-specific ownership metadata;
- canonical modes preserved;
- USTAR archive format.

CI builds the tool for Linux and Windows and proves two independent bundle invocations are byte-identical.

## Portable USB v2 EROFS compatibility bridge — retained, not target architecture

The durable USB architecture needs a compressed read-only filesystem image, while the signed release protocol v1 remains immutable for compatibility. The following bridge is therefore retained **only for legacy v1/v2 consumers and regression coverage**; it is not the Stable/MVP target architecture:

```text
canonical system/
 -> tools/release-bundle policy
 -> deterministic system.tar
 -> portable-release-image builder
 -> deterministic system.erofs candidate
```

`system.tar` remains the only artifact accepted by `release-manifest/1`, the v1 signer and the current acquisition agent. The EROFS candidate does **not** silently become a v1 release artifact.

`tools/portable-release-image/build.py` first revalidates the normalized tar metadata boundary, then creates `system.erofs` with fixed timestamp, fixed filesystem UUID, root ownership and LZ4 compression. CI must build the image twice and require byte-identical output, then run EROFS integrity verification.

This candidate does not publish, sign, activate or authorize physical media. The newer v4 path below is the Stable/MVP release architecture; do not infer a future design requirement from this retained v1 bridge.

**Bridge owner:** `ordaxsystems/ordax-os` release protocol/bundle tooling. **Removal condition:** remove this bridge only after every supported acquisition, rollback and compatibility path has stopped consuming `release-manifest/1` + `system.tar`, and tests/contracts prove no live v1 consumer remains. Until then it may be maintained for backward compatibility, but it must not gain new product responsibilities or become a second release authority.

## Portable v4 Stable/MVP path

The current USB Stable/MVP path no longer treats the v1 tar bridge as the final
portable release identity. It uses `prototype-ordax.release-manifest/4` and binds
three exact read-only images:

```text
system.erofs
native-surface-runtime.erofs
local-ai-runtime.erofs
```

The third artifact is content-addressed and tied to the canonical
`ordax.local-ai/1` source lock/model identity. The v4 signer, release-acquisition
agent and Stable boot handoff all validate this schema without changing v1/v2/v3
semantics. Repository CI already proves real-byte v4 materialization with an
ephemeral test key; that proof is intentionally non-promotional.

The canonical Stable/MVP release still requires the matching external private key
for `bootstrap/trust/release-ed25519.json`. That key remains outside Git. A
canonical signature does not itself activate a release or authorize writing a
physical device.

## Release boundary

This tooling does not publish a GitHub Release and does not sign a release envelope by itself.

The current portable MVP pipeline is:

```text
verified OS composition + pinned external/native/runtime inputs
 -> deterministic system.erofs
 -> deterministic native-surface-runtime.erofs
 -> deterministic local-ai-runtime.erofs
 -> release-manifest/4 tied to exact source commit and AI source lock
 -> external canonical Ed25519 signing boundary
 -> release-envelope/1
 -> canonical HTTPS artifact channel
 -> materialize-portable-v4 + verify-portable-v4-exact
 -> disposable boot proof
 -> separate physical-write authorization gate
```

The legacy `system.tar -> release-manifest/1` path remains documented and
verified for compatibility; it is not the target Stable/MVP portable release.

A production release must not be published until the canonical public Ed25519 trust anchor has an explicitly owned private key outside Git and the release-signing gate validates that the external private key matches that trust anchor.

## Current state

```text
RELEASE_BUNDLE_TOOLING_IMPLEMENTED=YES
DETERMINISTIC_SYSTEM_TAR_CONTRACT=YES
DEVICE_SIDE_SAFE_EXTRACTION_IMPLEMENTED=YES
PORTABLE_V4_RUNTIME_ARTIFACTS=PASS_SOURCE_CI
CANONICAL_RELEASE_TRUST_RESOLVED=YES
CANONICAL_SIGNED_STABLE_V4_CANDIDATE_03F88EEA_MATERIALIZATION=YES_2026-10-11
CANONICAL_SIGNED_STABLE_V4_MATERIALIZATION=YES_2026-10-11_CANDIDATE_03F88EEA
CANONICAL_STABLE_PROMOTION=NO
PRODUCTION_RELEASE_PUBLISHED=NO
PHYSICAL_USB_WRITE_EXECUTED=NO
```

Materialization above refers only to the frozen candidate `03f88eea…` verified from its HTTPS prerelease on 2026-10-11 (`docs/evidence/canonical-v4-release-proof.json`, `canonical_materialization_verified=true`); it is not Stable promotion, activation or a physical write.

`system/` is the **composed OS release tree** assembled from OS-owned bytes plus exact verified external component revisions; it is not the universal Git source of the product. The presence of bundle tooling must not be interpreted as a completed OrdaX release.

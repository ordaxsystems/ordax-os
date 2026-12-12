# Release Pipeline Contract

Status: CI PROOF ONLY — NOT A PRODUCTION RELEASE OR PHYSICAL AUTHORIZATION

The release pipeline is intentionally split into small owners with independent validation. OS runtime assembly is a build-time composition owner, not a new runtime channel:

```text
shared system source + pinned Native/Surface/AI inputs
 -> deterministic system.erofs
 -> deterministic native-surface-runtime.erofs
 -> deterministic local-ai-runtime.erofs
 -> tools/release-manifest (release-manifest/4)
 -> tools/release-signing + canonical public trust + external canonical private key
 -> release-envelope/1
 -> bootstrap/release-acquisition materialize-portable-v4
 -> verify-portable-v4-exact
 -> Stable boot handoff with read-only Surface + AI runtime mounts
 -> disposable boot proof
 -> non-physical release proof (no media writer)
```

The v4 signed-handoff publication staging boundary is documented in [`docs/CANONICAL-V4-PUBLICATION-STAGING.md`](CANONICAL-V4-PUBLICATION-STAGING.md). It is a derived, read-only admission plan and does not publish, activate or authorize physical media by itself.

The v1 `system.tar` pipeline remains supported as a legacy compatibility path and
is not silently reinterpreted as v4.

## OS runtime release assembly

The OS owns the Native services and execution source under `system/`; the shared **visual** source is tracked in `ordaxsystems/ordax-os/main`. The source assembly step `tools/surface-source/assemble.py` creates a disposable `system/` tree by preserving the same OS commit and verifying its tracked visual UI/Workspace blobs (see `docs/contracts/surface-source.json`). Native-only prebuilt executables required by the OS runtime capability boundary are then injected into this **same staged tree** by `tools/native-release-assembly/build.py --system-source .../system` before bundling. The Native assembler rechecks the same OS commit identity and every visual source byte against the assembly receipt.

The OS runtime release assembly adds one contracted binary:

```text
system/bin/ordax-runtime-component-channel
```

The runtime-component signature verifier and activation-state owner supports the `component-slot` path; it has no component publishing authority and receives no private signing key. The Native installation target helper was retired under ADR-032.

CI cross-compiles both as static `linux/amd64` binaries, records SHA-256/size/mode/source package/source commit in `system/.ordax/native-release-tools.json` (generated inside the signed bundle, not a source-tree file), proves repeat-byte identity across two independent assemblies, and then the ordinary deterministic bundler includes those bytes in the same signed `system.tar`.

There is no separate helper download channel and no compilation on the user's device. Because both helpers are inside `system.tar`, their executable bytes are covered by the same whole-system release manifest hash and Ed25519 envelope. Runtime-component package authenticity remains a separate component-trust domain; the whole-OS signature does not authorize a component package. No Native disk installer or physical APPLY path exists. Component publication remains separately unauthorized.

## CI integration proof

`.github/workflows/area-tests.yml (area: release-pipeline)` composes the real tools against an isolated temporary system fixture. It proves:

```text
SOURCE_TO_BUNDLE=PASS
BUNDLE_TO_MANIFEST=PASS
MANIFEST_TO_SIGNED_ENVELOPE=PASS
SIGNED_ENVELOPE_TO_AGENT=PASS
```

The workflow uses a CI-only ephemeral Ed25519 key. The private key exists only under the runner temporary directory, is removed before completion and is never uploaded. A separate Local AI candidate gate also proves release-manifest/4 signing, loopback-HTTPS acquisition, exact materialization and byte identity of the real AI EROFS without using the canonical private key.

The proof deliberately does **not**:

- create or rotate the canonical release key;
- satisfy `bootstrap-release-trust`;
- publish a GitHub Release;
- move the canonical `latest` release pointer;
- authorize a physical-media APPLY path;
- write or repartition physical media.

## Production boundary

Production release publication remains blocked until all of these are true:

```text
CANONICAL_SYSTEM_RUNTIME_COMPLETE=YES
CANONICAL_RELEASE_TRUST_RESOLVED=YES
SIGNER_PRIVATE_TRUST_MATCH=PASS
RELEASE_ARTIFACT_IDENTITY=PASS
RELEASE_ENVELOPE_VERIFY=PASS
PUBLICATION_POLICY=PASS
```

The temporary CI system fixture is only a protocol fixture. It is not the OrdaX product runtime and must never be promoted as a user release.

## Intelligence SSOT in the Native release CI

The canonical release workflow now composes the pinned external Surface source and then the same-commit OS Intelligence module, including its technical inference builder before Native assembly. The OS-owned reusable action `.github/actions/assemble-intelligence` invokes the same-commit verifier, not a second package manager or updater. Both Native assemblies and their later verifications **require** `--require-intelligence`.

The ordinary deterministic `system.tar` test asserts full byte identity between independent builds; the tar contains the pinned Intelligence blobs, exactly five OS public-contract wrappers in place of their previous implementation bodies, and both source and Native provenance with inactive authorization. OS remains canonical for Identity, Account, Memory, Space, signatures, model selection, Supervisor and rollback.

**Not a physical product release:** this is release CI, while the source lock is still `integration-candidate`; the Owner/Dev Supervisor stage, Stable v4 image input and hardware/UEFI first boot are not yet switched over. The CI-only signing tests are not user-release signing authorization. No duplicated engine, updater, runtime grants, package publisher or Alpine dependencies are introduced.

## Portable EROFS candidate — same Intelligence source

The portable-v2 candidate pipeline now reuses the OS-owned Intelligence materializer **after** the Surface materializer. Its normalized `system.tar` includes the complete portable source graph pinned in `docs/contracts/intelligence-source.json`, replacing five old implementation bodies with public-contract wrappers only. CI verifies the lock, provenance, bytes and wrapper size before building and independently validating two bit-identical read-only `system.erofs` images. The Intelligence receipt is included in the metadata artifact.

This remains a **candidate-only** v2 image: activation and physical media authorization stay disabled. Stable v4 signed acquisition, Supervisor source staging and QEMU boot require separate verification; physical media distribution is deferred by ADR-032; a successful image build cannot imply those are complete.

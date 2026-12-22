# External candidate verifier toolkit

The App SDK publishes the read-only verifier used to validate unsigned external first-party component candidates before any platform signing or activation step.

## Canonical files

- `verify_unsigned_candidate.py` — canonical verifier implementation.
- `runtime-component-package-policy.json` — public SDK snapshot of the package policy consumed by that verifier.

The policy snapshot is byte-identical to `docs/contracts/runtime-component-package.json` for this SDK release. CI rejects drift between the two files, so external consumers do not need to import or copy private platform implementation code.

## Usage

From a checkout or vendored copy of `sdk/app-sdk-v1`:

```bash
python3 verify_unsigned_candidate.py \
  --candidate-dir /path/to/candidate \
  --package-policy runtime-component-package-policy.json
```

The candidate directory must contain the deterministic package, release descriptor, compatibility descriptor, unsigned handoff, and `SHA256SUMS` expected by the verifier.

## Authority boundary

This toolkit is verification-only. It does not read private keys and cannot sign, publish, install, stage, promote, rollback, or activate components. A successful verification result means only that the unsigned candidate matches the public package/handoff contract. Production trust, publication authorization, component-slot activation, health/probation, promotion, rollback, and installed inventory remain platform-owned gates.

The toolkit therefore remains compatible with App SDK `authority: none`.

## What PASS does not prove

`RUNTIME_COMPONENT_UNSIGNED_CANDIDATE=PASS` proves only internal consistency of the unsigned candidate against the public package/handoff contract and a closed-gate package policy (the verifier rejects a policy whose `package_schema` drifted or whose `publish_allowed`, `slot_activation_available`, `activation_allowed_from_unsigned_candidate`, or `direct_activation_allowed_from_signed_package` gate is not `false`). It does **not** prove that the component is eligible for signing, publication, installation, or activation, and it does not validate the semantics of the compatibility descriptor's `provides`/`requires`/`state` contents (only their shape), dependency satisfiability, or runtime behavior. Those remain platform-owned gates.

Note on schema versions: the policy's `release_descriptor_schema` names the signed `prototype-ordax.runtime-component-release/1` descriptor, while this verifier checks the unsigned-candidate `prototype-ordax.runtime-component-release/2` descriptor. The two intentionally coexist; do not "align" them without a migration decision.

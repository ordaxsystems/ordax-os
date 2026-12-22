# Release Operator

Operator-invoked Python steps around the canonical v4 signing ceremony:
sequence allocation, signing-request build/validation/selection,
publication staging validation, exact signed-envelope export, live
artifact probing, and verified publication. Each script's module
docstring states its exact scope and non-goals (for example, the
publisher is not a USB writer, activator, or signing authority).

- Related contracts: `docs/CANONICAL-V4-PUBLIC-SIGNING-REQUEST.md`,
  `docs/CANONICAL-V4-PUBLICATION-STAGING.md`, `docs/RELEASE-TRUST-CEREMONY.md`
- Tests live in the repository-root `tests/` directory
  (`test_release_sequence_allocation.py`,
  `test_publish_verified_v4_release.py`, `test_build_canonical_v4_request.py`,
  and siblings); gate wiring is currently via the canonical-v4 workflows.
  Whether this directory should also be mapped in
  `tools/ci/area-tests.json` is a pending owner decision
  (document audit, P2-4).
- Scripts import siblings by bare module name, so run them from this
  directory (or as script paths), not as installed modules.

# Release Bundle

Deterministic tar owner for OrdaX releases: builds the canonical
`system.tar` consumed by release acquisition from a staged system tree
(see `tools/native-release-assembly/` for Native staging).

- Contract: `docs/RELEASE-BUNDLE.md`
- Implementation: single-module Go (`main.go`, stdlib only), tests in
  `main_test.go` (including determinism).
- Does not sign, publish, activate, or write physical media; manifest,
  trust and signature belong to `tools/release-manifest/` and
  `tools/release-signing/`.

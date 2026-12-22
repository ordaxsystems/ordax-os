# Release Manifest

Produces the exact unsigned release manifest (schemas
`prototype-ordax.release-manifest/1` … `/5`) consumed by the
release-signing boundary and the release-acquisition agent.

- Contract: `docs/RELEASE-MANIFEST.md`
- Implementation: single-module Go (`main.go`, stdlib only), tests in
  `main_test.go`.
- Note: schemas v3/v4 still declare the historical storage profile name
  `portable-usb-v2`; renaming it is a schema-version decision, not a
  cosmetic edit (see document audit).
- Does not sign or publish; signing lives in `tools/release-signing/`.

# Portable Release Image

Builds a deterministic portable OrdaX EROFS image from the canonical
`system.tar`: validates the release-bundle metadata boundary, feeds the
exact tar to `mkfs.erofs` with fixed timestamp/UUID/ownership, and
verifies the resulting image (`build.py`).

Candidate-only bridge for portable USB v2; the signed release protocol
v1 remains `system.tar`. It never signs, publishes, activates, or
authorizes physical media.

Contract: [`docs/RELEASE-BUNDLE.md`](../../docs/RELEASE-BUNDLE.md)
(portable-release-image builder boundary).

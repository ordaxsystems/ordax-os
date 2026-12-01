# Native Release Assembly

Status: canonical OS release staging recipe.

This recipe prepares the OS-owned Native system tree consumed by the deterministic release-bundle tool. It does not own signing, publication, boot activation or physical media writing.

The assembly stage:
- verifies the same-commit Surface source and provenance;
- verifies same-commit Intelligence source when the release pipeline requires it;
- builds the OS-owned runtime component verifier from tools/runtime-component-channel;
- records the helper hash, size, role and source provenance in system/.ordax/native-release-tools.json;
- leaves final deterministic archive production to tools/release-bundle;
- leaves release manifest, trust, signature, acquisition, activation, health and rollback to their existing OS owners.

No Creator source, standalone installer, raw-disk writer or Native-install target-discovery helper is part of the release assembly. USB media is not written by this recipe. Initial media distribution is tracked only by the future proposal at docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md.

Physical writes remain outside the OS release pipeline. A signed system release is not proof that a complete Rufus-ready disk image has been built or physically booted.

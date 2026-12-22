# Runtime component and profile-content public trust

This directory intentionally contains no canonical component trust anchor until
the operator ceremony and encrypted-recovery proof have completed. It likewise
contains no canonical profile-content trust anchor: that separate ceremony has
not started (`docs/PROFILE-CONTENT-TRUST-CEREMONY.md`), and its future public
anchor path is:

```text
system/trust/profile-content-ed25519.json  (future ceremony anchor — does not exist in the tree yet)
```

The future canonical public anchor path is:

```text
system/trust/runtime-components-ed25519.json  (future ceremony anchor — does not exist in the tree yet)
```

Only public material may exist here. The matching Ed25519 private key is owned
outside Git and outside the device.

Promotion is performed only from the public handoff created by the component
trust recovery ceremony. Source support for the promoter does not mean that the
anchor is pinned, publication is enabled or component-slot activation is enabled.

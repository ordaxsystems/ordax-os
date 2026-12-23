# Public-site operation tools

Operator/CI gates and proofs for the public portal deployment and the
public account activation boundary. Frontend, release catalog and identity
state policy live in `site/` — nothing here renders pages or activates
anything by itself. Contract: `docs/contracts/public-site-deployment.json`.

**Read the effect column before running anything.** Several tools talk to
production; one can write. When in doubt, run the read-only preflights and
ask the owner before any apply/activation step.

| Script | Effect | Purpose / when |
| --- | --- | --- |
| `auth_activation_preflight.py` | Read-only (local files) | Fail-closed activation preflight. Normal CI accepts a coherently disabled account surface and reports blockers; `--require-ready` is the operator/release check. |
| `require_account_release_ready.py` | Read-only (live evidence) | Final public-account release gate: hosted Auth config, control-plane privilege boundary, session revocation through the public origin; then delegates to the activation preflight. |
| `vercel_identity_preflight.py` | Read-only (local contract) | Derives/validates the production Vercel OIDC identity (issuer/audience/subject) from the team/project pair in the contract. |
| `resolve_auth_provider_target.py` | Read-only (local contracts) | Resolves the current hosted Auth probe target and emits validated CI env assignments. Not authorization to promote a destination or enable registration. |
| `probe_auth_provider.py` | Read-only (live, credentialed) | Probes hosted Supabase Auth configuration via the Management API (token from env, never printed/persisted); config-file mode lets CI run without credentials. |
| `probe_public_network.py` | Read-only (live, no credentials) | External DNS/HTTPS smoke for the canonical portal after DNS/hosting changes. Sends no credentials, changes nothing. |
| `prove_deployment.py` | Read-only (live, no credentials) | Verifies a deployed public-site origin (routes, headers, legal integrity) without account credentials. |
| `activate_account_legal_policy.py` | **Write in apply mode** | Builds a reviewed legal-policy activation candidate; apply mode calls the service-role-only activation RPC and writes a sanitized receipt. Owner/legal gate — never run apply without explicit owner authorization. |
| `legal_operator.py` | Library (no CLI) | Single source for legally-responsible-operator identity rules, shared by the activation gates. |
| `legal_snapshots.py` | Library/validator | Immutable legal-document snapshot ledger validation; never activates a policy. |
| `public_legal_integrity.py` | Library | Verifies SHA-256 of the exact legal HTML bytes linked by the server-owned active policy; shared by probes/proofs. |

Notes:

- Account activation, legal readiness, recovery and sync are owner/legal
  gates declared in the deployment contract; a green preflight here is
  evidence, not authorization to open public registration.
- No secret, token or service-role key belongs in this directory or in any
  output these tools print; receipts are sanitized by design.

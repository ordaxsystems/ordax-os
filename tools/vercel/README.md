# Vercel deployment tools

Canonical web deployment path for the public portal and OrdaX Web.
Policy/contract: `docs/contracts/public-site-deployment.json`;
routing/headers: `vercel.json` at the repository root.
Production deploys automatically from `main` only; preview deployments do
not carry production identity.

| File | Effect | When it runs |
| --- | --- | --- |
| `build.py` | Build (writes `out/vercel/` only) | Vercel build command for both canonical projects. Fails closed on unknown project, non-canonical SHA, or `VERCEL_GIT_COMMIT_SHA` different from the checkout HEAD. Each project receives exactly one root artifact (public portal or Web). |
| `should_skip_build.sh` | Read-only decision | Vercel ignore-build step. Fail-safe: missing previous SHA, shallow history, diverged HEAD or unknown project all mean "build". |

Publication gate: the SHA×HEAD fail-closed check in `build.py` means a
manual build from a tarball/without `.git`, or a redeploy carrying another
commit's SHA, fails by design. Before publishing changes to this directory,
prove in CI plus a disposable Vercel preview that the platform-supplied
`VERCEL_GIT_COMMIT_SHA` matches the checkout HEAD on a real build.

Build-impact authority is intentionally split today: the Web path list lives
in `should_skip_build.sh`, while `site/scripts/build_impact.py` owns the
public-site impact list (including `api/`, `lib/account-proxy-core.mjs`,
`vercel.json`, `tools/vercel/`). A new build input must be added to the list
that owns the affected project — check both when in doubt.

## Rollback runbook (DRAFT — not yet rehearsed)

Status: written from the deployment contract, **never rehearsed against a
real project**. The owner must approve and rehearse it (disposable
project/preview, recorded evidence) before it counts as a proven procedure.
Nothing here authorizes touching production without the owner's word.

Trigger: a production deployment from `main` is broken (site/Web down,
wrong artifact, broken auth routes) and a fix-forward commit is not
immediately safe.

1. **Stop the bleeding first.** In the Vercel project, promote the last
   known-good production deployment back to production (Deployments →
   previous good deployment → Promote to Production), for each affected
   project (public portal and/or Web). Record the deployment IDs and the
   commit SHAs involved.
2. **Freeze automatic deploys** so the next push to `main` does not
   re-publish the bad commit while investigating: disable Git deployments
   for the affected project(s) (or pause the project) until step 4.
3. **Fix at the source.** Revert the offending commit on `main` (revert
   commit, never force-push/rewritten history) or land a reviewed fix.
   The reverted/fixed SHA becomes the new candidate; do not hand-edit
   artifacts.
4. **Unfreeze and verify.** Re-enable Git deployments, let `main` deploy,
   then verify the public origin (headers, cache policy, `/auth/*` and
   `/sync/*` behaviour) — `tools/public-site/prove_deployment.py` and
   `probe_public_network.py` are the read-only proofs for this.
5. **Record evidence.** What broke, which deployment was promoted, which
   commit reverted/fixed it, and the verification output. Update the
   deployment contract snapshot if observed production state changed.

Decision owner: the repository owner decides promote-vs-fix-forward and any
freeze longer than the incident. Gateway (Supabase) deploys are a separate
manual ceremony (`.github/workflows/ordax-*-gateway-destination.yml`) and
are not rolled back by this procedure.

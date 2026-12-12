# Account sync service

The canonical account sync runtime owns reconciliation for portable account state. Data-class adapters project domain objects into the versioned sync protocol; they do not create independent sync loops, cursors or provider semantics.

Pull pages are validated by the runtime before anything in them is applied: a malformed, regressing or non-advancing cursor fails the refresh with the checkpoint untouched, and a refresh that exhausts the pull page budget reports the account as not synced — the pages already pulled stay durably checkpointed, so the next refresh resumes instead of restarting or claiming success early.

## Account-owned Intelligence Memory foundation

`account-memory-runtime.mjs` carries eligible `ordax.memory/1` objects through the existing `ordax.sync-transport/1` protocol. Native composition is now wired through the canonical Account Memory foundation with server-authoritative entitlement checks and fail-closed restore; Web durable Memory remains unavailable and no public Cloud Memory capability is promoted. The generic gateway path still does not accept client-claimed Memory authority.

Memory cloud semantics are additionally constrained by `docs/contracts/cloud-memory-sync-boundary.json`. The local Memory domain/storage remains the semantic source of truth; sync objects are transport mirrors only and cannot redefine Memory ownership, scope, provenance, sensitivity, retention or authority.

The v1 boundary is intentionally narrower than the Memory store:

- `ownerKind=device` never enters account sync;
- only account-owned `account` and `space` scopes are eligible;
- `project`, `device` and `session` scopes remain local;
- `restricted` sensitivity remains local/fail-closed;
- stable sync identity is exactly the canonical `memory_id`; the existing `(account, data_class, stable_object_id)` transport namespace means no encoded second Memory identity is created;
- the payload embeds a validated `ordax.memory/1` item under `ordax.memory-sync-payload/1`;
- unknown provider transport metadata cannot redefine Memory semantics or authority; provider-envelope owner/scope/sensitivity/retention/training/telemetry/tool/action fields are rejected;
- delete/forget uses an identity-only tombstone and does not carry deleted Memory content;
- an authoritative tombstone at a newer revision than a pending local delete is convergent, not a conflict: it fulfils the delete intent, drops the pending mutation and any quarantine for that object, and records the tombstone revision/fingerprint;
- an authoritative upsert at a newer revision whose payload fingerprint is identical to a pending local upsert is convergent, not a conflict: it fulfils the local intent (including the echo of the device's own mutation delivered by pull before its acknowledgement), drops the pending mutation and any quarantine for that object, and records the authoritative revision/fingerprint;
- a forget is staged before it is applied locally: when the delete cannot be staged (conflict quarantine, authorization, coordination recovery) the local item survives and no delete intent is silently dropped, so local state never diverges from the remote object the owner still has to resolve;
- a remember is staged before it is applied locally: when the upsert is refused by the conflict quarantine or by authorization, the edit is refused too and local Memory keeps the previously staged state, so an edit never exists locally without its sync intent; a coordination-recovery block instead freezes only synchronization — the local remember still applies, because the local Memory store is healthy and the block distrusts coordination state, not local saves;
- server revisions are conflict authority; client wall clocks are not;
- a mutation ack whose `serverRevision` is older than the revision the mutation was sent against is stale and is ignored entirely: it never regresses the known revision or the persisted checkpoint, is never acknowledged and never becomes a conflict rebase base — the pending mutation stays for a later retry, as on a transport failure;
- a mutation ack whose `serverRevision` is older than the revision already known for the object is stale and is ignored entirely: it never regresses the known revision, never acknowledges the pending mutation and never becomes a conflict quarantine base — the mutation stays pending for a later retry, as on a transport failure;
- remote application is serialized: the revision check, the local apply, the Memory flush and the revision/fingerprint record are one atomic unit, so a concurrent pull/restore can never land an older revision's content under a newer recorded revision;
- transport failure leaves local Memory intact and keeps the pending mutation for retry.

The Memory handler does **not** own `snapshot()`, `pullChanges()`, the account cursor or transport lifecycle. `system/services/sync/account-runtime.mjs` remains the sole account reconciliation orchestrator, so Memory cannot become a second synchronization loop.

The initial snapshot is a set, not a log: a duplicated object in one snapshot resolves to its newest revision (never the last entry listed), and a snapshot entry older than the revision the runtime already knows never rolls applied state back — the same monotonic rule the incremental pull path applies.

Memory sync coordination uses the existing `ordax.sync-state-store/1` boundary and a subject-bound `ordax.memory-sync-state/1` envelope. It persists only revisions, accepted-object fingerprints, pending validated mutations and conflict quarantine needed for safe retry. Pending idempotency identity survives durable runtime recreation; accepted revisions remain the next mutation base; persisted fingerprints keep a same-revision redelivery idempotent across restarts instead of quarantining it as a spurious divergence (payloads written before fingerprints were durable carry no fingerprint list and still recover); tombstones survive without deleted content; and invalid/corrupt persisted coordination blocks replay instead of silently resetting to revision zero.

The shared state registry (`state-store-registry.mjs`) multiplexes logical sync namespaces over the existing bounded physical store. Account-specific Memory coordination uses bounded subject partitions, so one account cannot overwrite another account's queue while Appearance and other sync coordination continue sharing the canonical store.

`account-memory-session-runtime.mjs` binds the Memory runtime to live identity. Signed-out identity has no account Memory sync runtime; account switch creates/reuses the new subject partition instead of mutating one runtime to impersonate another account; switching back recovers that account's durable coordination.

### Conflict boundary

Memory does not use the automatic rebase policy used by Appearance/preferences/workspace metadata. A concurrent/divergent Memory object is quarantined and blocks canonical account cursor advancement until the domain conflict is explicitly resolved.

`memory-conflict-resolution.mjs` defines the source-only `ordax.memory-conflict-resolution/1` primitive with exactly two explicit decisions:

- `preserve-local-intent` creates a new validated mutation based on the authoritative server revision with a new idempotency key;
- `accept-authoritative-remote` discards the pending local intent but does not apply provider state directly; the runtime persists `reconciliation-required` until canonical remote state is actually reapplied.

Both decisions are manual, `automatic=false`, and neither introduces global last-write-wins.

The canonical account runtime also treats unresolved Memory coordination as a cursor barrier. A Memory-less follow-up batch cannot advance the account cursor while `conflictCount > 0`; after `accept-authoritative-remote`, the authoritative remote object must actually be consumed and flushed through the Memory domain before cursor advancement resumes. Because a cursor pull never re-delivers an object whose change is already behind the checkpoint, a refresh whose pull cannot consume an outstanding `reconciliation-required` Memory conflict falls back to the canonical snapshot before failing, so the accepted remote state is re-delivered and the reconciliation can actually complete; the adopted snapshot cursor never regresses the checkpoint cursor.

### Restore foundation

`account-restore-plan.mjs` defines `ordax.account-restore-plan/1` for restore ordering. Native CI now proves the real composition path on fresh local state: `createNativeAccountMemoryFoundation` and `createNativeAccountSyncRuntime` restore eligible Memory from the canonical account snapshot, confirm Memory durability before advancing the account checkpoint, and do not echo remote Memory as a local mutation. This is a source/CI composition proof, not a physical USB reinstall proof. Portable state still precedes eligible Memory, derived indexes/caches remain rebuildable, and health verification stays last.

Memory restore is fail-closed on coordination recovery, pending local intent, unresolved conflict or `reconciliation-required`. A healthy coordination snapshot alone is not authorization: when Memory objects are present the planner requires an explicit `authorizeMemoryRestore()` decision supplied by trusted composition, and only the literal result `true` marks the Memory phase ready. The planner does not issue, infer or trust a client-claimed cloud entitlement and continues to report `grantsAuthority=false`. Never-sync classes abort planning; unpromoted metadata classes remain explicitly deferred rather than guessed.

### Backend enforcement foundation

The canonical backend now has the dedicated server-authoritative atomic Memory mutation `public.ordax_apply_memory_mutation_v1`. It writes `public.ordax_memory_items` and its private sync mirror in one database transaction, remains entitlement-gated, and public rollout is still disabled. The generic account mutation RPC deliberately does **not** accept `memory`.

`20260929193000_cloud_memory_privacy_hardening_v1.sql` is a later source-prepared migration for two privacy invariants that must hold before promotion: known never-sync secret material aborts the atomic write, and a Memory forget scrubs replayable historical mutation payloads while preserving revisions/change cursors. This hardening migration is not claimed as deployed by this branch.

The local-first identity-allocation contract is now resolved in source. `20260929214500_cloud_memory_local_first_identity_v1.sql` preserves an existing local UUID v4 on first cloud synchronization and retains server-generated UUID allocation only as a fallback when no local identity is supplied. This removes the need for a parallel identifier or silent Memory-id rewrite. The migration is still source-prepared rather than claimed deployed here, and live client wiring remains disabled until that migration plus the gateway/client path are applied and proven.

Every upload/restore operation still requires explicit authorization supplied by trusted composition. Synchronized Memory is **user cloud state**; synchronization does not imply AI-training authorization, telemetry authorization, community-data authorization, model egress, tools or actions.

This remains a pre-promotion foundation. Native app-facing Memory writes are now wired through the local-first protected composition when device-durable coordination is available, while Web durable Memory wiring remains unavailable. Public cloud promotion still requires the deployed identity-allocation boundary to be live-proven end to end, canonical full-resync after accept-remote when required, final user-facing conflict review and a real authenticated two-client backend proof. Native fresh-install restore is now CI-proven at composition level; physical USB reinstall remains a separate hardware evidence class. The Native Account Surface now exposes explicit manual Memory conflict review for preserve-local versus accept-remote decisions; it never applies an automatic last-write-wins choice.

Core rules remain:

- one OrdaX identity spans Web, Mobile, Desktop, USB and native-disk modes;
- shared data classes have stable IDs and versioned object schemas;
- platform adapters provide secure storage, background execution and transport integration, but do not redefine conflict or entitlement policy;
- mutations are idempotent so reconnect/retry does not duplicate state;
- work queued while a flush pass is in flight gets another pass in the same flush; a transport failure leaves the mutation pending (visible, same idempotency key) for the next trigger instead of looping;
- incremental cursors are opaque implementation details and clients must tolerate a safe full resync;
- server revisions, not client wall clocks, are the conflict authority;
- deletion is explicit state (tombstone), not an ambiguous absence;
- there is no universal last-writer-wins rule; conflict resolution is deterministic and versioned per data class/content type;
- device-private material, machine-local privileged state and other never-sync classes cannot become syncable through a paid plan;
- changing database/provider must not require changing the client-facing domain model.

### Owner-direct local identity (no account, no entitlement)

The owner's stick is a direct tool: local Memory/sync coordination must
never wait for an account session or a server entitlement decision.
`ownerDirect: true` + `ownerSubjectId` (a subject id derived from the
owner's own key — the same key as the stick MCP, never the raw key)
threads through `account-memory-authorization.mjs`,
`account-memory-entitlement-session.mjs`,
`account-memory-session-runtime.mjs`, `account-memory-composition.mjs`
and `account-memory-authorized-composition.mjs`:

- authorization snapshot is `state: "owner-direct"`, `authority:
  "owner-key"`; `refresh()` never queries an entitlement provider;
- staging/coordination run signed-out under the owner subject partition;
- protected mutations accept the owner subject signed-out;
- transport remains fail-soft offline: pending mutations stay queued,
  local Memory is never blocked or discarded.

Account sign-in remains optional and only adds cloud sync under the
account subject (server entitlement still gates that cloud path).
Remaining wiring (outside this service): native composition must pass
`ownerDirect` with the key-derived subject when a stick key is seeded,
and account-runtime (non-Memory classes) still keys off signed-in
identity — those classes stay local-only until then, never blocking
local use.

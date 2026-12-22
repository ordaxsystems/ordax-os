# Shared Runtime Contracts

`system/contracts/` is the innermost, platform-neutral boundary of the OrdaX OS runtime/composition.

It exists so the OS host, catalog/projection layer, shared services and platform adapters can evolve independently, while external Surface/apps consume the same public contracts through their owners. This layer graph describes **runtime dependencies inside the composed OS tree**, not Git repository ownership. Concrete interfaces and value types should be added here only when a real implementation needs them; this directory is not a dumping ground for speculative abstractions.

Dependency direction:

```text
contracts
   ^
   |------ services
   |          ^
   |          |------ apps
   |          |          ^
   |          |          |------ surface
   |          |
   |----------|------ adapters
```

Adapters implement environment-specific capabilities. OS host/catalog/services and externally owned Surface/app code consume platform-neutral contracts and must not import concrete `adapters/web`, `adapters/mobile`, `adapters/desktop` or `adapters/native` implementations directly. Repository ownership is defined separately by `docs/contracts/repository-ownership.json`.

Rules are machine-readable in `docs/contracts/module-boundaries.json`.
Component update contracts follow the same boundary: `component-manifest.mjs` declares identity, version, failure domain and release mode; `component-state-store.mjs` owns persisted slot state; `component-manager.mjs` exposes the neutral runtime port. A semantic version does not by itself grant independent update authority — only `releaseMode: "component-slot"` does.
`component-runtime-metadata.mjs` is the single shared validator for the read-only Native `current|pending` runtime-component resolution. Services must consume it instead of reimplementing `slot|absent|bundled` identity rules.

O preflight compartilhado de ações é implementado pelo owner de sistema
`system/services/device-agent/action-preflight.mjs`, consumindo as
validações existentes em `device-agent.mjs` e
`device-action-envelope.mjs`. O wrapper legado do Studio não é uma
autoridade distinta. Este preflight não é uma porta de execução, não
autentica grants e não habilita ações por qualquer aplicativo.
Veja `docs/MCP-SYSTEM-CAPABILITIES.md`.

## Pre-MVP ecosystem contracts

The product foundation also defines narrow provider-neutral ports for the next account/ecosystem layer:

- `account-lifecycle.mjs` — provider-neutral, capability-gated account lifecycle actions; destructive close authority remains server-owned and requires current-password reauthentication plus explicit confirmation;
- `entitlements.mjs` — server/local-default entitlement decisions; client-claimed paid state is never authoritative;
- `spaces.mjs` — read-only Spaces, membership and Profile Pack descriptors;
- `space-lifecycle.mjs` — explicit versioned rename/archive/restore action boundary; requests carry Space identity, bounded payload and idempotency only, never client-supplied actor/role/ownership authority;
- `space-actor-capability.mjs` - subject-bound, read-only Space participation/capability projection; presentation capability is server-authored and never derived from role in the client;
- `space-membership-actions.mjs` — bounded actions over already-existing memberships (`change-role`, `suspend`, `reactivate`, `remove`); direct member creation, invites, leave and ownership transfer remain separate flows, and `owner` is never assignable through this boundary;
- `space-invites.mjs` — transport-neutral, versioned invite value/port contract only (no mounted executor): invites are not memberships; owner transfer is forbidden; secrets never enter the invite read model; authenticated acceptance and authorization remain server-owned when implemented.
- `memory.mjs` — scoped, provenance-bearing OrdaX Memory independent of model provider;
- `model-router.mjs` — local/external inference route selection with explicit egress for cloud providers;
- `intelligence-artifact.mjs` — signed/content-addressed identity, provenance, compatibility and resource gates for replaceable engines, models, embeddings, tool runtimes and knowledge packs;
- `intelligence-tool.mjs` — typed local tool declarations and explicit owner/Space/project grants; prompt/model text cannot create authority and dangerous generic host actions remain forbidden;
- `personal-ordax.mjs` — identity-bound work, visible activity, persisted work-result provenance and action-decision values for Personal OrdaX; persisted model output remains `authority=none` and never creates privilege;
- `personal-ordax-store.mjs` — bounded owner-partitioned work/activity/result persistence and runtime snapshot contract; persistence is separate from Memory and cannot redefine owner/scope/authority;
- `personal-action-proposal.mjs` — catalog-bound, ephemeral Personal OrdaX proposal value with fixed `authority=none`; it cannot carry tool/action/grant/approval/resource authority or authorize execution;
- `work-coordination.mjs` — system-owned, provider-neutral plan/task/claim/checkpoint/evidence values plus explicit user coordination policy; finite claims prevent permanent chat locks, while every value remains `authority=none` and public/background coordination stays disabled;
- `work-coordination-store.mjs` — bounded owner+project coordination snapshot with full graph validation, exact revision binding, evidence-backed completion, explicit format versioning and a CAS-only mutation port; retention is separate from Memory and unknown formats fail closed;
- `system/services/work-coordination/runtime.mjs` — policy-bound coordination transitions over CAS for plan creation/update, dependency-state derivation, claim/heartbeat/checkpoint/handoff, verified evidence, completion and stale-claim reconciliation; system-triggered mutations require confirmed automatic policy and the service remains unmounted;
- `semantic-index.mjs` — derived/rebuildable vector index identity; embedding changes invalidate the index without migrating or redefining OrdaX Memory.
- `profile-provisioning.mjs` — lightweight Profile distribution identity and fail-closed provisioning plans; Stable USB bundles catalog metadata, not every professional payload.
- `profile-component-inventory.mjs` — content-addressed installed Profile component inventory; Native is durable/read-only to Surface and Web is explicitly session-only.
- `profile-install-receipt.mjs` — verified installation receipt binding artifact version/hash, Ed25519 verification metadata and healthy activation before inventory admission.
- `profile-content-pack.mjs` — declarative Knowledge/Skill payload structure with per-entry hashes, per-source provenance, no executable media, and no Skill authority/tools in the current foundation.
- `operational-realtime.mjs` — Space-scoped live operational events plus typed Device Action request/receipt validation; account sync, notifications and action authorization remain separate authorities.
- `mobile-companion.mjs` — explicit, expiring phone/tablet capability grants for camera, microphone, location/presence, sensors, sharing and notifications; silent sensor activation is forbidden.
- `audio-outputs.mjs` — bounded, session-scoped output/input (microphone) selection, volume and mute snapshots; native host actions remain behind the per-session loopback token.
- `application-compatibility.mjs` — fail-closed inspection and runtime-selection boundary for foreign desktop formats; no install/execute authority and no implicit Wine/Proton provider.
- `application-compatibility-profile.mjs` — payload/runtime-bound isolated profile identity and side-effect-free creation planning; no absolute host path or profile mutation authority.

These contracts prepare architecture only. They do not enable billing, public Store installation, cloud memory, external AI egress, Windows application execution or mutating MCP tools by themselves.

## Complete contract index

Manual index of the 184 contract modules in `system/contracts/` at its last regeneration (the prose above only describes a subset). No automatic check enforces this list yet, so it can lag the directory: if the count or entries differ from `system/contracts/` on disk, the directory wins. Regenerate this list whenever a contract is added or removed; a contract missing here is a documentation defect, not a signal that it is unused.

- `account-lifecycle.mjs`
- `action-executor.mjs`
- `action-gateway.mjs`
- `action-policy.mjs`
- `action-review.mjs`
- `app-activation.mjs`
- `app-artifact-acquisition-source.mjs`
- `app-artifact-identity.mjs`
- `app-data.mjs`
- `app-intelligence-manifest.mjs`
- `app-lifecycle-plan.mjs`
- `app-lifecycle-request.mjs`
- `app-presentation-manifest.mjs`
- `app-store.mjs`
- `application-action-capability.mjs`
- `application-action-manifest.mjs`
- `application-action-preparation.mjs`
- `application-action-provider-activation.mjs`
- `application-action-provider-binding.mjs`
- `application-action-provider-manifest.mjs`
- `application-action-provider-resolution.mjs`
- `application-action-provider.mjs`
- `application-compatibility-profile.mjs`
- `application-compatibility.mjs`
- `application-intelligence-awareness.mjs`
- `audio-outputs.mjs`
- `background-runtime.mjs`
- `browser-download.mjs`
- `browser-favorites-store.mjs`
- `browser-favorites.mjs`
- `browser-history-store.mjs`
- `browser-history.mjs`
- `browser-navigation.mjs`
- `browser-page-find.mjs`
- `browser-page-selection.mjs`
- `browser-search-preferences.mjs`
- `browser-session.mjs`
- `capability-discovery.mjs`
- `component-manager.mjs`
- `component-manifest.mjs`
- `component-runtime-metadata.mjs`
- `component-runtime.mjs`
- `component-slot-source.mjs`
- `component-state-store.mjs`
- `component-update-compatibility.mjs`
- `desktop-intelligence.mjs`
- `desktop-recovery.mjs`
- `device-action-envelope-v2.mjs`
- `device-action-envelope.mjs`
- `device-action-result.mjs`
- `device-agent.mjs`
- `device-capabilities.mjs`
- `device-profile.mjs`
- `diagnostic-copy.mjs`
- `diagnostic-export.mjs`
- `diagnostic-journal-store.mjs`
- `display-outputs.mjs`
- `entitlements.mjs`
- `file-association-manifest.mjs`
- `file-search-store.mjs`
- `file-search.mjs`
- `file-space.mjs`
- `first-party-app-delivery.mjs`
- `first-party-app.mjs`
- `first-party-product-oauth.mjs`
- `first-run-cursor.mjs`
- `first-run-state-store.mjs`
- `hardware-inventory.mjs`
- `hardware-pack.mjs`
- `identity-actions.mjs`
- `identity-credentials.mjs`
- `identity-session.mjs`
- `installed-application.mjs`
- `intelligence-artifact.mjs`
- `intelligence-conversation-capabilities.mjs`
- `intelligence-tool-grant-authority.mjs`
- `intelligence-tool.mjs`
- `intelligence.mjs`
- `keyboard-layout.mjs`
- `local-ai.mjs`
- `local-session.mjs`
- `locale-profile.mjs`
- `localization-pack.mjs`
- `localization.mjs`
- `memory-capture.mjs`
- `memory-context.mjs`
- `memory-evolution.mjs`
- `memory-mutation.mjs`
- `memory-record-store.mjs`
- `memory-store.mjs`
- `memory.mjs`
- `mobile-companion.mjs`
- `model-router.mjs`
- `network-draft.mjs`
- `network-management.mjs`
- `network-message-content-v1.mjs`
- `network-mutation-outcome-v2.mjs`
- `network-profile-affiliations.mjs`
- `network-status.mjs`
- `network-transport-v2.mjs`
- `notification-store.mjs`
- `notifications.mjs`
- `operational-realtime.mjs`
- `personal-action-catalog.mjs`
- `personal-action-proposal.mjs`
- `personal-activity-export.mjs`
- `personal-approval-consent.mjs`
- `personal-ordax-store.mjs`
- `personal-ordax.mjs`
- `personal-work-recovery-suggestion.mjs`
- `portable-runtime-policy.mjs`
- `power-actions.mjs`
- `power-status.mjs`
- `preference-runtime.mjs`
- `preference-store.mjs`
- `proactive-research.mjs`
- `product-connector.mjs`
- `product-family.mjs`
- `product-version-governance.mjs`
- `product-version.mjs`
- `profile-activation-state.mjs`
- `profile-app-references.mjs`
- `profile-component-inventory.mjs`
- `profile-content-context-capability.mjs`
- `profile-content-context.mjs`
- `profile-content-pack.mjs`
- `profile-discovery.mjs`
- `profile-install-receipt.mjs`
- `profile-pack-catalog.mjs`
- `profile-pack-restore.mjs`
- `profile-pack-source.mjs`
- `profile-pack.mjs`
- `profile-provisioning.mjs`
- `profile-taxonomy.mjs`
- `project-binding-review.mjs`
- `project-catalog.mjs`
- `project-cloud-link-store.mjs`
- `project-cloud-links-data.mjs`
- `project-cloud-links-reader.mjs`
- `project-cloud-links.mjs`
- `project-mutations.mjs`
- `project-store.mjs`
- `project-web-reference-store.mjs`
- `project-web-references.mjs`
- `recent-files-store.mjs`
- `recent-files.mjs`
- `recovery-status.mjs`
- `repository-connections.mjs`
- `scheduler.mjs`
- `semantic-index.mjs`
- `service-quota.mjs`
- `space-actor-capability.mjs`
- `space-create-port.mjs`
- `space-creation.mjs`
- `space-experience.mjs`
- `space-invites.mjs`
- `space-lifecycle.mjs`
- `space-members.mjs`
- `space-membership-actions.mjs`
- `space-selection.mjs`
- `spaces.mjs`
- `studio-action-context.mjs`
- `studio-runtime-v2.mjs`
- `studio-runtime-v3.mjs`
- `studio-runtime.mjs`
- `surface-host.mjs`
- `surface-render-lifecycle.mjs`
- `sync-checkpoint-store.mjs`
- `sync-runtime.mjs`
- `sync-state-store.mjs`
- `sync-transport.mjs`
- `system-foundation.mjs`
- `system-metrics.mjs`
- `system-terms.mjs`
- `update-history.mjs`
- `update-status.mjs`
- `user-cloud-storage.mjs`
- `verified-app-store-catalog.mjs`
- `verified-component-package-source.mjs`
- `web-research.mjs`
- `work-coordination-store.mjs`
- `work-coordination.mjs`
- `workspace-metadata-source.mjs`
- `workspace-store.mjs`

## Versioned generations (status not yet declared)

These families carry a version suffix on disk; only some coexist with another generation (`device-action-envelope` and `studio-runtime`), while the `network-*` families currently have a single versioned module and no unversioned sibling. Which generation is live, in migration, or retirable is **not declared anywhere yet** — that declaration is a pending owner decision, so do not infer it from the suffix alone and do not delete an older generation on the strength of this table:

| Family | Generations on disk |
|---|---|
| `device-action-envelope` | `device-action-envelope.mjs`, `device-action-envelope-v2.mjs` |
| `network-message-content` | `network-message-content-v1.mjs` (no unversioned sibling) |
| `network-mutation-outcome` | `network-mutation-outcome-v2.mjs` (no unversioned sibling) |
| `network-transport` | `network-transport-v2.mjs` (no unversioned sibling) |
| `studio-runtime` | `studio-runtime.mjs`, `studio-runtime-v2.mjs`, `studio-runtime-v3.mjs` |

## Contracts without a naming test reference

Document audit found no exact `contracts/<name>` reference in `tests/` for `action-policy.mjs`, `action-review.mjs`, `component-manager.mjs`, `personal-approval-consent.mjs`, `profile-content-context-capability.mjs` and `profile-pack-restore.mjs`. They may still be exercised indirectly through importers; a naming reference is not proof of coverage, and its absence is not proof of no coverage. Directed tests for `action-policy.mjs` and `personal-approval-consent.mjs` are the recommended first step (policy/consent domain).

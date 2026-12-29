# Spaces and Profiles

Status: CANONICAL PRODUCT UX — one Space journey; Profile Packs are technical composition

Reviewed 2026-12-21 (document audit). Does not prove: installed Desktop delivery, login→create→provision→activate→select→restart, or a healthy Profile Pack lifecycle.

This document is the **single user-facing UX authority** for Spaces and professional composition, subordinate to executable contracts and source. It does not create a second Profile catalog, Space authority, identity, provisioning runtime or Store.

**Normative rule:** the ordinary user creates, switches and manages a **Space**. A professional type automatically resolves its exact, approved Profile Pack as a versioned composition under that Space. Profile Pack catalogs, installation reviews, advanced version/rollback controls and manifest editing may exist for authorized administrators/developers **inside Space configuration**, never as a competing primary product journey.

**Implementation checkpoint (2026-10-31 — historical source evidence, not current pin authority):** Surface #34 and #35 and OS #2369 established the single Spaces journey in source at that time. The current Surface source is committed in `ordax-os/main:system/surface/{ui,workspace}` and is verified by [`docs/contracts/surface-source.json`](contracts/surface-source.json) using `same-commit`; these PR references are historical. The Meridian sidebar exposes `spaces`; legacy `profiles` destinations resolve to Spaces. The authenticated Space-create path is composed only when its host transport and identity/authorization are verified. This source integration **does not** prove delivery to the installed Desktop, real account login→create→provision→activate→select→restart, or a healthy Profile Pack lifecycle. The former follow-up was recorded historically in `ordaxsystems/ordax-surface` issue #33; inspect the current OS source, contracts and tests for live status.

## Core distinction

```text
Profile Pack = versioned composition/template
Space        = real user/business workspace and its data
```

A Profile Pack can declare apps, templates, Knowledge/Skill Packs, connectors, Intelligence defaults and capability requirements. It is not the user's business data and it is not another account.

A Space is the actual environment where the user works. Orders, customers, files, projects, operational data, Memory and settings belong to the appropriate domain/owner inside that Space.

Multiple Spaces may use the same Profile Pack without sharing data.

**Spaces without an account.** On the native composition the owner may also keep Spaces that belong only to this computer (`system/services/spaces/local-spaces.mjs`): a name plus its own folder in Files, kept in the `spaces.local` preference. They have no members, roles, Profile Pack or server identity, are shown only while no account catalog is ready, and removing one never deletes its folder.

Example:

```text
Space "Pizzaria Centro"   -> pizzaria-br@1
Space "Pizzaria Shopping" -> pizzaria-br@1
```

The two Spaces use the same composition but keep their customers, orders, stock, staff and settings isolated.

## Single required user-facing flow

The normal user must **not** need to understand, choose or separately activate a Profile Pack merely to finish creating a professional Space.

```text
Criar Space
  -> escolher um tipo efetivamente disponível no catálogo (ex.: Pizzaria, Impressão 3D)
  -> informar nome/dados mínimos
  -> preflight da composição padrão exata e requisitos conhecidos
  -> criar Space com autoridade da Conta e chave idempotente
  -> validar o recibo e atualizar o catálogo autorizado
  -> resolver e preparar o Profile Pack canônico daquele tipo
  -> revisar permissões/downloads/custos quando exigidos, sem aprovação automática
  -> ativar somente com provas de componentes, consentimento e saúde
  -> abrir/selecionar o Space autorizado
```

Types whose lifecycle is `deferred` (such as Development or School in the current catalog) must not appear as installable/creatable just because they are described in a design document. If activation cannot complete, **the created Space remains real** and shows an explicit pending/blocked/recoverable composition state: do not fabricate an installed Profile, fake dashboard capabilities, or create a second Space on retry.

For example:

```text
Usuário escolhe: Pizzaria
        |
        v
criar Space profissional
        |
        v
aplicar composição pizzaria-br@1
        |
        v
Space "Minha Pizzaria"
```

For 3D printing:

```text
Usuário escolhe: Impressão 3D
        |
        v
criar Space profissional
        |
        v
aplicar composição impressao-3d-br@1
        |
        v
Space "Minha Produção 3D"
```

## Mandatory Surface and account UX

For mainstream product UX:

- **Spaces** is the single primary navigation section and creation/selection entry point; do not expose a parallel top-level **Professional Profiles** journey;
- the user chooses a **type of Space**;
- the OrdaX resolves the corresponding Profile Pack automatically;
- technical identifiers such as `pizzaria-br@1` and `impressao-3d-br@1` stay internal/advanced;
- the UI may explain the included composition before confirmation when permissions, downloads, entitlements or costs are involved;
- Profile manifests, version/activation status and recovery appear as secondary **Space settings → Professional composition** context, not as a separate workspace or Account section;
- activation never bypasses trust, permission, entitlement, provisioning or consent gates;
- there is no second identity or second runtime per Profile.

The concept **Profile Pack** may still appear in advanced/admin/developer surfaces for review, versioning, activation status, rollback, debugging and composition management. It should not become a mandatory concept the ordinary user must learn before creating a professional Space.

## Technical separation remains mandatory

Simplifying the UX does not merge the underlying objects.

```text
Space
  -> stable identity and business/user data
  -> selected/active Profile composition metadata

Profile Pack
  -> slug + version
  -> declarative composition
  -> no ownership of user/business data
```

This separation enables:

- two or more businesses using the same Profile independently;
- Profile upgrades without recreating the Space;
- rollback of composition without rolling back user data;
- changing or extending composition under explicit migration/policy;
- reusable horizontal apps/capabilities across Pizzaria, Impressão 3D and future verticals.

## Versioning

`pizzaria-br@1` means the first version of the technical Pizzaria composition. `impressao-3d-br@1` follows the same rule.

A future version can coexist:

```text
pizzaria-br@1
pizzaria-br@2
```

Updating the Profile Pack must not create a new Space automatically and must not erase business data.

## Horizontal capabilities

A Profile should compose/recommend shared capabilities rather than duplicate them inside every vertical.

Examples:

- Files / Projects;
- Intelligence;
- People / Workforce;
- Payments;
- Finance;
- Inventory / CRM owners where shared;
- Operational Realtime;
- Device Agent / Action Gateway where hardware is involved.

Therefore Pizzaria and Impressão 3D can consume the same horizontal capability while keeping their vertical domain logic separate.

## Creation and activation are different operations internally

The product may present one simple flow, but implementation must preserve explicit boundaries:

1. create/authorize the Space;
2. resolve the requested Space type to an allowed Profile Pack identity;
3. validate compatibility/entitlements;
4. produce a provisioning plan;
5. show permission/cost/download diff when required;
6. install/stage verified components;
7. activate composition;
8. health-check;
9. open/select the Space.

Failure in Profile provisioning must not silently corrupt or recreate the Space. If activation cannot complete, the product must expose a safe recoverable state.
The source now has an authority-free **creation preflight** before step 1 mutates anything. For an MVP-foundation type, that preflight resolves only an explicit exact default Profile identity (currently `pizzaria-br@1` or `impressao-3d-br@1`) against the real published Profile catalog. It never chooses an alias, "latest" version or first matching binding. Deferred/unknown types and missing exact Profiles fail closed. The preflight exposes no Space-create, Profile-provision or activation authority; successful resolution only hands off to the existing Profile provisioning validation path.

## Existing MVP boundary

The current MVP already has bounded Profile Pack candidates such as `pizzaria-br@1` and `impressao-3d-br@1`. Their current small compositions remain governed by MVP/Profile owners.

This UX direction does **not** expand the current MVP into the complete commercial Food or Fabrication products. It only establishes how the future user-facing Space creation flow should map to the existing Profile architecture.

## Invariant for all implementations

Do not build a public flow that requires the ordinary user to perform both:

```text
Criar Space
+ escolher/aplicar Profile em uma segunda unrelated step
```

when the requested Space type already has one canonical default Profile.

Default path:

```text
Escolher Space Pizzaria -> Profile Pizzaria aplicado pelo OrdaX
Escolher Space Impressão 3D -> Profile Impressão 3D aplicado pelo OrdaX
```

Advanced composition changes remain a separate expert capability and must be permissioned/versioned.

## Capability-driven Space projection foundation — 2026-10-15

The source now keeps four responsibilities explicitly separate:

```text
Profile Pack
  -> versioned technical composition

Space type (`domain.subtype`)
  -> domain/UX semantics and the set of capabilities that are allowed to exist

Capability provider
  -> whether that capability is actually available for this Space now
  -> provider-owned metrics/context

Surface projection
  -> contextual navigation + dashboard/widgets + global Spaces card metrics
  -> only from ready providers; never from type names alone
```

The canonical semantic catalog is `system/services/spaces/type-catalog.mjs`. The deterministic projection is owned by `system/services/spaces/composition.mjs`, with versioned contracts in `system/contracts/space-experience.mjs`. Profile Pack manifests intentionally do **not** duplicate Space navigation, dashboard schemas or provider availability.

User-facing Space type identity is resolved by `system/services/spaces/presentation.mjs` from the canonical catalog. Explicit `domain/subtype` always wins. A Profile Pack binding may identify the type only for legacy rows that have no explicit semantics; an unknown explicit type never falls back to the Profile Pack. Surface components consume the localized type message id and may show Profile state only as secondary technical context.

A declared capability is not an entitlement, grant, installed component or live data source. For a contextual item to appear, its provider must return a valid `ready` snapshot for the same authorized Space. A missing, unavailable, malformed or failing provider removes that capability from the projection without breaking Surface. A dashboard/card metric is rendered only when that ready provider supplies the exact metric; zero is valid data, absence is not converted into a fabricated zero.

Capability names are not globally unique owners. Every provider must declare the exact `spaceTypes` it serves. Multiple providers may implement the same capability only when their Space-type scopes are disjoint; the compositor selects by `capability + space type`. This keeps, for example, future Food `orders` and Fabrication `orders` from becoming interchangeable merely because both verticals use the word `orders`.

The global OrdaX sidebar remains independent of this projection. Space-specific navigation is contextual data returned by the Space experience composition and must never replace or mutate the global shell navigation.

Aura uses the same rule. The Native composition now registers `system/services/spaces/aura-provider.mjs` as the first real capability provider. It is ready only when the requested Space is exactly the currently selected authorized Space and the existing selected-Space Intelligence reports inference available. The provider emits no fabricated `aura.summary` metric; that widget remains absent until a real summary owner supplies it. Aura remains consultative and never becomes the transactional source of orders, users, printers, students, payments or other domain state.

**Dormant projection labels (H3 trigger, owner decision 2026-12-11, option A).** Space type names are localized message ids, but navigation, dashboard and card-metric items in the type catalog still carry only a raw pt `label` — there is no `label_id` on projection items, and no dead message catalog is created before a provider exists. This is safe only while Aura (which publishes no metrics) is the sole wired provider: nothing dormant renders. The first transactional capability provider (orders/tables/finance/…) wired into the Native composition is the trigger, and that same PR must — before the provider publishes any metric — add `label_id` to navigation/dashboard/card-metric items, message keys in pt-BR, en-US, es-ES, de-DE and fr-FR, and fix the unaccented `general.personal` labels ("Visao geral"/"Configuracoes"). A provider must not publish metrics without `label_id`; otherwise raw pt copy leaks into every locale through the Account card. `tests/test_space_taxonomy_h3_trigger.mjs` guards this: wiring a non-Aura provider while projection items lack `label_id` fails the test. The machine-readable record is `space_type.projection_label_trigger` in `docs/contracts/spaces-and-profile-packs.json`.

Current structured types:

| Space type | Source status | Runtime promotion in this foundation |
| --- | --- | --- |
| `food.pizzeria` | MVP structural foundation | current-Space Aura provider promoted; business/transaction providers remain absent |
| `fabrication.3d-printing` | MVP structural foundation | current-Space Aura provider promoted; fabrication/transaction providers remain absent |
| `product-operations.territorial-platform` | structured | `DEFERRED`; emits no contextual navigation/widgets |
| `education.school` | structured | `DEFERRED`; emits no contextual navigation/widgets |
| `development.software` | structured | `DEFERRED`; one Space can contain many Projects; Studio is only the project-opening tool |

The canonical account owner now stores Space semantics as paired `ordax_spaces.domain` + `ordax_spaces.subtype` and projects them through `/account/spaces`. New canonical Spaces must use those explicit fields. Nullable rows remain supported only for legacy compatibility; new database inserts require explicit `domain/subtype`, and once a Space has explicit semantics it cannot be demoted back to the legacy `null/null` state. A legacy row may still be promoted to explicit semantics later. When both fields are absent on a legacy row, the resolver may still derive semantics from the existing Pizzaria/Impressão 3D Profile binding. That fallback is not an ownership source, is not backfilled into the database, and never makes a capability available.

The Development definition models `project` as a many-valued resource owned by the Space and opened with Studio. A repository is not promoted to a Space merely because it exists, and Studio does not become the owner/SSOT of the Project.

The 3D-printing type declares Jobs as domain resources but does not implement a fabrication owner in this foundation. When that owner is promoted, reprinting must append a new Job and preserve prior Job/history records; a reprint is never modeled as deleting or rewriting the original production history. The Pizzaria type deliberately does not declare `quotes` because no current real owner justified that capability.

### Read-only Native host gate — 2026-10-25

`system/services/spaces/identity-bound-experience.mjs` wraps the **existing**
`createSpaceExperienceSource` in the Native composition. This is a
presentation gate, not a new owner of grants, membership, Identity,
Space selection, capabilities or operational data.

Before exposing a Space projection, the host checks the live signed-in
Identity subject, server-backed authorized Spaces catalog and selected
Space from their canonical ports. The requested Space, selected Space and
catalog entry must match exactly, including owner, semantic type, Profile
binding and active status. Missing/outdated catalogs, account switching,
selection changes or disposed sources return `unavailable` with **no**
navigation, widgets, metrics, Aura context or resource identifiers.
A second authorization check after the provider read suppresses data if
the selection changed during that read. Subscriptions propagate upstream
identity/catalog/selection changes and are released on disposal.

Only the read-only **Space Experience projection** is exposed. Its
snapshot `ready` is **not** a permission to issue commands, and this
gate is not a substitute for server-side membership/grants enforcement
or per-action authorization. Native continues to register only the
existing selected-Space **Aura** provider. FOOD-001 operational orders,
Inventory and Payments providers remain absent until their owners have
authorized, published and tested real transactional ports.

### Deferred safety constraints

The structured School definition does not promote the vertical and does not create `orders`. REL-001 remains binding: external student/guardian identities are not internal Space members. No unrestricted camera/tracking capability is introduced; transport remains a separate declared capability and still requires its own consent, purpose and owner before promotion. Data about minors is not an advertising/targeting source.

The structured Achegue-se definition remains an operational product-operations Space, not a development Space. `offers`, `jobs_publications` and `orders_public` are only declared possibilities and remain invisible until the corresponding real owner/provider is promoted. The product boundary remains: Achegue-se discovers/connects; OrdaX organizes/operates; product SSOTs remain independent.

## Release-safe Space foundation — 2026-10-17

`MVP.md` now defines `MVP` as historical compatibility terminology rather than the active product strategy. Therefore old labels such as `mvp-foundation`, `deferred`, `post-MVP` or `MVP boundary` do not by themselves authorize cutting an already-started Space capability from the product, nor do they make that capability a USB launch blocker. They remain compatibility/source-state labels until a deliberate contract migration replaces them.

The release-safe dependency direction is:

```text
Boot / Base / local runtime
        |
        v
Identity/session when available
        |
        v
Spaces catalog + selection
        |
        v
Space experience projection
        |
        v
Domain capability providers / vertical services
```

Space is a core product domain but is not a boot dependency. An unavailable account endpoint, Space catalog, Profile Pack, Aura integration or vertical provider must degrade only the affected product capability. It must not block boot, local runtime, recovery or an unrelated local workflow.

### Stable public boundary

`ordax.spaces/1` remains a read-only Surface port. Create, rename, archive, restore, destructive deletion, membership changes, invites and ownership transfer must not be added as write methods to that read port. New mutations belong to explicit versioned action/service contracts with server-authoritative subject, membership/role revalidation, idempotency where retry is expected and audit receipts for sensitive transitions.

This separation is what allows an already-shipped USB/Base to continue consuming the compatible Space read projection while account management and collaboration evolve independently through product updates.

### Additive update rule

**Store vs Space vs Profile versioning:** `Space` is the stable workspace/ownership boundary. The OrdaX Spaces service and its versioned contract can evolve without recreating Spaces. A Profile Pack (`pizzaria-br@1`, `@2`) changes the versioned **composition**, not the application binaries. The Store and component runtime own independently versioned signed app artifacts and their install/update/rollback lifecycle. Profile `apps[]` contains only references to those app IDs; its `components[]` cannot publish `kind: app`. Reusing one app across Spaces never shares their domain data. A Profile reference alone must never make a nonexistent/uninstalled app appear available, and Store install/update is not authorized by selecting or activating a Profile.

**Read-only Store projection:** `system/services/spaces/profile-store-status.mjs` resolves the exact pinned `profilePack` identity and projects only the Store's verified snapshot. It must fail closed: no selected Space → `no-space`; inactive Space → `space-inactive`; bare/unpinned slug → `profile-unpinned`; malformed binding → `profile-invalid-binding`; exact Profile absent → `profile-not-listed`; wrong Space kind → `profile-kind-mismatch`; unavailable Store → `store-unavailable` with unknown app status. A valid Profile may reference app IDs, but never grants installation, entitlement, permission or lifecycle authority. Do not add a second Profile version field to Space; the canonical `profilePack` binding carries the exact `slug@version` identity.


Prefer additive evolution below stable ports:

- add a capability provider instead of expanding the Spaces read port;
- add a versioned action service instead of giving database authority to Surface;
- publish a new Profile Pack version instead of mutating an already-published version;
- add domain resources behind explicit Space ownership instead of embedding vertical state into the Space record;
- keep capability declaration separate from runtime availability;
- keep deployment/database projections subordinate to the canonical semantic catalog rather than creating another Space-type SSOT.

Base/USB, Surface, Space contracts, Profile Pack versions, capability providers and Web/Mobile/Desktop/native clients may advance independently as long as their versioned boundaries remain compatible.

### Degradation contract

A declared capability is never enough to expose working UI. A provider must prove a valid `ready` snapshot for the authorized Space. Missing, malformed, unavailable or failing providers remove only their capability-specific navigation/widgets/context. Capability-independent Space shell/navigation may remain available.

A failing vertical provider must not invalidate the Space record, cross authentication subjects, corrupt selection or make the OS unusable.

### Resource ownership direction

Every domain resource that belongs to a Space should carry an explicit `spaceId` or equivalent server-authoritative foreign key in its owner domain. Examples include Projects, Files, Jobs, Orders, Models, conversations, Memory scopes, automations and app state.

The domain service remains the SSOT of its resource schema. The Space record must not become a monolithic container for every vertical's state, and client-provided ownership must never be treated as authority for cross-Space access.

### Collaboration boundary

Global membership roles remain intentionally small: `owner`, `admin`, `member`, `viewer`. Business/work functions such as `pizzaiolo`, `professor`, `financeiro` or `operador-3d` belong to People/domain capability policy rather than expanding the global identity enum.

Invite is not membership. Pending invites are separate temporary entities; only authenticated acceptance may create server-authoritative membership.

### Current mutation authority — 2026-10-17

The product backend now has explicit, bounded server-authoritative mutation boundaries instead of relying on direct client table writes:

- Space creation uses `ordax_create_space_v1`; creation authority, type resolution, quota and idempotency are checked below the client, and the owner membership is created by the same server-side flow.
- Space rename/archive/restore use `ordax_mutate_space_lifecycle_v1`; direct authenticated `UPDATE`/`DELETE` on `ordax_spaces` is revoked.
- direct authenticated `INSERT`/`UPDATE`/`DELETE` on `ordax_space_members` is revoked and the historical membership write policies are removed;
- actions over an **existing** membership use `ordax_mutate_space_membership_v1` and the versioned `ordax.space-membership-actions/1` contract for `change-role`, `suspend`, `reactivate` and `remove`.
- presentation capability for the authenticated actor uses `ordax_get_space_actor_capability_v1` and `ordax.space-actor-capability/1`; `canManageMembers` is projected by the server from the canonical authorization predicate and must not be recomputed from `role` in Surface code.

All of these action paths derive the actor from the authenticated server session, revalidate current authority, use idempotency where retry is expected and keep private receipts/state out of the public Surface read model. Membership administration preserves the global roles `owner/admin/member/viewer`: only the actual Space owner can grant or administer `admin`; a delegated admin can administer `member/viewer`; owner membership is never changed through the ordinary membership-action boundary.

These backend capabilities do **not** imply that every Web/Native/Mobile UI is already wired or publicly available. Product surfaces must advertise an action only when their adapter/backend reports it supported; no UI may infer mutation capability merely because a contract exists in source.

Still intentionally absent from the current authority foundation:

- invite creation/delivery/accept/decline/revoke/expiry;
- creating a new membership outside the canonical Space-create owner bootstrap and future authenticated invite acceptance;
- voluntary member `leave`;
- ownership transfer;
- destructive Space deletion ceremony.

Those flows remain separate because their authorization, consent, token/reauthentication and audit requirements differ. They must not be folded into `ordax.spaces/1`, lifecycle actions or a generic membership mutation endpoint.

### USB launch rule

A USB release does not wait for every Space vertical or provider to be complete when those capabilities are independent from that USB channel's promised flow. The Space foundation is compatible with release when:

1. boot/Base/local runtime remain independent from Space/network availability;
2. public Space contracts remain backward compatible or deliberately versioned;
3. missing providers fail closed and degrade locally;
4. Space selection cannot cross authenticated subjects;
5. creation/quota/authorization remain server-authoritative;
6. future Space work can ship as verified product updates without requiring a new USB image unless it genuinely introduces a new Base/kernel/local-runtime requirement.

This does not permit shipping fake UI, broken promised flows, unsafe authorization or permanent mocks. It only prevents unrelated Space evolution from becoming an artificial blocker for a USB whose own gates have passed.

## Update ownership: Space core vs Store apps (canonical rule)

The **Space structure is native OrdaX core**, not an app packaged by the Store. It keeps a stable Space identity, type, membership, selection and resource ownership; its compatible read/action boundaries evolve separately from OS/Base and Store app versions. A new Space core version must not recreate the Space or rewrite domain data as an implicit side effect.

**Apps and vertical modules (Pedidos, Estoque, Caixa, models, production)** are **Store-distributed, independently versioned verified packages**, not executable code embedded in a Pizzaria/3D Profile Pack or duplicated per Space. One app version may serve multiple authorized Spaces. Its runtime/data service remains the domain SSOT, with every resource scoped to the authorized Space. Store installation/update alone never grants account or Space permissions.

**Profile Packs are immutable versioned recipes**, not a second package store or app runtime. They may reference/request Store app identifiers and compatible versions, templates and capabilities; activation must pass actual Store package signature/trust, compatibility, entitlement, permission and applicable consent gates. Declaring an app in a Profile Pack does **not** mean the app is installed, ready, available or authorized. Rollback of the recipe must not roll back the business records.

**OS/Base updates are a fourth independent lane** and never depend on a vertical app being available. An app fault does not prevent boot or unrelated Spaces. No new Store or Space update API is implied by this architecture rule; the updater and lifecycle gates must be implemented and proven separately.

This division is machine-readable under `update_ownership` in the existing `docs/contracts/spaces-and-profile-packs.json`; do not create another competing Space/app ownership registry.

### Inventory enforcement — Store remains the only app delivery owner

The Profile component inventory contract refuses `kind: "app"` records. Such records are not proof of Store installation, availability, entitlement or trust, and cannot satisfy Profile provisioning. Profile inventory continues to cover only knowledge/skill/model packs and connectors. Installed applications and individual updates remain projections of the canonical App Store/Native lifecycle, never inferred from Profile manifests or receipts.

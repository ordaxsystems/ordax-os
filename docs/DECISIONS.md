# Architectural Decisions

Status: ACTIVE LOG

This file records decisions that change the prototype's durable architecture. Do not use it as a changelog for routine edits.

## ADR-001 - Separate clean-room repository

Decision: build the simplified architecture in `washingtonmsdj/prototipo-ordax-os` instead of rewriting the legacy repository in place.

> **Namespace superseded:** that slug is historical. The canonical repository today is `ordaxsystems/ordax-os`; see `docs/REPOSITORY-OWNERSHIP.md` and `docs/contracts/repository-ownership.json`. Do not treat the old slug as a destination.

Reason:

- preserve the known legacy reference while the new model is unproven;
- avoid inheriting obsolete contracts by default;
- make every migrated responsibility explicit;
- allow the new physical layout to be designed from first principles.

Consequences:

- no bulk Git-history import;
- legacy repository remains reference/fallback during prototype phase;
- promotion requires physical gates.

## ADR-002 - Two physical partitions

Decision:

```text
ORDAX-ESP
ORDAX
```

There is no mandatory physical `ORDAX-HOME` partition in the prototype.

Reason: minimize physical layout while preserving logical separation of bootstrap, releases, persistent state and user data.

## ADR-003 - Git is source authority

Decision: `main` is the canonical implementation authority. USB/notebook contents are materializations.

Direct physical edits are experiments only until represented by an equivalent source change and validation.

## ADR-004 - Minimal pre-Git substrate

Decision: only capabilities necessary to boot, establish minimal network access, acquire/verify a trusted release, and recover from acquisition failure may exist before release activation.

The complete OS, Remote Core and Control Plane must not be baked into the bootstrap merely for convenience.

## ADR-005 - Immutable commit-addressed releases

Decision: deploy into `releases/<commit>` and activate through `current` (or an equivalent atomic pointer/state record).

Reason: reproducibility, rollback and separation between immutable implementation and mutable state.

## ADR-006 - HOME is initially logical

Decision: user/workspace data lives logically under the main partition. Backup, encryption, snapshots or quotas may evolve without forcing a separate partition.

A future physical HOME partition requires a new ADR and evidence that logical isolation is insufficient.

## ADR-007 - Remote/Control is optional post-release capability

Decision: OrdaX Remote Core and Control Plane are not required for bootstrap, normal Git/release updates, or daily development.

They may be added later as normal versioned system capabilities if a concrete need for device management, pairing, support or remote recovery is proven.

SSH is not a required product dependency.

If a future Remote/Control capability is implemented, it must use mature authenticated/encrypted transport and standard cryptography; custom cryptographic primitives remain forbidden.

This decision supersedes the earlier prototype idea that Remote Core/Control Plane belonged to the pre-Git substrate.

## ADR-008 - Legacy components are selected, not inherited

Decision: reuse from `novo-ordax-os` is component-by-component through `SOURCE-MIGRATION.md`.

Working behavior alone is not sufficient provenance. Source commit, role and validation must be known.

## ADR-009 - Clean reprovisioning is preferred for incompatible old media

Decision: once the new two-partition provisioner and disposable tests pass, an obsolete physical USB may be wiped and recreated rather than permanently supporting migration from every historical layout.

This ADR does not itself authorize a physical write. Execution still requires the destructive-operation gate.

## ADR-010 - One OrdaX product across five execution modes

Decision:

```text
OrdaX Web
 -> OrdaX Mobile (Android / iPhone)
 -> OrdaX Desktop
 -> OrdaX USB
 -> OrdaX Native (SSD/HD)
```

These are capability modes of one product, not separate forks.

They share account model, Surface source, app source and safe synchronizable user state. Device-local secrets and hardware state remain local. Mode-specific authority is expressed through capability adapters rather than copied product implementations.

This expands the original Web/USB/native prototype decision to the canonical five-mode product model.

## ADR-011 - Single-source Surface and applications

Decision: Web, Mobile, Desktop, USB and native-disk OrdaX use shared user-facing source trees wherever the feature is applicable.

Platform-specific differences are capability adapters only. Shared code may react to capability availability; it must not fork product policy by platform identity when a capability boundary can express the difference.

Copied CSS, copied screens, Android/iOS product forks, Desktop-only copies of shared apps and native-specific visual forks are forbidden.

## ADR-012 - Host-independent architecture

Decision: WSL, QEMU, PowerShell, Bash, one Linux distribution or one desktop OS cannot be mandatory architectural dependencies.

Canonical product/tooling logic is portable and shared. Thin host adapters are allowed only where raw disk, elevation or other host APIs genuinely differ.

QEMU is optional test infrastructure, never source authority or a product prerequisite.

## ADR-013 - OrdaX Creator is the single provisioning product (SUPERSEDED by ADR-032, 2026-11-30)

Decision: users create USB media and later native installations through one OrdaX Creator product with a shared policy/core.

Host adapters may integrate with Windows/Linux/macOS disk APIs but cannot fork layout, artifact or security policy.

End users must not need WSL, QEMU or a kernel toolchain to install OrdaX.

## ADR-014 - Standard cryptography only

Decision: any future OrdaX-owned remote/control protocol may own application semantics, but must not invent cryptographic algorithms.

Use mature audited transport/crypto implementations and fail-closed identity/authentication.

## ADR-015 - Initial physical media is minimum release-acquisition-first

Decision: the first USB contains only boot-critical artifacts and the minimal substrate required to reach, verify and activate a complete release.

The initial media does not preseed the normal Surface, applications, high-level services, Remote Core, Control Plane, SSH, full source checkout or build toolchain.

Target:

```text
UEFI
 -> kernel/initramfs
 -> minimal bootstrap
 -> minimal network
 -> signed release acquisition
 -> verify
 -> releases/<commit>
 -> current
```

Recovery remains available if acquisition fails. After the first verified release is activated, it remains local for normal offline boot and rollback. Network is needed for acquiring new releases, not for booting an already known-good system.

Reason: keep physical provisioning small, stable and infrequent while almost all future system development happens through Git/CI/release delivery.

See `docs/MINIMAL-USB-BOOTSTRAP.md`.

## ADR-016 - Repository-owned autonomous builds; Codex is optional

Decision: no artifact may require Codex or undocumented developer-machine state to be built.

Canonical build ownership is:

```text
main source
 -> versioned repository recipe
 -> pinned build environment
 -> CI execution
 -> tests
 -> provenance + SHA-256
 -> artifact/release candidate
```

The kernel follows this rule like every other artifact. The developer does not manually compile it as a prerequisite for ordinary work or installation.

GitHub Actions is the current executor, not source authority. Build entrypoints must remain portable to another compatible container/CI executor.

Codex may be used as an optional reviewer, investigator or parallel engineering partner. It is not build authority, release authority, source authority or a required solver.

See `docs/BUILD-AUTONOMY.md` and `docs/contracts/build-autonomy.json`.

## ADR-017 - Mutable release selector, immutable signed release identity

**Repository namespace update:** the architectural decision remains active, but the repository transfer superseded the original selector owner. The operational selector is defined by `docs/contracts/release-channel.json`; redirects from historical repository slugs are compatibility only and must not be treated as authority.

Decision: the bootstrap release channel uses the stable GitHub Releases selector:

```text
https://github.com/ordaxsystems/ordax-os/releases/latest/download/release-envelope.json
```

This URL is a **delivery selector only**. It is allowed to move when a newer release is published. It is not trusted as an authenticity source.

Authenticity remains exclusively bound by:

```text
local Ed25519 public trust anchor
 -> signed release envelope
 -> exact source repository
 -> exact source commit / release_id
 -> exact artifact size + SHA-256
```

Consequences:

- changing the `latest` target cannot make an invalid signature acceptable;
- the private signing key must remain outside Git, USB bootstrap and distributable clients;
- only the public trust anchor is embedded in the minimal bootstrap;
- key rotation requires an explicit future trust-policy ADR/protocol;
- the channel URL is source-controlled and hash-bound in `minimal-bootstrap.json`;
- a missing release endpoint fails closed into recovery on first acquisition;
- physical write remains blocked until a real public trust anchor and the remaining promotion gates are satisfied.

## ADR-018 - Product growth is capability-driven and additive

Decision: new product features and execution environments extend stable capability contracts instead of creating platform forks.

Machine-readable authority: `docs/contracts/product-capabilities.json`.

Rules:

- capability IDs are stable;
- adding a capability definition or an optional capability is the normal backward-compatible path;
- a new required capability on an existing mode requires an explicit migration;
- changing the meaning of an existing capability requires a new capability ID or contract major;
- an unknown optional capability may be ignored;
- an unknown required capability fails closed;
- security-sensitive capabilities keep explicit privilege boundaries.

Reason: allow future hardware, mobile APIs, remote-management functions, AI capabilities or entirely new modes to be added without rewriting shared product logic.

## ADR-019 - Published release protocol schemas have immutable semantics

Decision: a published release schema keeps its meaning for the lifetime of that schema. Breaking release changes require a new schema version and explicit support in every relevant owner.

Machine-readable authority: `docs/contracts/release-protocol.json`.

The current `release-manifest/1` remains exactly one complete `system.tar` addressed by source commit. Delta updates, multiple artifacts or new required fields cannot be silently added to v1.

A future version may coexist with an older version during a migration window. Optional delta delivery must preserve a verified full-release fallback until its migration policy says otherwise.

Reason: old devices must never reinterpret previously understood signed data under new semantics.

## ADR-020 - Sync semantics are provider-neutral and versioned

Decision: account/synchronization semantics are owned by `system/services/sync`, not by a database vendor, cloud provider or platform adapter.

Machine-readable authority: `docs/contracts/sync-model.json`.

Stable object IDs, object schema versions, server revisions, idempotent mutation keys, explicit tombstones and deterministic versioned conflict resolvers form the domain boundary. Client wall clocks are not conflict authority and universal last-writer-wins is forbidden.

Infrastructure may change without forcing a client-domain migration solely because the storage provider changed. Device-private keys, machine secrets, raw-disk state and other never-sync classes remain local regardless of paid plan.

Reason: keep future backend, scaling and hosting choices replaceable without locking the product model to today's infrastructure.

## ADR-021 - Shared modules follow an acyclic contract-first dependency direction

Decision: shared runtime modules depend inward through platform-neutral contracts rather than importing concrete environment implementations.

Machine-readable authority: `docs/contracts/module-boundaries.json`.

Canonical direction:

```text
contracts
  <- services
  <- apps
  <- surface

contracts/services
  <- adapters

contracts/services/apps/surface/adapters
  <- composition
```

`system/contracts/` is intentionally small and only gains concrete interfaces when a real implementation requires them. It is not a speculative framework layer.

Surface/apps/services do not import concrete Web/Mobile/Desktop/native adapters. Adapters implement capabilities and do not own shared screens or application policy. Dependency cycles are forbidden. Temporary compatibility bridges require an owner and removal condition; permanent ownerless bridges are forbidden.

Reason: keep modules replaceable and independently evolvable as the codebase grows, while avoiding both monolithic coupling and premature abstraction.

## ADR-022 - Runtime component trust and activation are independent boundaries

Decision: independently delivered runtime components use a trust domain and activation lifecycle that are distinct from the whole-OS release boundary.

Machine-readable authority: `docs/contracts/runtime-component-package.json`.

A runtime component release is bound as:

```text
runtime-component public trust
 -> Ed25519 signed component release descriptor
 -> exact component id + semantic version + source commit
 -> exact package size + SHA-256
 -> exact component-package manifest SHA-256
 -> exact packaged file hashes
 -> immutable staged slot
```

The whole-OS release trust anchor is not implicitly reused as component trust. A canonical component key requires its own explicit custody/promotion decision outside Git. Ephemeral CI keys may prove the protocol but cannot establish product trust.

A valid signature authorizes verification and staging only. It does not authorize direct activation. Promotion requires a separate runtime-health gate:

```text
signed + verified package
 -> immutable slot
 -> pending
 -> runtime load/mount
 -> health observation
 -> promote current
 -> preserve previous
```

Production slot activation remains blocked until this full path exists for a component. During Git-first prototype development, a first-party app may instead declare `releaseMode: "git-app"`: its source, semantic version and runtime entrypoint are owned by the app, while delivery still arrives through the ordinary Git checkout/reload path. `git-app` does not claim signed independent activation, a `current/previous` slot pair or component-local rollback.

When the product reaches the MVP/real-user hardening phase, an app may move from `git-app` to `component-slot` only after signed verification, pending health, promotion and rollback are implemented and proven.

Reason: development speed and production activation safety are separate concerns. A cryptographically valid package can still contain a runtime regression; the signed-slot protocol remains fail-closed without forcing prototype app development through production ceremony.

## ADR-023 - Release-signing custody is provider-neutral and must be rotatable

Decision: the OrdaX release protocol must not permanently depend on one exportable private-key file, one workstation, one GitHub secret or one cloud provider.

The first controlled physical prototype may use the locally generated Ed25519 PEM under the canonical ceremony because it keeps the private material outside Git/USB/CI artifacts and allows the bootstrap/update protocol to be proven without paid infrastructure. This local key is a **prototype signing backend**, not the final production custody model.

Canonical responsibility split:

```text
GitHub / CI
 -> source + build + orchestration + short-lived authorization

Signing backend
 -> local-pem for controlled prototype/development
 -> managed non-exportable KMS/HSM for later production custody

OrdaX devices
 -> verify only public trust + signed release metadata
```

Rules:

- GitHub is not a private-key custodian.
- The signing API/protocol must remain provider-neutral; changing custody provider must not require changing the device-side release protocol.
- A managed KMS/HSM backend is deliberately deferred while the project has no budget requirement for it; it is not a blocker for the first controlled physical Stable/MVP proof.
- The current local PEM must never become the only unrecoverable production authority.
- A signed trust-transition/rotation protocol is required before broad public distribution.
- Losing one workstation, one local file, one operational release key or one provider account must not permanently end the ability to publish future trusted updates.
- Root/recovery policy may later use threshold authorities; its exact provider/topology is a separate decision and must not be hard-coded into the v1 release envelope.
- End users never receive, back up or manage publisher private keys.

Reason: preserve zero/low-cost prototype velocity now while ensuring the long-term trust architecture can move to non-exportable managed custody and recover from operational key loss without reprovisioning the entire installed population.

## ADR-024 - OrdaX Intelligence is a system layer with replaceable inference

Decision:

```text
Surface / applications
 -> shared Runtime and authorized context
 -> OrdaX Intelligence
 -> AI Runtime / Inference Broker
 -> local model by default in Stable/MVP
```

OrdaX Intelligence is a first-class system service, not an application. A conversational Assistant may exist as one client, while Files, Notes, Search, Settings, diagnostics and future automation may consume the same stable intelligence contract.

For Stable/MVP, local inference is part of the target distribution and is not exposed as a Creator option to omit system Intelligence. This product requirement is deliberately separate from boot criticality: a failed or unavailable model degrades Intelligence but must not block boot, recovery, files or updates.

The stable product boundary is `ordax.intelligence/1`. Engine/model execution remains behind `ordax.local-ai/1`, allowing llama.cpp/Qwen or future local backends/models to change without redefining product semantics.

The MVP Intelligence authority is consultative only. Prompt text never grants privileges. File writes, commands, package installation, external network transmission, system changes, disk operations, tools, agents and persistent memory require explicit future contracts/policies; none is implied by installing a local model.

This decision selectively reimplements the useful architecture invariants documented in `washingtonmsdj/novo-ordax-os` rather than copying its runtime.

## ADR-025 - Personal OrdaX is an orchestration layer, not a new authority

Decision:

```text
identity + Workspace/Projects + Spaces + Memory + Intelligence
                         |
                         v
                   Personal OrdaX
                         |
                  work + activity
                         |
            existing grants / Action Gateway
                         |
                 bounded execution
```

OrdaX may evolve toward persistent, proactive and eventually background work, but the personal
orchestration layer must reuse the product's existing identity, Memory, Space/project scope,
Intelligence and capability-grant authorities.

The stable foundation is split into `ordax.personal-work-item/1`,
`ordax.personal-activity/1` and `ordax.personal-action-decision/1`.

Rules:

- prompt, model output, Profile Pack, Memory content and project content never create action authority;
- sensitive writes, external egress and device control require an explicit existing grant reference;
- generic shell, raw disk, release-key access and physical-write authorization remain outside this layer;
- activity is visible and ordered so autonomous evolution does not become hidden execution;
- execution backend is replaceable: future local, Edge or cloud workers must preserve the same work,
  activity and permission semantics;
- specialist or multi-agent workers, if added later, operate below the same personal owner boundary
  instead of creating parallel Memory or permission systems;
- the current Stable/MVP remains consultative: background execution, proactive research and
  specialist agents are not enabled by this ADR.

Reason: the repository already contains the durable identity, Spaces, Projects, Memory, Intelligence
and Action Gateway boundaries. Composing them into one personal work model scales the product
without creating a second agent stack or coupling OrdaX to one model/provider.


## ADR-026 - Integrated MVP scope is distinct from per-release availability (2026-10-08)

> **Partial supersession by ADR-032 (2026-11-30):** the Creator application, physical writer and associated Native-install path were retired. Do not treat their historical implementation or launch scope as active work. A future official image + Rufus direction is documented separately and remains unimplemented.

Decision: **Every product capability with a substantive implementation already started belongs in the integrated MVP consolidation inventory**, across OrdaX OS, Apps, Runtime and Platform. No artificial rule pushes started work to "post-MVP" merely to close an issue or ship a narrow USB release. This includes the existing Native SSD/NVMe/HDD installation foundation, alongside boot, Creator, Account, Intelligence, Memory, Profiles/Spaces, Store/apps, Studio, site, platform and update/recovery.

Do not equate **scope** with **public availability**. Each capability must have one canonical owner, a coherent functional slice, verified compatibility, negative security tests where relevant, host-specific proof and an authorized release. A source file, PR, package candidate or signed manifest cannot, by itself, claim a usable feature. Unready capabilities remain safely unavailable and recorded with specific gates; improvements may be integrated before or after the first USB release without destabilizing its known-good path.

> **Historical scope superseded by ADR-032:** the following Native/Creator implementation target is retained only to preserve the original decision record. It is not an active MVP target, backlog item, source owner, installation path, or authorization. Do not implement it from this historical paragraph.

~~Native installation is an **in-scope MVP engineering and homologation target**, using the existing Creator Core and shared `native-disk` profile. Initially whole-disk only, with exact-target identity, source-boot protection, explicit destructive confirmation, verified signed release, independent readback, actual UEFI boot without USB, first-boot health and recovery/rollback. It is **currently not implemented/authorized for physical APPLY**; neither documentation nor this ADR grants privileges or changes flags. Keep the current Stable runtime and public site USB-only until the Native path passes its independent gates. Promotion must update authoritative machine-readable contracts, consumer tests and operators' approvals atomically in an implementation PR. Never advertise install where the code cannot safely perform it.~~

Release governance remains progressive: a safe USB candidate may be shipped while independent work is still in progress, but finishing that candidate does not silently close the full integration backlog. Features proven in their own environment can enter subsequent signed releases, including before a public launch. The work coordination issue must retain real blockers and evidence for every unfinished started capability.

This decision refines earlier USB-only **MVP scope** language in ADRs/docs; it does not rewrite history or revoke earlier physical-write safety gates. Scope owner: `MVP.md`; actual runtime activation and proof owner: matching machine-readable contracts and destination receipts in the responsible owner; `docs/CURRENT-STATE.md` is a navigation index only.

## ADR-027 - OrdaX Intelligence transversal e ChatGPT/plugin desacoplados do Studio (2026-10-10)

**Decisão:** Intelligence é uma capacidade sistêmica de `ordax-os`, consumida por Web/OS/Studio e aplicativos via contratos públicos, sem provider, memória, sessão, action broker ou catálogo duplicados nos clientes. O plugin `ordax-chatgpt` permanece sob `ordax-platform` e é um canal **ChatGPT externo → OrdaX**, independente do canal **chat OrdaX → provedor de IA**. “Disponível na raiz” é escopo de produto/autoridade, não transferência de source para outro repositório. O Studio é um consumidor e não é pré-requisito para executar uma solicitação autorizada via Product MCP.

**Consequências:** IA local continua baseline; adapters de provedor externo exigem canal oficialmente/contratualmente suportado, egress e provas; o plugin não cria API para embutir a sessão do ChatGPT Web no nosso painel. Apps first-party declaram intents/manifests verificados, mas nunca grants. Side effects dependem dos atuais Action Catalog, approvals, grants e Action Gateway, com recibos e escopo. Usar ações nativas antes de controle visual, que permanece fallback quando apropriado. `authority=none` permanece invariável na saída do modelo.

**Implementação e gates:** esta é uma decisão, não conclusão de funcionalidades. Revalidar `docs/INTELLIGENCE.md`, `docs/CAPABILITY-FABRIC.md`, `docs/APPLICATION-ACTIONS.md`, contratos versionados, source, recibos e owners; `docs/CURRENT-STATE.md` serve somente para localizar essas fontes. As PRs experimentais [Apps #192](https://github.com/ordaxsystems/ordax-apps/pull/192) e [Runtime #63](https://github.com/ordaxsystems/ordax-runtime/pull/63) não habilitam ChatGPT real; [Apps #197](https://github.com/ordaxsystems/ordax-apps/pull/197) não prova Studio Web E2E. Para provenance do roteiro daquele ciclo, consultar o [snapshot histórico de Intelligence](https://github.com/ordaxsystems/ordax-os/blob/d4027cd6d4c2458b735946767043d6ba49526dad/INTELLIGENCE-HANDOFF.md); trabalho atual parte de `docs/INTELLIGENCE.md`, contracts e owners.


## ADR-028 - Space UX is domain-semantic and capability-projected (2026-10-15)

Decision: a Space type owns domain/UX semantics, while runtime availability is projected exclusively from real capability providers. Profile Pack remains the versioned technical composition owner and does not become the owner of Space navigation, dashboard cards, operational metrics or business state.

**UX clarification (2026-10-31):** `Spaces` is the **sole ordinary-user entry point** for professional workspaces. Creation selects a Space type and resolves its exact approved Profile Pack automatically. There must not be a second top-level `Perfis Profissionais` management journey, duplicate Space identity or separate account. Profile versions, permission review, installation state, rollback and advanced changes belong beneath the selected Space's professional-composition settings. Internal create, provisioning, approval, activation and health remain separate authorized operations, with a recoverable pending state; a create receipt must never be misrepresented as completed installation. Canonical UX details: `docs/SPACES-AND-PROFILES.md`. This refines this ADR without inventing another registry or backend.

Canonical flow:

```text
Space identity + domain.subtype
  -> allowed capability set
  -> ready capability providers for that authorized Space
  -> contextual navigation + dashboard widgets + Space-card metrics
  -> authorized current-Space context for Aura
```

A capability declared by a type is not installed/available merely because the type or Profile Pack exists. Missing, unavailable, malformed or failing providers degrade cleanly and cannot block boot/Surface. A widget or summary metric is omitted unless its ready provider supplies the exact value; the UI must not synthesize mock numbers. Providers declare explicit Space-type scopes, and providers for the same capability may coexist only when those scopes are disjoint; runtime resolution uses capability plus Space type, never capability name alone. The global OrdaX sidebar is a separate Surface owner and is never replaced by Space contextual navigation.

Space type definitions may be structured ahead of product promotion, but a `deferred` type publishes no contextual capabilities/navigation/widgets until a later explicit promotion. This allows School, Achegue-se operational and Development semantics to be modeled without advertising them as available products. Canonical Space semantics are owned by paired `ordax_spaces.domain` + `ordax_spaces.subtype` and projected through the Account boundary. Existing Pizzaria and Impressão 3D Profile bindings remain only as a legacy fallback when both canonical fields are absent; the binding is never backfilled as semantic authority and does not confer capability availability.

Aura remains the single OrdaX Intelligence layer. Space projection may provide only current-Space-bound authorized context and never turns Aura into the transactional SSOT. Domain owners remain authoritative for orders, jobs, users, students, payments and other business data.

Implementation note (2026-10-15): the first promoted provider is `system/services/spaces/aura-provider.mjs`. It reuses the already authorized selected-Space Intelligence owner, requires exact selected-Space identity plus real inference availability, and emits no dashboard metric. This promotion does not imply availability of any domain transaction capability.

Machine-readable/versioned contracts: `system/contracts/space-experience.mjs` and `docs/contracts/spaces-and-profile-packs.json`. Semantic catalog owner: `system/services/spaces/type-catalog.mjs`. User-facing type presentation owner: `system/services/spaces/presentation.mjs`; explicit `domain/subtype` takes precedence and Profile Pack resolution is legacy-only when canonical semantics are absent. Projection owner: `system/services/spaces/composition.mjs`.

## ADR-029 - Client delivery must not depend on USB Creator (2026-10-31)

> **Owner/tooling status superseded by ADR-032 (2026-11-30):** this decision remains historical architecture policy. The Creator-specific impact classifier and its tests were removed with Creator; current client-only impact is owned by the independent Surface/Site tools and their current contracts.

Decision: OrdaX Desktop Windows and OrdaX Web are independent delivery
artifacts. Their changes use their own installer/Native Windows or Chromium Web
build and verification paths, without a dependency on Creator, Buildroot,
Linux kernel, initramfs, USB provisioning or physical USB testing.

The product remains one canonical codebase/contract graph: Surface visual code
belongs to `ordax-surface`, shared Account/Spaces semantics to their original
owners, and product capability availability to authenticated runtime receipts.
Windows-only behavior lives in `system/adapters/desktop/` or the installed
Windows host; Web-only composition lives in `system/composition/web/`.
Do not add Desktop-only conditional wiring into
`system/composition/native/main.mjs` merely to save a client-layer change.
Native shared entrypoints, boot code, and Web adapters used by Native still
require their legitimate impact proofs.

The authoritative dependency relationship is
`docs/contracts/build-autonomy.json#client_build_independence`.
`tools/ci/creator_owner_impact.py` (retired with the Creator owner; see `docs/BUILD-AUTONOMY.md`) and its tests classified only proven
exclusive client owners as lightweight; unknown and mixed deltas fail
closed. Neither the client classifications nor the absence of a Creator
build proves a released Desktop, Web login, Space creation UI, or Profile Pack.

## ADR-030 - First usable integrated Windows delivery before independent USB completion (2026-11-06)

> **Creator and Native-disk installation scope superseded by ADR-032 (2026-11-30):** the current OS has no Creator owner, physical writer or canonical Native disk installer for distribution. Scope note: a disposable-disk owner executor does exist (`system/surface/runtime/owner_disk_installer.py`, `docs/ARM64-AND-DISK-INSTALLER.md`) and an Owner Development USB image is recordable (`docs/USB-DEV-IMAGE.md`); both are owner-development artifacts under explicit destructive authorization, not a canonical installer or public distribution (see `docs/CURRENT-STATE.md`). The old Native whole-disk installation target is no longer an active launch capability. Windows/Surface/Apps/Site ownership below remains historical context only where those paths have since moved.

> **Owner update (2026-11-21):** the separate Desktop, Surface and Site repository roles described in this historical decision were superseded by same-commit modules in `ordax-os/main`. The physical Windows installer acceptance criteria below remain mandatory. See `docs/contracts/repository-ownership.json`.

> **Operational sequencing superseded on 2026-11-13.** The Windows acceptance criteria below remain valid for declaring the Desktop channel usable, but Windows is no longer a global prerequisite or priority queue for OS/USB, Surface, Apps, Creator, Site or Intelligence. ADR-031 and the current `MVP.md` define parallel owner execution and synchronization only at real adoption points.

**Decision:** Prioritize one verified **operational first-user release** of OrdaX Desktop Windows, rather than counting isolated repository PRs as product completion or waiting for the separate USB/Buildroot/Creator path. “MVP operacional” means a complete, honest vertical journey for the declared channel, **not** a fork, a second product, a simulated feature or removal of started capabilities from the integrated launch baseline (ADR-026 and `MVP.md`).

**First-channel acceptance:** One canonical installer and actually running Surface; real Account and authorized Space; Store reading the official verified catalog; at least one actual first-party app installed, launched with its own authority, updated and removable; compatible host/app update with appropriate health/recovery; exact source/provenance and physical Windows proof. Source, CI, preview and declared version are not equivalent to installed execution. A controlled early-user cohort may receive only the capabilities actually proven and advertised. Unproven features remain fail-closed and visible as unavailable when relevant.

**Execution/ownership:** `ordax-desktop` owns its Desktop packaging/delivery responsibility; `ordax-os` owns host composition, lifecycle and update boundaries; `ordax-surface` owns shared UI; `ordax-apps` owns removable apps; `ordax-platform` owns identity/grants; `ordax-site` owns public distribution. Use immutable compatible revision pins and verified receipts across owners, **not duplicate modules** or forced identical repository HEADs. Reuse existing PRs, tests and CI by impact; changes confined to Windows/Web must not trigger USB/kernel builds without a causal requirement (ADR-029).

**Scope retained:** USB, Native disk, Runtime/MCP and already started product capabilities remain in their current owners and baseline. They are not prerequisites for an independent Windows release unless they are part of that release's declared user journey or a real safety dependency. Security, isolation, signing, authorization, honest status, update and rollback/recovery gates cannot be deferred merely to claim launch. Keep proof receipts in the responsible owner and `docs/evidence/` when appropriate; use `docs/CURRENT-STATE.md` only to navigate to those sources. `MVP.md` remains the single scope/acceptance SSOT, not another roadmap or per-repository MVP.

## ADR-031 - Repository separation is ownership; product integration is composition (2026-11-13)

> **Update (2026-11-30):** the Creator owner, installer and media-writer flow were retired by ADR-032. Any previous Creator references below are historical composition context, not an active dependency or execution path.

> **Partial supersession (2026-11-21):** this original cross-repo topology is historical for Desktop, Surface and public Site. They now reside respectively in `desktop/`, `system/surface/` and `site/` of `ordax-os/main`. The original independent-owner boundaries still apply to Runtime, Platform and Apps according to the **current ownership contract**. Creator was retired by ADR-032 and has no active owner role. Do not resurrect retired checkouts or source locks.

**Decision:** OrdaX repositories remain separated by responsibility, but they form one product through versioned contracts, immutable artifacts and direct-dependency composition. Repository separation must reduce coordination, not create a distributed monolith that requires synchronized PRs across every owner.

For Native delivery, `ordax-os` is the composition owner: it owns host/services/lifecycle/contracts and selects exact compatible external revisions through the existing locks and component/release mechanisms. This does **not** make the OS the source owner of Surface, Apps, Intelligence, Runtime or other external components.

The dependency graph is intentionally one-directional:

```text
Surface / Apps / Intelligence / capability owners
                    |
                    v
             OrdaX OS composition
                    |
             verified candidate
              /             \
       Desktop host       Retired Creator media (historical)
```

The public Site consumes authorized published catalog/assets and remains outside Native composition.

**Direct-dependency rule:** a consumer pins only the direct dependency it actually composes. A transitive component must not be pinned again by every downstream consumer. Therefore Desktop consumes the OrdaX/OS composition candidate rather than independently integrating Surface; Surface consumes capability ports rather than implementations; Apps publish packages/catalog entries rather than source copies.

**Operational consequence:** independent owners advance in parallel and synchronize only when a new contract/artifact/revision is adopted. Compatible producer changes do not force immediate consumer PRs. Incompatible changes require a versioned contract transition and explicit adoption. No forced identical repository HEADs, source mirroring, manual Web-to-device ports or cascade PRs for bookkeeping.

**Completion consequence:** implementation, integration, deliverability and product acceptance are distinct states. Merge/CI is not proof of installed Desktop, booted USB or installed app. Conversely, a local source change is not required to perform unrelated physical/release gates.

Existing machine-readable contracts remain authoritative: `docs/contracts/repository-ownership.json`, source locks such as `docs/contracts/surface-source.json`, component/package/channel contracts, build-autonomy contract and signed release manifests. This ADR defines their cross-repository composition rule and creates no second manifest.

## ADR-032 - Retire OrdaX Creator and defer official image distribution (2026-11-30)

**Status: ACCEPTED. Supersedes ADR-013 and the Creator/Native-install portion of ADR-026.**

> **Scope note (2026-12-21):** the statements below retire the Creator product and its writer/installer; they do not deny the owner-development artifacts that exist outside the canonical distribution path — the disposable-disk owner executor (`system/surface/runtime/owner_disk_installer.py`, `docs/ARM64-AND-DISK-INSTALLER.md`) and the recordable Owner Development USB image (`docs/USB-DEV-IMAGE.md`), both usable only under explicit destructive authorization. Neither is a Creator replacement, a canonical installer, a Stable release, or public distribution; see `docs/CURRENT-STATE.md`. The decision body below is unchanged.

### Decision

Retire the OrdaX Creator product from the active OrdaX OS source. Remove its standalone Windows app, Go Core, media-consumer channels, physical writer, Native-install path, Creator-only release/signing tools, contracts, tests, workflows and installation documentation. No active Creator owner, application package, updater, publisher or disk-writer implementation remains.

Do not replace it with another OrdaX writer or installer. Keep one structural future proposal only: docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md.

The intended future distribution is a single complete, reproducible, signed OrdaX OS image, written by the user with an external tool such as Rufus. That image does not exist as a complete, physically validated installation artifact today. The existing bootstrap seed is not a full installation image and must not be advertised as Rufus-ready.

### Responsibilities retained in the OS

- ordax-os/main remains the single source for OS boot, storage/runtime composition, release recipes, public trust policy and signed release manifests.
- The OS must verify signed release identity and integrity before activation.
- system/supervisor remains the only owner for update transaction, health, known-good, activation, rollback and recovery after boot.
- The external image-writing utility does not become an OrdaX source owner, release authority, trust authority, updater or runtime dependency.

### Scope retired

The Creator-based Native disk-install workflow is not an active MVP implementation target. Do not restore creator.native-install, creator.usb-media, host.raw-disk, the Native install broker, or a second raw-disk writer as part of the current product. Any future SSD/NVMe/HDD installation requires a separate decision and proven product requirement; it is not implied by this retirement.

### Re-entry criteria

Reopen this subject only when a concrete distribution requirement exists. First prove a complete official image, capacity-safe layout/expansion, manifest and signature binding, removable-media readback, UEFI boot, first-boot health, offline reboot and recovery on disposable media. Only then decide whether Rufus is sufficient or whether one narrowly-scoped OrdaX component is unavoidable.

Until those gates are met, the proposal remains documentation only. No Creator code, package, workflow, release, or second SSOT may be reintroduced.

## ADR-033 - One public MCP entry point for ChatGPT (2026-12-01)

**Status: ACCEPTED.** The only supported external MCP registration for the OrdaX user in ChatGPT is **OrdaX MCP**, at `https://mcp.ordax.com.br/mcp`. Do not expose a separate Forge MCP registration or create another versioned endpoint for the same user journey.

### Ownership and implementation

- **Platform** owns the public MCP protocol, OAuth identity, grants, instance routing, remote dispatch, PostgreSQL receipts and audit.
- **Runtime** owns local device execution and the native Forge executor transport.
- **Apps** owns the Forge product, UI, App-owned tool catalog, Task/project semantics and its internal `ordax.forge/1` contract.
- **OS** owns the cross-repository boundary and this decision; it does not copy the implementation or task store from another owner.

> **Ownership reconciliation pending:** `docs/contracts/repository-ownership.json`, the operational owners table in `docs/REPOSITORY-OWNERSHIP.md` (§10) and `docs/CURRENT-STATE.md` register Forge App/Core, Forge MCP and Forge Git under the independent `ordaxsystems/forge` repository, which this ADR does not mention. Whether the canonical Forge owner is that repository, Apps, or product-in-Apps with source in `forge` is an open owner decision, to be closed by a reconciling note here or a successor ADR. Until then, neither reading alone is the complete map.

The OrdaX MCP session may project the live Forge App catalog and internally route Forge-owned tool calls through the existing Platform gateway. This is a single external interface, not generic app dispatch. It must preserve OAuth owner/client identity, explicit instance selection, live catalog digest validation, write retry correlation, Task/command claims, fencing, receipts and Runtime-side enforcement. The Forge App remains optional and removable; its capabilities do not become OS boot or authorization dependencies.

### Single source of truth

Continue using the existing Forge App state and the existing PostgreSQL gateway/action records. Do not port Forge Tasks, dependencies, leases, messages, project memory or receipts into `ordax_core.OrchestratorStore`/Runtime SQLite. The Runtime local orchestrator is a different local contract and must not become a second remote Task authority. Do not create a second database, coordinator, scheduler, queue or task schema to bridge the two systems.

The OrdaX MCP OAuth client must have its own owner-scoped instance binding. Reuse the existing explicit list/select flow and compare-and-swap semantics; do not silently transfer an old OAuth client's binding or infer authorization from a shared account. Before the first real Forge read, the Owner must also authorize the existing least-privilege `forge-app-read` profile for the exact OrdaX Product MCP OAuth client and selected device. Do not copy or transfer the old Forge MCP client's read grant. This profile is distinct from `full-computer-control` and from per-repository Runtime read/write/process grants. Existing old-client bindings and receipts remain historical evidence until their own retention policy applies; never rewrite or delete them as part of endpoint cutover.

### Cutover and retirement

1. Publish the Forge App catalog and tool dispatch inside OrdaX MCP, with the exact same OAuth client, PostgreSQL authority and request correlation checks as the canonical endpoint.
2. Prove one instance selection, read, write, idempotent retry, Task claim/fence, action status and failure reconciliation through OrdaX MCP, including a real authenticated Runtime executor.
3. Verify that old outstanding requests are terminal or reconciled before disabling the old hostname. Do not replay uncertain commands.
4. Retire the public MCP resource and OAuth discovery paths on `forge-mcp.ordax.com.br` (HTTP 410) and update the existing ChatGPT registration to OrdaX MCP. Until the already-installed physical Forge App is updated and its native route is proven, preserve only the typed authenticated `/v1/forge/instance/*` compatibility paths on the old hostname, internally forwarded to the same canonical gateway. All other old-host paths return 410. Remove these native compatibility paths in a separate change after canonical-host presence and receipts are observed. Keep App source, native executor, project data and historical receipts.

No grant is broadened by merging catalogs. A successful OAuth session, catalog listing, target presence or queued receipt alone does not prove execution. Release/deployment and the real device E2E remain separate gates. Never delete the Forge App or its state as a side effect of retiring the second MCP registration.

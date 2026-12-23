# Account Sync and Plans

Status: CANONICAL FOR PROTOTYPE

> State map (reviewed 2026-12-21; revalidate before announcing any
> capability). Canonical code in this document does not mean an activated
> feature — each section declares its own gates:
>
> | Capability | Source / proof | Activation |
> | --- | --- | --- |
> | Cross-device sync | Partial source/backend; two-client proof with a real account still pending | Not publicly activated ("Em breve") |
> | Cloud Memory | Source boundary defined | Disabled for the public MVP |
> | Owner device console (`full-computer-control`) | Inventory/authority/activate/revoke routes in source; publication authority is the code on `main` (see below) | Owner-controlled release, not general public availability; gates `ORDAX_MCP_OWNER_DEVICE_GRANT_ENABLED` / `ORDAX_MCP_OWNER_PROJECT_GRANT_ENABLED` still apply |
> | Project / GitHub OAuth onboarding | Routes in source | Manual `owner_project_rollout=enable` mechanism authorized, but not activated in this stage; binding and Project grants keep independent gates, off until E2E proof and future approval |
> | Commercial catalog | Reference BRL prices | No checkout |
> | Public registration / recovery / close | Flows exist in source | Off in the gateway until legal activation (see `docs/PUBLIC-LEGAL-READINESS.md`) |

## One identity

An OrdaX user has one account across every supported product mode:

```text
Web
Android / iPhone / iPad
Desktop
USB
Native
```

The account owns identity, entitlements and synchronized user state. A device owns only device-local state and secrets.

## Account activation on Native/USB

OrdaX OS is **one product**: Dev and Stable share the same First Run,
Identity Session contract, Native Account gateway adapter and online-account
activation. Their update channels differ, not their authentication semantics.

A successful login HTTP response is only a credential-operation acknowledgement.
The Native Host must fetch a **fresh authenticated** `/auth/session` response
from the configured HTTPS account gateway, verify the canonical schema, provider,
subject and email, and return a sanitized public session projection. The Web/USB
credentials adapter independently requires a fresh same-origin session before
telling the interface that the account is active. HTTP redirects, opaque
responses, unavailable backends, missing subject identity and anonymous sessions
must not be presented as successful logins. Registration awaiting email
confirmation is explicitly `confirmationRequired`, not signed-in.

First Run is offline-first. An initial failed probe cannot permanently disable
the login controls after Wi-Fi is connected: entering/resuming the Account step
refreshes existing Identity Session/Actions owners and displays a bounded user
retry action. A user can still choose `Continuar sem conta`. The clock, DNS
and verified gateway availability must be tested separately in QEMU/physical
hardware before live login activation is declared proven.

The canonical USB/Native credential policy is `docs/contracts/native-account-session.json`.
The Native Account Gateway remains the single account-session owner. The same Native
Host PIN/password verifier can unlock an AES-256-GCM encrypted refresh-cookie vault
only when the local secret is a strong passphrase (at least 16 characters),
using memory-hard scrypt with a distinct random salt. Short PINs remain
screen locks only: a copied USB has no hardware-backed rate limiting, so
persisting an offline-guessable refresh token would be unsafe.
The kernel keyring remains the current-boot cache. Once unlocked, the Gateway
revalidates and renews the restored session online; a revoked or permanently
expired account session requires login, and no offline cloud session is invented.
The keyring copy is only ever replaced by a complete cookie pair or erased by
an explicit session teardown: a response that deletes or rotates a single
cookie never erases the stored pair, so the still-valid half of the session
keeps same-boot continuity across Native Host restarts.
Explicit logout deletes the encrypted vault and revokes the Gateway session.
Legacy plaintext `session.json` is cleanup-only. This conditional capability
does not claim short-PIN persistence, TPM enrollment or physical USB proof.
Dev and Stable share the same session implementation and differ only in update channels.

## Spaces and professional Profile Packs

The account profile identifies the user. **Spaces** organize contexts of work, projects, memory and future collaboration.

A professional profile such as Developer, Creator, Business or Legal is modeled as a versioned **Profile Pack applied to a Space**, not as another user identity and not as another operating system.

Profile Pack categories are not paid merely because of their name. Future plans may monetize measurable ecosystem value such as additional active Spaces, shared membership, cloud memory/history, sync/backup capacity, external-model compute, connectors, automations and support.

The pre-MVP foundation carries a **provisional two-private-Space default** for the free experience. This is a product-capacity default, not a frozen price or final commercial tier.

Profile Packs may compose apps, templates, knowledge-source policy and Intelligence defaults, but they cannot grant privileges, bypass app signature verification or bypass entitlement checks.

## Cross-device continuity — incremental backend v2 + Web/Native source integration

The account-scoped synchronization backend is applied to the dedicated `ordax-control-plane` project. It provides owner-scoped RLS, stable object IDs, per-object server revisions, idempotent mutation keys, explicit tombstones and optimistic conflict detection. Backend v2 also records an immutable account change sequence: first reconciliation uses `ordax_sync_snapshot_v1` to obtain an atomic object snapshot plus baseline cursor, mutations use `ordax_apply_sync_mutation_v2`, and later reconciliations page through `ordax_pull_sync_changes_v1`. This avoids incorrectly treating a per-object revision as an account-wide cursor.

The canonical backend and Web transport adapter support `appearance`, `preferences` and `workspace-metadata`, and the Native/USB composition currently runs the account-sync orchestrator for those classes. The Web composition does not yet mount that orchestrator, so Web-to-USB continuity is not currently available. Native portable preferences are limited to accessibility contrast, motion and text scale; regional locale and time zone are not in the sync allowlist. Web stores its preferences locally. Each Native client persists a subject-bound checkpoint containing the opaque account cursor plus known object revisions; Native stores it in private device state and degrades to an in-memory session checkpoint if durable checkpoint persistence is unavailable. Provider tokens remain outside Surface JavaScript. A credential-safe two-client proof harness has a manual-only GitHub Actions wrapper: it opens two independent cookie jars for the same dedicated proof account, proves A -> B incremental delivery, tombstones the unique proof object and uploads only a sanitized receipt with cursors/source provenance. The workflow requires encrypted repository secrets and does not persist account identifiers, credentials, cookies or tokens. It has not yet been executed with a real proof account, so multi-device E2E remains pending. Mobile still lacks its final integration. Native/USB physical proof and public same-origin browser activation also remain pending, so synchronization remains **Em breve** in public copy and is not advertised as a released MVP capability.

### Live proof execution boundary

The real continuity and session-revocation proofs are deliberately **manual-only**. They require a dedicated, non-admin OrdaX proof account that is already valid for password sign-in; do not use a personal or production user account. Store its credentials only as GitHub encrypted repository secrets named `ORDAX_PROOF_ACCOUNT_EMAIL` and `ORDAX_PROOF_ACCOUNT_PASSWORD`. Never commit them, paste them into workflow inputs or save them in proof artifacts.

Run `Account Sync Two Client Proof` to prove two independent sessions observe the same incremental account stream and the temporary proof object is tombstoned. Run `Account Session Revocation Proof` to prove local logout invalidates session A and its captured refresh token without revoking independent session B. Both workflows upload only sanitized receipts and remain pending until a real credentialled execution succeeds. The receipts intentionally exclude account identifiers, credentials, cookies and tokens.

The architecture remains prepared for future synchronized state such as:

- appearance and theme;
- preferences;
- workspace metadata;
- app-state metadata that is safe to move between devices;
- explicitly selected cloud-backed user content.

The long-term target is that one identity can continue safely across supported experiences without account silos. This is a future service objective, not an MVP availability claim.

### Cloud Memory source-of-truth boundary

Cloud Memory remains **disabled for the public MVP**. The canonical persisted source of truth is `public.ordax_memory_items`; `private.ordax_sync_objects` is only a transport mirror for Memory through the deployed server-authoritative `ordax_apply_memory_mutation_v1` boundary, which updates canonical Memory and sync/tombstone state atomically. Independent client dual-writes are forbidden. The manual proof path now models two independent authenticated sessions of the same dedicated non-admin account: Client A mutates Memory and Client B verifies incremental delivery, stale-revision rejection and the final tombstone/canonical deleted state. The proof still requires a `memory.cloud.enabled` entitlement that was provisioned before the run and cannot create that entitlement itself. Public rollout remains disabled until that real authenticated execution and the remaining rollout policy are explicitly approved.

The proof entitlement has a separate operator-only source boundary: it can issue only account-scoped `memory.cloud.enabled` for the two-client proof, requires a 5–30 minute TTL plus exact source commit and audit reason, and exposes no EXECUTE privilege to public, anonymous, authenticated or service-role clients. Applying that schema does not issue any grant; selecting the dedicated proof account and invoking the operator function remain explicit later actions.

The initial future-eligible scopes are account and Space only, gated by authenticated ownership/access plus the server-authoritative `memory.cloud.enabled` entitlement. Device/session/project and restricted Memory remain excluded from cloud sync until separate policies exist. Deletion must propagate as an explicit tombstone; wall-clock last-writer-wins is not an acceptable universal conflict rule. The machine-readable gate is `docs/contracts/cloud-memory-sync-boundary.json`.

## Never-sync boundary

The following classes remain local regardless of plan:

- private device keys;
- machine identity secrets;
- hardware-specific drivers;
- raw disk state;
- ephemeral caches;
- credentials that are intentionally device-bound;
- privileged recovery material whose security contract requires locality.

A paid plan never turns device-private security material into cloud-synchronized data.

## Offline-first behavior

Clients may continue working with locally available data while offline. Synchronization resumes when connectivity returns.

Before production promotion the sync engine must define deterministic conflict handling for concurrent changes. Silent last-writer-wins for all data classes is not an acceptable universal policy.

The scalable sync boundary is now machine-readable in `docs/contracts/sync-model.json`. It requires stable object IDs, versioned object schemas, server revisions, idempotent mutation keys, explicit deletion tombstones, opaque incremental cursors and support for a safe full resync. Client wall-clock time is not authoritative for conflict resolution.

Conflict algorithms are deliberately not frozen globally. Each data class or content type owns a deterministic, versioned resolver. This allows richer future models without rewriting every client and prevents a simplistic global last-writer-wins rule from becoming permanent architecture.

For the three currently integrated portable classes — appearance, preferences and workspace metadata — resolver v1 uses a narrow rule: if a local user change is already pending and the server reports a newer authoritative object revision, the client preserves that local intent, issues a new idempotency key and rebases it onto the observed server revision. A single flush performs at most one rebase retry; a second conflict remains pending for a later synchronization cycle. This rule does **not** apply automatically to Notes, files or other user-selected cloud content. Those classes require their own resolver before cloud synchronization is enabled.

## Operational realtime is not account sync

Cross-device continuity does not make the account sync stream a business event bus.

Orders, production queues, device telemetry and other live operational state use the
separate `ordax.operational-event/1` boundary defined in
`docs/OPERATIONAL-REALTIME.md` and `docs/contracts/operational-realtime.json`.

Rules:

- account sync remains responsible for portable user/account state;
- each operational domain owns its canonical business/device state;
- realtime delivery uses a server-authoritative sequence and aggregate revision;
- reconnect may resume from sequence, but a replay gap requires canonical reconciliation;
- notifications may be derived from operational events but are not the state itself;
- device commands never travel through sync or push payloads;
- remote mutations require the shared OrdaX Action Gateway and an explicit Device Agent grant.

This foundation is intentionally source-only before the first USB. Runtime realtime transport,
Mobile integration and public device actions remain post-MVP promotion work.

## Provider independence

Sync/domain semantics belong to `system/services/sync`, not to a database vendor, cloud provider or platform adapter. A future backend may use any suitable durable store, queue or object storage combination as long as it satisfies the domain contract.

Clients consume OrdaX object/revision semantics rather than database rows or provider-specific identifiers. Changing the backend therefore must not require a client migration solely because infrastructure changed.

Platform adapters own secure token storage, lifecycle/background integration and transport plumbing. They cannot redefine data classification, conflict policy, entitlements or never-sync boundaries.

## Security

Synchronization requires:

- encrypted transport;
- server-side authorization for every user-scoped object;
- device/session revocation;
- bounded token lifetime and secure local token storage;
- explicit data classification;
- auditable entitlement checks for premium capabilities;
- no client-side trust in a locally claimed paid plan.

Platform biometric APIs may protect local session access, but biometrics do not replace canonical account authentication or server authorization.

## Plans, benefits and additional products

The canonical commercial catalog is `docs/contracts/entitlements.json`. Free,
Personal, Professional and Team retain their stable IDs and structural benefits.
The operator authorized implementation on 2026-10-22. The first increment records
reference BRL prices, storage/history/MCP capacities and additional offers in that
same owner; no checkout, paid assignment or cloud quota allocation is enabled.

The public landing page and Account consume the same deterministic build-time
projection. They show planned benefits and reference values, without claiming
an active subscription, confirmed consumption or availability of future services.
Changing a reference value is not a payment receipt or entitlement grant.

Free preserves local OS use, local first-party apps, local Intelligence/Memory,
identity, official update/recovery and own-data access. Personal targets continuity,
cloud memory, supported sync/backup and small-scale sharing. Professional expands
professional capacity, connectors, automations and support. Team targets shared
Spaces, access administration and pooled organizational capacity.

MCP can be standalone and included in paid bundles; buying a bundle must not
charge twice for the same MCP capacity. Flow central AI, research/compute, storage
and MCP top-ups, commercial content/connectors, vertical business modules and
implementation services are distinct offers when actually delivered. GPT used by
the customer's external MCP client is paid by that customer; Flow/API inference
has its own provider budget and is not implicitly included. Profile category names
never create a paywall. A business Profile does not itself supply a complete ERP.

Space-member capacity is not a paid-seat count. Team seats, execution budgets,
structured cloud-memory limits, retention after cancellation and provider fees
must be specified before purchase. The reference storage pool covers personal
files, versions and backups; it does not authorize unbounded database rows,
semantic indexes, inference, media processing or permanent cloud VMs.

The execution plan is registered as COMMERCE-001 in the existing planning hub.
Real payment activation requires verified idempotent provider events, server-side
assignment, reconciliation and real cancellation/downgrade tests. Public cloud
benefits additionally require each service's existing authorization, measurement,
restore and availability gates. No billing provider is selected by this increment.

## Downgrade safety

A plan downgrade must not silently delete user data. If the stored amount exceeds the new quota, the service should enter a documented limited state, for example retaining existing data while blocking new uploads until usage is reduced or the plan is upgraded.

Exact retention and grace-period policy is a later commercial decision, but destructive surprise is forbidden.

## Devices

The MVP defines **no commercial device-count limit**.

A future device registry exists for session security, revocation, continuity and device management. It distinguishes devices/sessions without synchronizing device-private keys. Any future commercial limit requires a separate explicit decision; charging merely for a second device is not the current direction.

## Data ownership and portability

Plan design must not make the user's own synchronized data inaccessible solely because a premium feature expired. Export/delete/account controls should remain account-level capabilities independent of the client used to invoke them.

## Architecture boundary

Shared services own sync semantics. Platform adapters own transport integration, secure storage, background scheduling and OS-specific lifecycle details.

```text
system/services/sync
        |
        +-> web adapter
        +-> mobile adapter (Android/iOS)
        +-> desktop adapter
        +-> native adapter
```

No platform gets its own incompatible synchronization model.


### Surface identity-session refresh ordering

The existing `ordax.identity-session/1` adapter (`system/adapters/web/identity.mjs`) is the only session reader for Surface consumers, including OOBE and account actions. Multiple `/auth/session` reads may overlap. Each refresh receives a monotonically increasing local sequence; only the most recently started pending refresh may publish a snapshot. Late older responses and transport errors cannot roll back a newer account/logout observation, and disposed instances cannot publish. This ordering is ephemeral presentation state, not a second session authority, authentication receipt or cross-device session sync. The existing identity-actions adapter also orders registration-policy reads: a stale earlier response cannot re-enable or disable Create account after a newer legal-capability decision, and disposing the adapter invalidates pending policy reads.

## Native USB gateway destination and activation proof (2026-10-19)

The Native USB Account client uses the existing `ordax-account-gateway` on
`ordax-platform` (`jhfphsjptrpmtnzkpwud`) through the one checked-in
`system/services/account/gateway-base-url` value. The previous direct
Native endpoint on `ordax-control-plane` (`eobcxuyvhkvdmkbaihwh`) failed
DNS resolution from the authorized Windows validation host; the replacement
returned HTTP 200 for both `/health` and the anonymous `/auth/session`
projection, without credentials.

This **client endpoint correction is not the global public identity-provider
cutover**: `docs/contracts/public-auth-hardening.json` still marks the
destination cutover incomplete; public account registration and production
activation gates are unchanged. The Native login must still validate a real
authenticated session after its POST, using the pre-existing gateway and
memory-only cookie owner. HTTP 200 from an anonymous session does **not**
prove login or account activation.

Regression: `tests/test_native_account_session_contract.py` pins the
configured HTTPS endpoint and guards against the dead legacy address,
while `tests/test_native_account_gateway.py` validates session parsing.
Verified in isolated Linux (5/5 + 19/19), not with an actual account or
the physical notebook. The real USB must receive a tested update via its
existing Dev channel before the client behavior changes on the device.

## Device-private account session

On Native/USB, provider bearer tokens never enter Surface JavaScript. The **Native Host process** is the sole owner of access/refresh cookies **in memory** and exposes only sanitized `/auth/*` and `/sync/*` responses to the loopback Surface. Login is accepted only after a fresh authenticated `/auth/session` proof from the configured HTTPS gateway. A Native Host restart during the same Linux boot can recover the current session from the kernel user keyring when supported; unsupported kernels fail closed to signed-out, not plaintext disk storage. A full notebook reboot clears the kernel session and requires authentication again. The retired `0600` on-disk `account/session.json` is cleanup-only and must never be loaded. Long-lived credentials on removable media remain prohibited until the versioned encrypted-vault, local-unlock and anti-rollback proof gate is approved in `docs/contracts/native-account-session.json`. This session is outside the sync data model, and local-only OS use must continue when no cloud session exists.

## Account MCP Owner gateway — controlled release (updated 2026-11-13)

A cadeia Owner MCP de Conta/Projeto/GitHub/Device binding já tem boundaries
canônicas integradas, cada uma com autoridade separada:

- [ordax-platform #364](https://github.com/ordaxsystems/ordax-platform/pull/364)
  → `ca00fd18bbe52b5e9abf81c06e38ac7343cadea3`: estado de onboarding e criação
  de Project sobre Space/Device já existentes;
- [ordax-platform #365](https://github.com/ordaxsystems/ordax-platform/pull/365)
  → `d150a2a046cc376872a4a5116afc1d325e93dfaf`: autorização GitHub
  server-authoritative e seleção de repositório verificado;
- [ordax-platform #366](https://github.com/ordaxsystems/ordax-platform/pull/366)
  → `a7d5533e1aba21e9241ecc83be8908d626cba317`: binding Project↔Device em
  duas partes, com intent Owner e confirmação pelo Device Agent enrolled;
- [ordax-os #2558](https://github.com/ordaxsystems/ordax-os/pull/2558)
  → `bf8da2ab12fbd8cf33ea83aa8a5cfbb3bbcc8dc3`: transporte Account/Vercel
  da autoridade GitHub sem expor bearer MCP ou token GitHub ao navegador;
- [ordax-os #2560](https://github.com/ordaxsystems/ordax-os/pull/2560)
  → `9e8a060cd89814858c828c0aaa3452e332305a01`: transporte Account somente
  para solicitar o binding intent Owner; a confirmação local permanece fora
  do browser e da Conta.

Os consumidores visuais estão em:

- [ordax-site #38](https://github.com/ordaxsystems/ordax-site/pull/38)
  → `7a777b1fa48bf5c186797b6a9d92384c42101d89`: criação/estado de Project;
- [ordax-site #44](https://github.com/ordaxsystems/ordax-site/pull/44)
  → `6b3656b06070f97391bad7c9fc368313d3a7ee8b`: início OAuth GitHub,
  listagem de candidatos verificados e seleção por `repository_id`.

### Rotas Account canônicas

A Conta projeta a autoridade existente; ela não mantém ACL, grants, catálogo
de devices, GitHub installation ou estado de projeto paralelos.

- `GET /account/mcp/devices`;
- `GET /account/mcp/authority?device_id=UUID`;
- `POST /account/mcp/device-activate`;
- `POST /account/mcp/device-revoke`;
- `POST /account/mcp/project-grants`;
- `GET /account/mcp/central-targets?client_id=UUID`;
- `GET /account/mcp/central-selections?client_id=UUID`;
- `POST /account/mcp/central-selections`;
- `GET /account/mcp/project-onboarding?device_id=UUID`;
- `POST /account/mcp/project-onboarding/projects`;
- `POST /account/mcp/project-onboarding/device-binding-intents`;
- `POST /account/mcp/github/authorization-challenges`;
- `GET /account/mcp/github/callback?code=...&state=...`;
- `GET /account/mcp/github/repository-candidates?challenge_id=UUID`;
- `POST /account/mcp/github/repository-selections`.

**Console Owner de dispositivos — ativação única do computador (revisão 2026-12-01).**
O catálogo único `account_transport_admission.mjs` admite, para o computador
pertencente ao Owner, somente inventário, consulta de autoridade, ativação
completa e revogação por dispositivo:

- `GET /account/mcp/devices` e `GET /account/mcp/authority?device_id=UUID`;
- `POST /account/mcp/device-activate`: uma confirmação explícita ativa o
  computador selecionado;
- `POST /account/mcp/device-revoke`: encerra toda a autoridade daquele
  computador e impede novos despachos.

Login isolado não concede acesso ao computador. Depois de autenticar-se,
o Owner ativa o dispositivo uma única vez na Conta. A Conta consulta os
clientes OAuth já conectados e consentidos naquele dispositivo; a Platform
cria e confirma um único perfil `full-computer-control` device-wide para cada
cliente elegível. O perfil reúne todas as 50 ações locais do computador:
arquivos/diretórios, leitura/edição/transferência, terminal, processos,
clipboard, janelas, entrada gráfica, ações Blender tipadas e descoberta do
catálogo local. Stable e DEV usam o mesmo catálogo de controle do computador.

Não existe concessão separada por terminal, processo, arquivo, aplicativo,
clipboard, Blender ou catálogo, nem toggle local `Full Access`, variável de
ambiente ou configuração em arquivo que possa conceder ou bloquear o MCP.
O Runtime usa o contexto assinado do despacho e o ID exato do dispositivo;
sem grant completo ou depois da revogação, a política efetiva fica desativada.
A revogação é device-wide e encerra os grants dos clientes conectados daquele
dispositivo. A Conta não mantém ACL nem autorização paralela: a Platform
continua sendo a autoridade que emite e valida os grants.

A ativação respeita o consentimento OAuth já existente para conectar cada
cliente MCP; ela não cria uma sessão OAuth, não compartilha grants entre
clientes e não ativa outros dispositivos. As permissões reais do usuário
Windows, UAC e ACLs do sistema operacional continuam valendo, sem elevação
automática para Administrador/SYSTEM. Os arquivos privados que guardam
credenciais, identidade do dispositivo e autoridade de revogação permanecem
protegidos contra alteração pelo próprio canal MCP.

**Project continuity continua distinta do controle do computador.**
`project-continuity` e os perfis `project-native-terminal` /
`project-native-process` tratam de escopo e recursos de um Project já vinculado
a Space, repositório e Device. Eles não são uma segunda permissão para controlar
o computador; as ações locais device-wide são autorizadas pela ativação única
`full-computer-control`. A seleção de conversa, onboarding Project e
autorização GitHub continuam sendo fluxos de negócio independentes.

**Código integrado não é concessão nem deploy:** respeitar os gates
existentes `ORDAX_MCP_OWNER_DEVICE_GRANT_ENABLED` e
`ORDAX_MCP_OWNER_PROJECT_GRANT_ENABLED`, Owner confirmado e release
do Account Gateway. Depois de publicação, conferir `ordax_targets`,
a descoberta de repositório e o esquema atual do cliente para
`continuity_update(expected_revision)` antes de validar o E2E remoto.

**A publicação do inventário e dos grants do Owner é autoridade do código
na `ordax-os/main`**, e não depende da alteração de um secret administrativo.
Esse modelo evita uma segunda decisão de rollout invisível ao usuário
quando a Conta e o gateway já foram publicados e verificados. Cadastro
público, Project/GitHub, binding e grants de projeto mantêm gates
independentes. A seleção de conversa continua exigindo
`ORDAX_MCP_OWNER_CENTRAL_SELECTION_ENABLED=1` além do desafio e grant.
O workflow manual de Account Gateway usa agora o input
`owner_central_selection_rollout=enable` somente para essa seleção.
Requer SHA exato da `main`, confirmação de release e verificação de paridade.
A falta de `edge_functions_secrets_write` na credencial CI deve ser
corrigida para futuras mutações administrativas de secrets; ela não altera
a autoridade nem a autenticação.

As rotas Owner **fora do console de dispositivos** permanecem fechadas
enquanto `ORDAX_MCP_OWNER_ACCOUNT_ENABLED` não estiver em `1`.

**Atualização do gate de release (2026-11-21):** a opção manual
`owner_project_rollout=enable` autoriza **somente** o registro de Project e
o OAuth GitHub para uma Conta já autenticada, ajustando
`ORDAX_MCP_OWNER_ACCOUNT_ENABLED=1`,
`ORDAX_MCP_OWNER_PROJECT_ONBOARDING_ENABLED=1` e
`ORDAX_MCP_OWNER_GITHUB_AUTHORIZATION_ENABLED=1`. Não modifica
`ORDAX_MCP_OWNER_PROJECT_DEVICE_BINDING_ENABLED`, nem
`ORDAX_MCP_OWNER_PROJECT_GRANT_ENABLED`; esses gates permanecem
independentes, desligados até prova E2E e aprovação futura. A opção
`disable` desliga somente Project/OAuth e não desliga o console de
dispositivos. `unchanged` não altera nenhum gate. O workflow continua
manual e exige SHA exato da `main` e provas de paridade antes/depois.
A implantação funcional da Conta `ordax-account-gateway` v24 já passou
no workflow #44937127989, **sem habilitar Project, OAuth ou grants**.
As flags de Project/OAuth não foram autorizadas para ativação nesta etapa.

Seleção central exige também `ORDAX_MCP_OWNER_CENTRAL_SELECTION_ENABLED=1`;
Project onboarding exige `ORDAX_MCP_OWNER_PROJECT_ONBOARDING_ENABLED=1`;
o request de binding exige separadamente
`ORDAX_MCP_OWNER_PROJECT_DEVICE_BINDING_ENABLED=1`; criação/substituição de
grant Project exige `ORDAX_MCP_OWNER_PROJECT_GRANT_ENABLED=1`; e GitHub exige
`ORDAX_MCP_OWNER_GITHUB_AUTHORIZATION_ENABLED=1`.
`PUBLIC_SITE_ACCOUNT_ENABLED` continua um gate independente.

### GitHub é autoridade server-side, não input do browser

O browser só pode iniciar autorização para um `project_id`, receber um
`challenge_id`, visualizar candidatos já verificados e selecionar um
`repository_id`. Ele não fornece `installation_id`, repository full name,
GitHub account id, metadata, device binding ou grant.

A Platform usa OAuth GitHub App com `state` armazenado apenas como SHA-256 e
PKCE S256 server-side. O user access token existe somente em memória durante a
verificação de `/user`, `/user/installations` e
`/user/installations/{installation_id}/repositories`; token/refresh token,
client secret e code verifier não são persistidos. O callback público é fixo
em `/account/mcp/github/callback`, é consumido pelo gateway e redireciona
imediatamente sem `code/state`, com `Referrer-Policy: no-referrer`.

A migration GitHub da Platform
`20261113223950_owner_github_installation_authority_v1.sql` foi aplicada no
ledger Supabase como versão `20261113225750`, nome
`owner_github_installation_authority_v1`, com relação source/ledger
`exact`. O blob aplicado é imutável; ajustes posteriores exigem migration
nova.

### Release atual: código canônico não significa feature ativada

Os merges OS #2558 e #2560 produziram deployments Vercel READY. Para #2560,
`ordax-web` e `ordax-os-public` estão READY no SHA `9e8a060c...`. Isso
publica source/proxy, **não** ativa GitHub Owner nem Project binding: o gateway
Supabase, o GitHub App real, os secrets e as flags Account/Platform continuam
gates separados. Nenhum deploy Supabase do Account gateway foi promovido por
#2560.

Os merges Site #38 e #44 **não foram publicados no Vercel**. Ambos tiveram
status Vercel failure por `build-rate-limit` no plano atual; portanto a UI
publicada anterior continua sendo a autoridade visual até um deployment
canônico que contenha `6b3656b0...` ficar READY. Não criar projeto/deploy
paralelo para contornar cota.

### Binding Project↔Device e próximo gate real

Depois da seleção GitHub, o Project avança para `needs_device_binding`.
A Platform #366 já implementa a autoridade canônica em duas partes:

1. Owner cria um intent de cinco minutos para o `project_id + device_id`;
2. o Device Agent enrolled lê esse intent pelo transporte Device existente e
   confirma um `local_project_ref` opaco do Project Catalog, formato
   `project-N`.

A confirmação transacional ativa
`ordax_space_devices(access_mode='execute')` e exatamente um
`ordax_device_project_bindings(state='active')`. Ela nunca cria
`ordax_remote_capability_grants`. O teto de `allowed_capabilities` do
binding apenas limita quais grants Project podem ser concedidos depois.

A migration
`20261113235000_owner_project_device_binding_authority_v1.sql` está aplicada
no ledger Supabase como
`20261114000316 / owner_project_device_binding_authority_v1`, source blob
imutável `de556507828ba53c2a69e234c353e01d07335e16`.

O Account #2560 pode solicitar somente o intent Owner com
`project_id + device_id + confirm=bind_project_device`. Ele não aceita
`project-N`, path, capabilities, repository/installation ids, metadata ou
grant profile.

**O próximo gate real é Runtime/Device Agent:** consumir o intent pendente,
resolver um Project local já registrado e confirmar o seu `project-N` pelo
transporte Device canônico. Até essa prova E2E, manter
`OWNER_PROJECT_DEVICE_BINDING_ENABLED` na Platform e
`ORDAX_MCP_OWNER_PROJECT_DEVICE_BINDING_ENABLED` na Conta desligados.

Grants continuam posteriores e separados; repository selection e binding
nunca auto-concedem `terminal.exec`, process, filesystem ou qualquer outro
grant.

### Grants Project pós-binding

A Conta pode projetar a autoridade de grant já existente na Platform, mas não
mantém ACL própria. `POST /account/mcp/project-grants` é uma operação Owner
explícita e aceita somente os perfis Project Native necessários ao E2E de #220:

- `project-native-terminal` → `terminal.exec`;
- `project-native-process` → process start/status/list/logs/write_stdin/stop.

Antes da mutação, a Conta reconsulta o onboarding do mesmo device e exige o
Project exato em `ready_without_grants`, com
`space_device_execute=true`, `project_device_bound=true` e repositório
GitHub verificado. Também reconsulta o catálogo Owner de OAuth clients. Depois
de exatamente um POST para a autoridade Platform já canônica, reconsulta
`remote-authority` e confirma o mesmo
`device/client/space/project/profile/expiry`, preservando todos os grants não
substituídos. Resultado incerto nunca é reenviado automaticamente.

O browser não escolhe capabilities nem `access_mode`; eles vêm do
`profile_key` canônico da Platform. `local_project_ref/project-N`, path,
repository/installation ids e grants device-wide não pertencem a essa rota.
`valid_until` precisa ser explícito; `null` significa sem expiração somente
quando enviado intencionalmente pelo Owner. A flag
`ORDAX_MCP_OWNER_PROJECT_GRANT_ENABLED` permanece independente e default-off.

Esse bridge não remove o gate Runtime: enquanto o Device Agent não confirmar o
`project-N`, o Project não alcança `ready_without_grants` e a criação de
grant é recusada antes da mutação.

**Gates de entrega — código não é deploy:** os workflows de destino Supabase
continuam manuais e exigem SHA/confirmacão de produção; merge não habilita
flags. A promoção do Worker MCP Cloudflare também continua um release gate
separado da Platform.

**Semântica do binding central:** o `expires_at` de
`central-selections` pertence somente ao challenge Owner pendente. Depois
da confirmação válida pelo Runtime, `conversa Product MCP -> device_id` é
persistente até revogação explícita; offline, heartbeat atrasado ou restart
não trocam automaticamente o target.

A progressão canônica de #220 é:
`needs_space` → `needs_project` → `needs_github_installation` →
`needs_repository_selection` → `needs_device_binding` →
`ready_without_grants` → grants explícitos → E2E/receipts assinados.

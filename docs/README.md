# OrdaX Documentation Index

Status: CANONICAL DOCUMENTATION ROUTER

This file is the entry point for documentation under `docs/`. Its purpose is to prevent stale plans and historical evidence from competing with current architecture.

## Autoridade documental do ecossistema multi-repositório

Este índice é o **roteador central de autoridade documental** de todo o ecossistema OrdaX, não um depósito de cópias da documentação de cada componente. O SSOT é federado por responsabilidade: [`docs/contracts/repository-ownership.json`](contracts/repository-ownership.json) identifica o owner; cada owner mantém seu source, contratos executáveis, APIs, runbooks e evidências locais. O OS mantém decisões, arquitetura e políticas *transversais*, bem como as referências para as autoridades externas. Um documento não se torna canônico globalmente apenas por estar neste repositório.

**Regras obrigatórias:**

1. Uma responsabilidade normativa = um documento/contrato proprietário; demais repos fazem referência por link, não por cópia ou paráfrase normativa concorrente.
2. Quando existir contrato executável ou schema, ele prevalece sobre prosa conflitante. O código atual do owner e os testes/recibos determinam o comportamento implementado; planos e handoffs datados não representam status atual.
3. A documentação do Desktop fica em `desktop/` e a do Site em `site/`, ambos na mesma `main` do OS. Os owners externos, como Runtime, Platform e Forge, continuam com documentação própria. O índice central aponta para cada autoridade.
4. Ao alterar contrato compartilhado: atualizar primeiro seu owner, validar consumidores compatíveis e corrigir referências afetadas. Não criar espelhos de contratos, novo repo de docs ou outra fila de migração.
5. Links para arquivos removidos ou históricos devem ser substituídos pelo índice/estado canônico, sem destruir evidências históricas.

**Diretório de documentação dos owners:** [Apps](https://github.com/ordaxsystems/ordax-apps/tree/main/docs) · [Forge](https://github.com/ordaxsystems/forge/tree/main/docs) · [Runtime](https://github.com/ordaxsystems/ordax-runtime) · [Platform](https://github.com/ordaxsystems/ordax-platform) · [Desktop](https://github.com/ordaxsystems/ordax-os/tree/main/desktop) · [Surface](https://github.com/ordaxsystems/ordax-os/tree/main/system/surface) · [Site](https://github.com/ordaxsystems/ordax-os/tree/main/site).

## Regra de publicação documental — SSOT central, sem espelhos

**O `ordax-os/docs/README.md` é o único ponto de descoberta e precedência das regras globais.** Qualquer nova regra que envolva dois ou mais repositórios, capabilities, segurança, grants, contratos públicos, update, release ou distribuição deve ser registrada no documento/contrato global existente indicado neste índice **antes** de ser aplicada a consumidores. Os demais repositórios **apontam por link** à regra; não republicam uma versão normativa do texto.

Não confundir **documentação global de produto** com **documentação interna de implementação**. Código, schemas/API executáveis, testes, instruções de build, operações e documentos de design exclusivos de um componente permanecem no owner do componente. Esse material não tem precedência sobre política transversal; não há necessidade de replicar seus detalhes no OS. Quando uma regra nova tocar somente um componente, ela é local e não força atualização de todos os repositórios.

**Mapa explícito de delegações locais (não são novos SSOT globais):**

| Assunto | Autoridade transversal | Documentação local de implementação |
| --- | --- | --- |
| Apps / permissões / composição | [ownership](contracts/repository-ownership.json), [SDK](../sdk/app-sdk-v1/README.md) e [workflow](DEVELOPMENT-WORKFLOW.md) | [Apps](https://github.com/ordaxsystems/ordax-apps/tree/main/docs) |
| Forge GPT-first / MCP / execução | [ownership](contracts/repository-ownership.json), [MCP](MCP-SYSTEM-CAPABILITIES.md), [fluxo de desenvolvimento](DEVELOPMENT-WORKFLOW.md) | [Forge: roteiro normativo central](forge/FORGE-GPT-FIRST-ADMINISTRADOR-ROADMAP.md); [source, contratos, testes e CI](https://github.com/ordaxsystems/forge/tree/main/docs) pertencem a ordaxsystems/forge |
| Runtime / ferramentas / acesso ao dispositivo | [remote control](REMOTE-CONTROL.md), [MCP](MCP-SYSTEM-CAPABILITIES.md), [ownership](contracts/repository-ownership.json) | [Runtime](https://github.com/ordaxsystems/ordax-runtime) |
| OAuth / grants / dispatch remoto | [ownership](contracts/repository-ownership.json) e contratos de integração publicamente versionados | [Platform](https://github.com/ordaxsystems/ordax-platform) |
| Surface / Desktop / Site | [ownership](contracts/repository-ownership.json), [composição](DEVELOPMENT-WORKFLOW.md), [releases](RELEASE-PIPELINE.md) | [Surface](https://github.com/ordaxsystems/ordax-os/tree/main/system/surface), [Desktop](https://github.com/ordaxsystems/ordax-os/tree/main/desktop), [Site](https://github.com/ordaxsystems/ordax-os/tree/main/site) |

**Mudança transversal:** (1) localizar contrato/ADR/doc normativo existente no OS e owner executável; (2) atualizar essa autoridade; (3) adaptar somente consumidores realmente afetados; (4) executar testes de contrato/compatibilidade por impacto; (5) evitar atualizar documentos locais apenas para repetir a regra. Não iniciar builds ou sincronização de SHA de owners independentes sem alteração de interface/artefato consumido.

## Authority order

When two files disagree, use this order:

1. **Source + machine-readable contracts** under `docs/contracts/` for exact structured behavior.
2. **`AGENTS.md`** (root) for work/safety rules, with **`URGENTE-LEIA.md`** as a pointer to the mandatory DEV policy section — the pointer itself creates no new rule.
3. **`docs/PROMOTION-GATES.md`** for promotion policy and gate grouping; its flags only promote with a dated receipt/contract at the exact revision.
4. **`docs/CURRENT-STATE.md`** as the operational navigation index for source owners and proof locations; it is not a snapshot or proof source.
5. **`MVP.md`** for current launch baseline and owner-specific completion scope (not a global minimum-product queue).
6. **`docs/DECISIONS.md`** for architectural decisions and rationale.
7. **Canonical topic documents** listed below for active design/runbook detail.
8. **Plans/proposals** for future work only.
9. **`docs/evidence/`** for dated proof/history; evidence proves what happened but does not define what should happen now.
10. **Superseded/archived material** has no current authority.

A prose document never silently overrides a machine-readable contract. A snapshot never silently overrides current source.

Historical wording inside a root `PLANO-*` such as `CANONICAL`, `P0`, `mandatory`, or equivalent does **not** change this authority order. If that wording conflicts with this router, `MVP.md`, current contracts or a canonical topic owner, the higher-authority source wins and the plan is interpreted as planning/reference material.

## Retomada transversal: localizar owners e fontes

Para mudanças cross-repo, **comece por `AGENTS.md`, o owner e o contrato aplicável**. Use `docs/CURRENT-STATE.md` somente como índice de navegação para localizar owners, fontes e tipos de prova; status atual deve ser confirmado no source, contratos, recibos do destino e PRs/artefatos vivos. **Não existe sequência obrigatória de leitura integral para toda tarefa.** O antigo handoff transversal de Intelligence foi retirado da árvore ativa; para proveniência dos checkpoints de 04/11 e anteriores use o [snapshot Git](https://github.com/ordaxsystems/ordax-os/blob/d4027cd6d4c2458b735946767043d6ba49526dad/INTELLIGENCE-HANDOFF.md). Ele não é entrada operacional nem fila de tarefas. Para Capability Fabric, `docs/CAPABILITY-FABRIC.md` permanece canônico para arquitetura e fronteiras, mas qualquer tabela de status ou sequência datada deve ser revalidada contra source, contratos, recibos e owners atuais antes de agir.

## Active canonical map

| Responsibility | Canonical owner |
| --- | --- |
| Launch baseline and owner-specific completion scope | `MVP.md` |
| Current operational index / owner and proof navigation | `docs/CURRENT-STATE.md` |
| Architecture | `docs/ARCHITECTURE.md` |
| Repository ownership + dependency direction | `docs/REPOSITORY-OWNERSHIP.md` + `docs/contracts/repository-ownership.json` |
| Same-commit Surface source / staging | `docs/contracts/surface-source.json` + `docs/REPOSITORY-OWNERSHIP.md` + `system/surface/README.md` |
| Brand tokens / derived public + email artifacts | `docs/BRAND-SSOT.md` (visual source is `system/surface/` in the OS; staged assets are verified against the same commit) |
| Intelligence source (interna ao OS) / fontes externas | `docs/EXTERNAL-SOURCE-INTEGRATION.md` (ponteiro vigente: Intelligence não é fonte externa; fonte única em `system/intelligence/`) + `docs/OWNER-INTELLIGENCE-TRANSACTION.md` (Supervisor/Owner) + `docs/contracts/intelligence-source.json` (estado/flags atuais). Histórico datado: [migração anterior](https://github.com/ordaxsystems/ordax-os/blob/f8c8f76d62de41fe5b91ef05904ce1f3d79068c8/docs/INTELLIGENCE-REPOSITORY-MIGRATION.md); não é autoridade vigente. |
| Personal OrdaX orchestration | `docs/PERSONAL-ORDAX.md` |
| Web Research source boundary (providers disabled) | `docs/WEB-RESEARCH.md`, `system/contracts/web-research.mjs` |
| Capability Fabric — arquitetura e fronteiras canônicas; checkpoints operacionais datados são referência | `docs/CAPABILITY-FABRIC.md` (arquitetura/limites); diário v1 histórico preservado na PR #2406 |
| Spaces + professional composition (single user journey) | `docs/SPACES-AND-PROFILES.md` + `docs/contracts/spaces-and-profile-packs.json` |
| Account sync / entitlements across product modes | `docs/ACCOUNT-SYNC-AND-PLANS.md` |
| App semantic manifests / intents | `docs/APP-INTELLIGENCE-MANIFEST.md` + `sdk/app-sdk-v1/README.md` |
| Profile knowledge and Intelligence | `docs/PROFILE-INTELLIGENCE-ARCHITECTURE.md` + canonical Profile manifests |
| Decisions / ADRs | `docs/DECISIONS.md` |
| Build autonomy | `docs/BUILD-AUTONOMY.md` |
| CI: cache Surface, runner persistente e Base Owner/Dev | `docs/CI-SURFACE-CACHE-SSOT.md` + `docs/CI-OWNER-BASE-CACHE-SSOT.md` (gates executáveis nos workflows, sem segunda política) |
| Product modes | `docs/PRODUCT-MODES.md` |
| Operational realtime / device actions | `docs/OPERATIONAL-REALTIME.md` |
| Mobile Companion | `docs/MOBILE-COMPANION.md` |
| Application compatibility | `docs/APPLICATION-COMPATIBILITY.md` + `docs/INSTALLED-APPLICATIONS.md` (presentation/trust invariant) |
| Minimal USB bootstrap | `docs/MINIMAL-USB-BOOTSTRAP.md` |
| Owner/Development USB Git update channel | `docs/DEV-USB-GIT.md` |
| Kernel LTS patch discovery / candidate proof | `docs/KERNEL-LTS-UPDATE-ENGINE.md` + `bootstrap/kernel/source.json` + `bootstrap/kernel/update_engine.py` + `bootstrap/kernel/candidate_pipeline.py` |
| Future official image + external Rufus distribution proposal | `docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md` |
| Host independence | `docs/HOST-INDEPENDENCE.md` |
| Physical media | `docs/PHYSICAL-MEDIA.md` |
| Development workflow | `docs/DEVELOPMENT-WORKFLOW.md` |
| Remote/control capability boundary | `docs/REMOTE-CONTROL.md` |
| MCP system capabilities / ownership boundary | `docs/MCP-SYSTEM-CAPABILITIES.md` |
| Windows Desktop visual test automation (developer-only runbook, not a Runtime/MCP owner) | [`tools/visual-test-bridge/README.md`](../tools/visual-test-bridge/README.md) |
| Multi-repository product composition | `docs/DEVELOPMENT-WORKFLOW.md#integração-multi-repositório--composição-do-produto-2026-11-13` + ADR-031 in `docs/DECISIONS.md` |
| Promotion gates | `docs/PROMOTION-GATES.md` |
| Release signing | `docs/RELEASE-SIGNING.md` |
| Release trust ceremony | `docs/RELEASE-TRUST-CEREMONY.md` |
| Release pipeline/channel/manifest | `docs/RELEASE-PIPELINE.md`, `docs/RELEASE-CHANNEL.md`, `docs/RELEASE-MANIFEST.md` |
| Release bundle / portable image compatibility boundary | `docs/RELEASE-BUNDLE.md` |
| Public site, identidade pública, Conta e console MCP de dispositivos | `docs/PUBLIC-SITE.md` + `docs/PUBLIC-LEGAL-READINESS.md` |
| Meridian visual identity / Surface source ownership | `docs/DESKTOP-IDENTITY.md` |
| Internet first-party app boundary | `docs/INTERNET-APP.md` |
| Storage | `docs/STORAGE-ARCHITECTURE.md` |
| Update nomenclature | `docs/UPDATE-NOMENCLATURE.md` |
| Legacy migration ledger | `docs/SOURCE-MIGRATION.md` |

Exact values and gates remain owned by their matching files under `docs/contracts/`.

## Planning router and execution window

The planning hub is `../00-PLANOS-PRIORITARIOS/`.

It separates:

- **document status** — whether a plan/research/reference is useful, ready, historical or superseded;
- **execution eligibility** — whether implementation may actually start in the current product window.

The current baseline and priorities come from `MVP.md`, live PRs/branches and each owner-specific SSOT. Use `docs/CURRENT-STATE.md` only to navigate to those owners; it does not store current flags or proof receipts.

## Active plans / proposals / references

| Topic | Route | Document status | Execution now |
| --- | --- | --- | --- |
| Planning/priorities router | `../00-PLANOS-PRIORITARIOS/README.md` | Planning index; non-canonical | Consult when planning or reconciling scope; no mandatory roadmap preflight for owner-defined implementation |
| Root historical/active plans | `../00-PLANOS-PRIORITARIOS/REGISTRY.md` | Classified centrally as reference/ready/guide/etc. | Plans do not authorize work; current Window/owner and relevant evidence decide |
| OS foundation audit and consolidation handoff | `../00-PLANOS-PRIORITARIOS/plans/FOUNDATION-001-OS-ARCHITECTURE-CONSOLIDATION.md` | **REFERENCE**; historical consolidation handoff, not canonical implementation status | Execution-eligible only when a current owner defect/gate requires that specific slice; no independent queue or physical authorization |
| OrdaX Web Research | `../00-PLANOS-PRIORITARIOS/plans/WEB-001-WEB-RESEARCH.md` | Source contracts and inert router implemented; no provider enabled | **DEFERRED FOR EXECUTION** until MVP closure and revalidation |

The planning router exists to organize reports/plans and cross-chat handoffs. It **does not become a second canonical documentation authority**; this file, contracts, current state and canonical topic owners continue to define authority.

Historical Meridian proposal/audit provenance was removed from the active tree; when needed, use the [immutable Git snapshot](https://github.com/ordaxsystems/ordax-os/blob/2ea0d3b3bdc88be99a8026f14a51a58aa78cc5bc/docs/architecture/MERIDIAN-PROVENANCE.md). Current visual ownership remains in `ordax-os/main:system/surface/`, with same-commit identity in `docs/contracts/surface-source.json`; no external `ordax-surface` repository is an active source owner.

## Document lifecycle

Use one active owner per responsibility.

- **CANONICAL**: current source of human-readable policy/design for that responsibility.
- **ACTIVE GUIDE/RUNBOOK**: current operational explanation; cannot redefine canonical contracts.
- **PLAN/PROPOSAL**: future intent, not implemented state.
- **REFERENCE**: useful planning/design/history retained for consultation, but not a current state owner or execution queue.
- **EVIDENCE**: immutable or append-only record of a proof/observation.
- **SUPERSEDED**: replaced by another named document; must not remain in the active reading path.
- **ARCHIVED**: retained only for history.

Execution eligibility is orthogonal to lifecycle. A `READY` plan may still be `DEFERRED FOR EXECUTION`.

When replacing a document:

1. update the canonical owner first;
2. update links/tests/contracts in the same change;
3. mark the old document `SUPERSEDED BY <path>` if it must remain temporarily;
4. move/remove it only after no live reference requires the old path.

Do **not** create `foo-v2.md`, `foo-final.md`, `foo-new.md` or parallel plans for the same active responsibility. Update the owner or record an ADR.

## Plans versus state

Historical root-plan snapshots that were removed from the active tree are cataloged **only** in `../00-PLANOS-PRIORITARIOS/REGISTRY.md`, with immutable Git references where provenance is useful. This canonical index does not repeat that archive.

The remaining root planning/reference files are subordinate to the authority order above:

- `PLANO-07-PERSONAL-ORDAX-E-TRABALHO-INTELIGENTE.md` — future execution plan/reference; `docs/PERSONAL-ORDAX.md` is the canonical owner;
- `PLANO-08-ORDAX-NETWORK-COMUNIDADES-E-MENSAGENS.md` — Network reference; current scope follows `MVP.md`, contracts and canonical owners.

New plans/reports belong in `../00-PLANOS-PRIORITARIOS/` only when a separate planning artifact is genuinely needed.

New factual state belongs in machine-readable contracts, evidence/receipts, or the canonical topic owner. Update `docs/CURRENT-STATE.md` only when its navigation links or architectural entry points need to change; never copy values into it as a second status store.

If a plan becomes stale, update its classification or supersede it; never treat its age or its historical status label as evidence that the implementation still matches it.

## Trust / signing status

Este indice nao replica flags operacionais de trust, assinatura ou autorizacao fisica. Use `docs/CURRENT-STATE.md` somente para localizar owners e caminhos; valores atuais pertencem ao codigo/contratos machine-readable correspondentes e provas observadas pertencem a recibos/evidencias do destino. Consulte `docs/PROMOTION-GATES.md` para politica de promocao. Evidencias datadas ficam em `docs/evidence/`; nao copie seus valores para este roteador como estado vigente.

### Assinaturas e benefícios

Owner: `ACCOUNT-SYNC-AND-PLANS.md` e `contracts/entitlements.json`; a apresentação de referência é compartilhada pela landing/Conta. O plano de execução é `../00-PLANOS-PRIORITARIOS/plans/COMMERCE-001-SUBSCRIPTIONS-AND-BENEFITS.md`. Catálogo não ativa billing ou serviços.

## Índice completo de documentos de topo (`docs/*.md`)

Todos os documentos de topo estão indexados aqui; o mapa canônico acima diz a autoridade por responsabilidade, esta lista garante descoberta. Documento novo em `docs/` entra nesta lista na mesma mudança.

- [`ACCOUNT-SYNC-AND-PLANS.md`](ACCOUNT-SYNC-AND-PLANS.md)
- [`APP-INTELLIGENCE-MANIFEST.md`](APP-INTELLIGENCE-MANIFEST.md)
- [`APP-PORTFOLIO-AND-PREINSTALL.md`](APP-PORTFOLIO-AND-PREINSTALL.md)
- [`APPLICATION-ACTION-PROVIDER-ACTIVATION.md`](APPLICATION-ACTION-PROVIDER-ACTIVATION.md)
- [`APPLICATION-ACTIONS.md`](APPLICATION-ACTIONS.md)
- [`APPLICATION-COMPATIBILITY.md`](APPLICATION-COMPATIBILITY.md)
- [`ARCHITECTURE.md`](ARCHITECTURE.md)
- [`ARM64-AND-DISK-INSTALLER.md`](ARM64-AND-DISK-INSTALLER.md)
- [`BOOT-PERFORMANCE.md`](BOOT-PERFORMANCE.md)
- [`BRAND-SSOT.md`](BRAND-SSOT.md)
- [`BUILD-AUTONOMY.md`](BUILD-AUTONOMY.md)
- [`CANONICAL-V4-PUBLIC-SIGNING-REQUEST.md`](CANONICAL-V4-PUBLIC-SIGNING-REQUEST.md)
- [`CANONICAL-V4-PUBLICATION-STAGING.md`](CANONICAL-V4-PUBLICATION-STAGING.md)
- [`CAPABILITY-FABRIC.md`](CAPABILITY-FABRIC.md)
- [`CHANGELOG-USUARIO.md`](CHANGELOG-USUARIO.md) — novidades em linguagem de usuário (rascunho interno "em preparação"; publicação, versão, data e canal são decisão pendente do dono, sem anúncio de lançamento)
- [`CI-OWNER-BASE-CACHE-SSOT.md`](CI-OWNER-BASE-CACHE-SSOT.md)
- [`CI-SURFACE-CACHE-SSOT.md`](CI-SURFACE-CACHE-SSOT.md)
- [`COMPONENT-TRUST-CEREMONY.md`](COMPONENT-TRUST-CEREMONY.md)
- [`CURRENT-STATE.md`](CURRENT-STATE.md)
- [`DECISIONS.md`](DECISIONS.md)
- [`DESKTOP-IDENTITY.md`](DESKTOP-IDENTITY.md)
- [`DEV-USB-GIT.md`](DEV-USB-GIT.md)
- [`DEVELOPMENT-WORKFLOW.md`](DEVELOPMENT-WORKFLOW.md)
- [`DEVICE-AGENT-PROJECTS-WEB-MCP.md`](DEVICE-AGENT-PROJECTS-WEB-MCP.md)
- [`EXTERNAL-COMPONENT-SIGNING-PREFLIGHT.md`](EXTERNAL-COMPONENT-SIGNING-PREFLIGHT.md)
- [`EXTERNAL-SOURCE-INTEGRATION.md`](EXTERNAL-SOURCE-INTEGRATION.md)
- [`FAQ.md`](FAQ.md)
- [`GLOSSARIO-USUARIO.md`](GLOSSARIO-USUARIO.md) — glossário em linguagem de usuário (REFERENCE, rascunho aguardando aprovação do dono; não é fonte normativa nem promessa de disponibilidade)
- [`GAMES.md`](GAMES.md)
- [`GUIA-SUPORTE-TRIAGEM.md`](GUIA-SUPORTE-TRIAGEM.md) — suporte e triagem de issues (REFERENCE, rascunho aguardando aprovação do dono; não cria canal público, SLA, `SUPPORT.md` nem labels — decisões pendentes registradas no próprio guia)
- [`HOST-INDEPENDENCE.md`](HOST-INDEPENDENCE.md)
- [`INSTALLED-APPLICATIONS.md`](INSTALLED-APPLICATIONS.md)
- [`INTELLIGENCE.md`](INTELLIGENCE.md)
- [`INTERNET-APP.md`](INTERNET-APP.md)
- [`KERNEL-LTS-UPDATE-ENGINE.md`](KERNEL-LTS-UPDATE-ENGINE.md)
- [`LOCAL-AI-TUNING.md`](LOCAL-AI-TUNING.md)
- [`LOCALIZATION-PACKS.md`](LOCALIZATION-PACKS.md)
- [`LOCALIZATION.md`](LOCALIZATION.md)
- [`MCP-SYSTEM-CAPABILITIES.md`](MCP-SYSTEM-CAPABILITIES.md)
- [`METRICAS-DE-SAUDE.md`](METRICAS-DE-SAUDE.md) — baseline datado (21/12/2026) das 12 métricas de saúde do repositório (PROPOSTA aguardando aprovação do dono; limiares não vigentes, valores são fotografia e não substituem estado vivo nem recibos)
- [`MINIMAL-USB-BOOTSTRAP.md`](MINIMAL-USB-BOOTSTRAP.md)
- [`MOBILE-COMPANION.md`](MOBILE-COMPANION.md)
- [`OPERATIONAL-REALTIME.md`](OPERATIONAL-REALTIME.md)
- [`OWNER-DIRECT-SYSTEM.md`](OWNER-DIRECT-SYSTEM.md)
- [`OWNER-INTELLIGENCE-TRANSACTION.md`](OWNER-INTELLIGENCE-TRANSACTION.md)
- [`OWNER-VOICE-AI.md`](OWNER-VOICE-AI.md)
- [`PERSONAL-ORDAX.md`](PERSONAL-ORDAX.md)
- [`PHYSICAL-MEDIA.md`](PHYSICAL-MEDIA.md)
- [`PRODUCT-MODES.md`](PRODUCT-MODES.md)
- [`PROFILE-CONTENT-TRUST-CEREMONY.md`](PROFILE-CONTENT-TRUST-CEREMONY.md)
- [`PROFILE-DISCOVERY-AND-SPONSORSHIP.md`](PROFILE-DISCOVERY-AND-SPONSORSHIP.md)
- [`PROFILE-INTELLIGENCE-ARCHITECTURE.md`](PROFILE-INTELLIGENCE-ARCHITECTURE.md)
- [`PROMOTION-GATES.md`](PROMOTION-GATES.md)
- [`PUBLIC-LEGAL-READINESS.md`](PUBLIC-LEGAL-READINESS.md)
- [`PUBLIC-SITE.md`](PUBLIC-SITE.md)
- [`RELEASE-BUNDLE.md`](RELEASE-BUNDLE.md)
- [`RELEASE-CHANNEL.md`](RELEASE-CHANNEL.md)
- [`RELEASE-COMPLIANCE.md`](RELEASE-COMPLIANCE.md)
- [`RELEASE-MANIFEST.md`](RELEASE-MANIFEST.md)
- [`RELEASE-NOTES.md`](RELEASE-NOTES.md) — modelo das notas de uma publicação real (rascunho interno aguardando aprovação do dono; não publicado, sem versão/data/canal preenchidos, não é anúncio de lançamento)
- [`RELEASE-PIPELINE.md`](RELEASE-PIPELINE.md)
- [`RELEASE-SIGNING.md`](RELEASE-SIGNING.md)
- [`RELEASE-TRUST-CEREMONY.md`](RELEASE-TRUST-CEREMONY.md)
- [`REMOTE-CONTROL.md`](REMOTE-CONTROL.md)
- [`REPOSITORY-OWNERSHIP.md`](REPOSITORY-OWNERSHIP.md)
- [`SECURE-BOOT.md`](SECURE-BOOT.md)
- [`SOURCE-MIGRATION.md`](SOURCE-MIGRATION.md)
- [`SPACES-AND-PROFILES.md`](SPACES-AND-PROFILES.md)
- [`STORAGE-ARCHITECTURE.md`](STORAGE-ARCHITECTURE.md)
- [`STORE-ARTIFACT-CACHE-PUBLICATION.md`](STORE-ARTIFACT-CACHE-PUBLICATION.md)
- [`STORE-HTTPS-ORIGIN-SSOT.md`](STORE-HTTPS-ORIGIN-SSOT.md)
- [`SYSTEM-FOUNDATION.md`](SYSTEM-FOUNDATION.md)
- [`THIRD-PARTY-INVENTORY.md`](THIRD-PARTY-INVENTORY.md)
- [`UPDATE-NOMENCLATURE.md`](UPDATE-NOMENCLATURE.md)
- [`USB-DEV-IMAGE.md`](USB-DEV-IMAGE.md)
- [`VERIFIED-APP-SEMANTICS.md`](VERIFIED-APP-SEMANTICS.md)
- [`VERSION-GOVERNANCE.md`](VERSION-GOVERNANCE.md)
- [`WEB-RESEARCH.md`](WEB-RESEARCH.md)
- [`WINDOWS-COMPAT-RUNTIME.md`](WINDOWS-COMPAT-RUNTIME.md)
- [`WORK-COORDINATION.md`](WORK-COORDINATION.md)

## Documentos de governança na raiz do repositório

Fora de `docs/`, na raiz (ainda não publicados): `CONTRIBUTING.md` (como contribuir) e `SECURITY.md` (política de segurança e reporte privado de vulnerabilidade). Ambos são rascunhos internos aguardando decisões do dono — contêm placeholders `[DECISÃO DO DONO]` (licença/CLA, canal de vulnerabilidade, prazos) e não são publicáveis como estão; não afirmam canal ativo nem prazo fechado.

## Subdiretórios de `docs/`

Material histórico/contratual fora do índice de topo: `audits/`, `contracts/`, `evidence/`, `evidence-templates/`, `forge/`, `legal/`, `plans/`, `proposals/`, `runbooks/` — evidências e auditorias datadas não são autoridade atual; o mapa canônico acima manda. Exceção intencional em `contracts/`: [`contracts/studio-app-runtime-port.md`](contracts/studio-app-runtime-port.md) é o único contrato em prosa (os demais são JSON); ele não habilita dispatch de runtime nem cutover de source.

- `evidence-templates/`: moldes vazios de evidência por gate (`gate-<issue>.md`) e checklists de QA manual por canal (`qa-*.md`), indexados em [`evidence-templates/README.md`](evidence-templates/README.md) (canal, fonte e `[CONFIRMAR]` por gate) e apontados por [`PROMOTION-GATES.md`](PROMOTION-GATES.md); copiar para registrar uma execução de gate, nunca preencher o molde. Molde não é autoridade nem prova.
- `evidence/`: classificação arquivo a arquivo em [`evidence/README.md`](evidence/README.md) (histórico datado × ambíguo sem data × procedimento × aposentado); nenhum arquivo é prova viva só por estar lá. Os 3 runbooks de prova física que moram em `evidence/` (`internet-native-physical-proof-runbook.md`, `mvp-surface-smoke-runbook.md`, `physical-ata-performance-runbook.md`) são procedimento, não prova datada, e estão registrados como tal no índice; movê-los para `runbooks/` é decisão pendente do dono.
- `contracts/` sem citação nominal fora de `contracts/`/`evidence/` (triagem pendente, item a item — citar no doc dono, registrar como intencional ou aposentar; ausência de citação não prova contrato morto, pois o caminho pode ser montado dinamicamente): `contracts/external-app-proof.json`, `contracts/localization-pack.json`, `contracts/native-disposable-proof.json`, `contracts/portable-state-image-growth.json`, `contracts/recovery-status.json`, `contracts/repository-connections.json`, `contracts/studio-app-runtime-port.md` (citado acima por caminho relativo) e `contracts/system-foundation.json`. Não apagar nenhum sem decisão do dono.

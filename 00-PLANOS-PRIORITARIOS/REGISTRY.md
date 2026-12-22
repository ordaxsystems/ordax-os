# Registry de planos, pesquisas e handoffs

Atualizado: **2026-12-21** (correções de catálogo da auditoria documental: FOUNDATION-001 alinhado ao arquivo encerrado, ausências registradas e status do WEB-001 normalizado para o vocabulário do hub; nenhuma promoção ou autorização de execução decorre desta correção)

Este catálogo evita que múltiplos chats criem documentos concorrentes para a mesma frente e separa **valor documental** de **autorização para executar**.

O registry não define uma fila global. Owners independentes avançam em paralelo; `EXECUTION-ELIGIBLE` exige owner/gate contemporâneo, contratos machine-readable, source atual, recibos necessários e estado real de PR/source. `docs/CURRENT-STATE.md` ajuda a localizar owners, mas não é pré-requisito de execução nem fonte de status. Não decorre de "MVP", `P0`, ordem histórica de canais ou de outro plano.

| ID | Tipo | Documento / rota | Prioridade | Status documental | Execução agora | Observação |
|---|---|---|---|---|---|---|
| EXEC-000 | snapshot antigo | [snapshot Git de 02/10](https://github.com/ordaxsystems/ordax-os/blob/ba81a08db707d032464ae18e521073ef7e416f4f/PLANO-00-ESTADO-ATUAL-E-PRIORIDADES.md) | histórico 02/10 | ARCHIVED | NOT APPLICABLE | Removido da árvore ativa; janela e prioridades atuais vêm de `MVP.md`, owners/contratos, source e PRs vivos; `docs/CURRENT-STATE.md` apenas localiza esses pontos de entrada |
| FOUNDATION-001 | auditoria e consolidação da fundação (histórica) | `plans/FOUNDATION-001-OS-ARCHITECTURE-CONSOLIDATION.md` | histórico | REFERENCE | NOT APPLICABLE | Encerrado como plano de execução pelo próprio arquivo ("HISTÓRICO / ENCERRADO COMO PLANO DE EXECUÇÃO"); não gera branches/PRs próprios nem é outro SSOT de arquitetura. Recorte exigido por owner canônico executa pelo owner, sem reabrir este plano |
| COMMERCE-001 | plano comercial | `plans/COMMERCE-001-SUBSCRIPTIONS-AND-BENEFITS.md` | solicitação explícita | READY | EXECUTION-ELIGIBLE no escopo autorizado em 2026-10-22 | Catálogo e apresentação nos owners existentes; billing/cotas pagas e serviços futuros continuam gated |
| SURFACE-001 | plano funcional histórico | [snapshot Git Surface/apps](https://github.com/ordaxsystems/ordax-os/blob/3f304b05af33e40658025ff289523560b298153c/PLANO-FUNCIONAL-SURFACE-E-APPS.md) | histórico | ARCHIVED | NOT APPLICABLE | Removido da árvore ativa; source visual pertence a `ordax-surface`, apps removíveis a `ordax-apps`, composição/contratos ao OS |
| LEGACY-001 | análise/migração histórica | [snapshot Git de 18/09](https://github.com/ordaxsystems/ordax-os/blob/c0b3b8555be487f4a105797ebe71fbec9149e97d/PLANO-02-EVOLUCAO-E-REAPROVEITAMENTO-DO-LEGADO.md) | histórico | ARCHIVED | NOT APPLICABLE | Removido da árvore ativa; reuso real é governado por `docs/SOURCE-MIGRATION.md` |
| USB-001 | baseline pré-USB histórico | [snapshot Git](https://github.com/ordaxsystems/ordax-os/blob/0f8749e8ccfa004628fec2dd59c5218aba331de2/PLANO-03-FECHAMENTO-PRE-USB-NOVA-ORDAX.md) | histórico | ARCHIVED | NOT APPLICABLE | Removido da árvore ativa; gates físicos vêm de `docs/PROMOTION-GATES.md`, contracts e owners canônicos |
| ECO-001 | plano de fundação | [snapshot Git pré-MVP](https://github.com/ordaxsystems/ordax-os/blob/7ceb1de7ba6cc5c2daa14757a161afc3ae007a33/PLANO-04-FUNDACAO-ECOSSISTEMA-PRE-MVP.md) | histórico | ARCHIVED | NOT APPLICABLE | Removido da árvore ativa; decisões atuais vivem nos owners/contratos canônicos |
| PERSONAL-001 | plano de execução | `PLANO-07-PERSONAL-ORDAX-E-TRABALHO-INTELIGENTE.md` | conforme canônicos | READY | DEFERRED FOR EXECUTION | Owner canônico: `docs/PERSONAL-ORDAX.md`; preservar fases futuras sem executá-las agora |
| NETWORK-001 | plano de produto | `PLANO-08-ORDAX-NETWORK-COMUNIDADES-E-MENSAGENS.md` | conforme `MVP.md`/contracts | REFERENCE | DEFERRED FOR EXECUTION como plano; requisitos reais do MVP seguem owners canônicos | Cabeçalho histórico de “canônico” não altera a hierarquia de `docs/README.md` |
| INTEL-001 | handoff histórico | [snapshot Git Intelligence](https://github.com/ordaxsystems/ordax-os/blob/d4027cd6d4c2458b735946767043d6ba49526dad/INTELLIGENCE-HANDOFF.md) | histórico/transversal | ARCHIVED | NOT APPLICABLE | Removido da árvore ativa; realidade atual é provada por `docs/INTELLIGENCE.md`, contracts/source, recibos e owners; CURRENT-STATE apenas aponta para essas fontes |
| ARCH-LEGACY-001 | proposta arquitetural histórica | [snapshot Git de 20/10](https://github.com/ordaxsystems/ordax-os/blob/fc5234b433a67609e3f2e6416201e316a6206675/REESTRUTURACAO.md) | histórico | ARCHIVED | NOT APPLICABLE | Estudo removido da árvore ativa; decisões atuais vêm de ADRs, contracts, source executado e owners; CURRENT-STATE é índice de navegação |
| USB-DEV-HIST-001 | handoff/evidência física datada | [snapshot Git 20-21/10](https://github.com/ordaxsystems/ordax-os/blob/7bc05cf1b598842988fc34042985188b2349eb0f/USB-DEV-PULL-VALIDATION.md) | histórico 20-21/10 | REFERENCE | NOT APPLICABLE como roteiro atual | Snapshot no Git preserva diagnóstico e provas do USB daquela revisão; estado/gates atuais vêm de PRs vivos, source, contratos físicos e recibos do destino; CURRENT-STATE apenas localiza os owners |
| NATIVE-001 | instalação whole-disk / Creator | superseded por ADR-032 | — | SUPERSEDED | NOT APPLICABLE | Creator, writer físico e instalador Native removidos; nenhuma implementação de instalação ativa. Distribuição futura somente pela proposta oficial de imagem + Rufus. |
| HARDWARE-001 | plano de produto/plataforma | `plans/HARDWARE-001-HARDWARE-DRIVERS-AND-PACKS.md` | **P1** | READY | **DEFERRED FOR EXECUTION**; promoções dependem de suporte de hardware efetivamente anunciado | Evolui hardware packs assinados, exact modalias/ABI e rollback até Hardware & Drivers; não adota APT/DKMS como arquitetura |
| DESKTOP-001 | plano de experiência | `plans/DESKTOP-001-DAILY-USE-EXPERIENCE.md` | **P1** | READY | **DEFERRED FOR EXECUTION**, salvo promoção canônica | Lacunas cotidianas: Displays, Help, SMB/MTP/PTP no Files, UX de Updates; reutiliza owners existentes e mantém Theme Packs como P2 |
| MODE-001 | plano de produto/arquitetura | `plans/MODE-001-WEB-CLOUD-DEVICE-RUNTIME.md` | **P1** | READY | **DEFERRED FOR EXECUTION** | Fecha wiring real do OrdaX Web e boundaries Web/Cloud/Device sem fork; candidato fundacional a revalidar cedo no pós-MVP |
| DEV-001 | plano de workspace/desenvolvimento | `plans/DEV-001-GENERAL-DEVELOPMENT-SPACE.md` | **P1** | READY | **DEFERRED FOR EXECUTION** | Space geral horizontal para múltiplos projetos; Studio é ferramenta dentro do contexto do projeto, não um Space; Git/CI/deploy continuam provider-owned |
| FAB-001 | plano de produto/vertical comercial | `plans/FAB-001-ORDAX-FABRICATION-3D-PRINTING-PILOT.md` | **P1** | READY | **DEFERRED FOR EXECUTION**, exceto recorte `impressao-3d-br@1` já exigido por owner canônico do MVP | Primeiro vertical comercial recomendado; une negócio, produção, arquivos, jobs, materiais, print farm, devices e Intelligence; piloto real na operação de impressão 3D do owner |
| FOOD-001 | plano de produto/vertical comercial | `plans/FOOD-001-ORDAX-FOOD-PIZZA-PILOT.md` | **P1** | READY | **DEFERRED FOR EXECUTION**, exceto recorte `pizzaria-br@1` já exigido por owner canônico do MVP | Estrutura OrdaX Food sobre o Profile/Space Pizzaria existente; Pizza é o segundo piloto comercial recomendado após FAB-001; reutiliza Account/Spaces/Realtime/Intelligence e proíbe backend/conta/authority paralelos |
| IDENTITY-001 | plano de identidade/colaboração | `plans/IDENTITY-001-SPACE-MEMBERS-INVITES-AND-ACCESS.md` | **P1** | READY | **DEFERRED FOR EXECUTION** | Fecha convite, aceite, roles, revogação e ownership de Spaces; People/emprego continua separado de login/membership |
| REL-001 | plano de plataforma | `plans/REL-001-EXTERNAL-RELATIONSHIPS-AND-PORTALS.md` | **P1** | READY | **DEFERRED FOR EXECUTION** | Fundação horizontal para clientes, responsáveis, alunos e outros externos sem transformá-los em membros internos; domínio mantém SSOT da relação |
| ACHEGUESE-001 | plano first-party/ecossistema | `plans/ACHEGUESE-001-FIRST-PARTY-PRODUCT-INTEGRATION.md` | **P1** | READY | **DEFERRED FOR EXECUTION** | Mantém Achegue-se independente e territory-first; integração somente por Product OAuth/API/events/projections, sem banco/credencial/SSOT compartilhado |
| ACHEGUESE-002 (proposta anterior) | proposta histórica de Space de desenvolvimento | `plans/ACHEGUESE-002-ORDAX-DEVELOPER-SPACE.md` | histórico | SUPERSEDED | NOT APPLICABLE | ID reutilizado pelo plano de operação abaixo; não confundir os dois arquivos. Sucessores: DEV-001 (desenvolvimento horizontal) + ACHEGUESE-002 Operations (operação do produto); mantido apenas para preservar links |
| ACHEGUESE-002 | plano de operação de produto | `plans/ACHEGUESE-002-ORDAX-OPERATIONS-SPACE.md` | **P1** | READY | **DEFERRED FOR EXECUTION** | Space privado para operar o Achegue-se: usuários, empresas, solicitações, territórios, assinaturas/pagamentos quando houver owner, moderação, métricas e Aura; desenvolvimento técnico fica no DEV-001 |
| TALENT-001 | plano de produto/ecossistema | `plans/TALENT-001-PROFESSIONAL-IDENTITY-JOBS-AND-HIRING.md` | **P2** | READY | **DEFERRED FOR EXECUTION** | Identidade profissional pessoal fora do Space + vagas/candidaturas/contratação; Network/People/Space continuam owners separados |
| EDU-001 | plano de vertical | `plans/EDU-001-ORDAX-EDUCATION-SCHOOL-AND-FAMILY-PORTAL.md` | **P2** | READY | **DEFERRED FOR EXECUTION** | Escola operacional no OrdaX + Portal da Família via REL-001; Achegue-se permanece página/descoberta pública; menores recebem privacy gates reforçados |
| MARKET-001 | plano de comércio/ecossistema | `plans/MARKET-001-OFFERS-DISCOVERY-AND-MARKETPLACE.md` | **P2** | READY | **DEFERRED FOR EXECUTION** | OrdaX pode author/publicar ofertas; Achegue-se é canal territorial natural; targeting sensível e ads baseados em dados privados são proibidos |
| HEALTH-001 | plano exploratório de vertical | `plans/HEALTH-001-HEALTHCARE-CLINIC-AND-PATIENT-PORTAL.md` | **P3** | TRIAGED | **DEFERRED FOR EXECUTION** | Preserva futura direção clínica/paciente sem declarar prontidão; exige pesquisa jurídica, segurança e owner clínico antes de qualquer promoção para READY |
| WEB-001 | pesquisa + roadmap | `reports/WEB-001-WEB-RESEARCH-DEEP-RESEARCH.md` + `plans/WEB-001-WEB-RESEARCH.md` | P1 | READY | **DEFERRED FOR EXECUTION** | Source foundation presente (contratos/router provider-neutral inertes), providers disabled; nenhum provider, egress ou authority autorizado; não boot-critical |
| WEB-001 (report 2026-10-14) | report de pesquisa (snapshot externo) | `reports/WEB-001-PROVIDER-UPDATE-2026-10-14.md` | snapshot 2026-10-14 | TRIAGED | NOT APPLICABLE como autorização | TRIAGED RESEARCH: preços/limites são snapshot de 2026-10-14 e devem ser revalidados antes de qualquer uso; não ativa provider nem substitui contracts/policy |
| PROFILE-001 | plano absorvido (histórico) | absorvido por `docs/SPACES-AND-PROFILES.md` e pelos contratos/manifests canônicos | histórico | DONE | NOT APPLICABLE | Encerramento documental por absorção, sem backlog duplicado; registrado aqui para não recriar plano concorrente de Spaces/Profile Packs |

## Interpretação obrigatória

- `READY` significa **documentalmente pronto**, não “começar agora”.
- `REFERENCE` significa que o documento ainda possui valor, mas não representa a fonte factual corrente nem uma fila ativa de execução.
- `TRIAGED` preserva uma direção ainda imatura; não deve ser tratada como plano pronto para implementação.
- `DEFERRED FOR EXECUTION` significa: não abrir task/issue/PR de implementação apenas por causa deste plano durante o fechamento do MVP.
- `FOUNDATION-001` está encerrado como plano de execução: é referência histórica (`NOT APPLICABLE`), e qualquer recorte necessário executa pelo owner canônico, não por este plano.
- NATIVE-001 está encerrado por ADR-032; não existe instalador Native ativo, e o registro não reabre essa frente.
- `FAB-001` não amplia o escopo do MVP: o `impressao-3d-br@1` atual continua sendo a prova segura governada pelos owners de Profile/MVP; farm comercial, adapters físicos, costing avançado, storefront e demais módulos permanecem pós-MVP até promoção explícita.
- `FOOD-001` não amplia o escopo do MVP: o `pizzaria-br@1` atual continua sendo a prova pública segura governada pelos owners de Profile/MVP; PDV, KDS, WhatsApp, delivery e demais módulos comerciais permanecem pós-MVP até promoção explícita.
- FAB-001 e FOOD-001 reutilizam as mesmas capacidades horizontais do OrdaX e não podem criar cópias de Account, Spaces, Realtime, Intelligence, Files/Projects ou Device authority.
- `IDENTITY-001` reutiliza o membership já existente; não autoriza People/Workforce a conceder login nem cria roles globais por profissão.
- `REL-001` é a fundação para acesso externo limitado; cliente, responsável, aluno ou paciente não vira `member` apenas para abrir um portal.
- `DEV-001` é horizontal: Achegue-se, STLForge e outros produtos podem existir como Projects; Studio continua app/ferramenta e nenhum projeto recebe acesso aos providers dos demais por associação implícita.
- `EDU-001`, `TALENT-001` e `MARKET-001` são expansões pós-MVP e não ativam Education/Jobs/Offers automaticamente em nenhum produto.
- `HEALTH-001` é deliberadamente P3/TRIAGED: não autoriza prontuário, prescrição, farmácia ou IA clínica; primeiro exige pesquisa regulatória/segurança e owner próprio.
- `ACHEGUESE-001` formaliza uma integração já iniciada em source, mas o runtime público continua fail-closed; Achegue-se e OrdaX mantêm bancos, releases, roadmaps e ownership independentes.
- `ACHEGUESE-002` representa operação privada do produto, não código: métricas e ações vêm dos owners reais do Achegue-se/integrações; o projeto técnico Achegue-se vive no DEV-001.
- dados escolares, de saúde, de menores, Memory, mensagens privadas e relações privadas nunca podem ser usados como fonte de targeting comercial no MARKET-001.
- se `MVP.md`, um contrato ou um owner canônico já exigir um comportamento que também aparece em um plano, a execução pertence ao owner canônico, **não ao plano**.
- frases históricas dentro de `PLANO-*` como “canônico”, “obrigatório” ou prioridades antigas não vencem `docs/README.md`.
- referências curtas mantidas na raiz por compatibilidade nunca criam um segundo owner documental.

## Como registrar novo material

1. procurar neste registry e no source por responsabilidade equivalente;
2. se for material bruto, usar `inbox/`;
3. após triagem, atribuir ID estável e mover para `reports/` ou `plans/` quando realmente necessário;
4. registrar owner canônico, status documental, elegibilidade de execução e dependências;
5. atualizar este catálogo e `ROADMAP.md` no mesmo commit quando a classificação mudar;
6. não abrir tarefa de implementação para item `DEFERRED FOR EXECUTION`;
7. quando uma implementação autorizada concluir, refletir a mudança no owner canônico real antes de marcar `DONE`.

## IDs sugeridos

- `WEB-*`: Web Research / aquisição de conhecimento externo.
- `MODE-*`: modos de produto, continuidade entre Web/Cloud/Device e resolução de runtime/capability sem forks.
- `NATIVE-*`: histórico superseded por ADR-032; não há plano de instalação Native ativo.
- `HARDWARE-*`: hardware discovery, support claims, hardware packs, drivers e expansão física da matriz.
- `DESKTOP-*`: experiência cotidiana transversal que consome owners existentes de Surface/System/Files sem criar shell paralelo.
- `FAB-*`: fabricação digital e verticais de produção; reutilizam Spaces/Profile/Realtime/Intelligence/Device Agent e não criam backend ou device authority paralelos.
- `FOOD-*`: domínio/verticais comerciais de alimentação; reutilizam Spaces/Profile/Realtime/Intelligence e não criam produto/backend paralelo.
- `REL-*`: relações externas, grants e portais; não substituem membership nem o owner do domínio relacional.
- `TALENT-*`: identidade profissional pessoal, vagas, candidatura e contratação; separado de Profile Pack.
- `EDU-*`: Education/escola e experiências de alunos/responsáveis; exige privacy gates para menores.
- `MARKET-*`: ofertas/commerce/publication/marketplace; separado da Loja de apps.
- `HEALTH-*`: Healthcare/clinics/patient portal; começa como pesquisa de alta sensibilidade e exige owner/compliance próprios.
- `ACHEGUESE-*`: integração first-party e operação específica do produto Achegue-se; mantém produtos, repositórios e SSOTs independentes.
- `COMP-*`: comparação/auditoria de referência externa; nunca executável por si só.
- `INTEL-*`: Intelligence/model routing.
- `USB-*`: mídia física/boot/release portátil.
- `FOUNDATION-*`: auditoria e consolidação transversal da fundação de OS sem substituir owners ativos de boot, update, storage ou runtime.
- `SURFACE-*`: Surface/apps/UI compartilhada.
- `IDENTITY-*`: conta/identidade/entitlements/membership e convites de Space.
- `NETWORK-*`: comunidades/mensagens/realtime social.
- `PROFILE-*`: Spaces/Profile Packs/perfis profissionais.
- `DEV-*`: desenvolvimento horizontal, Developer workflow/USB/tooling e Space geral de projetos; não confundir Studio com Space.
- `SEC-*`: segurança transversal.

Novas famílias podem ser criadas quando houver owner real; não reutilizar ID de responsabilidade diferente e não criar ID apenas para preencher sequência numérica.

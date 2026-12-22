# AGENTS.md

Este arquivo e a entrada obrigatoria para qualquer IA, agente, Codex ou pessoa que trabalhe neste repositorio. Antes de trabalhar, leia tambem [`URGENTE-LEIA.md`](URGENTE-LEIA.md) (encaminhamento para a politica DEV referenciada — regime em decisao, ver abaixo) e [`MVP.md`](MVP.md). Atualizado em 2026-12-21 (correcoes documentais factuais; o regime de integracao da `main` — DEV direto x Forge/worktree/PR x protecao com PR obrigatorio — segue pendente de decisao do dono, sem precedencia nova criada por esta edicao).

## Regra canônica de integração entre repositórios — 13/11/2026

Separação de repositórios significa **ownership separado, produto único**. `ordaxsystems/ordax-os` é canônico para **OS, composição Native e contratos sistêmicos**, não para o source pertencente aos outros owners. O mapa completo de owners permanece em `docs/contracts/repository-ownership.json`, o estado da migração histórica de namespace em `docs/contracts/repository-migration-status.json`, e qualquer promoção Stable/MVP continua sujeita a `docs/PROMOTION-GATES.md`. Antes de criar coordenação cross-repo, leia a seção [Integração multi-repositório — composição do produto](docs/DEVELOPMENT-WORKFLOW.md#integração-multi-repositório--composição-do-produto-2026-11-13) e ADR-031.

Regras obrigatórias:
- `ordaxsystems/ordax-os` é o compositor Native e owner dos módulos internos `desktop/`, `site/` e Surface, sem duplicar implementações dos owners ainda externos.
- `desktop/` neste monorepo é o único owner do host/shell/NSIS Windows; consome a composição Native/Surface do mesmo commit OS, sem checkout ou pin externos do Desktop.
- Consumidor fixa apenas dependência direta. Desktop consome a composição OrdaX/OS; não mantém pin separado da Surface. A gravação inicial será feita por ferramenta externa somente após existir uma imagem oficial completa; o OS não mantém gravador próprio.
- Surface e Intelligence pertencem ao mesmo commit de `ordax-os/main`, em `system/surface/` e `system/intelligence/`. Apps permanece owner independente; não existe pin ou checkout Git externo de Intelligence.
- Owners independentes avançam em paralelo. Sincronizar somente no ponto de adoção de contrato/artefato/revisão.
- Não usar SHA, PR, evidência ou estado datado em README/plano como instrução vigente se o contrato/source atual divergir.
- `merged`/CI verde não equivale a produto instalado. Distinguir Implementado, Integrado, Entregável e Produto concluído.

## 1. Identidade do repositorio
`ordaxsystems/ordax-os` é o **repositório oficial e canônico do OrdaX OS**. A identidade e os responsáveis atuais são definidos por `docs/contracts/repository-ownership.json` e `docs/contracts/repository-migration-status.json`.

O produto continua em desenvolvimento e homologação: a promoção/renomeação do repositório **não equivale à aprovação de uma release Stable/MVP**, assinatura, aceite físico ou autorização para publicação e gravação de dispositivos. Esses gates permanecem independentes; consulte `MVP.md` e `docs/PROMOTION-GATES.md`.

## Proteção contra retomada de checkpoints históricos

Antes de **continuar** uma missão envolvendo Fabric, Aura, aplicativos
ou Product MCP, use [`docs/CURRENT-STATE.md`](docs/CURRENT-STATE.md) como índice
para localizar owners/fontes; consulte o owner/código/contratos atuais e o
estado vivo das PRs/artefatos pertinentes. [snapshot histórico de Intelligence](https://github.com/ordaxsystems/ordax-os/blob/d4027cd6d4c2458b735946767043d6ba49526dad/INTELLIGENCE-HANDOFF.md) é
**REFERENCE/HISTORICAL** e só deve ser consultado quando for necessária
proveniência de checkpoints anteriores.
Execute a menor entrega realmente pendente no **owner correto**, sem
reiniciar auditoria, criar outro plano/SSOT, repetir migração ou executar
tarefas encerradas. Documentos antigos e seções datadas são contexto
histórico, **não** autorização para recomeçar.
O fluxo Windows MCP DEV da [Platform #291](https://github.com/ordaxsystems/ordax-platform/issues/291)
foi encerrado com recibos reais e cinco devices obsoletos revogados;
**não** repetir limpeza/grants/instalação. A ponte Native da
[OS #2400](https://github.com/ordaxsystems/ordax-os/pull/2400) foi
**integrada em 04/11/2026**; não tratá-la como pendência nem reabrir
branch/PR por causa deste checkpoint.
Qualquer lacuna atual entre Aura, Native Store `CURRENT` e Product MCP deve ser derivada do source executado, contratos consumidos, recibos reais e estado vivo dos owners/PRs.
A OS #2405 é uma frente separada; verificar seu estado atual antes de agir, sem fundi-la à Surface ou reexecutar trabalho já encerrado.



Antes de alterar Intelligence, chat, plugins, MCP, Studio ou a UI global do OrdaX Web, comece por `docs/README.md`, use `docs/CURRENT-STATE.md` somente como índice para localizar owners/fontes e confira o owner canônico, contratos, source e PRs vivos. O índice não registra status nem provas. [snapshot histórico de Intelligence](https://github.com/ordaxsystems/ordax-os/blob/d4027cd6d4c2458b735946767043d6ba49526dad/INTELLIGENCE-HANDOFF.md) é referência datada, não fila operacional. Para Capability Fabric, use `docs/CAPABILITY-FABRIC.md` como arquitetura/limites; tabelas e sequências datadas devem ser revalidadas contra os owners e recibos atuais. Diferencie explicitamente **chat OrdaX → provedor** de **ChatGPT externo → plugin MCP → OrdaX** e não ative bridges experimentais nem crie outra autoridade em Apps/Lovable.

**Capability Fabric — leitura obrigatória somente quando a tarefa o envolver:** [docs/CAPABILITY-FABRIC.md](docs/CAPABILITY-FABRIC.md) reúne o estado do v1 **integrado pela PR #2406**, o contrato `ordax.capability-discovery/1`, fontes Native/Store/Aura/Personal, evidências e gates futuros de UI/MCP. A descoberta tem `authority=none` e `toolExecution=false` e NÃO substitui Product tools, grants ou atestação da Platform. O diário v1 foi retirado da árvore ativa (preservado no histórico Git da PR #2406); não reexecutar etapas antigas nem criar catálogo, Runtime ou executor paralelos.

`washingtonmsdj/novo-ordax-os` e os slugs anteriores do repositório canônico são somente referências históricas e de proveniência, nunca uma segunda autoridade de desenvolvimento.

## 2. Fonte de verdade

- `main` e o unico source authority deste prototipo.
- Preservar a ancestralidade de commits da `main` já consumidos por dispositivos Owner/Development: preferir merge commit nas PRs; nunca reescrever/forçar `main` nem transformar por squash/rebase um HEAD publicado para esses dispositivos. A recuperação automática de divergência é uma proteção transacional do Supervisor, não autorização para quebrar o histórico intencionalmente.
- Midia fisica, notebook, imagens, backups e copias locais nao sao source authority.
- Nenhuma alteracao fisica sem equivalente reproduzivel no source.
- Nao criar caminhos paralelos para a mesma responsabilidade.
- Codex nao e source authority, build authority ou release authority.

Para geometria do seed bootstrap, `docs/contracts/physical-media.json` continua descrevendo somente a mídia mínima de bootstrap. O layout completo de distribuição por imagem + Rufus é apenas proposta futura em `docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md`; não há imagem completa homologada.

## 3. Leitura proporcional ao impacto (sem auditoria integral obrigatoria)

**Regra de Evolução Rápida DEV:** seguir a sequência de execução da [política operacional canônica](docs/DEVELOPMENT-WORKFLOW.md#regra-operacional-transversal--evolução-rápida-dev-2026-11-04): localizar o owner e o ponto de mudança, **executar a tarefa**, integrar, realizar testes pertinentes e entregar. Não antecipar pesquisa ampla, relatório, novo workflow ou leitura de todo o projeto para uma mudança simples.

Para mudanças localizadas, ler este `AGENTS.md`, os arquivos afetados e somente os contratos/documentos relevantes. A lista abaixo é um **roteiro de referência para tarefas transversais**, não um checklist obrigatório de dezessete leituras antes de cada edição. Alterações físicas, de trust, identidade, segurança, release ou arquitetura exigem os contratos e preflights específicos, independentemente da pressa.

Roteiro de referência por assunto/impacto:

1. `README.md`
2. `MVP.md`
3. `docs/README.md`
4. `docs/CURRENT-STATE.md`
5. `docs/ARCHITECTURE.md`
6. `docs/BUILD-AUTONOMY.md`
7. `docs/PRODUCT-MODES.md`
8. `docs/MINIMAL-USB-BOOTSTRAP.md`
9. `docs/HOST-INDEPENDENCE.md`
10. `docs/REMOTE-CONTROL.md`
11. `docs/OPERATIONAL-REALTIME.md`
12. `docs/MOBILE-COMPANION.md`
13. `docs/PHYSICAL-MEDIA.md`
14. `docs/DEVELOPMENT-WORKFLOW.md`
15. `docs/SOURCE-MIGRATION.md`
16. `docs/PROMOTION-GATES.md`
17. `docs/DECISIONS.md`

`docs/CURRENT-STATE.md` e um indice operacional, nao um snapshot de valores. Quando texto historico conflitar com source, contratos ou recibos atuais, prevalecem o owner executavel e os contratos machine-readable correspondentes. Para a separacao Owner/Development vs Stable/MVP, `docs/contracts/distribution-profiles.json` e a autoridade machine-readable. Para numero/geometria de particoes, os dois contratos fisicos acima sao a autoridade final porque descrevem artefatos diferentes.

Antes de usar valores correntes como versoes, `releaseMode`, geometria de midia ou estado de uma capacidade, consulte manifests/owners, contratos machine-readable e recibos na revisao exata. Se divergirem, corrija a autoridade proprietaria na mesma mudanca; nao planeje trabalho novo em cima de uma afirmacao obsoleta.

### Ciclo de vida da documentacao

`docs/README.md` e o indice canonico da documentacao e define a hierarquia entre contratos, estado atual, decisoes, guias, planos, evidencias e historico. Nao criar um segundo documento ativo para uma responsabilidade que ja possui owner documental. Quando um documento for substituido, marcar explicitamente o sucessor e retirar o documento antigo da rota de leitura ativa; evidencias historicas permanecem em `docs/evidence/` e nunca viram source authority por envelhecerem bem. Remover ou arquivar somente depois de confirmar que referencias, testes e links nao dependem do caminho antigo.

### Planejamento e janela de execucao

Antes de **abrir uma nova frente**, criar task/issue/PR de implementacao a partir de um plano ou retomar trabalho futuro, leia tambem:

1. `00-PLANOS-PRIORITARIOS/README.md`;
2. `00-PLANOS-PRIORITARIOS/ROADMAP.md`;
3. `00-PLANOS-PRIORITARIOS/REGISTRY.md`.

O hub de planejamento e **nao canonico**. Ele separa maturidade documental de elegibilidade de execucao. Durante a janela atual de fechamento do MVP, planos futuros ficam `DEFERRED FOR EXECUTION` por padrao: podem ser documentados, auditados e reconciliados, mas nao devem abrir implementacao apenas por estarem `READY`, P1/P2/P3 ou detalhados.

Se `MVP.md`, um contrato ou outro owner canônico já exigir uma capacidade, o trabalho pertence a esse owner. `docs/CURRENT-STATE.md` apenas ajuda a localizar a fonte; não exige nem prova uma capacidade. O plano correspondente não cria uma segunda fila nem uma segunda autoridade.

**Fundação arquitetural, boot e atualizações:** para retomar a auditoria/consolidação entre agentes sem depender de histórico de conversa, consulte [`FOUNDATION-001`](00-PLANOS-PRIORITARIOS/plans/FOUNDATION-001-OS-ARCHITECTURE-CONSOLIDATION.md) após a leitura canônica e do roadmap. É roteiro/handoff, não novo SSOT, nem consentimento para gravação física; revalide sempre o source e as PRs.

### Plano funcional da Surface e dos aplicativos

Para provenance histórica de área de trabalho/sidebar/apps, o antigo plano funcional permanece no [snapshot Git](https://github.com/ordaxsystems/ordax-os/blob/3f304b05af33e40658025ff289523560b298153c/PLANO-FUNCIONAL-SURFACE-E-APPS.md). Trabalho novo parte dos owners atuais e não exige reler esse snapshot.

Esse arquivo e **REFERENCE**: detalha telas, subsecoes, responsabilidades, lacunas, prioridades e criterios de aceite acumulados, mas nao e `CURRENT-STATE`, changelog canonico nem autorizacao para abrir trabalho. Compare qualquer inventario datado com a `main` atual; nao reconstrua recursos ja existentes nem trate sugestoes como capacidades prontas.

A comparacao historica com `novo-ordax-os` foi retirada da arvore ativa e permanece no [snapshot Git](https://github.com/ordaxsystems/ordax-os/blob/c0b3b8555be487f4a105797ebe71fbec9149e97d/PLANO-02-EVOLUCAO-E-REAPROVEITAMENTO-DO-LEGADO.md). Qualquer portabilidade ou reaproveitamento atual exige owner corrente e registro em `docs/SOURCE-MIGRATION.md`; nao reabrir a analise antiga como backlog.

O antigo baseline pre-USB foi retirado da arvore ativa e permanece no [snapshot Git](https://github.com/ordaxsystems/ordax-os/blob/0f8749e8ccfa004628fec2dd59c5218aba331de2/PLANO-03-FECHAMENTO-PRE-USB-NOVA-ORDAX.md) apenas para provenance. Gates vivos de Stable/MVP, prova fisica, boot, recovery, cold-health e Surface pertencem exclusivamente aos owners canonicos atuais, em especial `MVP.md`, `docs/PROMOTION-GATES.md` e contratos/recibos correspondentes. `docs/CURRENT-STATE.md` e somente o indice para localizar esses owners. Nunca reabrir uma lacuna a partir do snapshot historico.

### Web, Mobile, realtime e controle de dispositivos

Antes de criar backend de pedidos/produção, realtime, push, controle remoto de equipamentos,
PWA, APK ou integração Mobile, leia `docs/OPERATIONAL-REALTIME.md`, `docs/MOBILE-COMPANION.md`,
`docs/ACCOUNT-SYNC-AND-PLANS.md`, `docs/PRODUCT-MODES.md` e os contratos
`docs/contracts/operational-realtime.json`, `docs/contracts/mobile-companion.json` e `docs/contracts/device-agent.json`.

Sync de conta não é fila operacional; notification não é source of truth; push não é transporte
de comando; pedido remoto não cria autoridade. Web/Mobile/Desktop/Native devem compartilhar o
mesmo domínio e o mesmo Action Gateway, sem backend paralelo por plataforma.

### Site publico

Antes de alterar landing page, download, login/cadastro ou futura area publica da conta, leia `MVP.md`, `docs/PUBLIC-SITE.md` e `docs/contracts/public-site.json`.

O código de apresentação do portal pertence **exclusivamente a `ordax-os/main:site/`**. `site/public/` hospeda o frontend; `site/api/` reexporta os módulos canônicos de `api/` e `lib/` no mesmo commit Git. A identidade de source está em `docs/contracts/public-site-source.json`. O repositório antigo `ordaxsystems/ordax-site` está arquivado **somente para histórico**: nenhum código ou workflow novo deve ser desenvolvido nele.

Não reintroduzir `sites/public/`, `tools/public-site/build.py`, `contracts/canonical-gateway-source.json`, `scripts/stage_canonical_gateway.py`, clones, locks ou cópias de Identity. Ferramentas em `tools/public-site/` executam gates/provas operacionais; frontend, catálogo de releases e política de estado da identidade têm única implementação em `site/`. O portal continua separado do **produto OrdaX Web**, mas não do monorepo. Não importar Surface para montar o Site, duplicar Identity/Conta ou inventar releases "latest". Cadastro, Conta integral e downloads ficam fail-closed até autorização de seus owners e evidências E2E.

## 4. Arquitetura física do USB

O alvo Stable/MVP é [Portable v2](docs/contracts/portable-usb-v2.json):
`ORDAX-ESP` FAT32 de 512 MiB para boot e recuperação e `ORDAX-DATA`
exFAT no espaço restante. As imagens EROFS e a imagem ext4 de estado
persistente ficam em `ORDAX-DATA/.ordax`. A distribuição externa por imagem oficial + Rufus permanece proposta futura; não há instalador ou gravador OrdaX ativo. A atualização normal, depois do primeiro boot, permanece dentro do OrdaX pelo Supervisor.

O seed e a mídia de três partições abaixo descrevem apenas os fluxos
anteriores de bootstrap e DEV, que ainda têm instalações em uso:

```text
BOOTSTRAP_SEED_PARTITIONS=2
SEED_ESP=ORDAX-ESP
SEED_MAIN=ORDAX

PREPARED_USB_WRITER=NONE
PREPARED_ESP=ORDAX-ESP
PREPARED_MAIN=ORDAX
PREPARED_DATA=ORDAX-DATA

SEPARATE_HOME_PARTITION=NO
```

`ORDAX-DATA` pertence ao layout-alvo Portable USB v2, não ao seed bootstrap assinado e independente de capacidade. Não há writer OrdaX que materialize esse layout no momento. Não reintroduzir uma partição `ORDAX-HOME` ou `ORDAX-PLATFORM` sem decisão arquitetural registrada.

## 5. Um produto, quatro modos de acesso e profiles internos (USB e imagem oficial sao o mesmo modo OS)

```text
OrdaX Web
 -> OrdaX Mobile (Android / iPhone; Tablet responsivo)
 -> OrdaX Desktop
 -> OrdaX OS — USB
 -> OrdaX OS — imagem oficial para USB
```

Sao modos de capacidade do mesmo produto, nao forks. Nomes publicos e vinculo de versoes: `system/contracts/product-family.mjs`; IDs internos permanecem `web`, `mobile`, `desktop`, `usb`, `native-disk`. `native-disk` e identidade tecnica reservada de runtime, nao instalador nem edicao anunciada. O OrdaX OS tem uma unica direcao de distribuicao por imagem oficial assinada para USB; gravacao futura por ferramenta externa como Rufus. Tablet nao e um sexto modo; Studio e app. Nao inventar versao de APK/Web/Desktop nao publicado.

Glossario "Native": `native-disk` e identidade tecnica reservada de runtime (instalacao Native em disco retirada por ADR-032); "composicao/runtime Native" e o subsistema vivo composto neste repo; "Desktop Native Windows" e o host em `desktop/`. Nao confundir os tres.

A Surface **visual** tem SSOT em `ordaxsystems/ordax-os/main`, versionada diretamente em `system/surface/ui/` e `system/surface/workspace/`, com o mesmo commit do host Native, serviços e composição. O contrato `docs/contracts/surface-source.json` exige `same-commit` sem repositório externo. Os aplicativos pertencem aos respectivos owners. Diferencas de ambiente vivem apenas em adapters de capacidade.

## 6. Pendrive inicial minimo

O bootstrap possui dois perfis deliberadamente distintos: o owner/development Git-first e o canonical signed-release. Ambos compartilham `main` como source authority e nao preinstalam o produto completo.

No owner/development Git-first, a base contem kernel/initramfs, drivers/firmware selecionados, rede, CA e Git; o checkout parcial/sparse de `system/` nasce em `/workspace/ordax` e mudancas normais nao exigem reflash. No perfil canonical, o bootstrap adquire e verifica uma release assinada antes de ativa-la.

O caminho canonical minimo continua:

```text
UEFI
 -> bootloader
 -> kernel/initramfs
 -> bootstrap minimo
 -> rede minima
 -> aquisicao de release assinada
 -> verificacao
 -> recovery
```

Nao sao obrigatorios antes da primeira release:

- SSH;
- OrdaX Remote Core;
- Control Plane;
- servico de identidade persistente;
- Surface/desktop;
- apps normais;
- servicos de alto nivel;
- checkout completo do source;
- toolchain de build;
- WSL/QEMU;
- dump do repositorio antigo.

Depois do primeiro boot canonical, a release completa deve ser adquirida, verificada e materializada em `/ordax/releases/<commit>`. Uma release conhecida deve permanecer local para boot offline e rollback.

## 7. Build autonomo e independente de Codex

Nenhum artefato pode depender de Codex, memoria de comandos manuais ou toolchain instalada na maquina do desenvolvedor.

```text
source em main
 -> receita versionada no repo
 -> ambiente de build fixado
 -> CI
 -> testes
 -> provenance + SHA-256
 -> artefato
```

Isso inclui kernel, initramfs, bootstrap, Surface e composição Native.

Regras:

- `CODEX_REQUIRED=NO`;
- `LOCAL_DEVELOPER_TOOLCHAIN_REQUIRED=NO`;
- `MANUAL_KERNEL_BUILD_REQUIRED=NO`;
- GitHub Actions e o executor atual, nao source authority;
- o entrypoint de build deve ser portavel para outro executor/container compativel;
- Codex pode ser parceiro opcional para revisao, investigacao fisica ou segunda opiniao;
- um build que depende de estado local nao documentado e defeito arquitetural.

O kernel pinado atual e 6.6.158 (`bootstrap/kernel/source.json`). O ambiente de build (imagem OCI por digest, snapshot APT, versoes exatas de pacotes, hashes repetidos) foi provado na era 6.6.52 e continua sendo o gate de ambiente reproduzivel; `physical_artifact_authorized` continua separado e fail-closed.

Ver `docs/BUILD-AUTONOMY.md` e `docs/contracts/build-autonomy.json`.

## 8. Desenvolvimento diario

Fluxo normal:

```text
editar source
 -> preview Web/HMR quando aplicavel
 -> testar
 -> commit/push main
 -> CI gera/verifica apenas artefatos afetados
 -> Web/Mobile/Desktop recebem o commit aplicavel
 -> OrdaX USB/Native detecta release ou delta
 -> verifica
 -> ativa
```

No owner/development Git-first, a etapa nativa equivalente pode ser `ordax-pull -> ordax-run`; `ordax-rollback` fixa o commit anterior entre reboots ate um `ordax-pull` explicito.

Nao exigir SSH, shell remoto, Remote Core, Control Plane ou Codex para esse fluxo.

Uma mudanca de Surface nao deve reconstruir kernel. Uma mudanca de kernel nao deve reconstruir Surface sem motivo real de dependencia.

## 9. Independencia do host

A arquitetura nao pode exigir como dependencia obrigatoria:

- WSL;
- QEMU;
- PowerShell;
- Bash;
- distribuicao Linux especifica no host do desenvolvedor;
- sistema desktop especifico;
- executavel SSH externo.

Quando Windows/Linux/macOS exigirem APIs diferentes para disco/elevacao, usar adapters finos sob um core compartilhado. Politica, formato, hashes, layout e comportamento nao podem divergir por host.

Um runner Linux/container pode compilar o kernel Linux no CI. Isso nao torna Linux/WSL uma dependencia da maquina do desenvolvedor.

## 10. Remote/Control opcional

Remote Core e Control Plane sao capacidades futuras opcionais.

Nao implementar ou colocar no bootstrap por antecipacao. So adicionar quando existir requisito concreto de diagnostico remoto, gerenciamento, suporte ou recovery.

Se forem implementados, devem usar transporte/criptografia padrao e auditado. Criptografia customizada e proibida.

## 11. Reuso do repositorio antigo

`novo-ordax-os` e referencia, nao dependencia automatica.

Para portar qualquer componente antigo, registrar em `docs/SOURCE-MIGRATION.md`:

- origem exata;
- commit/SHA;
- responsabilidade;
- por que ainda e necessario;
- dependencias;
- testes;
- decisao: ADOPTED / REIMPLEMENTED / REJECTED / REFERENCE_ONLY.

Nao copiar pastas inteiras, history, tmp, backups, scripts antigos, stack SSH/QEMU/F7 ou contratos obsoletos.

## 12. Seguranca

- Nunca versionar private keys, tokens, secrets ou credenciais.
- Integridade, autorizacao e selecao de alvo falham fechado.
- Operacao destrutiva de disco exige identificacao inequivoca do alvo, dry-run e evidencia.
- Criptografia customizada e proibida.

## 13. Trabalho fisico

Antes de formatar ou escrever em pendrive/notebook:

1. confirmar dispositivo por identidade/capacidade/serial quando disponivel;
2. confirmar que o source da operacao esta na `main`;
3. executar dry-run ou teste descartavel quando aplicavel;
4. registrar o payload minimo exato;
5. registrar o que sera apagado/criado;
6. exigir autorizacao destrutiva explicita no momento da escrita;
7. somente depois aplicar;
8. verificar leitura/hashes/layout depois da escrita.

Não existe gravador ou instalador OrdaX ativo. O seed bootstrap atual não é uma imagem completa pronta para Rufus. A proposta futura deve produzir uma única imagem reproduzível, assinada e verificada antes de qualquer anúncio de distribuição.

## 14. Qualidade

- SSOT unico por responsabilidade.
- Sem bridges permanentes ou compatibilidade legada sem owner.
- Testes cobrem contratos criticos.
- Documentacao canonica muda junto com arquitetura e com valores correntes que ela registra.
- Snapshot canonico de versao, `releaseMode`, geometria fisica ou capability deve ser validado mecanicamente contra seu source/contrato quando houver fonte estruturada.
- Divergencia entre source atual e documentacao canonica e falha de CI/qualidade, nao detalhe editorial para corrigir depois.
- Platform adapters nao podem duplicar regras de produto.
- Build reproduzivel e provenance sao parte da qualidade, nao tarefas opcionais de release.

## 15. Estado atual

O clean-room ja possui receitas e provas para kernel, initramfs, rede minima, release acquisition, release bundle e composições descartáveis de boot/armazenamento. O `system/` real tambem possui um entrypoint compartilhado e bundling deterministico.

O ambiente do kernel esta fechado por prova repetida: imagem OCI por digest, snapshot APT, pacotes fixados e os tres artefatos do kernel reproduziram hashes identicos em execucoes independentes. Esse fato nao autoriza por si so uso fisico.

O owner/development Git-first tambem possui base com Git nativo, rede e firmware selecionado; o runtime usa partial+sparse checkout de `system/`, `git pull --ff-only` e rollback fixado entre reboots ate pull explicito. Isso e um perfil de desenvolvimento e nao substitui a trust canonical signed-release.

O código do Creator e seu publicador físico foram retirados da árvore ativa. A gravação inicial por imagem externa ainda não está implementada; o OS continua responsável por confiar, verificar e ativar a release depois do boot.

A prova byte-completa com confianca efemera tambem passou para o bootstrap seed. A chave privada efemera e a imagem RAW foram destruidas antes do upload; somente metadados de prova foram preservados. O anchor Ed25519 canonico ja foi gerado, recuperado criptograficamente, promovido e pinado; o full-bootstrap canonical-trust proof tambem passou. Esses fatos nao autorizam por si so promocao fisica.

A release v4 exata foi assinada, materializada/verificada pelo caminho canonical e agregada em prova vinculada; ela segue como prerelease versionada, sem promocao do canal `latest`. Esse fechamento habilita apenas o preflight separado de consentimento, nao uma escrita fisica.

Ainda permanecem abertos antes do primeiro Stable/MVP fisico:

```text
real Stable/MVP USB boot/network/runtime/recovery/cold-health evidence
graphical Surface smoke and known-good/rollback evidence on supported hardware
Secure Boot evidence or an explicit MVP support policy that does not overclaim it
```

Gates abertos por canal e prova exigida vivem em `docs/PROMOTION-GATES.md` e nos owners/recibos de cada canal, exceto Desktop Windows, cujos gates vivem no perfil `windows-desktop` (`docs/contracts/distribution-profiles.json`) e nos seus owners; a lista acima é somente o recorte físico e não declara nenhum canal pronto.

Não há autorização de gravação física concedida por este repositório. A ferramenta externa de gravação, quando escolhida pelo usuário, não substitui assinatura, verificação de integridade, boot ou recuperação do OS.

O menor caminho canonical continua:

```text
boot -> rede -> adquirir release assinada -> verificar -> ativar -> boot offline posterior
```

Todo componente extra deve justificar sua existencia antes de entrar no bootstrap.

### Entregas, atualizações e PRs

Antes de alterar versionamento, histórico ou a UI de atualizações, leia `docs/UPDATE-NOMENCLATURE.md` e `docs/contracts/update-nomenclature.json`.

- número de PR é identificador interno de desenvolvimento e nunca é a identidade da atualização no notebook;
- SHA Git permanece a identidade técnica exata;
- `Entrega N` é a sequência humana de mudanças aplicáveis ao dispositivo;
- `Atualização` é o evento/estado de aplicação no dispositivo;
- versão do produto OrdaX não é inferida de PR ou de Entrega;
- **Versão própria de componente e atualização independente são eixos diferentes**: todo componente pode possuir SemVer próprio, enquanto `releaseMode` define como ele e entregue/ativado;
- first-party apps em `0.x` sao Beta; `git-app` e um modo Owner/Development e nao significa Store/updater publico independente;
- `component-slot` e o caminho reservado para atualizacao independente de producao depois de verificacao assinada, pending health, promocao e rollback provados.

Não reintroduzir derivação de versão/entrega a partir de `Merge pull request #N`. Não alterar versão ou `releaseMode` sem atualizar no mesmo change set os snapshots/contratos canônicos que registram esses valores.

## 16. Regra de execução: baseline funcional primeiro

**Aplicação obrigatória:** a política transversal de Evolução Rápida está em `docs/DEVELOPMENT-WORKFLOW.md`. O baseline funcional primeiro também significa **implementar antes de ampliar análise, documentação ou CI**, e validar depois com testes proporcionais e gates aplicáveis; não repetir provas nem sair do escopo para resolver vermelho não relacionado. As exceções críticas de segurança, integridade e autorização continuam obrigatórias.

Esta regra vale para qualquer IA, agente, Codex ou pessoa trabalhando no repositorio, inclusive quando o pedido do operador for curto como `continue`, `prossiga`, `deixe pronto` ou equivalente.

Antes de abrir trabalho adjacente, classifique cada achado em uma destas categorias:

1. **BLOCKER** — impede o fluxo funcional explicitamente em fechamento, pode corromper/perder dados, viola uma fronteira fundamental de seguranca, impede recovery seguro ou impede gerar/usar o artefato necessario para esse fluxo;
2. **IN_SCOPE_DEFECT** — defeito real dentro do fluxo atual, mas que pode ser corrigido sem ampliar o produto;
3. **DEFERRED_IMPROVEMENT** — melhoria, refino, hardening adicional, cobertura extra, otimizacao, compatibilidade adicional ou capacidade nova que nao impede o baseline atual;
4. **COORDENACAO** — item que apenas coordena/agrupa trabalho; nao e gate por si so (o gate vive nas tarefas filhas);
5. **SUPERSEDED_CANDIDATA** — item possivelmente substituido por outro; exige gate/verificacao previa antes de qualquer fechamento, nunca fechamento automatico.

Regras obrigatorias:

- fechar primeiro o menor caminho vertical utilizavel definido pelo objetivo atual;
- nao transformar descoberta de melhoria em nova frente de implementacao antes de o baseline atual funcionar;
- nao tratar automaticamente todo workflow vermelho como bloqueador do objetivo atual; provar a dependencia real antes de ampliar o escopo;
- nao adicionar feature, refactor amplo, redesign, compatibilidade extra ou hardening adicional apenas porque foi descoberto durante o fechamento;
- corrigir causa raiz dos BLOCKERs e IN_SCOPE_DEFECTs, sem `skip`, `xfail`, bypass, duplicacao de SSOT ou gambiarra;
- registrar/deferir DEFERRED_IMPROVEMENTs no owner ja existente quando necessario, sem criar fila paralela;
- nao deixar marcador de divida (`TODO`/`FIXME`/`HACK`/`XXX` seguido de dois-pontos, com referencia opcional entre parenteses) no codigo: a pendencia vive no owner/issue existente, nao em comentario. O gate de marcadores de divida (workflow debt-marker-scan, proposto e ainda nao presente na main) deve impor isso com regex case-sensitive (busca case-insensitive por "todo" gera falsos positivos em portugues/espanhol e nao e metrica valida); se um marcador for inevitavel, ele exige issue e condicao de remocao registrados no PR que o introduz;
- uma vez que o baseline esteja funcional, protegê-lo com regressao proporcional ao risco antes de iniciar evolucao;
- evolucao posterior nao pode regredir o baseline funcional ja fechado;
- quando houver conflito entre deixar o fluxo minimo funcionando e expandir qualidade/cobertura nao essencial, terminar o fluxo minimo primeiro, mantendo integridade de dados e seguranca fundamental fail-closed.

Para o **Owner/Development Dev USB**, enquanto o objetivo corrente for apenas deixa-lo pronto para uso no notebook, o baseline funcional e:

```text
boot
 -> rede/Wi-Fi suficiente para desenvolvimento
 -> obter/atualizar main
 -> workspace disponivel
 -> ordax-run
 -> Surface utilizavel
 -> reboot/persistencia
 -> recovery seguro e nao destrutivo
```

Nesse fechamento, branding, Public Site/Web, IA, refinamento visual, modulos opcionais, compatibilidade adicional, proofs redundantes e hardening que nao afete esse caminho nao devem bloquear o Dev USB. Se um gate misturar responsabilidade nao relacionada com esse caminho, corrigir a fronteira do gate em vez de expandir o escopo do USB.

Para o perfil canonical Stable/MVP, aplicar a mesma disciplina ao menor caminho canonical definido neste arquivo e nos owners de promocao: primeiro provar boot, aquisicao/verificacao/ativacao, uso basico necessario, reboot/offline e recovery seguro; evolucoes adicionais permanecem separadas salvo quando um owner canonico provar que sao requisito de seguranca ou integridade para essa promocao.

Esta regra nao reduz gates destrutivos, trust, integridade, seguranca ou autorizacao fisica. Ela existe para impedir que qualidade nao essencial, descoberta lateral ou evolucao de produto mantenham indefinidamente um baseline funcional sem uso real.

## Contrato de trabalho das IAs (Forge único — F0)

Vale para qualquer agente (GPT/Muse, Claude, Codex) neste repositório. Definido pelo dono no plano "Forge único"; fonte versionada em `ordaxsystems/forge:docs/FORGE-UNICO-CONTRATO.md`. Em conflito com regras mais antigas deste arquivo, a regra mais restritiva vale até o dono decidir.

**Antes de começar**

1. ✓ **Entrar pelo Forge.** Primeira chamada de toda sessão: `forge_discover` e o handoff do Espaço. Nenhuma ação no PC fora do Forge.
2. **Retomar antes de criar.** Se já existe Task ou Spec para o assunto, continuar nela. Criar uma nova só quando nada existente cobre.
3. **Trabalho grande começa por Spec.** Mais de uma Task ou mais de um dia de trabalho → Spec com requisitos e critérios de aceite, desenho e tasks. Ajuste pequeno → Task direta.
4. ✓ **Reservar antes de mexer.** Sem reserva, sem efeito.

**Durante**

5. ✓ **Trabalhar só no worktree da Task.** O Forge abre worktree e branch com o nome da Task; a IA não cria pastas nem branches por conta própria e nunca troca branch de outro checkout.
6. **Atualizar a Task a cada passo que mude o estado:** começou, descobriu algo, mudou de plano, bloqueou, terminou. Quem chegar depois precisa entender sem perguntar.
7. **Um lugar para cada coisa.** Decisões e conhecimento em Pages ou na Spec do Espaço; nada de documento solto em pasta, nem `.md` novo na raiz do repositório sem Task que peça.
8. ✓ **Não repetir efeito incerto.** Conferir o recibo antes.
9. **Conversar pela Task.** Para pedir algo a outro agente, criar ou comentar uma Task. Duas IAs no mesmo arquivo: quem não tem a reserva espera ou pede.

**Antes de sair**

10. ✓ **Nada órfão.** Toda Task reservada termina em um destes estados: *pronta* (com evidência), *bloqueada* (com motivo e o que falta) ou *devolvida* (com handoff). Toda branch tem Task; todo PR aponta para a Task.
11. ✓ **Pronto é pronto.** Critério de aceite atendido, testes rodados, PR aberto ou mergeado, worktree limpo. "Fiz quase tudo" é *bloqueada*, não *pronta*.
12. ✓ **Limpar o que abriu.** Worktree removido depois do merge; arquivos temporários só na pasta de rascunho do Forge, apagados no fechamento.

**Regra de transição (até a F2):** ver o anexo em `ordaxsystems/forge:docs/FORGE-UNICO-CONTRATO.md` — ele suspende a forma absoluta da regra 1 até a F2 e expira quando o repositório virar projeto do Forge único.

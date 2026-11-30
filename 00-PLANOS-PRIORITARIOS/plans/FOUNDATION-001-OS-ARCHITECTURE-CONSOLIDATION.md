# FOUNDATION-001 — Auditoria e consolidação da fundação do OrdaX OS

> **Corte vigente de ownership (2026-11-21):** as afirmações de 01–17/11 abaixo sobre `ordax-desktop`, `ordax-surface` ou `ordax-site` como owners Git separados foram **substituídas**. Seu código atual pertence respectivamente a `ordax-os/desktop/`, `ordax-os/system/surface/` e `ordax-os/site/`, no mesmo commit. Este plano preserva contexto datado, não autoriza novo checkout, pin, release publisher ou owner externo. A fonte executável é `docs/contracts/repository-ownership.json`; para Desktop consultar `desktop/docs/CUTOVER-2026-11-21.md`. Runtime/Platform e demais owners ainda separados permanecem intocados.

- **Tipo:** PLAN / MVP FOUNDATION / CROSS-AGENT HANDOFF
- **Status documental:** REFERENCE — roteiro/handoff de auditoria e consolidação, alinhado ao `REGISTRY.md`; não é fila paralela de implementação.
- **Elegibilidade de execução:** EXECUTION-ELIGIBLE **somente** para defeitos reais, limpeza e integração exigidos por owners/gates atuais. Nenhum owner é adiado apenas por pertencer a USB, Desktop, Surface, Apps ou Creator; publicação e escrita física continuam sujeitas a autorização própria.
- **Prioridade:** integridade/SSOT e defeitos que bloqueiam jornadas reais; eficiência de integração/CI depois, sempre por impacto causal.
- **Criado:** 2026-10-23; **sequenciamento Windows-first de 2026-11-01 superseded em 2026-11-13** pelo paralelismo por owner.
- **Owner de execução:** `ordaxsystems/ordax-os` (consolidação transversal; NÃO se torna dono dos demais repositórios).
- **Owners e autoridades reais:** `AGENTS.md`, `docs/README.md`, `MVP.md`, `docs/ARCHITECTURE.md`, `docs/PROMOTION-GATES.md`, `docs/DECISIONS.md`, `docs/contracts/repository-ownership.json`, contratos de boot/storage/atualização e respectivos arquivos-fonte. `docs/CURRENT-STATE.md` é índice de navegação, não autoridade factual.
- **Planejamento:** `00-PLANOS-PRIORITARIOS/ROADMAP.md` e `REGISTRY.md`; `NATIVE-001` continua proprietário do plano de instalação whole-disk, sem duplicação.
- **Base da fotografia inicial (não pin permanente):** OS `eff13564d93ca729cd39b259bc2e41246e4f7928`; Apps `cba14ff9eb742cc462c2dca66d0edc78d792f5fc` após PR #330; Runtime `9154cb977bbad9f007e7734ebfbeeb4997e7db57`; Platform `3ae5d914df03f8f6a677ddd18cf3337cd0bcb89a`. Revalidar antes de executar.

> **Referência independente de conversa:** este arquivo preserva checklists de auditoria/consolidação que podem ser reutilizados **somente quando um defeito ou gate contemporâneo do owner exigir o recorte correspondente**. Não é roteiro persistente de execução, fila transversal nem novo SSOT de arquitetura, versões, bugs, grants, estado físico ou releases. Nunca presumir que o snapshot abaixo permanece atual. Nenhuma tarefa pode ser marcada concluída por edição, teste isolado ou PR aberta; exigir evidência no owner correto.


## Guardrails de referência adotados em 2026-11-13 — aplicar apenas ao recorte atualmente elegível

**Precedência:** `ROADMAP.md`, `REGISTRY.md`, `MVP.md`, source executável, contratos e recibos dos owners atuais vencem fotografias históricas abaixo. `docs/CURRENT-STATE.md` serve apenas para localizar esses owners/fontes e não estabelece status ou prova. Estes guardrails atualizam a referência de consolidação, **não** criam outro SSOT, backlog ou autorização de release. As subseções `P0-A`…`P2`, fases e checklists abaixo **não são gates ativos por si só**: use apenas o item que corresponda a uma lacuna comprovada do owner atual.

**Condição de desenvolvimento:** ainda não há uma base pública de usuários a sustentar retrocompatibilidade artificial de APIs internas. Portanto, **preferir corte limpo**: alterar consumidores, contratos e testes e **remover o caminho antigo na mesma migração validada**, sem aliases, wrappers duplicados, flags eternas, cópias de código, mocks permanentes ou fallback silencioso. Isso **não** dispensa preservar dados de desenvolvimento existentes, proveniência Git, releases assinadas já consumidas, trust, consentimento, known-good, rollback e recovery. Não reescrever a `main` nem modificar um protocolo assinado antigo sem migração explícita; segurança não é legado descartável.

### Regras inegociáveis para o agente que remove pendências

- [ ] **Prova antes de exclusão:** para cada arquivo/caminho candidato, registrar owner, propósito, imports/callers, CLI, instalador, CI, testes, contratos, source locks, release, recovery, docs e consumo cross-repo; classificar `KEEP / MOVE / REPLACE-AND-DELETE / DELETE / GENERATED / HISTORICAL / DEFER`. Ausência em busca textual isolada não é prova suficiente.
- [ ] **Sem coexistência permanente:** uma implementação por responsabilidade. Uma ponte temporária só pode existir durante um cutover delimitado, com owner, teste, condição objetiva e PR de remoção vinculada; não encerrar a migração deixando o shim como solução final. Não deixar diretórios `old`, `legacy`, `v2-final` ou cópias paralelas ativas.
- [ ] **Sem compatibilidade fictícia:** quebrar APIs internas ainda não publicadas é aceitável quando todos os consumidores são migrados atomicamente e os testes passam; manter contratos publicados/assinados ou estados persistidos **apenas** enquanto houver consumidor real e política canônica. Nunca falsificar PASS, remover testes para fazê-los passar, reduzir gates, desligar assinatura, usar `try/catch` para esconder erro ou trocar integração real por mock.
- [ ] **Sem novo produto por organização:** não criar outro OS, Runtime, Identity, Memory, Store, updater, Creator, motor de IA, release publisher, serviço MCP ou base de dados. Não confundir código-fonte duplicado com assets gerados/staged verificados, adapters legítimos, contracts publicados ou artefatos de distribuição.
- [ ] **Remoção completa por change set:** eliminar código, imports, rotas, exports, scripts, dependências, workflows, fixtures obsoletas, documentação ativa e referências ao caminho antigo; incluir feature flags de migração encerrada, ramos mortos, código comentado como reserva e TODOs que apenas prometem restaurar legado. Manter somente evidência histórica em `docs/evidence/`/Git e links necessários à proveniência. Adicionar teste negativo que falhe se o legado voltar.
- [ ] **PRs pequenas e coordenadas:** uma fronteira por owner, sem PRs concorrentes nos mesmos arquivos; comparar SHA da `main` antes de editar, preservar histórico com merge commit, medir regressões e atualizar contratos, CI e recibos no owner correspondente quando fatos mudarem; atualizar `docs/CURRENT-STATE.md` somente se os pontos de entrada/links de navegação mudarem.
- [ ] **Segurança e dados continuam fail-closed:** nunca apagar dados de usuário/Owner/Dev ou known-good automaticamente, nem abrir acesso a filesystem/terminal/GUI por conveniência; nada de credenciais em source, ações destrutivas, publicação Stable ou escrita física sem autorização própria. O rollback de uma refatoração deve restaurar commit/artefato íntegro e validado, **não** manter a implementação antiga escondida no binário novo.

## Revisão da composição multirepo — 17/11/2026 (recorte de integração de produto)

**Decisão mantida:** aplicar a ADR-031, não migrar para monorepo e não introduzir um coordenador, registry, updater, manifesto global ou fonte duplicada. Este checkpoint complementa **este FOUNDATION-001 de referência**, não cria fila de execução global nem altera o mapa de owners, o roadmap, os gates de release ou os locks. Diagnóstico realizado nas `main` e em PRs/contratos relevantes dos nove repositórios; **não equivale a varredura exaustiva de todos os arquivos, todas as CI ou provas físicas**.

### Matriz de responsabilidade e adoção (consultar contratos para revisões exatas)

| Fonte/owner | Entrega ou autoridade | Consumo/limite |
| --- | --- | --- |
| `ordax-os` | Kernel, boot, serviços Native, Supervisor, contratos, composição e release | Seleciona revisões externas por locks e artefatos verificados; não copia o source pertencente a outros owners |
| `ordax-surface` | Apresentação visual compartilhada | OS adota pelo único `docs/contracts/surface-source.json`; Desktop/Creator não criam outro pin |
| `ordax-apps` | Apps, Studio/Forge, pacotes e catálogo | OS/Store consomem pacotes pelo lifecycle existente; UI Surface apenas projeta por ports |
| `ordax-intelligence` | Source portátil candidato de inferência/router | OS seleciona por `docs/contracts/intelligence-source.json`; ainda `integration-candidate`, sem autorização de ativação/cutover |
| `ordax-runtime` | Runtime local, controle computacional, adapters e enforcement | Platform autoriza/roteia a parte remota; Native/Windows usam as capacidades existentes, sem segundo executor |
| `ordax-platform` | OAuth, Device/Owner, grants, roteamento MCP e recibos remotos | Não controla o host local nem substitui Runtime/OS |
| `ordax-desktop` | Host Electron/NSIS Windows e atualização do shell | Consome a composição OS exata, não a HEAD móvel de Surface/Apps/Intelligence |
| `ordax-creator` | Creator Core/GUI e verificação/gravação de mídia | Consome mídia OS já verificada; não produz kernel/Base nem constitui autorização de escrita física |
| `ordax-site` | Apresentação pública, Conta visual e downloads autorizados | Não compõe Native; `contracts/canonical-gateway-source.json` é exceção transitória Dev, não produção |

**Nuance contratual:** `docs/contracts/repository-ownership.json` enumera oito autoridades operacionais; Intelligence é a nona fonte, deliberadamente candidata, definida no seu lock. Não alterar o teste `tests/test_repository_ownership_contract.py` para fazê-la parecer ativa.

### Lacunas verificadas e atribuição sem duplicação

1. **Handoff desatualizado (Runtime):** `ordax-runtime/AGENTS.md` ainda chamava a PR `ordax-os#2400` de aberta/com conflito. A PR foi integrada em 04/11/2026. Corrigir somente o handoff no owner Runtime; não reabrir ponte nem repetir matrícula/grants concluídos.
2. **Entrega de artefato Surface para OS/Creator:** `ordax-os#2570` permanece aberta e trata fallback de artefato confiável quando cache/R2 não estiverem disponíveis. Preservar essa PR e seus gates; **não** criar espelho da Surface, fallback não verificável ou workflow concorrente.
3. **Rede Native em paralelo:** `ordax-os#2592` permanece aberta para impedir DHCP Wi-Fi antes da autenticação WPA. O owner de rede resolve ali, não na coordenação de repositórios.
4. **Gateway do Site:** a materialização de source no host Dev está explicitamente presa ao lock temporário do Site e `production_authorized=false`. Só retirar após gateway same-origin implantado ou artefato versionado do owner, com consumidor migrado e prova de contrato. Não transformar exceção em padrão.
5. **Intelligence e aceite físico:** `intelligence-source.json` declara `activation_authorized=false` e `cutover_complete=false`. CI de source/lock não valida modelo Native ativado. Desktop instalado, USB/boot, Store e Runtime autenticado exigem seus recibos reais no canal aplicável; nenhuma fonte atual é prova automática de instalação.

### Plano de execução por evento real (sem fila nem builds por hábito)

**A — Higiene imediata, baixo risco.** Atualizar handoff factual obsoleto no Runtime. Reutilizar ADR-031, `docs/DEVELOPMENT-WORKFLOW.md`, `docs/EXTERNAL-SOURCE-INTEGRATION.md`, `docs/contracts/build-autonomy.json` e o contrato de ownership; não criar um novo plano independente nem reabrir estágios históricos. Validar apenas diffs de documentação.

**B — Quando um producer mudar source consumido.** Executar a validação do owner para o commit exato; para Surface/Intelligence, manter `.github/workflows/external-source-lock-integration.yml` (agenda de seis horas e disparo manual), `tools/source-integration/advance.py`, materializadores e **uma única PR por lock**. CI ausente/fracassada, mudança de ancestry ou hashes invalidam a adoção (fail-closed). PR de atualização de lock não ativa produto nem faz merge automático. Para Apps, Runtime e Platform respeitar seus próprios canais/pacotes/contratos, sem inventar pin global.

**C — Quando o OS realmente adotar nova composição.** Alterar somente o lock/manifesto direto no owner correto, validar compatibilidade e a CI consumidora já existente, com artefato imutável, hash e provenance. Se contrato quebrar, migrar consumidores explícitos e retirar o caminho substituído na mesma entrega comprovada. Não sincronizar HEADs por rotina; não disparar kernel, QEMU, Buildroot, Creator ou instalador Desktop por mudança apenas visual/cliente.

**D — Quando for exigida entrega a usuário/dispositivo.** Diferenciar `implementado`, `integrado na main`, `entregável com artefato verificável` e `produto aceito no destino`. Desktop: verificar revisão efetivamente instalada, health, Store/app e rollback. USB/Native: exigir mídia autorizada, boot/health/recovery e consentimento físico. MCP: distinguir presença, readiness local e grants/recibos remotos. Não promover Stable nem afirmar E2E por teste sintético, PR integrada ou CI verde.

**E - Encerramento proporcional.** Fechar o menor fluxo funcional no owner e deixar evidência/recibo no owner do artefato/canal (e em `docs/evidence/` quando aplicável). Não copiar status ou provas para `docs/CURRENT-STATE.md`; atualize esse índice somente se um link ou ponto de entrada mudar. Evite segundo dashboard, versões copiadas para READMEs ou PRs de sincronização. Se a pendência estiver em PR existente, continuá-la, sem duplicar trabalho de outro agente.

**Aceite deste recorte:** ownership sem ambiguidade; fonte/lock/artefato e consumidor direto identificáveis; handoffs não orientam a repetir trabalho concluído; mudança compatível de um owner não produz cascata de PRs ou rebuilds; mudanças incompatíveis falham fechadas até adoção; instalação e ativação só são declaradas com prova específica. **Estado inicial verificado em 17/11:** política e automação de source já presentes; correções de artefato Surface/rede em PRs separadas; Intelligence ainda candidata; instalação física da composição atual não atestada nesta revisão.

### P0-A — inventário real e fronteiras dos nove repositórios (primeiro gate)

- [ ] Revalidar SHA/branch, PRs abertas, jobs obrigatórios, source locks, manifests e entrypoints em **todos os nove** repositórios: `ordax-os`, `ordax-desktop`, `ordax-surface`, `ordax-apps`, `ordax-runtime`, `ordax-platform`, `ordax-intelligence`, `ordax-creator` e `ordax-site`.
- [ ] Construir matriz `owner → responsabilidade → consumidores → contrato → artefato → release → testes → status`. Gerar grafo de dependências/imports, detectar ciclos, consumo de `main` flutuante, caminhos relativos entre checkouts, clones/copias versionadas e código morto comprovado. Inventariar também feature flags, endpoints não chamados e workflows abandonados; preferir automação de inventário existente ou relatório simples, sem criar framework de auditoria permanente.
- [ ] Reconciliar `docs/contracts/repository-ownership.json` com `repository-migration-status.json`, `module-boundaries.json` e docs dos repos. Quando houver `CODEOWNERS`, verificar alinhamento como mecanismo de revisão (não como segunda autoridade). **Fronteira já comprovada:** há oito autoridades operacionais, incluindo o owner independente `ordax-desktop`; `ordax-intelligence` é a nona fonte/repositório candidato registrado em `docs/contracts/intelligence-source.json`. Sua ausência do mapa de owners ativos é intencional até o gate P0-B; o OS mantém autorização, Memory, Supervisor e composição Native.
- [ ] Auditar SSOT visual `ordax-surface` versus `ordax-os/system/surface` (host, não UI); `ordax-apps` versus `system/apps` (apps removíveis versus Store/Settings/Account/System estruturais); `ordax-creator` versus `tools/creator` (app/core versus provas, payload e assinatura do OS); `ordax-site` versus gateways OS. Não apagar adapters legítimos por nomes parecidos.
- [ ] Registrar cada defeito **com caminho, evidência, owner, consumidor, teste que falha, correção mínima, remoção esperada e PR existente**; não marcar hipóteses como bugs nem criar documento paralelo ao owner.

**Aceite P0-A:** inventário verificável sem ownership ambíguo, fila deduplicada por owner e zero tarefa de exclusão sem prova.

**Revalidação parcial de P0-A (2026-11-01, sem promoção):** os oito
repositórios foram consultados por suas branches `main` no GitHub.
O contrato atual descreve oito autoridades operacionais, incluindo o owner separado `ordax-desktop`; o nono
(`ordax-intelligence`) é proprietário somente da fonte candidata,
identificada pelo lock `docs/contracts/intelligence-source.json`.
A fronteira foi documentada no owner `docs/REPOSITORY-OWNERSHIP.md`
e recebeu regressão em `tests/test_repository_ownership_contract.py`.
Nove repos existentes **não significam** nove runtime owners ativos:
não alterar `cutover_complete`, nem remover motor OS antes do gate P0-B.
Inventário de consumidores, ciclos, flags e artefatos, além das provas
Windows, continua aberto. Nenhuma etapa P0-A é marcada completa
somente por esta correção documental/contratual.

**Snapshot operacional adicional (2026-11-01):** consulta de branches main
retornou OS `6e181598`, Surface `ae74b02a`, Apps `2a068bab`, Runtime
`9e9bec72`, Platform `10c9e9bf`, Intelligence `025cb017`, Creator
`600eb152` e Site `0db2cf72`. A busca de PRs abertas retornou 14 no OS
(`#2396, #2383, #2343, #2296, #2243, #2142, #2135, #2035, #2009, #1980,
#1841, #1791, #1780, #1778`) e uma em Apps (`#402`); as outras seis
consultas não retornaram PRs. Isto é apenas snapshot da busca autenticada:
não prova branch protection, checks obrigatórios, ausência de branches sem PR
ou completude da matriz cross-repo. Revalidar antes de qualquer integração.


### P0-B — cutover de Intelligence sem código antigo

- [x] Confirmar o `docs/contracts/intelligence-source.json` vigente, o grafo portátil completo fixado (nove blobs na revisão atual), o `integration-candidate` e `cutover_complete=false`; verificado contra a `main` do Intelligence sem assumir que a migração terminou. Evidência: lock, materializador, avanço automático e Owner slot derivados da árvore/lock canônicos; testes de expansão/redução, composição real com os nove blobs e pin `9ea04bc09618e1f0e5e1eb9b68c5330e8868a400`, cuja [Intelligence CI #41301047081](https://github.com/ordaxsystems/ordax-intelligence/actions/runs/41301047081) passou.
- [ ] Separar motor portátil (`intelligence/runtime`, `model-router`, `local-ai/runtime`, streaming, compatibilidade e builder técnico) dos owners OS de `native-service`, `authorized-memory`, `client-actions`, `tool-grants`, Supervisor, modelos/locks, permissões, assinatura e distribuição.
- [ ] Substituir consumidores da implementação OS por portas `ordax.intelligence/1`, `ordax.model-router/1` e `ordax.local-ai/1` e por artefatos/source fixados, sem import privado cross-repo; validar composição e inferência reais nos ambientes afetados. Windows, Linux/Buildroot/QEMU entram somente quando houver causalidade do candidato/canal correspondente.
- [ ] Cobrir buffered/SSE, timeout, cancelamento, ausência de modelo, rejeição de `tool_calls`/ações não autorizadas, permissões, restart, modelo incompatível, falha do motor e recuperação; registrar limites de CPU/RAM quando testados de fato.
- [ ] **Após gate real de cutover**, apagar as implementações OS substituídas, builder duplicado e referências antigas; bloquear sua reintrodução no CI. Não deixar implementação velha como fallback “temporário” indefinido; não marcar `cutover_complete=true` antes das provas.
- [ ] Atualizar ownership, source lock, docs e receipts **na mesma PR/coordenação**; não copiar contratos OS para Intelligence nem criar segunda autoridade de Memory/Identity.

**Aceite P0-B:** um motor canônico, nenhum import do legado, contratos/testes dos consumidores afetados verdes, execução real no canal em adoção quando exigida, falha fechada, rollback verificável e status canônico fiel.

**Validação parcial do consumidor Windows (2026-11-01):** naquele checkpoint, a CI de integração resolvia o SHA do lock OS, materializava a fonte candidata e executava testes de contratos no runner `windows-2022`. Essa prova usava backend fixture; não era inferência real, Desktop instalado, ativação nem rollback. O primeiro runner Windows revelou a diferença de modos POSIX do filesystem; o materializador passou a validar o modo canônico do Git e as representações nativas Windows sem relaxar hashes, regularidade ou rejeição de links. **Naquele checkpoint, P0-B permanecia aberto.** Estado atual de cutover e implementações substituídas deve vir do lock, source e owner vigentes, não deste parágrafo.

### P0-C — identidade, Platform e Runtime: uma autoridade por operação

- [ ] Mapear emissão, renovação, validação, revogação e persistência de sessões; OAuth remoto, grants e filas em `ordax-platform`; gateway, sessão e aplicação de política local no `ordax-os`. A revisão de código/contratos identificou como limites a conferir `services/product-oauth`, `services/public-identity`, `services/product-gateway` e o entrypoint remoto atual em `ordax-platform` **antes** de qualquer corte de código.
- [x] Auditar duplicação de Product MCP remoto: o contrato de ownership atribui o remoto a `ordax-platform` e proíbe `product-mcp-remote` no OS; `ordax-platform` identifica `control-plane/cloudflare/src/product_mcp_entry.ts` como entrypoint. No OS, `services/product-mcp/` continha apenas um README de proposta antiga, sem código, teste, workflow ou consumidor ativo; a busca por referências ao caminho encontrou somente este handoff. O README foi removido nesta change set. Nenhuma implementação funcional foi movida ou apagada.
- [ ] Verificar `ordax-runtime` como owner único de host/device agent, computer-control e MCP local Windows; Desktop integra por API/IPC tipada e grants existentes, sem segundo dispatcher, executor, terminal genérico ou agente auxiliar disfarçado.
- [ ] Testar sessão expirada, revogada, offline, reconnect, troca de Space, isolamento de device, privilégio mínimo e negativa de ações não autorizadas; preservar a distinção entre Conta, Space, Device e Profile Pack.

**Auditoria parcial P0-C (2026-11-01, source e contratos):** naquele checkpoint, `services/public-identity` no OS era o gateway de Conta, sessão e sync com adapter Supabase; `services/product-oauth` mais `services/product-gateway` eram fronteiras de autorização/resource para first-party products, enquanto Platform mantinha grants remotos/queue/audit. Os limites observados eram compatíveis com `repository-ownership.json`. **Naquele checkpoint, P0-C permanecia aberto** por falta de prova integrada de sessão/revogação. Revalidar o owner e os contratos atuais antes de inferir qualquer pendência hoje.
- [ ] Remover rotas, bridges, flags e serviços de transição obsoletos **no mesmo corte validado** e atualizar os contratos/consumidores em cada repo owner.

**Aceite P0-C:** uma autoridade remota, enforcement local claro, zero rota paralela de concessão e regressões de autenticação/permissão verificadas.

### P0-D — composição de versões/release: usar owners existentes, não inventar outro manifest

- [ ] Inventariar `docs/contracts/release-protocol.json`, `release-channel.json`, `component-update-compatibility.json`, `surface-source.json`, `intelligence-source.json`, contratos de Apps/Runtime, `tools/release-manifest` e recibos de build Desktop; **já existe protocolo de release**, logo não criar `ordax-release-manifest` separado automaticamente.
- [ ] Determinar se o registro canônico de **composição do produto** já fixa SHA/tag/versão, hash, API major, provenance e artefatos efetivos de OS, Surface, Apps, Runtime, Intelligence e Desktop, além do contrato Platform API. Se faltar informação, **estender o owner correto** ou propor ADR de um lock de integração pequeno, sem duplicar o manifest assinado ou mudar semântica `release-manifest/1`. **Não usar SHAs, versões, nomes de artefatos ou APIs ilustrativos dos relatórios de pesquisa como valores reais**; qualquer entrada deve ser obtida do source/artefato verificável.
- [ ] Impedir que build/release use HEAD/`main` flutuante de outro repo, checkout vizinho, asset “latest” não verificado ou download sem hash. Resolver um conjunto exato, reproduzir em CI e comparar recibo do instalador com o conjunto consumido.
- [ ] Versionar portas e mudanças incompatíveis, testar produtor/consumidor antes do merge; distinguir versão do produto, versão do componente, versão do contrato e commit Git. Release Windows, Web e USB têm artefatos próprios, sem bifurcar política do produto.
- [ ] Para atualização: `download → verify → stage → health → promote / rollback`, known-good, interrupções e recuperação. Assinatura/trust de Stable continuam gates separados de DEV e não podem ser contornados.

**Aceite P0-D:** uma composição reconstituível por SHAs/hashes, contrato compatível, recibos verificáveis e nenhum segundo publisher/SSOT.

### P0-E — Desktop Windows instalado: produto real no owner separado

- [ ] Auditar `ordaxsystems/ordax-desktop`, Electron/NSIS, composição OrdaX/OS consumida, Runtime distribuído, instalador, atualização e evidências reais; **não** inferir que CI verde significa produto instalado pronto. O antigo `tools/windows-desktop` é histórico e não deve ser restaurado como segundo host.
- [ ] Executar E2E em Windows físico instalado: instalação limpa → primeira abertura → login/Conta → criar/selecionar Space → Store/Apps → Files → Aura/Intelligence → Runtime/MCP permitido → fechar/reabrir/reiniciar → offline/reconnect → update e rollback; registrar SHA OS/Surface/Runtime/Intelligence, hashes, versão, logs e falhas.
- [ ] Segurança Electron: `contextIsolation`, sandbox, `nodeIntegration` desativado no renderer não confiável, preload com allowlist, IPC tipada, validação de origem/parâmetros, CSP/navegação, acesso a arquivos mediado e testes de tentativa de escalada. Não expor token, shell ou APIs Windows genéricas à Surface.
- [ ] Garantir que o Desktop não mantenha segunda UI, segundo catálogo de Apps, segunda sessão, segundo motor IA, segundo updater ou política divergente; diferenciar host Windows de Surface visual e Runtime de dispositivo.
- [ ] Corrigir causas reais e remover caminhos/fallbacks de DEV obsoletos após substituição testada; manter mecanismos de recovery e diagnóstico necessários, sem esconder falhas com retries infinitos.

**Aceite P0-E:** E2E instalado reproduzível com evidência de Windows real, atualização/rollback íntegros e nenhuma implementação concorrente.

### P1-A — CI por impacto, contratos, supply chain e exclusão comprovada

- [ ] Estabelecer grafo de impacto por componente: alteração visual não recompila kernel/Buildroot; alteração de contrato aciona consumidores; jobs essenciais de validação não desaparecem por `paths`. Reutilizar `docs/contracts/build-autonomy.json`, `ci-supply-chain.json` e workflows atuais; um `plan` sempre executável pode controlar o fan-out.
- [ ] Exigir lint/typecheck, testes unitários, contratos cruzados, integração de artefatos fixados, smoke de Desktop instalado quando afetado e testes negativos que detectem imports/paths legados; nunca tornar teste “verde” pulando o caminho relevante.
- [ ] Fixar actions/dependências/ambientes por SHA/digest, gerar hashes e SBOM, attestations/provenance para artefatos de entrega, separar permissões de build, assinatura e publicação, e auditar secrets, licenças e dependências vulneráveis.
- [ ] Eliminar workflows duplicados, scripts não chamados, geradores antigos, dependências e lockfiles sem consumidores, assets rastreados indevidamente e documentação ativa contraditória **com teste de ausência e rollback**. Artefatos gerados intencionalmente e evidências históricas não são source duplicado.
- [ ] Medir p50/p95 de CI, builds por impacto, taxa de PRs cross-repo, regressões de contrato, tempo de recuperação, falhas de instalação/update e taxa de releases reconstruíveis; comparar antes/depois. Metas de encerramento: **zero implementações concorrentes da mesma autoridade, zero imports para caminhos removidos, zero flags de migração concluída, zero dependência de branch/path cross-repo mutável, zero rebuild de kernel causado só por Surface**, e **100% dos artefatos efetivamente promovidos** vinculados ao source SHA, hash e evidência de verificação. Não declarar 100% de E2E físico sem execução real.

**Aceite P1-A:** builds por impacto corretos, provenance verificável, falhas de contrato detectadas antes do merge e resíduos antigos não reaparecem.

### P1-B — repositórios já separados: preservar owners, medir coordenação

A decisão de extração já ocorreu para Desktop, Surface, Apps, Runtime, Platform, Intelligence, Creator e Site. **Não reabrir a pergunta “criar ou não criar” esses repos** a partir deste plano. O trabalho atual é assegurar que a separação reduza coordenação:

- consumidores pinam apenas dependências diretas e usam contratos/artefatos imutáveis;
- nenhuma extração cria source duplicado, publisher paralelo ou cópia de Surface;
- `ordax-desktop` mantém host/packaging Windows; `ordax-os` mantém composição/serviços; `ordax-surface` mantém UI; `ordax-creator` mantém o app/Core de mídia;
- novo repositório adicional só nasce com owner/ciclo/release realmente independente e ADR atual, nunca por estética;
- medir cascata de PRs, rebuilds sem causalidade e pins transitivos; corrigir o mecanismo de composição, não recombinar repos apenas para esconder integração ruim.
### P2 — Kernel, Base, USB/Creator e Native físico: preservar arquitetura e executar por causalidade

- [ ] Manter Kernel Linux, boot, initramfs, Buildroot/Base, Supervisor, recovery e updater estrutural sob owners `ordax-os`, com upstream pinado, patches/configuração versionados, builds por artefato e sem fork/repo novo por estética.
- [ ] Reconciliar `ordax-creator` (aplicação/Core) com `ordax-os/tools/creator` (provas/payload/assinatura) somente quando o contrato/artefato direto exigir; eliminar duplicação comprovada sem apagar produtores legítimos.
- [ ] Não iniciar builds caros de kernel/Buildroot, USB/QEMU, publicação de mídia ou testes físicos **apenas para satisfazer este plano**. Quando um owner/gate ativo realmente exigir essas provas, executá-las sem esperar outro canal independente.
- [ ] Em eventual corte de Base, provar ABI, PID1, recovery, health, update e boot real no perfil-alvo antes de apagar a implementação anterior; depois remover todo legado de execução sem compatibilidade eterna.

### Ordem de entrega, critérios de encerramento e handoff

1. **Gate 0 — baseline:** inventário e métricas, PRs existentes, source locks e defeitos comprovados; nenhuma mudança cega.
2. **Gate 1 — ownership:** oito repos reconciliados, imports proibidos bloqueados, contratos e documentação canônica alinhados.
3. **Gate 2 — cutovers:** Intelligence e identidade/Platform sem duas implementações; cada PR termina com exclusão do legado e teste negativo.
4. **Gate 3 — integração:** composição exata de artefatos/contratos e Desktop Windows instalado E2E, incluindo update/recovery.
5. **Gate 4 — qualidade:** CI por impacto, supply chain, métricas e revisão de resíduos; reavaliar o canal afetado com evidência.
6. **Gate 5 — físico quando aplicável:** USB/Creator/Buildroot/Native podem avançar em paralelo quando o owner/gate atual exigir; escrita física continua com autorização própria.

**Definição de DONE por pendência:** owner correto; mudança na `main` após merge; implementação substituta exercitada por consumidor real; **implementação obsoleta e seus imports/scripts/tests/docs ativos removidos**; nenhum alias/fallback permanente; testes positivos, negativos e cross-repo verdes; release/rollback/segurança preservados; recibo com SHA/CI/evidência no owner de destino e contrato atualizado quando aplicável. `docs/CURRENT-STATE.md` só muda quando a navegação muda, nunca para copiar status. Caso falte qualquer item, marcar `BLOCKED`/`NOT-PROVEN` com causa objetiva, não `DONE`.

**Fontes de comparação (referência, não autoridade OrdaX):** [AOSP source/manifest](https://source.android.com/docs/setup/download/source-control-tools), [GNOME build-meta](https://gnome.pages.gitlab.gnome.org/gnome-build-meta/docs/index.html), [Buildroot br2-external](https://buildroot.org/downloads/manual/manual.html), [VS Code source organization](https://github.com/microsoft/vscode/wiki/source-code-organization), [Element monorepo](https://github.com/element-hq/element-web/blob/develop/docs/monorepo.md), [Bitwarden clients](https://github.com/bitwarden/clients), [Electron Security](https://www.electronjs.org/docs/latest/tutorial/security), [SLSA](https://slsa.dev/) e [Reddit ExperiencedDevs — mono vs multi](https://www.reddit.com/r/ExperiencedDevs/comments/ywbw0a).


## Problema e resultado esperado

Consolidar a fundação do OrdaX OS sem criar subsistemas paralelos, retrocompatibilidade artificial ou reestruturação simultânea incontrolável. **Não existe mais ordem global Foundation → Windows → USB/Creator/Native.** Quando um owner/gate contemporâneo expuser um defeito de fundação, usar o checklist pertinente, corrigir no owner correto, provar o substituto e remover o antigo no mesmo fechamento. Owners e canais independentes avançam em paralelo conforme ADR-031; este documento não pode colocá-los em espera nem transformar uma auditoria transversal em programa obrigatório.

Pronto significa: layout reproduzível, cold boot previsível, Surface e sessão saudáveis, atualização determinística com known-good/rollback, shutdown limitado, recuperação diagnóstica, source/CI/documentação alinhados; evidência física separada de testes de CI.

## Não objetivos e restrições

- Não implementar funcionalidades secundárias, polimento visual, novos apps, novo atualizador, outro supervisor, outro Creator, novos bancos/catálogos de estado nem novos frameworks por conveniência.
- Não substituir fontes de verdade: `docs/contracts/*`, manifests, código e owners permanecem superiores a este plano.
- Não promover Stable, autorizar release, gravar USB, escrever SSD/NVMe/HDD ou desabilitar integridade/consentimento por este plano.
- Não apagar recovery, rollback/known-good, logs, referências históricas necessárias ou artefatos ativos sem comprovar consumidores e substituição; eliminar legado com prova de ausência de referências.
- Não declarar dependência Alpine removida ou portabilidade de Runtime concluída porque PR/CI passaram; exigir provas reais no perfil-alvo.
- Não mudar `main` por force/squash/rebase que rompa a ancestralidade consumida por USB Owner/Dev. Preferir **merge commit**, conforme `AGENTS.md`.

## Fotografia de evidências — 2026-10-23 (revalidar)

| Evidência | Status na fotografia | Fonte/limite |
| --- | --- | --- |
| Quatro repositórios examinados neste snapshot histórico (não é inventário atual) | Confirmados naquela fotografia | A revisão de 2026-11-01 considerava oito repos antes de o Desktop separado entrar no contrato; o inventário atual é de nove, com Intelligence ainda candidata |
| Estrutura `ordax-os` | Inspeção inicial, NÃO auditoria exaustiva | Árvore Git com ~3.480 entradas; `boot/`, `bootstrap/`, `system/`, `tools/creator/`, `docs/contracts/` |
| Desenvolvimento Git-first | Implementação existente | `bootstrap/dev-base/ordax-pull`, `system/supervisor`, `docs/contracts/distribution-profiles.json`; não comprovado neste snapshot no USB físico |
| Stable/MVP signed | Contrato e componentes existentes, promoção física não provada aqui | `bootstrap/release-acquisition/`, `docs/PROMOTION-GATES.md` |
| USB Dev preparado | Layout **transitório** de 3 partições | `docs/contracts/physical-prepared-media.json`: ESP FAT32, ORDAX ext4, DATA exFAT |
| Portable MVP final | Alvo de 2 partições; escrita física ainda gated | `docs/contracts/portable-usb-v2.json`: ESP FAT32 + DATA exFAT; EROFS e imagem ext4 interna |
| Base independente | Migração incompleta | PR #1860 (draft na fotografia), checar CI, ABI, inicialização e consumidores antes de remover Alpine |
| Desenvolvimento transacional | **Código integrado na main@85ac5fe8** | PR #2161 mesclada por merge commit, 11 workflows da PR aprovados (Creator offline QEMU + Portable QEMU + Foundation + Preflight). `ordax-pull`, helper Native `RENAME_EXCHANGE`, ABI e Supervisor no mesmo SSOT; **Base do notebook ainda NOT-PROVEN** |
| Diagnóstico de boot/power | **Código integrado** | PR #2169 (`8bdea25a`) e #2168 (`cf38cfa2`) mescladas após QEMU/Creator; confirmação física de ext4/UEFI/boot continua separada |
| Superfícies estruturais | PR concorrente | PR #2177; na fotografia `web-client` falhou, rever checks atuais |
| Creator / geometria QEMU | PRs concorrentes | PRs #2167 e #2000; não duplicar inventário de artefatos |
| Testes locais de atualização | 28 testes Node passaram na fotografia | Testes de contrato, status e UX; NÃO são boot/rollback físico |
| Apps ownership documental | PR #330 integrada na `ordax-apps/main` | Correção de fonte documental, não do boot |
| USB físico | NÃO inspecionado/atualizado | Desktop Commander viu apenas SATA interno no desktop; mídia OrdaX ausente durante a verificação |

**Dívida/risco em investigação, não remoção já autorizada:** antigos entrypoints da Base/ESP, política de transição `legacy-tree`, fontes `system/apps` removíveis, documentação histórica, projeções geradas do SDK, scripts e gates de CI possivelmente sobrepostos. Antes de eliminar qualquer arquivo, produzir grafo de referências (code search, build, installer, runtime, docs, CI, recovery, PRs) e teste negativo. Cópias byte-idênticas de assets distribuídos separadamente **não** implicam automaticamente segundo SSOT.

## Arquitetura de referência (validar com implementações e contratos)

```text
ordax-os/
  boot/                    UEFI/systemd-boot e entradas de recuperação
  bootstrap/
    kernel/                source/build de kernel
    initramfs/             early boot/descoberta de volumes
    independent-base/      alvo de base independente
    dev-base/              aquisição Git Owner/Development
    base-update/           stage/arm/promotion de kernel/Base
    release-acquisition/   aquisição/verificação assinada
    recovery/              recuperação controlada
  system/
    entrypoint             início da composição do sistema
    supervisor             autoridade de ciclo de vida e health
    contracts/             contratos do produto
    services/              serviços estruturais (account, power, state, update, apps, etc.)
    surface/               host/composição Native; UI visual canônica é ordax-surface
    composition/           composição por ambiente
    adapters/              portas e adaptadores de plataforma
  tools/creator/           único produtor/provisionador de mídia física
  docs/contracts/          fonte estruturada para comportamento e distribuição
  tests/                   regressões e contratos
```

Esta é uma **organização lógica**, não uma autorização para mover diretórios de modo massivo. Se os contratos atuais exigirem localização diferente, prevalecem; alterações efetivas exigem ADR/contrato, refatoração de consumidores e provas.

**USB Owner/Development corrente:** GPT com ESP FAT32 + ORDAX ext4 + DATA exFAT; contrato `physical-prepared-media.json`, **somente transitório**. **USB Portable/MVP alvo:** GPT com ESP FAT32 e DATA exFAT, subárvore `ORDAX-DATA/.ordax/` contendo releases EROFS verificadas, runtimes endereçados por hash, estado persistente em imagem ext4 e ativação current/candidate/known-good dentro do estado Linux; contrato `portable-usb-v2.json`. Não colocar OverlayFS writable diretamente no exFAT, nem armazenar ponteiro de commit atômico no exFAT. Preservar arquivos do usuário na troca de release. Não alterar a geometria sem prova de Creator, PID1, QEMU e consentimento físico específico.

## Owners — não duplicar

| Capacidade | Source/execução proprietário |
| --- | --- |
| Boot, Base, early mount, recovery | `ordax-os/boot`, `bootstrap/*`; referência `docs/ARCHITECTURE.md` |
| Transição do sistema, supervisão, health, update routing | `ordax-os/system/supervisor` e owners de update definidos por `docs/contracts/distribution-profiles.json` |
| Git Dev (`ordax-pull`) | `bootstrap/dev-base/ordax-pull`, acionado pelo Supervisor; somente aquisição de código Dev |
| Kernel/Base A/B, ativação e promoção | `bootstrap/base-update` e `system/services/base-update` conforme `docs/contracts/base-update.json` |
| Stable signed release/Portable activation | `bootstrap/release-acquisition`, `bootstrap/initramfs`, `ordax-portable-state`, Supervisor e contratos `portable-*` |
| Provas, payload, assinatura e autorização física do OS | `ordax-os/tools/creator` e `docs/contracts/physical-*.json`; NÃO é segunda implementação do Creator standalone |
| Conta/sessão local, política nativa, Settings/Store estruturais e lifecycle | `ordax-os/system/*`; apresentação visual canônica em `ordax-surface` |
| Aplicativos removíveis | `ordax-apps`; o OS fornece contracts/ports, não source duplicado |
| Agente de ações e adaptadores nativos do computador | `ordax-runtime`; OS hospeda lifecycle/permissão local |
| OAuth remoto, grants, sessões atestadas, MCP/queue | `ordax-platform`; OS mantém somente gateways/adapters e enforcement local legítimos, sem segunda autoridade remota |

`ordax-pull` e release-agent são **aquisições distintas por política**, não dois sistemas independentes de autoridade de estado/health; consolidar contratos de estado, detecção, ativação, promoção/rollback com seus owners reais sem forçar um único binário para tarefas fisicamente diferentes.

## Biblioteca histórica de fases/checklists e evidência exigida

**Precedência atual (13/11/2026):** as fases abaixo preservam uma decomposição útil de auditoria, mas **não formam uma sequência executiva e não existe mais “janela Windows-first”**. Qualquer fase só é reutilizada quando um defeito/gate atual do owner exigir exatamente aquele recorte. Nenhuma menção a `P0`, número de fase, PR, Desktop, USB ou Creator cria prioridade, dependência ou autorização por si só.

### Fase 1 — auditoria real do source e concorrência (P0)

- [ ] Revalidar heads dos **oito** repos (`ordax-os`, `ordax-surface`, `ordax-apps`, `ordax-runtime`, `ordax-platform`, `ordax-intelligence`, `ordax-creator`, `ordax-site`), PRs/workflows ativos, alterações concorrentes por arquivo e owners.
- [ ] Construir inventário de diretórios/entrypoints, imports, runtime call graph, serviços, scripts, build/test/CI, arquivos gerados, dependencies e source duplicated/unused.
- [ ] Distinguir **código morto comprovado**, projeções deliberadas, compatibilidade temporária necessária e caminho de recovery essencial.
- [ ] Mapear boot firmware→ESP→initramfs→Base→Supervisor→Surface→sessão, incluindo gates de maintenance e shutdown.
- [ ] Mapear Creator→partições→boot→updater Dev/Stable, estados persistidos, failure/rollback.
- [ ] Registrar achados reproduzíveis com path, consumidores, causa raiz, risco, teste e PR/owner; não chamar suspeita de evidência.

**Aceite:** mapa de dependências e conflitos revisável; nenhuma remoção física ou de código às cegas; resultados e recibos registrados nos owners; auditoria datada em `docs/evidence/` quando necessária. `docs/CURRENT-STATE.md` permanece índice de navegação.

### Fase 2 — definição/reconciliação canônica (P0)

- [ ] Conferir e corrigir **contratos e docs existentes**, não criar segundo contrato, e documentar ADR apenas quando houver decisão nova.
- [ ] Formalizar separação lógica kernel/boot/Base/estado/Surface/apps/Runtime e diretórios gerados vs versionados.
- [ ] Alinhar source Creator, target Portable e preparações de update/boot sob contratos correntes; explicitar o caminho transitório para Dev e gates de substituição.
- [ ] Comprovar que arquitetura proposta remove acoplamento sem redesenhar funções saudáveis ou expandir dependências.

**Aceite:** owner único por capacidade; contratos e consumidores alinhados; nenhum estado paralelo introduzido.

### Fase 3 — limpeza com prova de ausência (P0 nos defeitos comprovados)

- [ ] Para cada candidato legado, enumerar consumidores em todas branches/CI/Creator/runtime/recovery e registrar dependências.
- [ ] Remover implementações substituídas, adaptadores obsoletos, scripts sem consumidores e artefatos versionados indevidamente **apenas** após prova de remoção segura.
- [ ] Revisar `system/apps`/superfícies estruturais em conjunto com PR #2177, sem mover Ajustes, Conta, Sistema e Store estrutural para Apps.
- [ ] Rodar testes positivos/negativos e atualizar owner documental no mesmo change set.

**Aceite:** nenhum consumidor quebrado; não há segunda autoridade; recuperação crítica não perde cobertura.

### Fase 4 — boot, Supervisor e desligamento (P0)

- [x] Reconciliar PRs #2168, #2169 e checkout #2161 nos owners existentes; commits de merge `8bdea25a`, `cf38cfa2`, `85ac5fe8`. **Somente integração de código, sem homologação física**.
- [x] Validar e integrar o readiness real do desbloqueio LUKS no QEMU Native (#2148; merge `abfcea93`; 10/10 workflows no HEAD da PR, inclusive Native ESP UEFI/PID1). **Não é prova de notebook ou USB físico**.
- [ ] Eliminar loops sem diagnóstico; distinguir falha de display, Surface, networking, Base e estado de update.
- [ ] Provar ordem, readiness, boot offline known-good, timeout bounded, manutenção só por erro real e logs estruturados.
- [ ] Validar reinício/desligamento sem esperar indefinidamente, sem mascarar falha de flush/remount.

**Aceite:** QEMU/OVMF com falhas injetadas e cold boot físico quando aplicável; nenhuma tecla Enter repetida necessária; recuperação previsível.

### Fase 5 — atualizações/rollback (P0)

- [x] Reconciliar #2155 (retry no Supervisor) e #2161 (checkout atômico no `ordax-pull`), sem segundo owner, por merges `2a661988` e `85ac5fe8`. A causa do read race observada na `main@caa309a7` (`git rev-parse HEAD` erro 128 no watcher) foi coberta por prova concorrente; **funcionamento da Base instalada fisicamente continua pendente**.
- [ ] Provar state machine download→verify→stage→ready→activate→cold-health→promote / reject→rollback com SHAs exatos.
- [ ] Manter Dev Git-first e Stable assinado como transports; validar Base separadamente de Surface/app sem controles conflitantes.
- [ ] Testar interrupção em cada commit point, energia/reboot, transação persistente, no-op, failed same SHA e retry limitado.

**Aceite:** instalada/ativa/Surface/versão técnica diferenciadas, sem atualização parcial anunciada como sucesso; last-known-good permanece íntegro.

### Fase 6 — Creator, layout e imagem USB (P0)

- [x] Reconciliar e integrar #2167: Portable assinado na geometria transitória Dev com RAW QEMU descartável e ESP FAT32 + ORDAX ext4 vazia + DATA exFAT (`cbd0239a`, 3/3 workflows). Não comprova Owner Git-first, EFI mixed-profile nem recovery cruzado.
- [ ] Concluir #2000: substituir o inventário duplicado de 17 fontes somente pelo Creator Core. A PR permanece draft; testes sintéticos não destrutivos devem ser provados no workflow antes do rebuild da release, mas o gate de publicação física continua obrigatório.
- [ ] Reconciliar Creator e boot com o layout final Portable de duas partições segundo `docs/contracts/portable-usb-v2.json`, sem modificar o contrato transitório Owner/Dev nem inventar geometria adicional.
- [ ] Validar payload preseeded de release e runtime/IA quando exigidos pelo release atual, sob hashes, assinatura e política de remoção independente.
- [ ] Provar Creator e boot consumindo exatamente a mesma topologia, hashes, capacidades e políticas; sem terceira geometria ad hoc.
- [ ] Gerar mídia descartável, validar GPT primária/secundária, FAT32/exFAT/EROFS/ext4, labels, acesso e readback.
- [ ] Antes de qualquer operação destrutiva, conferir disco selecionado, tamanho, serial, bus, partições e autorização física válida; não inferir consentimento deste plano.

**Aceite:** imagem reproduzível no CI e execução física **apenas** quando gates aplicáveis autorizarem; update e recovery na mesma geometria.

### Fase 7 — validação ponta a ponta (P0)

- [ ] Executar testes estáticos e integração no source das PRs, depois na `main` exata.
- [ ] Provar primeiro boot, boot offline, login/sessão persistida, shutdown, restart, atualização/rollback e interrupção por QEMU/dispositivo real.
- [ ] Coletar hashes, comandos, saídas, run IDs, modelo e identificação do USB, active SHA e Surface SHA antes/depois.
- [ ] Diferenciar PASS-CI, PASS-QEMU, PASS-PHYSICAL; em falha ou ausência de dispositivo, manter **NOT-PROVEN**, jamais converter em PASS.

**Aceite:** matriz por ambiente, commit, versão da Base e mídia, com falhas e recuperação rastreáveis; nenhum sucesso inferido de código alterado.

### Fase 8 — consolidação na `main` e handoff (P0)

- [ ] Integrar PRs concluídas validadas por **merge commit**, fechá-las, sem acumular forks de implementação.
- [ ] Atualizar contratos/owners afetados, `docs/PROMOTION-GATES.md` e evidências/recibos na mesma entrega quando houver mudança de fato; atualizar `docs/CURRENT-STATE.md` apenas se links ou pontos de entrada precisarem mudar.
- [ ] Remover resíduos da refatoração somente após inventário de consumidores e prova.
- [ ] Revalidar `main` e notebook/USB **separadamente**; publicar pendências reais e próximo owner/tarefa.

**Aceite:** source, CI, documentação e status de mídia conciliados; PRs abertas justificadas, sem herança de conversa.

## Política de coordenação entre agentes

1. Ler `AGENTS.md`, `docs/README.md`, o plano, `ROADMAP.md`, `REGISTRY.md` e os owners antes de editar.
2. Revalidar imediatamente `main` e PRs que alteram os mesmos paths; uma PR existente é a unidade de coordenação preferida. Não criar segunda PR da mesma área sem demonstrar que a primeira não cobre o defeito.
3. Uma refatoração por owner, preservando boot/update operáveis. Não mesclar changesets simultâneos e desconectados de Base, EFI, Supervisor e Creator sem contrato/teste de integração.
4. Antes de cada write: confirmar SHA de base, paths afetados, consentimento físico se aplicável e lock de concorrência por owner. Nenhum force push em `main`.
5. Após cada merge: registrar no owner factual o commit, prova CI/QEMU/física, limitações e falhas; usar este plano apenas como **checklist de referência**, nunca como ordem/handoff que imponha a próxima fase.
6. Se outro agente já concluiu um item, validar a evidência e avançar; não reimplementar a partir de um snapshot antigo.

## Segurança, custos, regressão e falha

A autorização física/trust/EFI é controlada exclusivamente por seus contratos e cerimônias; status de desenvolvimento não remove essas condições. Provas em arquivos RAW descartáveis não autorizam escrita em disco real. Mudanças de filesystem e estado exigem preservação de user-data e known-good. Para PC fraco, medir tempo de boot, CPU/RAM, I/O USB e latência da Surface **antes e depois**, fixando regressões por perfil; não introduzir serviços extras em background. Não aumentar superfície de ataque, serviços remotos ou dependências por conforto.

## Handoff histórico de 2026-11-01 — superseded, não executar como próxima ação

**Snapshot histórico:** em 01/11 o handoff priorizava software/Windows Desktop e inventário cross-repo. **Essa prioridade foi superseded em 13/11 pelo paralelismo por owner de ADR-031.** Não iniciar inventário, cutover, auditoria de Identity/Platform ou unidade de correção a partir deste parágrafo; derivar a lacuna contemporânea de source, contratos, recibos, owner e PRs vivos. Use `CURRENT-STATE` somente para localizar os pontos de entrada.

**Sequência histórica subsequente:** a janela de 01/11 previa validar composição e Desktop instalado. O repositório `ordax-desktop` já é hoje um owner separado e ativo; portanto as instruções de “avaliar/criar o repo” e a sequência Windows-first **não são aplicáveis**. Critérios técnicos ainda úteis devem ser exercitados apenas quando o owner/candidato atual os exigir.

**Naquele handoff:** Creator/USB/QEMU/Buildroot/Kernel/Native físico eram colocados fora da janela Windows-first. **Essa exclusão temporal também foi superseded.** Esses owners podem avançar quando seus próprios gates atuais exigirem; este documento não abre nem bloqueia suas frentes. Os checkpoints abaixo continuam históricos e devem ser revalidados antes de qualquer uso.

**Rota atual para qualquer chat/agente:** começar em `AGENTS.md` → `docs/README.md` → usar `docs/CURRENT-STATE.md` como índice de navegação → owner/contrato/PR vivo. Consultar `FOUNDATION-001` somente se a lacuna atual precisar de um checklist de consolidação específico. **Não seguir a diretriz de 01/11, não impor Windows-first e não bloquear USB/Creator/Native por este arquivo.** Permanecem válidos os invariantes: não criar SSOT/bridges/updaters paralelos, não manter implementação obsoleta sem consumidor real e nunca confundir CI, instalação Windows e prova física.

## Checkpoint de execução da Fase 1 — 2026-10-23

Mapa inicial de entrypoints, contratos de USB e colisões de PR: [evidência datada](../../docs/evidence/foundation-001-source-map-2026-10-23.md). Revalidado sobre `main@ec6cb268cbcfe`: #2177 e #2176 **já integradas**. Esta é evidência **PARCIAL**, não fase concluída: faltam grafo exaustivo de consumidores, prova QEMU/CI do HEAD e dados físicos. Evitar novo updater/Creator/Base e não refazer trabalho das PRs existentes.

## Checkpoint source/CI/QEMU — 2026-10-23 (não é contrato canônico)

- `main`: as PRs #2148 (Native QEMU readiness; `abfcea93`) e #2167 (Portable assinado em geometria Dev transitória; `cbd0239a`) foram integradas por **merge commits**, com provas QEMU/CI no HEAD final de cada PR. Os workflows disparados *após* o merge são verificados separadamente; não presumir aprovação até a conclusão efetiva.
- **Creator 17 fontes:** #2000 permanece draft. O owner `tools/creator/core/portable_sources.go` produz hashes/tamanhos a partir do inventário único `portableMediaTargets`; `VerifyPortableSources` faz a leitura independente. A falha histórica `First Physical USB Payload` é anterior à execução do binder, no `apk add` da Base pinada à release antiga; nenhum botão de bypass é permitido.
- **Geometrias distintas:** `docs/contracts/physical-prepared-media.json` (Dev/Owner transitório: FAT32 + ext4 + exFAT) e `docs/contracts/portable-usb-v2.json` (Stable final: FAT32 + exFAT, com imagens internas) não podem ser colapsados nem misturados como fonte de geometria genérica.
- **Próximos gates exclusivamente de software:** fonte do Creator; publicação reproduzível e verificável dos 17 assets; prova mista Owner Git + Portable no mesmo QEMU com transação/known-good; matriz objetiva PASS-CI / PASS-QEMU / NOT-PROVEN físico. Sem reaproveitar artefatos não assinados nem cadastrar novo SSOT.
- **Execução física:** propositalmente fora do escopo de trabalho até a fundação de source estar finalizada. O fato de um dispositivo estar indisponível não bloqueia esta fase, nem autoriza relatá-lo como validado.
- **QEMU/Creator SSOT fechado:** #2190, merge `269c39ff`, 3/3 workflows PASS no HEAD `737bf56c` (Foundation, mount handoff, boot Portable real não-skipped em geometrias final e Dev). O executor QEMU agora lê GUIDs/labels/offsets dos contratos de dois e três partitions, sem valores paralelos. Não prova Git-first misto, firmware físico ou rescue Ed25519 inválida (step separado skipped).
- **Higiene de branches:** após #2190, run `40027556781` falhou em `gh compare` por HTTP 502; #2191, merge `0203f890`, implementou retry curto e limitado de leituras idempotentes, mantendo erros permanentes fail-closed e proibindo retry de DELETE. Foundation Contract do HEAD `e2325347` PASS; workflow operacional pós-merge deve ser verificado separadamente, não presumido.
- **Creator bloqueado com prova distinta:** #2000, HEAD `a8c11fb`, 12/13 workflows success e `First Physical USB Payload` FAILURE (run `40023236896`). O teste Core sintético de 17 fontes passou antes da construção; o Stable Base histórico `03f88eea` exige `ca-certificates=20260909-r0` indisponível. A composição **local** de 17 fontes aproveita os cinco assets v4 assinados mais artefatos locais, mas falha antes dela; o **publisher físico v3**, separadamente, exige 17 assets **remotos publicados e conferidos**, ainda inexistentes nessa release. Não confundir gates nem regravar tag.
- **Base independente sem corte Alpine:** #1860 contém 21 workflows success no HEAD histórico `46551591`, mas está 281 commits atrás da main na auditoria de `269c39ff`. Dos 47 paths, 45 não sofreram alteração concorrente; os dois conflitantes são `system/services/base-update/dev_channel.py` e `tests/test_hot_update_supervisor.py`. O Buildroot Owner ainda não inclui o helper nativo `ordax-checkout-exchange`/ABI exigido hoje pela `main`. Reconciliar com o produtor/toolchain canônicos antes de qualquer promoção; não reviver a troca com dois `mv`. Evidência/handoff registrado na PR #1860.


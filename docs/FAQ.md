# FAQ técnico do OrdaX

Status: **REFERENCE — FAQ técnico interno, não canônico e não público.**
Atualizado em 2026-12-21 a partir de fontes locais (docs deste repositório e
snapshot de issues abertas); nenhum teste, build ou gate foi executado para
produzir este texto.

Este FAQ **não é SSOT**: em conflito, prevalecem o owner, o contrato
machine-readable e o recibo de gate correspondente (ver a ordem de autoridade
em [`README.md`](README.md) deste diretório). Ele também **não substitui** o
FAQ público curto do site (`site/public/index.html`, seção `#duvidas`); onde os
dois se sobrepõem, as respostas coincidem. Expandir o FAQ público é decisão do
dono, ainda não tomada — nenhuma resposta daqui deve virar texto de site sem
essa aprovação.

Cada resposta traz a fonte e um selo de estado:

- **[doc]** — afirmado em doc canônico;
- **[pendente #N]** — issue aberta no snapshot trata disso (não é prova de
  funcionamento);
- **[não provado]** — sem evidência local.

Regra que atravessa todo o FAQ: produto em MVP/desenvolvimento/homologação,
sem release Stable pública; código/CI verde ≠ instalado/disponível
(`README.md` na raiz, `MVP.md` §4, [`PROMOTION-GATES.md`](PROMOTION-GATES.md)).

## A. Produto e canais

**1. O OrdaX já foi lançado? Posso baixar a versão Stable?**
Não. Status: MVP em desenvolvimento/homologação; promoção do repositório não
autoriza release pública Stable/MVP, assinatura nem gravação física de
USB/HD/SSD. Gates independentes em `docs/PROMOTION-GATES.md`.
**[doc]** (`README.md`, topo; `MVP.md`)

**2. Quais são os modos do produto? São produtos separados?**
Um produto, modos evolutivos: OrdaX Web (navegador), Mobile (Android/iOS,
tablet por layout), Desktop (app PC) e OrdaX OS (sistema, futuramente imagem
oficial completa assinada para USB). Studio é aplicativo, não edição. Sem
forks; diferenças em adapters/capabilities.
**[doc]** (`README.md` §"Um produto, modos evolutivos";
`docs/PRODUCT-MODES.md`; owner de nomes `system/contracts/product-family.mjs`)

**3. "MVP" significa versão reduzida/cortada?**
Não mais: `MVP.md` é o Baseline de Lançamento (nome mantido por
compatibilidade). Capacidade já iniciada/exposta deve ser concluída, não
cortada nem mockada; ideia não iniciada não bloqueia. Canais fecham por
jornadas paralelas por owner, sem fila global.
**[doc]** (`MVP.md` §§1–3, modelo 2026-11-13)

**4. Implementado = disponível para o usuário?**
Não. Escada explícita: conceito → contrato/owner → implementação → testes →
integração → homologação no host/canal → disponibilidade autorizada.
UI/código/CI verde isolados não significam disponibilidade.
**[doc]** (`MVP.md` §4)

## B. USB, imagem e instalação

**5. Como preparo o OrdaX OS num pendrive hoje?**
Para o público: ainda não há imagem oficial completa assinada. A direção
futura é imagem única assinada gravável por ferramenta externa (ex.: Rufus) —
proposta, não implementada
(`docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md`, ADR-032 em
`docs/DECISIONS.md`). O seed/bootstrap atual não é instalação completa.
**[doc]** (`README.md` §"Canais físicos"; `MVP.md` §11; o FAQ público em
`site/public/index.html` diz o mesmo)

**6. O que é a imagem Owner Development então?**
Ferramenta do dono, não release: 4 GB, gravável via Rufus DD, não assinada,
Secure Boot desligado, artefato `ordax-owner-usb-dev-<commit>` com retenção de
1 dia (carrega chave MCP semeada — baixar logo e apagar o artefato; o valor
nunca é registrado em doc). Layout: `ORDAX-ESP` FAT32 256 MiB + `ORDAX` ext4,
sem terceira partição.
**[doc]** (`README.md`; `docs/USB-DEV-IMAGE.md`)

**7. E instalar no SSD/HD interno (Native)?**
Sem disponibilidade pública. Creator/gravador próprio/instalador Native
retirados por ADR-032. Existe executor owner em disco descartável
(`system/surface/runtime/owner_disk_installer.py`,
`docs/ARM64-AND-DISK-INSTALLER.md`) que só escreve com autorização destrutiva
explícita, frase exata e token do plano — ferramenta do dono, não instalador
de distribuição. `native-disk` é ID técnico reservado, não edição.
**[doc]** (`README.md`; `MVP.md` §§5, 11; `docs/PRODUCT-MODES.md`)

**8. O boot funciona offline? Preciso de rede sempre?**
Desenho: bootstrap mínimo (UEFI → kernel/initramfs → rede mínima se preciso →
release assinada verificada → `current` conhecido = boot offline). Aquisição
inicial e updates podem precisar de rede; recursos online dependem de
conexão. Prova física completa (First Run gráfico offline + boot sustentado em
hardware real) é BLOCKER aberto.
**[doc + pendente #1932]** (`README.md` §"Pendrive inicial"; snapshot #1932)

**9. Secure Boot / assinatura: já valem?**
Não para distribuição: imagem Owner Dev é não assinada com Secure Boot
desligado; Stable assinado continua futuro e gateado. Não confundir os canais.
**[doc]** (`README.md` §"Canais físicos"; `docs/PROMOTION-GATES.md`)

## C. Atualização, recovery e integridade

**10. Como o sistema atualiza sem Git para o usuário final?**
Stable usa releases verificadas, health, conhecido-bom e rollback/recovery;
Supervisor é o único Update Engine. Git/checkout é ferramenta
Owner/Development, não dependência do usuário final. Recuperação/atualização
offline por pacote assinado sem Git no notebook é BLOCKER aberto.
**[doc + pendente #2005]** (`MVP.md` §6; `README.md`)

**11. Se uma atualização quebrar, volto atrás?**
O desenho prevê known-good/rollback e recovery no bootstrap; promoção exige
essa prova por canal. Sem recibo físico, não declarar provado.
**[doc; prova pendente — ver #1932/#2005]** (`README.md` §"Promocao";
`MVP.md` §18)

**12. Build verde/artefato existente = pode gravar/publicar?**
Não. Promoção não se infere de plano, README, build verde ou artefato; valem
owners, contratos e evidências exigidas. CI nunca escreve em USB físico.
**[doc]** (`README.md` §"Promocao"; `docs/USB-DEV-IMAGE.md`;
`docs/PROMOTION-GATES.md`)

## D. Conta, sessão e privacidade

**13. Preciso de conta para usar?**
Não para uso básico do OS pelo USB (FAQ público). Conta OrdaX = identidade
online/autenticação/sync/serviços autorizados; sessão/bloqueio local é
responsabilidade distinta — não reutilizar senha da Conta como PIN local.
Signup/login real e prontidão de conta cloud são itens abertos.
**[doc + pendente #805/#974]** (`site/public/index.html`; `MVP.md` §10)

**14. O site já tem cadastro/download funcionando?**
Site público vive em `site/` do monorepo (produção `ordax.com.br`, projeto
Vercel `ordax-os-public`); enquanto identidade/catálogo não configurados,
integrações falham fechado, sem formulários/downloads fictícios. Deploy do
bundle não autoriza cadastro, Conta integral nem Stable.
**[doc]** (`README.md` §"Site publico"; `docs/PUBLIC-SITE.md`)

**15. PIN desbloqueia ou desloga após reboot?**
Comportamento alvo: sessão de Conta persiste após reboot, PIN desbloqueia (não
faz logout) — issue aberta trata de provar isso em USB Dev/Stable.
**[pendente #2110]** (snapshot de issues)

## E. Arquitetura e repositórios (para quem desenvolve)

**16. Onde vive cada responsabilidade?**
`ordaxsystems/ordax-os` é canônico para OS, composição Native, Desktop
(`desktop/`), Surface (`system/surface/`) e Site (`site/`), mesmo commit.
Owners externos consumidos por contrato/artefato: Apps, Intelligence (source
portátil), Runtime/Device Host, Platform (Control Plane/Product MCP/grants).
Consumidor fixa só dependência direta, sem repinar transitivas (ADR-031).
**[doc]** (`README.md` §§"Integração", "Estrutura";
`docs/REPOSITORY-OWNERSHIP.md`; `docs/contracts/repository-ownership.json`)

**17. `docs/CURRENT-STATE.md` diz o estado atual?**
Não: é só índice para localizar owners/fontes. Estado provado se confere em
código executado, contratos consumidos, artefatos e recibos na revisão exata.
Não citar flag/versão a partir dele.
**[doc]** (`MVP.md` intro; `docs/CURRENT-STATE.md`)

**18. Por onde começo a ler para mexer em algo?**
Menor conjunto aplicável: `AGENTS.md` (owner/contrato afetado) →
`docs/README.md` (só o domínio) → `docs/CURRENT-STATE.md` + `MVP.md` para
localizar fonte/gate. Não há leitura obrigatória de todos os docs por
alteração.
**[doc]** (`README.md` §"Leia primeiro")

**19. Posso trabalhar direto na `main`? Preciso de PR/build completo?**
Política DEV (2026-11-21): editar → aplicar → executar → observar → corrigir;
validar só o impacto real; doc não dispara compilação; mudança de Surface não
reconstrói kernel. Isso não revoga gates Stable, assinatura, integridade nem
proteções existentes; proteger a `main` com versionamento estrutural é BLOCKER
aberto. O regime de integração da `main` segue pendente de decisão do dono
(ver `AGENTS.md`).
**[doc + pendente #2011]** (`docs/DEVELOPMENT-WORKFLOW.md`; `URGENTE-LEIA.md`)

**20. Codex/IA é requisito de build ou release?**
Não: parceiro opcional, nunca requisito de source/build/release/instalação.
Builds nascem de receitas versionadas + CI + provenance/hash.
**[doc]** (`README.md` §"Principios")

## F. Intelligence, MCP e apps

**21. O chat do OrdaX Web e o conector MCP no ChatGPT são a mesma coisa?**
Não: fluxos distintos. Começar por `docs/INTELLIGENCE.md`; snapshot histórico
de handoff é proveniência, não roteiro. Capability Fabric v1 integrado é
descoberta com `authority=none`/`toolExecution=false` — não concede
ferramentas MCP nem grants.
**[doc]** (`README.md` §"Continuidade do Intelligence";
`docs/CAPABILITY-FABRIC.md`)

**22. MCP já conecta identidade, permissões e apps ponta a ponta?**
Há frentes abertas: gateway same-origin de dispositivos/grants/revogação com
E2E (#2404), consentimento OAuth 2.1 canônico (#1639), identidade Native +
Settings/Permissions + Action Gateway (#1985). Não declarar fechado sem
recibo E2E.
**[pendente #2404/#1639/#1985]** (snapshot de issues)

**23. A Loja/apps já instalam de verdade?**
Critério do canal Desktop exige catálogo verificado e pelo menos um app real
instalado/aberto/atualizado/removido quando a jornada for declarada; endpoint
do catálogo no emulador Windows é item aberto.
**[doc + pendente #2351]** (`MVP.md` modelo de fechamento; snapshot)

**24. Spaces já podem ser criados/homologados?**
Homologação real de criação no emulador isolado e E2E Desktop/lifecycle seguem
abertos.
**[pendente #2352/#2007]** (snapshot de issues)

## G. Estado das issues (snapshot)

**25. Quantas issues abertas e qual o padrão?**
Snapshot local de 2026-12-21: 47 issues. Classificação da Fase 0: 15 BLOCKER,
6 IN_SCOPE_DEFECT, 10 COORDENACAO, 10 DEFERRED_IMPROVEMENT,
6 SUPERSEDED_CANDIDATA. Padrão dominante: implementação majoritariamente
presente; falta prova viva/física/E2E registrada. 12 dos 15 BLOCKERs pedem
reescrita para o resíduo verificável; nenhum é fechar-candidata. O snapshot
pode estar atrás do GitHub — conferir antes de citar como estado vivo.
**[verificado localmente no snapshot]**

**26. Qual é o fechamento do MVP (#850)?**
Scope freeze, release candidate e aceite físico por canal; depende dos
gates/recibos dos BLOCKERs, não de texto.
**[pendente #850]** (snapshot de issues)

## Regras de manutenção deste FAQ

- Toda resposta nova entra com fonte (doc/contrato/issue) e selo de estado;
  sem fonte, não entra.
- Resposta `[pendente #N]` só vira `[doc]`/disponível com recibo do gate
  correspondente, nunca por merge/CI verde (`MVP.md` §4).
- Revisar contra `docs/CURRENT-STATE.md` (índice) + contratos a cada leva;
  FAQ não é SSOT — em conflito, prevalecem owner/contrato/recibo.
- Versão pública (site) é subconjunto aprovado pelo dono; este FAQ técnico não
  vai ao ar como está.
- Preço/tiers/monetização ficam fora do FAQ até decisão própria do dono
  (`MVP.md` §15).

# Guia de suporte e triagem de issues do OrdaX

Status: **REFERENCE — rascunho interno aguardando aprovação do dono; não
canônico, não público e sem efeito operacional por si só.**
Atualizado em 2026-12-21 a partir de fontes locais (docs deste repositório,
snapshot de issues abertas e classificação da Fase 0); nenhum teste, build,
gate, label ou publicação foi executado para produzir este texto.

Este guia **não é SSOT**: em conflito, prevalecem o owner, o contrato
machine-readable e o recibo de gate correspondente (ver a ordem de autoridade
em [`README.md`](README.md) deste diretório). Ele também **não cria** canal de
suporte público, SLA, `SUPPORT.md` na raiz nem templates de issue no GitHub:
essas são decisões pendentes do dono (§10), registradas aqui sem serem
executadas. Enquanto elas não forem tomadas, a triagem descrita é um roteiro
interno proposto, não uma promessa a usuários externos.

Regra que atravessa todo o guia: produto em MVP/desenvolvimento/homologação,
sem release Stable pública; código/CI verde ≠ instalado/disponível/provado
(`../README.md`, `../MVP.md` §4, [`PROMOTION-GATES.md`](PROMOTION-GATES.md)).
Dúvidas de produto respondem-se com os selos de estado do
[`FAQ.md`](FAQ.md): **[doc]** / **[pendente #N]** / **[não provado]**.

Contexto datado que motivou o guia (snapshot local de 47 issues abertas,
dez/2026): o snapshot não traz labels/assignee/milestone, os comentários se
concentram em trackers de coordenação (ex.: #850, #805, #1680) e boa parte da
fila estava sem atualização havia mais de um mês. Números do snapshot não são
métrica viva; servem só para justificar cadência e classificação (§§2–3, 9).

## 1. Princípios (não negociáveis)

1. **Triagem classifica, não promete.** Classificar uma issue não autoriza
   fechar, publicar, gravar mídia nem declarar gate verde. Label de ação do
   tipo "fechar-candidata" não autoriza fechar; fechamento é um a um, com
   prova citada e palavra do dono (§8).
2. **Evidência antes de veredito.** Sem evidência registrada = não provado,
   nunca verde presumido. Template preenchido ≠ prova; a prova é a sessão
   real autorizada, com recibo (ver
   [`evidence-templates/README.md`](evidence-templates/README.md)).
3. **Um dono por issue.** Toda issue triada sai com canal, lane e próximo
   passo nomeado; issue sem dono volta para a fila de triagem, não fica "de
   todo mundo" (espelha `../AGENTS.md`: nada órfão — pronta com evidência,
   bloqueada com motivo, ou devolvida com handoff).
4. **Segredo nunca entra na issue.** Token/senha/chave não se cola em
   issue/comentário/log; se aparecer, registrar só arquivo+tipo, sem o valor,
   e escalar (§7). Base: `../AGENTS.md` ("Nunca versionar private keys,
   tokens, secrets ou credenciais").
5. **Suporte não vira claim de produto.** Responder dúvida não transforma
   capacidade em desenvolvimento em disponibilidade pública; usar os selos do
   [`FAQ.md`](FAQ.md).

## 2. Fluxo de triagem (6 passos, por issue nova ou reativada)

| Passo | Pergunta | Saída |
|---|---|---|
| 1. Segurança primeiro | Expõe segredo, conta, disco, boot, assinatura ou dados de terceiro? | Sim → §7 (escalar, sem detalhe público). Não → passo 2 |
| 2. É duplicada/superada? | Já existe issue do mesmo resíduo, ou decisão/implementação posterior a cobriu? | Linkar a canônica; candidata a superada (fechar só com palavra do dono) |
| 3. Qual o canal? | Onde o usuário sente: stable, owner-dev-usb, desktop-windows, web-conta, transversal ou futuro | 1 classificação de canal (§3) |
| 4. Qual a classe? | Bloqueia fechamento do canal? Defeito em escopo? Coordenação? Deferida? Superada? | 1 classificação de classe (§3) |
| 5. Qual a lane e a ação? | Quem resolve (lane) e qual o próximo movimento (manter/reescrever/mover-backlog/fechar-candidata) | 1 lane + 1 ação transitória (§3) |
| 6. Está acionável? | Tem objetivo, evidência, critério de aceite e fora-de-escopo? (§5) | Não → pedir o que falta com o modelo §6.4; Sim → entra na fila da lane |

Cadência proposta, ainda **decisão pendente do dono** (§10): varredura de
triagem 1×/semana sobre issues novas/sem classificação + revisão mensal das
sem atualização há >30 dias.

## 3. Taxonomia proposta (não aplicada)

Reusar a taxonomia já proposta na Fase 0 em vez de inventar outra: 23 labels
em 4 dimensões ortogonais, exatamente 1 de cada por issue — `classe/` 5
(blocker, in-scope-defect, coordenacao, deferred, superseded-candidata),
`canal/` 6 (stable, owner-dev-usb, desktop-windows, web-conta, transversal,
futuro), `lane/` 8 (usb-boot, apps-spaces, conta-identidade,
intelligence-mcp, governanca, stable-runtime, desktop-windows,
backlog-futuro), `acao/` 4 transitórias (manter, reescrever, mover-backlog,
fechar-candidata). Milestone único proposto: `Fase 0 — gates de fechamento
MVP`. Sem label de prioridade/status/owner nesta rodada: prioridade está
embutida em `classe/blocker`; prefixo `P0`/`P1` no título é convenção de
título, não taxonomia — a triagem registra a classe, não confia no prefixo.

**Nada disso está aplicado no GitHub por este guia.** Aprovar a taxonomia e
aplicar labels/milestone (de forma aditiva, com backup e validação por
contagem) é decisão pendente do dono (§10).

## 4. Roteamento por canal (exemplos do snapshot)

| Canal | Sinais típicos | Exemplos no snapshot | Primeira checagem |
|---|---|---|---|
| owner-dev-usb | boot, First Run, QEMU, Surface, USB offline | #2613, #2032, #1932, #2005 | Commit/SHA da imagem, QEMU × hardware real, log serial |
| stable | imagem assinada, aceite físico, showcase | #586, #807 | Candidato nomeado? Sem candidato, é gate futuro, não bug |
| desktop-windows | Native 503, Aura local, Emulator, Loja | #2252, #2251, #2351, #2007 | Instalador/versão, Windows real × emulador, endpoint afetado |
| web-conta | signup/login, OAuth, MCP Owner, grants | #805, #974, #1639, #2404 | Deployment/origin, conta de teste dedicada, fail-closed? |
| transversal | main, governança, MCP transversal, sessão | #2011, #1985, #2110, #850 | É coordenação (#850) ou resíduo verificável próprio? |
| futuro | backlog pós-MVP, roadmap | #680–#692, #848, #910 | Não criar filhas agora; resíduo enxuto (§6.5) |

Trackers de coordenação (ex.: #850, #1680) não recebem suporte direto: a
triagem aponta para a sub-issue/gate filho onde o resíduo vive.

## 5. Checklist de qualidade da issue

Issue acionável tem:

- [ ] **Objetivo/resíduo** em 1–3 linhas (o que falta provar/fazer, não o
      histórico inteiro)
- [ ] **Evidência** do estado atual (log, run, foto, recibo) com data e
      commit/SHA quando aplicável
- [ ] **Critério de aceite** verificável (o que, observado, fecha a issue) —
      para BLOCKER, o gate + template de recibo de
      [`evidence-templates/`](evidence-templates/README.md)
- [ ] **Escopo e fora-de-escopo** explícitos
- [ ] **Dependências** linkadas por número (não só citadas em texto)
- [ ] **Canal/lane/classe** conforme §3

Faltou item → comentário-modelo §6.4 pedindo só o que falta; não reescrever a
issue inteira pela pessoa sem necessidade.

## 6. Modelos copiáveis (rascunho; publicar só com palavra do dono)

### 6.1 Bug/defeito

```md
## Sintoma
<o que acontece, em qual canal/versão/commit>
## Esperado
<o que deveria acontecer, com fonte: doc/contrato>
## Reprodução
1. ... 2. ... (ambiente: QEMU/hardware real/Windows/emulador/web)
## Evidência
<log/foto/run com data; sem segredo/token/senha>
## Critério de aceite
<observação que prova a correção>
## Fora de escopo
<o que esta issue NÃO cobre>
```

### 6.2 Gate/blocker de fechamento

Usar o template de evidência do gate correspondente em
[`evidence-templates/`](evidence-templates/README.md) (convenção de recibo
`evidencia-<gate>-<AAAA-MM-DD>-<sha-curto>.md`); issue só fecha com recibo da
sessão real, nunca com template em branco ou CI verde isolado.

### 6.3 Dúvida de suporte

Responder com o selo de estado do [`FAQ.md`](FAQ.md) — [doc] / [pendente #N] /
[não provado] — linkando a issue quando for pendência. Dúvida repetida 3×
vira candidata a entrar no FAQ, não a virar issue nova.

### 6.4 Pedido de informação (triagem)

```md
Triagem: para esta issue entrar na fila falta <item do checklist §5>.
Pode anexar <evidência/versão/commit/critério>? Sem segredos/tokens no texto.
Enquanto isso ela fica como <classe/canal/lane propostos>.
```

### 6.5 Backlog/futuro

Título `Backlog: <tema>`, resíduo enxuto, sem criar sub-issues até a
reativação do guarda-chuva.

## 7. Escalonamento (sair da issue pública)

- **Segredo exposto** (token/chave/senha em issue, log ou artefato): não
  citar o valor, não "testar" a credencial; registrar arquivo+tipo, avisar o
  dono no mesmo dia e tratar rotação/revogação como decisão dele.
- **Conta/identidade/grants** (ex.: #805, #974, #1639, #2404): só conta de
  teste dedicada em prova; nunca pedir senha/PIN do usuário em issue (PIN
  local ≠ senha da Conta; ver [`FAQ.md`](FAQ.md)).
- **Disco/boot/assinatura** (ex.: #1932, #2005, #586): operação destrutiva ou
  gravação física só com autorização expressa e identificação inequívoca do
  alvo (`../AGENTS.md`); suporte nunca instrui gravar imagem não assinada
  como se fosse Stable.
- **Legal/privacidade** (termos, consentimento OAuth): escalar ao dono; não
  responder como se estivesse ativado.
- **Canal privado de segurança**: a minuta em
  `SECURITY.md` (ainda não publicado) descreve onde ele vive (reporte
  privado proposto), mas os canais seguem como marcadores de decisão
  até ativação pelo dono (§10). Até lá, escalar direto ao dono, sem
  detalhe público. Contribuição segue a minuta em
  `CONTRIBUTING.md` (ainda não publicado).

## 8. Fechamento e reabertura

Fecha quando: critério de aceite observado + evidência/recibo citado no
comentário de fechamento, um a um. Não fecha por: idade, silêncio, CI verde
isolado, template preenchido, ou label de "fechar-candidata" sozinha.
Reabre se o sintoma voltar no mesmo canal com evidência nova; sintoma em
outro canal = issue nova linkada.

## 9. Métricas semanais propostas (1 página, sem ferramenta nova)

Issues novas × triadas; sem classificação por dimensão (meta 0); BLOCKERs
sem recibo; issues sem atualização >30 dias; tempo até primeira resposta de
triagem; dúvidas repetidas que viraram FAQ. Métrica viva exige leitura do
GitHub; os números do snapshot citado no topo são só o ponto de partida
datado.

## 10. Decisões pendentes do dono (registradas, não executadas)

Este guia não decide nem executa nenhum item abaixo; cada um aguarda a
palavra do dono:

1. **Aprovar este guia e a taxonomia** (23 labels/4 dimensões + milestone
   único, §3) e autorizar aplicar labels/milestone no GitHub.
2. **Canal de suporte público**: existe suporte a usuário externo antes do
   Stable, ou a triagem é só interna até o fechamento do MVP? (Recomendação
   da fonte: interna até o Stable, com o FAQ público curto do site como
   única porta externa.)
3. **Cadência e responsáveis** pela triagem (§2): quem tria e com que
   frequência. (Recomendação da fonte: varredura semanal registrada; a preparação é interna,
   dono decide fechamentos/escalonamentos.)
4. **SLA de primeira resposta**, se houver suporte externo. (Recomendação da
   fonte: não prometer SLA público antes do Stable; meta interna de triagem
   em até 7 dias.)
5. **Publicar** `SUPPORT.md` na raiz e o diretório de templates de issue do GitHub (ainda a criar) com os
   modelos §6.1/6.3/6.5 no GitHub. (Recomendação da fonte: sim, no mesmo
   bloco de publicação das labels/reescritas.)
6. **Canal privado para reporte de segurança** (§7): o "onde" já existe
   como minuta em `SECURITY.md` (ainda não publicado); falta ativar os
   canais (caixa dedicada e/ou private vulnerability reporting).

## 11. Anti-padrões vedados

Tracker virando suporte; prefixo `P0` no título substituindo classificação;
issue-guarda-chuva sem resíduo fechável; colar reescrita sem conferir
comentários vivos; declarar disponível o que é só implementado.

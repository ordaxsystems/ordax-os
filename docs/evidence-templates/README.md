# Templates de evidência dos gates

Índice dos 15 templates de evidência dos gates BLOCKER. Cada `gate-<número>.md`
é um **molde em branco**: preencher o template não é a prova — a prova é a
sessão real executada com autorização expressa do dono, no ambiente indicado
no corpo de cada template. Nenhum template preenchido pela metade, e nenhum
campo em branco, afirma resultado de prova que não rodou.

## Regra geral de uso

1. **Copiar por sessão:** copiar o corpo do template (a partir da linha
   `---8<---`) para um arquivo novo por execução e preencher durante a
   sessão, não de memória depois. Nunca preencher sobre o molde.
2. **Nome do recibo (convenção única):**
   `evidencia-<gate>-<AAAA-MM-DD>-<sha-curto>.md`, onde `<sha-curto>` é o
   commit candidato/deploy provado naquela sessão.
3. **Resolver `[CONFIRMAR]` antes:** todos os campos `[CONFIRMAR]` do gate
   devem ser resolvidos antes de agendar/executar a sessão. Campo obrigatório
   em branco ou `[CONFIRMAR]` aberto = recibo incompleto, nunca verde. Não
   inventar comando, caminho nem resultado para fechar um `[CONFIRMAR]`.
4. **Nunca registrar segredo:** senha, token, cookie, código, link de
   confirmação, chave ou identificador além do mascarado previsto no
   template não entram no recibo nem no pacote de evidência. Se algum segredo
   vazar para print/log/recibo: parar, refazer o recibo sanitizado e
   rotacionar/revogar o segredo vazado.
5. **Template ≠ prova:** valores pré-preenchidos nos corpos são os esperados
   citados nas fontes ou snapshots históricos rotulados com data; conferir
   cada um contra o candidato/deployment vigente antes da sessão. Se o
   roteiro-fonte ou o contrato vigente divergir do template, prevalece a
   fonte vigente e o template deve ser atualizado antes do uso.
6. **Sem evidência = não verde:** item sem evidência registrada é
   fail/inconclusivo, nunca pass por omissão — e nunca `WARN`.

## Mapa de vereditos (painel transversal)

O vocabulário varia entre gates porque cada corpo segue o roteiro de origem;
para leitura transversal vale esta equivalência:

| Veredito no recibo | Leitura transversal |
|---|---|
| verde / pass (todos os itens obrigatórios com evidência) | gate provado naquela sessão/candidato |
| vermelho / fail | gate não provado; defeito ou violação registrada |
| inconclusivo / parcial / bloqueado / escopo reduzido | gate **não** provado; não conta como verde nem fecha a issue |
| campo em branco ou `[CONFIRMAR]` aberto | recibo incompleto; tratar como inconclusivo |
| `WARN` | proibido — não usar como veredito |

## Os 15 gates

Contagem de `[CONFIRMAR]`: ocorrências literais no arquivo do template
(incluindo a menção no cabeçalho), conferidas na revisão documental — esta tabela é a contabilidade oficial para
planejar as sessões (total: 196 ocorrências). Gates mais pesados:
2252/1639/2404 (20), 2351 (19) e 2007 (18); mais leves: 805/2251 (3) e
807 (4).

| Gate | Canal | O que prova | Template | Fonte | `[CONFIRMAR]` |
|---|---|---|---|---|---|
| 2613 | owner-dev-usb | segfault WebKitWebProcess no QEMU (loop de boots, um candidato) | [gate-2613.md](gate-2613.md) | roteiro do gate #2613 | 8 |
| 2032 | owner-dev-usb | Supervisor polling stale após First Run no QEMU + Pull controlado | [gate-2032.md](gate-2032.md) | roteiro do gate #2032 | 16 |
| 1932 | owner-dev-usb | First Run gráfico offline e boot sustentado em hardware real | [gate-1932.md](gate-1932.md) | roteiro do gate #1932 | 15 |
| 2005 | owner-dev-usb | pacote assinado offline, sem Git (sessão física USB) | [gate-2005.md](gate-2005.md) | roteiro do gate #2005 | 16 |
| 805 | web-conta | signup/login real da conta OrdaX (cadastro, confirmação, sessão, revogação) | [gate-805.md](gate-805.md) | roteiro do gate #805 | 3 |
| 974 | web-conta | Account Sync Two Client Proof (duas sessões, entrega A → B, tombstone) | [gate-974.md](gate-974.md) | roteiro do gate #974 | 10 |
| 1639 | web-conta | consentimento OAuth 2.1 para MCP em produção (DCR + PKCE, aprovar/negar, revogação) | [gate-1639.md](gate-1639.md) | roteiro do gate #1639 | 20 |
| 2404 | web-conta | E2E autenticado Conta MCP Owner (devices, authority, revogação device-wide) | [gate-2404.md](gate-2404.md) | roteiro do gate #2404 | 20 |
| 2252 | desktop-windows | Windows Desktop: capacidades Native 503, host seguro e E2E físico | [gate-2252.md](gate-2252.md) | roteiro do gate #2252 | 20 |
| 2251 | desktop-windows | Aura local offline no .exe Windows instalado | [gate-2251.md](gate-2251.md) | roteiro do gate #2251 | 3 |
| 2351 | desktop-windows | catálogo verificado da Loja `ready` no Desktop Windows instalado | [gate-2351.md](gate-2351.md) | roteiro do gate #2351 | 19 |
| 2007 | desktop-windows | Spaces: E2E Desktop + lifecycle em produção | [gate-2007.md](gate-2007.md) | roteiro do gate #2007 | 18 |
| 586 | stable-transversal | Stable/MVP physical boot hardening (ciclo físico) | [gate-586.md](gate-586.md) | roteiro do gate #586 | 11 |
| 807 | stable-transversal | smoke físico showcase Profiles Pizzaria/Impressão 3D (Stable) | [gate-807.md](gate-807.md) | roteiro do gate #807 | 4 |
| 2011 | stable-transversal | proteger `main` no GitHub (enforcement administrativo) | [gate-2011.md](gate-2011.md) | roteiro do gate #2011 | 13 |

## Checklists de QA manual por canal

Folhas de sessão que ordenam os gates de um canal numa única sessão;
não são templates de gate, não substituem o recibo de cada molde acima, não
provam gate algum sozinhas e não alteram a contagem dos 15 gates nem o total
de `[CONFIRMAR]` — o veredito continua sendo o de cada recibo.

| Canal | Checklist | Gates cobertos | Fonte | Status |
|---|---|---|---|---|
| stable | [qa-stable.md](qa-stable.md) | 586, 807 (2011 é administrativo, fora do QA manual) | checklist de QA stable | aguardando aprovação do dono |
| web-conta | [qa-web-conta.md](qa-web-conta.md) | 805 → 974 → 1639 → 2404 (blocos A–F, casos `QA-WC-*`) | checklist de QA web-conta | aguardando aprovação do dono |
| desktop-windows | [qa-desktop-windows.md](qa-desktop-windows.md) | 2252 → 2251 → 2351 → 2007 (Spaces por último: muta produção) | checklist de QA desktop-windows | aguardando aprovação do dono |
| owner-dev-usb | [qa-manual-owner-dev-usb.md](qa-manual-owner-dev-usb.md) | 2613 → 2032 → 1932 → 2005 | checklist de QA owner-dev-usb | aguardando aprovação do dono |

## Proveniência e limites

- Corpos dos templates: derivados dos roteiros de gate verificados;
  cabeçalhos normalizados e este índice criados na consolidação da
  revisão documental, sem alteração dos corpos.
- Nenhum gate foi executado por existir este índice: cada sessão exige
  autorização expressa do dono e resolução prévia dos `[CONFIRMAR]` do gate.
- Recibos preenchidos são evidência datada (destino aprovado por sessão, ex.:
  issue do gate ou `docs/evidence/`); não definem comportamento vigente —
  ver a ordem de autoridade em [`../README.md`](../README.md).

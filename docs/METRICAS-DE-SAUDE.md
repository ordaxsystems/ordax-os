# Métricas de saúde do repositório — baseline

Status: **PROPOSTA / BASELINE DATADO — aguardando aprovação do dono.**
Este documento não é autoridade normativa, não cria gate, required check nem
compromisso de coleta. Ele registra, em um só lugar, o baseline medido em
**21/12/2026** sobre o estado publicado então conhecido do repositório e os
limiares propostos para leitura semanal, atualizado pela quarta medição
(v4, mesma data de referência): no estado publicado conhecido o delta
contável contra a medição anterior é zero e nenhuma métrica muda de cor;
a única piora é o estoque de decisões do dono (métrica 3, de 46 para 52).
Valores aqui são fotografia datada:
não substituem o estado vivo (issues, runs e ruleset no GitHub, recibos de
gate e aceite físico), que prevalece sempre que divergir.

## Regras de leitura

1. **Nenhuma métrica sobe por texto.** Issue só sai de BLOCKER com recibo de
   gate; workflow só conta como prova com run verde registrado; documento só
   conta como corrigido quando confere com código/contrato. Edição local não
   publicada, rascunho e molde preenchido não contam.
2. **Recibo > contagem.** Fechar issue, mergear PR ou escrever documento não
   é saúde; saúde é gate verde registrado por canal.
3. **"Sem coleta" é um sinal, não um zero.** Número sem fonte não entra na
   tabela semanal; entra "sem coleta", com o motivo (GitHub, hardware etc.).
4. **Vermelho gera ação nomeada, não reunião.** Cada métrica tem uma ação
   padrão quando estoura o limiar proposto.
5. **Limiares são proposta, não medição.** As cores abaixo leem o baseline
   contra limiares ainda não aprovados nem validados por série histórica.

## Baseline de 21/12/2026 (12 métricas)

Medição por leitura de texto do estado publicado conhecido e do snapshot de
issues então disponível (último `updated_at` em 15/12/2026), sem executar
código, gate ou workflow. "Sem coleta" = depende de estado vivo do GitHub ou
de hardware, fora desta medição.

| # | Métrica | Baseline (21/12/2026) | Cor (limiar proposto) | Limiar proposto (verde / amarelo / vermelho) | Ação padrão se vermelho |
|---|---|---|---|---|---|
| 1 | BLOCKERs abertos + Δ da semana | 15 (transversal 1, owner-dev-usb 4, stable 2, web-conta 4, desktop-windows 4); Δ semanal sem coleta (snapshot único) | Indeterminada | Δ ≤ −1 / Δ = 0 / Δ ≥ +1 ou 2 semanas sem saída | Nomear o BLOCKER do caminho crítico e o próximo recibo dele |
| 2 | BLOCKER mais antigo sem movimento | #807, 81 dias completos sem update no snapshot; 10/15 acima de 28 dias; mediana 43 dias | Vermelho | <14d / 14–28d / >28d | Dono decide: destravar, rebaixar com justificativa ou fatiar |
| 3 | Decisões do dono pendentes | 46 abertas no estoque canônico nesta fotografia datada (recontagens posteriores chegaram a 52 e depois a 56; a contagem viva é a lista de pendências do dono, que prevalece sobre este baseline); núcleo P0 = 8 | Vermelho | P0 = 0 / P0 = 1–2 / P0 ≥ 3 ou P0 >14d | Pacote de decisão de 1 página por P0, com opção recomendada marcada |
| 4 | `main` protegida? merges sem verde | Não provado (última consulta registrada em 14/11/2026); merges da semana sem coleta | Vermelho | Protegida e 0 merges sem verde / protegida com exceção registrada / não protegida ou não provada | Proteger a `main` antes de interpretar qualquer taxa de verde |
| 5 | Verde `area-tests` + `foundation` em 7 dias (%) | Sem coleta (runs no GitHub); denominador: 115 áreas, 22 workflows com gatilho de PR | Indeterminada | ≥95% / 85–95% / <85% ou flaky repetido na mesma área | Área vermelha ganha dono e prazo; flaky vira issue própria |
| 6 | Provas dispatch-only executadas / 14 | Sem coleta de execuções; denominador: 14 workflows só-manuais (+1 dispatch/`workflow_call`) de 38 | Indeterminada | ≥2/semana com recibo / 1 / 0 por 2 semanas | Agendar a prova do canal mais próximo do go/no-go |
| 7 | Aceite físico verde por canal | 0 verde registrado; matrizes prontas, nenhum recibo de aceite | Amarelo | Δ verde ≥ +1/canal ativo / Δ = 0 / item que era verde voltou a vermelho | Regressão física congela a promoção do canal até novo recibo |
| 8 | Segredos novos / itens "REVISAR" abertos | Novos sem coleta (sem scanner de segredos no CI publicado); estoque conhecido: 0 segredo real, 5 "REVISAR" | Amarelo forte | 0 novos e REVISAR = 0 / REVISAR 1–2 / qualquer segredo real | Rotacionar primeiro, investigar depois; nunca colar o valor em issue/relatório |
| 9 | Dependências flutuantes / deprecated | `@supabase/supabase-js` em 3 formas, com `@2` flutuante em 3 functions; 4 pacotes deprecated no lock do desktop, 0 nos demais locks | Vermelho | 0 fora de manifesto / só deprecated conhecidos / nova dependência flutuante | Fixar versão exata no manifesto ou registrar exceção com prazo |
| 10 | Testes órfãos de gate / com skip | 1.495 arquivos de teste; ~794 sem citação nominal e 55 com skip (estoque herdado da auditoria anterior) | Amarelo | Órfãos e skips caindo / estáveis / subindo | Ligar o órfão a uma área ou remover com justificativa; skip sem issue vinculada vira issue |
| 11 | Divergências documento × código abertas | Sem coleta quantitativa — nenhuma fonte fecha o total; só exemplos e correções pontuais (incl. 1 divergência interna conhecida em documento ainda não publicado) | Indeterminada | Caindo / estável / divergência nova em documento canônico | Corrigir o documento ou o código na mesma semana, com dono nomeado |
| 12 | Licença decidida? inputs de terceiros resolvidos /6 | Não decidida (sem `LICENSE`/`COPYING` na raiz, sem campo `license` no `package.json` raiz); 0/6 inputs resolvidos; `PUBLIC_RELEASE_COUNT=0` | Vermelho para release pública | Licença decidida e inputs resolvidos / decisão tomada, resolução em curso / release pública cogitada com item aberto | Travar qualquer publicação até fechar |

## O que não medir toda semana

Linhas de código, número de commits, número de arquivos de teste isolado,
issues fechadas sem recibo e cobertura global sem recorte por área sobem com
atividade, não com saúde, e mascaram o caminho crítico. Quantidade de
rascunhos ou relatórios produzidos também não é métrica do repositório: mede
quem produziu, não o que foi aplicado e provado.

## Ritual semanal proposto (30 min, 1 página)

1. **Coletar (10 min):** preencher as 12 linhas a partir das fontes nomeadas
   (issues/runs/ruleset no GitHub, recibos de gate, matrizes de aceite,
   manifestos/locks, inventário de compliance); sem fonte, "sem coleta".
2. **Comparar (5 min):** Δ contra a semana anterior e contra este baseline;
   destacar só o que mudou de cor.
3. **Decidir (15 min):** no máximo 3 ações da semana, cada uma com dono e
   recibo esperado. O resto espera.
4. **Arquivar:** salvar a página datada junto às evidências, para a série
   histórica existir sem ferramenta nova.

## Decisões do dono (pendentes — registradas, não tomadas aqui)

- **Aprovar (ou cortar) as 12 métricas e os limiares como piloto de 4
  semanas** — recomendação registrada na proposta original: aprovar como
  estão, rodar o ritual arquivando a página datada e só ajustar limiar com
  série real na 5ª semana. Enquanto não aprovado, este documento é baseline
  de referência, não regime vigente.
- Dizer quem faz a coleta viva semanal (métricas 1, 2, 4, 5, 6 e 7 exigem
  GitHub/hardware) e em que dia o ritual acontece.
- Proteger a `main` (métrica 4) e decidir a licença do produto (métrica 12)
  são decisões próprias, com roteiros e opções fora deste documento; nada
  aqui as antecipa.
- **Congelar e publicar (ou segurar) o diff local acumulado** — na v4 ele
  voltou a crescer (216 → 218 arquivos), defasando o pacote de publicação
  anterior; recomendação registrada: congelar, aceitar a última entrada e
  refazer só o delta do pacote. Sem essa decisão, as métricas 4, 5, 6 e 8
  seguem sem coleta e nenhum sinal local vira saúde do repositório.

## Lacunas desta medição

- Estado vivo do GitHub não consultado nesta medição: runs, ruleset atual,
  merges, execuções dispatch e idade real das issues podem divergir do
  snapshot usado.
- Nenhum gate, teste ou workflow foi executado; taxas de verde e aceite
  físico seguem sem coleta.
- Varredura de segredos não refeita (métrica 8 é estoque herdado) e total de
  divergências documento × código (métrica 11) segue sem fonte que o feche.
- Limiares não validados por série histórica; cores são leitura contra a
  proposta, não veredito.

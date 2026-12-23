# Template de evidência — Gate #807 — smoke físico showcase Profiles Pizzaria/Impressão 3D (Stable)

> **Status:** template em branco (canal: stable-transversal). Preencher este arquivo **não** é a prova; a prova é a sessão real executada com autorização expressa do dono, no ambiente indicado no corpo do template. Nenhum campo abaixo afirma resultado de prova que não rodou: valores observados nascem em branco e os únicos valores pré-preenchidos são os esperados citados nas fontes.
> **Como usar:** copiar o corpo abaixo (a partir da linha `---8<---`) para um arquivo novo por execução — nome sugerido: `evidencia-807-<AAAA-MM-DD>-<sha-curto>.md` — e preencher durante a sessão, não de memória depois. Resolver todos os `[CONFIRMAR]` antes de agendar/executar; campo obrigatório em branco ou pendência aberta = incompleto, nunca verde. Nunca registrar senha, token, cookie, código, link de confirmação, chave ou identificador além do mascarado previsto no template.
> **Fonte:** roteiro do gate #807 verificado; cabeçalho normalizado na consolidação da revisão documental, sem alteração do corpo. Se o roteiro-fonte ou o contrato vigente divergir deste texto, prevalece a fonte vigente e este template deve ser atualizado antes do uso.

---8<---
# Recibo do gate #807 — smoke físico showcase Profiles Pizzaria/Impressão 3D (Stable)
<!-- Molde: roteiro do gate #807, a partir do roteiro roteiro do gate #807 / #807. Preencher na sessão física. -->

## 0. Identificação da sessão (preencher ANTES de começar)
- Data: ____/____/________   Hora de início: ______   Hora de fim: ______
- Executor(es): ______________________________________________
- Autorização do dono para usar hardware nesta sessão: [ ] sim (data/hora: ________)  [ ] não -> PARAR
- Hardware (modelo): __________________________________________
- Canal: stable
- Candidato Stable (commit/build exato): ______________________
  - Contém a integração da #874 (4527e27b... ou posterior)? [ ] sim  [ ] não  [ ] não sei -> registrar como lacuna
  - Hash da imagem/build (se houver artefato identificável): ______________________  [ ] N/A
  - Onde a versão/build foi lida na UI/comando: ______________________  [CONFIRMAR caminho oficial]
- Tipo de instalação: [ ] limpa  [ ] atualização  [ ] outra: ____________
- Conta usada: [ ] conta de teste  [ ] conta do dono  (identificador, sem senha/token: ____________)
- Space profissional real selecionado (nome/id, sem segredo): ______________________
- Backup feito antes (se houver dados reais no Space)? [ ] sim (onde: ____________)  [ ] não  [ ] N/A (sem dados reais)
- Estado inicial dos Profiles no Space: Pizzaria [ ] inativo [ ] ativo | Impressão 3D [ ] inativo [ ] ativo
- Meio de captura de tela/foto e logs: ______________________  [CONFIRMAR ferramenta do candidato]

## 1. Pré-checagens de catálogo (roteiro do gate #807 passo 4 — uma vez, antes dos Profiles)
| # | Item | PASS/FAIL/NAO-TESTADO | Evidência (arquivo) | Hora | Observação |
|---|------|-----------------------|---------------------|------|------------|
| 1.1 | Login na Conta concluído | | | | |
| 1.2 | Space profissional real selecionado explicitamente (não automático/herdado) | | | | |
| 1.3 | Pizzaria aparece como disponível/instalável | | | | |
| 1.4 | Impressão 3D aparece como disponível/instalável | | | | |
| 1.5 | developer NÃO aparece como instalável | | | | |
| 1.6 | legal-br NÃO aparece como instalável | | | | |
<!-- 1.5/1.6 FAIL = boundary de promoção furado = vermelho do gate (roteiro do gate #807). -->

## 2. Profile A — pizzaria-br@1 (título canônico esperado: "Pizzaria")
<!-- Repetir integralmente na seção 3 para Impressão 3D (roteiro do gate #807, passos 4-9 e 10). -->
| # | Passo (roteiro do gate #807) | PASS/FAIL/NAO-TESTADO | Evidência (arquivo) | Hora | Observação (o que foi visto, literal) |
|---|-----------------|-----------------------|---------------------|------|--------------------------------------|
| A1 | Ativação por seleção explícita (passo 5) | | | | |
| A2 | Título canônico exibido = "Pizzaria" (passo 5) | | | | título visto: ____________ |
| A3 | Nenhum pedido de privilégio extra/grant inesperado (passo 5) | | | | |
| A4 | Ambiente em uso visível após ativar (passo 5) | | | | |
| A5 | Arquivos abre e permite uso básico (passo 6) | | | | ação feita: ____________ |
| A6 | Notas abre e permite uso básico (passo 6) | | | | ação feita: ____________ |
| A7 | Internet abre e permite uso básico (passo 6) | | | | ação feita: ____________ |
| A8 | Projetos abre e permite uso básico (passo 6) | | | | ação feita: ____________ |
| A9 | Sem capability falsa: nada de PDV/fiscal/delivery/iFood/financeiro completo prometido como funcional (passo 6) | | | | |
| A10 | Marcador criado: gate-807-pizzaria-<data> (passo 6) | | | | onde: ____________ |
| A11 | Reinício completo feito (passo 7) | | | | hora do reinício: ______ |
| A12 | Pós-reinício: Conta + mesmo Space selecionados (passo 8) | | | | |
| A13 | Pós-reinício: Profile Pizzaria ainda ativo/em uso, título canônico (passo 8) | | | | |
| A14 | Pós-reinício: marcador A10 presente (passo 8) | | | | |
| A15 | Pós-reinício: Arquivos/Notas/Internet/Projetos abrem (passo 8) | | | | |
| A16 | Desativação do Profile concluída (passo 9) | | | | |
| A17 | Pós-desativação: dados preservados (marcador/arquivos/notas do Space presentes) (passo 9) | | | | |

## 3. Profile B — impressao-3d-br@1 (título canônico esperado: "Impressão 3D")
| # | Passo (roteiro do gate #807) | PASS/FAIL/NAO-TESTADO | Evidência (arquivo) | Hora | Observação (o que foi visto, literal) |
|---|-----------------|-----------------------|---------------------|------|--------------------------------------|
| B1 | Ativação por seleção explícita (passos 10+5) | | | | |
| B2 | Título canônico exibido = "Impressão 3D" (passos 10+5) | | | | título visto: ____________ |
| B3 | Nenhum pedido de privilégio extra/grant inesperado (passos 10+5) | | | | |
| B4 | Ambiente em uso visível após ativar (passos 10+5) | | | | |
| B5 | Arquivos abre e permite uso básico (passos 10+6) | | | | ação feita: ____________ |
| B6 | Notas abre e permite uso básico (passos 10+6) | | | | ação feita: ____________ |
| B7 | Internet abre e permite uso básico (passos 10+6) | | | | ação feita: ____________ |
| B8 | Projetos abre e permite uso básico (passos 10+6) | | | | ação feita: ____________ |
| B9 | Sem capability falsa: nada de slicer/CAD/controle de impressora/conectores externos prometido como funcional (passos 10+6) | | | | |
| B10 | Marcador criado: gate-807-impressao-3d-<data> (passos 10+6) | | | | onde: ____________ |
| B11 | Reinício completo próprio feito (passos 10+7) | | | | hora do reinício: ______ |
| B12 | Pós-reinício: Conta + mesmo Space selecionados (passos 10+8) | | | | |
| B13 | Pós-reinício: Profile Impressão 3D ainda ativo/em uso, título canônico (passos 10+8) | | | | |
| B14 | Pós-reinício: marcador B10 presente (passos 10+8) | | | | |
| B15 | Pós-reinício: Arquivos/Notas/Internet/Projetos abrem (passos 10+8) | | | | |
| B16 | Desativação do Profile concluída (passos 10+9) | | | | |
| B17 | Pós-desativação: dados preservados (marcador/arquivos/notas do Space presentes) (passos 10+9) | | | | |

## 4. Observações complementares (registrar; obrigatoriedade = decisão do dono)
<!-- Origem: reescrita da issue #807, resíduo/critério item 3. Não estavam como passo numerado em roteiro do gate #807;
     preencher se testado, ou NAO-TESTADO com aceite explícito do dono. -->
| # | Item | PASS/FAIL/NAO-TESTADO | Evidência | Observação |
|---|------|-----------------------|-----------|------------|
| C1 | Troca de conta/Space não herda Profile de outro subject | | | |
| C2 | Profile não exige internet para o uso do smoke | | | |
| C3 | Profile não vira boot-critical (boot normal sem ele / com ele desativado) | | | |
| C4 | Logs do período coletados e revisados (erros/warnings relevantes ou ausência deles) | | | caminho/comando: ____________ [CONFIRMAR] |

## 5. Inventário do recibo (anexos — roteiro do gate #807, "Recibo esperado")
- [ ] Identificação do candidato completa (seção 0: commit/build, canal stable, datas/horas, hardware)
- [ ] Captura/foto datada: lista de Profiles disponíveis (1.3-1.6)
- [ ] Captura/foto datada por Profile: ambiente ativo com título canônico (A4/B4)
- [ ] Captura/foto datada por Profile: apps abertos e/ou marcador criado (A5-A10/B5-B10)
- [ ] Captura/foto datada por Profile: estado pós-reinício (A13-A15/B13-B15)
- [ ] Captura/foto datada por Profile: dados presentes após desativação (A17/B17)
- [ ] Nomes dos marcadores registrados (A10/B10) e presença pós-reinício/pós-desativação conferida
- [ ] Logs do período anexados, ou ausência/indisponibilidade registrada em C4
- [ ] Hash da imagem/build registrado, ou N/A justificado na seção 0
- Pasta/local dos anexos: ______________________________________________
- Limpeza pós-gate (passo 11): [ ] marcadores removidos com autorização  [ ] mantidos como resíduo conhecido: ____________

## 6. Veredito (aplicar a regra, não a impressão — roteiro do gate #807, "Verde / vermelho")
Regra:
- VERDE: todos os itens 1.1-1.6, A1-A17 e B1-B17 = PASS, e inventário (seção 5) completo.
  (C1-C4: PASS ou NAO-TESTADO com aceite explícito do dono registrado abaixo.)
- VERMELHO: qualquer FAIL em 1.x/Ax/Bx — inclui: Profile não aparece/não ativa, exige
  grant/privilégio, título difere do canônico, app não abre/quebra, capability falsa,
  pós-reinício incoerente/marcador sumido, desativação apaga dados, developer/legal-br
  instaláveis. Item obrigatório NAO-TESTADO ou sem evidência = não-verde (tratar como
  vermelho para fins de fechamento até completar).
- PARCIAL: um Profile todo PASS e o outro com FAIL/NAO-TESTADO = VERMELHO para fins de
  fechamento; registrar qual passou (reduz o resíduo da #807 ao Profile que falhou).

- Veredito desta sessão: [ ] VERDE  [ ] VERMELHO  [ ] PARCIAL (passou: ____________ / falhou: ____________)
- Itens FAIL/NAO-TESTADO (ids + passo exato + captura/log): ______________________________________________
- Defeito(s) a registrar/abrir (se vermelho/parcial): ______________________________________________
- Aceites explícitos do dono para NAO-TESTADO (item + data/hora + forma do aceite): ______________________________________________

## 7. Pós-gate (só preencher/executar conforme o veredito, com aprovação do dono)
Se VERDE:
- [ ] Atualização de docs/CURRENT-STATE.md preparada citando esta prova (data, candidato/commit, hardware)
- [ ] Aprovação do dono para publicar CURRENT-STATE e fechar/comentar a #807 (data/hora: ____________)
- [ ] Referência deste recibo registrada na #807 / CURRENT-STATE (onde: ____________)
Se VERMELHO/PARCIAL:
- [ ] CURRENT-STATE NÃO atualizado e #807 NÃO fechada (confirmar: [ ] sim)
- [ ] Recibo do vermelho registrado (passo exato, captura, log, candidato/commit)
- [ ] #807 mantida como BLOCKER stable, resíduo = Profile/item que falhou: ____________
- [ ] Nova tentativa só em candidato novo identificado: ____________

## 8. Assinatura da sessão
- Executor: ______________________  Data/hora: ______________
- Conferência do dono (visto/aceite): ______________________  Data/hora: ______________
- Observações livres (sem segredos/tokens/senhas): ______________________________________________

# Template de evidência — Gate #805 — signup/login real da conta OrdaX (cadastro público, confirmação de e-mail, sessão, logout/revogação, negativos)

> **Status:** template em branco. Preencher este arquivo **não** é a prova; a prova é a sessão real executada com autorização expressa do dono, no ambiente indicado no corpo do template. Nenhum campo abaixo afirma resultado de prova que não rodou: valores observados nascem em branco e os únicos valores pré-preenchidos são os esperados citados nas fontes.
> **Como usar:** copiar o corpo abaixo (a partir da linha `---8<---`) para um arquivo novo por execução — nome sugerido: `evidencia-805-<AAAA-MM-DD>-<sha-curto>.md` — e preencher durante a sessão, não de memória depois. Resolver todos os `[CONFIRMAR]` antes de agendar/executar; campo obrigatório em branco ou `[CONFIRMAR]` aberto = incompleto, nunca verde. Nunca registrar senha, token, cookie, código, link de confirmação, chave ou identificador além do mascarado previsto no template.
> **Fonte:** roteiro do gate #805 verificado. Se o roteiro-fonte ou o contrato vigente divergir deste texto, prevalece a fonte vigente e este template deve ser atualizado antes do uso.

---8<---
# Recibo do gate #805 — signup/login real da conta OrdaX
Roteiro de origem: roteiro do gate #805 (fases A–F, passos 1–26). Uma execução = um recibo.

## 0. Autorização e [CONFIRMAR] resolvidos ANTES da sessão
- [ ] Autorização expressa do dono registrada (quem/quando/como): ____________
      (nomeia: publicar Privacidade/Termos finais + virar PUBLIC_WEB_REGISTRATION_ENABLED;
       autorização genérica NÃO serve — roteiro do gate #805 pré-condição 1)
- [ ] URLs públicas de Privacidade e Termos + mecanismo de publicação: ____________
- [ ] Onde o aceite das versões é registrado (conta/log/nenhum): ____________
      (se "nenhum": registrar como lacuna, não como PASS — roteiro do gate #805 passo 3)
- [ ] Commit candidato do site/gateway (SHA): ____________
      (o commit 5de0245 citado em #805 é só leitura local, não candidato aprovado)
- [ ] Ambiente: ( ) produção  ( ) staging same-origin equivalente: ____________
      (localhost NÃO serve como prova final — roteiro do gate #805 pré-condição 4)
- [ ] Executor(es) e credenciais de admin a usar (sem valores): ____________
- [ ] Conta de prova dedicada (e-mail mascarado): ____________
      Senha forte gerada p/ o gate (mín. 12 caracteres), guardada em: ____________
      (nunca conta pessoal do dono nem reutilizada — roteiro do gate #805 pré-condição 5)
- [ ] Janela de baixo tráfego combinada: ____________
- [ ] Mecanismo EXATO de virada da flag (comando/painel, quem, propagação): ____________
- [ ] Procedimento EXATO de reversão p/ PUBLIC_WEB_REGISTRATION_ENABLED=false: ____________
      (sem reversão rápida conhecida, NÃO habilitar — roteiro do gate #805 riscos)
- [ ] Como ler flag efetiva em produção sem expor segredo: ____________
- [ ] Domínio público exato + rotas de conta: ____________
- [ ] Telas/campos do provider p/ política (password floor, confirmação, allowlist, HIBP): ____________
- [ ] Onde o rate-limit é definido e qual o valor (cadastro/login): ____________
- [ ] URL e caminho de navegação p/ Criar conta / Continuar sem conta: ____________
- [ ] Remetente esperado do e-mail de confirmação + prazo do link: ____________
- [ ] O que a UI mostra como prova de sessão ativa: ____________
- [ ] Método de reuso de sessão pós-logout a testar (sem expor cookie/token): ____________
- [ ] Senha vazada de teste combinada p/ HIBP (sem credencial real): ____________
- [ ] Mensagem esperada de login com senha errada (sem revelar existência): ____________
- [ ] Comportamento aprovado p/ cadastro repetido com mesmo e-mail: ____________
- [ ] Nº de tentativas/janela p/ provar rate-limit (não além do necessário): ____________
- [ ] Método aprovado de teste de origem estranha (nenhum teste contra terceiros): ____________
- [ ] Quem decide manter/reverter a flag e em que prazo após o E2E: ____________
- [ ] Destino combinado da conta de prova (manter identificada/remover via admin): ____________
- [ ] Destino oficial deste recibo (issue #805/repo/pasta de evidências): ____________
      (até confirmar: guardar junto aos resultados da fábrica e citar o caminho — roteiro do gate #805)

REGRA: qualquer [ ] acima vazio no dia = FAIL de pré-voo. Parar, não virar flag.

## 1. Identificação da execução
- Data/hora de início (com fuso): ____________  Fim: ____________
- Executor: ____________  Acompanhante/revisor: ____________
- Ambiente e domínio: ____________
- Commit implantado do site: ____________
- Versão da Edge Function ordax-account-gateway em produção: ____________
      (snapshot citava v19 em #805; registrar a vigente, não a do snapshot)

## 2. Fase A — Legal (passos 1–3 de roteiro do gate #805)
| # | Item | Esperado | Observado | PASS/FAIL | Evidência (arquivo) |
|---|------|----------|-----------|-----------|---------------------|
| A1 | Privacidade final publicada | imutável, versão+data efetiva visíveis | URL: ____ versão: ____ data: ____ | ____ | ____ |
| A2 | Termos finais publicados | imutável, versão+data efetiva visíveis | URL: ____ versão: ____ data: ____ | ____ | ____ |
| A3 | Hash SHA-256 Privacidade | conteúdo canônico definido na seção 0 | hash: ____________ | ____ | ____ |
| A4 | Hash SHA-256 Termos | conteúdo canônico definido na seção 0 | hash: ____________ | ____ | ____ |
| A5 | Cadastro referencia essas versões | link/aceite aponta p/ A1/A2, não rascunho | ____ | ____ | ____ |
| A6 | Registro do aceite | conforme seção 0 (ou lacuna declarada) | ____ | ____ | ____ |

FAIL em qualquer linha A = VERMELHO; não prosseguir p/ virada de flag.

## 3. Fase B — Pré-voo do deployment (passos 4–9 de roteiro do gate #805)
### 3.1 Flags efetivas ANTES da virada (passo 5)
| Flag | Esperado antes | Observado em produção | PASS/FAIL |
|------|----------------|------------------------|-----------|
| PUBLIC_SITE_ACCOUNT_ENABLED | conferir (fonte: false em source) | ____ | ____ |
| ACCOUNT_REGISTRATION_ENABLED | conferir (fonte: false em source) | ____ | ____ |
| PUBLIC_WEB_AUTH_ENABLED | true | ____ | ____ |
| PUBLIC_WEB_REGISTRATION_ENABLED | false (antes da virada) | ____ | ____ |
| ACCOUNT_CLOSE_ENABLED | false | ____ | ____ |
| ACCOUNT_RECOVERY_REQUEST_ENABLED | false | ____ | ____ |
| ACCOUNT_RECOVERY_COMPLETION_ENABLED | false | ____ | ____ |
(Fonte dos esperados: #805, index.ts:62-89 do clone local; divergência = FAIL.)

### 3.2 Deployment e provider (passos 6–8)
| # | Item | Esperado | Observado | PASS/FAIL | Evidência |
|---|------|----------|-----------|-----------|-----------|
| B1 | HTTPS + same-origin | site e chamadas de conta mesma origem, sem mixed content | ____ | ____ | ____ |
| B2 | CORS origem estranha | sem CORS permissivo p/ origem estranha | ____ | ____ | ____ |
| B3 | Password floor do provider | mínimo 12 caracteres | ____ | ____ | ____ |
| B4 | Confirmação de e-mail | ligada | ____ | ____ | ____ |
| B5 | Redirect allowlist | só URLs do próprio site (listar) | ____ | ____ | ____ |
| B6 | Leaked-password/HIBP | ativo | ____ | ____ | ____ |
| B7 | Rate-limit configurado | valor da seção 0, p/ cadastro e login | ____ | ____ | ____ |
| B8 | IP visto pelo gateway | IP real do cliente, não do proxy (mascarado no recibo) | ____ | ____ | ____ |
| B9 | Captura do painel do provider | anexada, sem segredos | ____ | ____ | ____ |

### 3.3 Ponto de decisão (passo 9)
- [ ] Todas as linhas das seções 2, 3.1 e 3.2 = PASS → prosseguir p/ Fase C.
- [ ] Algum FAIL → PARAR. Veredito: VERMELHO de pré-voo. Nenhuma flag virada.
      Motivo/evidência: ____________  Próxima ação e responsável: ____________

## 4. Fase C — Virada controlada (passos 10–11 de roteiro do gate #805)
| # | Item | Registro | PASS/FAIL |
|---|------|----------|-----------|
| C1 | Autorização expressa p/ esta virada conferida (seção 0) | quem/quando: ____ | ____ |
| C2 | Somente PUBLIC_WEB_REGISTRATION_ENABLED habilitado | mecanismo: ____ executor: ____ | ____ |
| C3 | Recuperação/encerramento NÃO virados | flags reconferidas: ____ | ____ |
| C4 | Horário da virada (com fuso) | ____ | ____ |
| C5 | Flag efetiva em produção após propagação | observado: ____ horário: ____ | ____ |

## 5. Fase D — E2E feliz, conta de prova (passos 12–17 de roteiro do gate #805)
Perfil de navegador limpo (novo/sem cookies) em D1 e D6.
| # | Etapa | Horário (fuso) | Resultado observado | PASS/FAIL | Evidência |
|---|-------|----------------|---------------------|-----------|-----------|
| D1 | Cadastro aceitando Privacidade/Termos da Fase A | ____ | ____ | ____ | captura: ____ |
| D2 | E-mail de confirmação recebido (remetente esperado) | envio: ____ recebimento: ____ | ____ | ____ | captura s/ link: ____ |
| D3 | Confirmação concluída pelo link (link NÃO colado aqui) | ____ | ____ | ____ | captura: ____ |
| D4 | Sessão ativa; identidade exibida = conta de prova | ____ | ____ | ____ | captura: ____ |
| D5 | Logout + revogação: área de conta cai p/ deslogado E reuso da sessão antiga NÃO autentica | ____ | método: ____ resultado: ____ | ____ | captura: ____ |
| D6 | Login novo e-mail/senha; sessão nova funcional | ____ | ____ | ____ | captura: ____ |
| D7 | "Continuar sem conta" em perfil limpo, sem exigir cadastro p/ uso local/download | ____ | caminho: ____ | ____ | captura: ____ |

FAIL em qualquer D = VERMELHO (sessão sobrevivendo ao logout ou auth parcial
é vermelho por definição — roteiro do gate #805). Ir direto à seção 7 (reversão).

## 6. Fase E — Negativos fail-closed (passos 18–23 de roteiro do gate #805)
| # | Teste | Esperado | Observado | PASS/FAIL | Evidência |
|---|-------|----------|-----------|-----------|-----------|
| E1 | Senha < 12 caracteres no cadastro | recusada, mensagem clara, sem criar conta | ____ | ____ | ____ |
| E2 | Senha vazada conhecida (teste da seção 0) | recusada por HIBP/leaked-password | ____ | ____ | ____ |
| E3 | Login com senha errada | falha sem revelar se e-mail existe, sem sessão | mensagem: ____ | ____ | ____ |
| E4 | Cadastro repetido, mesmo e-mail | sem 2ª conta, sem vazar além do aprovado | ____ | ____ | ____ |
| E5 | Rate-limit: tentativas até o limite (seção 0) | bloqueio/throttling; IP real no log (mascarado) | tentativas: ____ resultado: ____ | ____ | log sanitizado: ____ |
| E6 | Chamada de conta de origem estranha | recusada (same-origin/CSRF) | método: ____ resultado: ____ | ____ | ____ |

Negativo aceito (E1–E6 sem recusa/bloqueio) = VERMELHO.

## 7. Fase F — Encerramento (passos 24–26 de roteiro do gate #805)
- Decisão do dono: ( ) manter cadastro habilitado  ( ) reverter p/ false
  Quem decidiu: ____________  Quando (com fuso): ____________
- Se reverter: horário da reversão: ____________  flag efetiva reconferida: ____________
- Destino da conta de prova executado: ____________
  (remoção, se houver, é ação admin registrada — NÃO é prova de encerramento
   self-service, que segue ACCOUNT_CLOSE_ENABLED=false — roteiro do gate #805 passo 25)
- Proposta de atualização do corpo da #805 preparada (avanço + este recibo),
  SEM fechar a issue: ( ) sim, caminho: ____________  ( ) não, motivo: ____

## 8. Inventário de evidências anexadas
| Arquivo | O que prova (seção/linha) | SHA-256 | Sanitizado? (sem senha/token/link/cookie/chave) |
|---------|---------------------------|---------|--------------------------------------------------|
| ____ | ____ | ____ | ( ) sim |
| ____ | ____ | ____ | ( ) sim |
| ____ | ____ | ____ | ( ) sim |
(adicionar linhas; captura com segredo visível = descartar e refazer, não anexar)

## 9. Veredito (calculado)
- Linhas obrigatórias PASS: ____ / total: ____   FAILs: listar ____________
- [ ] VERDE — todas PASS. Próximo passo: manter/reverter conforme seção 7;
      atualizar corpo da #805 com o recibo SEM fechá-la; abrir um a um os
      gates de recuperação, exportação e encerramento; depois a prova
      credentialled de nuvem da #974 (roteiro do gate #805; #805).
- [ ] VERMELHO — algum FAIL (inclui pré-voo). Próximo passo: reverter
      PUBLIC_WEB_REGISTRATION_ENABLED=false de imediato (se foi virada),
      registrar etapa exata da falha com evidência sanitizada, manter #805
      como BLOCKER, corrigir na origem e remarcar; não repetir no mesmo dia
      sem causa identificada (roteiro do gate #805).
- O que este veredito NÃO prova (não anunciar "Conta pronta" só com isto):
  recuperação, exportação, encerramento, troca de conta sem vazamento,
  OOBE/Conta Native, nuvem mínima #974 (roteiro do gate #805 riscos; #805).
- Validade: commit/deployment/versão do gateway das seções 1 e 4; troca
  posterior de flag, provider ou documento legal invalida a parte afetada.
- Assinatura do executor: ____________  Data/hora (fuso): ____________
- Ciência do dono: ____________  Data/hora (fuso): ____________

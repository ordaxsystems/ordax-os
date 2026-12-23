# Checklist de QA manual — canal web-conta

> **Status:** roteiro em branco, aguardando aprovação do dono. Este checklist
> **não** é a prova de nenhum gate e nada aqui foi executado: a evidência de
> cada gate é o template correspondente preenchido na sessão autorizada —
> [gate-805.md](gate-805.md), [gate-974.md](gate-974.md),
> [gate-1639.md](gate-1639.md) e [gate-2404.md](gate-2404.md). Marcar `PASS`
> neste checklist sem o recibo do template não prova o gate, não fecha issue,
> não liga gate/flag e não promove UI.
> **Como usar:** uma rodada = um candidato/deployment identificado + os quatro
> templates copiados para arquivos novos (ver [README.md](README.md)). Resolver
> todos os `[CONFIRMAR]` de um bloco antes de começá-lo; item em branco, não
> conferido ou com `[CONFIRMAR]` aberto = FAIL/incompleto, nunca "amarelo".
> Nunca registrar senha, token, código de autorização, `code_verifier`, link
> de confirmação, cookie, bearer ou valor de secret/env — só presença/nomes,
> status, claims mascaradas e hashes.
> **Fonte:** checklist de QA web-conta verificado (fusão dos templates
> roteiro do gate #805/roteiro do gate #974/roteiro do gate #1639/roteiro do gate #2404 e da matriz de aceite web-conta). Se o
> roteiro-fonte ou o contrato vigente divergir deste texto, prevalece a fonte
> vigente e este checklist deve ser atualizado antes do uso.

Ordem de execução do canal: #805 (cadastro/login) → #974 (Account Sync Two
Client Proof) → #1639 (consentimento OAuth 2.1 para MCP) → #2404 (Conta MCP
Owner: devices/authority/revogação). Superfície web citada:
`site/public/cadastro/`, `site/public/login/`, `site/public/conta/`,
`site/public/privacidade/`, `site/public/termos/`, `site/public/recuperar/` e
handlers `site/api/oauth-consent.mjs`/`site/api/account-proxy.mjs` — a
existência dessas páginas no repositório não é prova em produção.

## Como usar (testador)
1. Uma rodada = um candidato/deployment identificado + os quatro templates de gate copiados para arquivos novos (nomes propostos nos próprios templates, ex. `gate-805-AAAA-MM-DD-recibo.md` em roteiro do gate #805). Este checklist aponta para o template; quem guarda a prova é o template.
2. Resolver todos os `[CONFIRMAR]` do bloco antes de começar o bloco; `[CONFIRMAR]` aberto no dia = parar no pré-voo, registrar FAIL e não mutar nada (roteiro do gate #805 passo 9; roteiro do gate #1639; roteiro do gate #2404).
3. Marcar `PASS`/`FAIL`/`N/A-justificado` por caso no momento da conferência, com horário (com fuso) e nome da evidência sanitizada. `N/A` sem justificativa escrita = FAIL.
4. Nunca colar em checklist, print ou recibo: senha, token (access/refresh), código de autorização, `code_verifier`, link de confirmação, cookie, bearer, chave do provider ou valor de secret/env — só presença/nomes, status, claims mascaradas e hashes (roteiro do gate #805, roteiro do gate #974, roteiro do gate #1639, roteiro do gate #2404). Vazou = parar, não anexar, tratar como incidente e pedir rotação ao dono (roteiro do gate #974, roteiro do gate #1639).
5. Contas/dispositivos só de prova dedicados; nunca conta pessoal do dono nem de usuário de produção; revogação só em PC descartável/reativável (roteiro do gate #805, roteiro do gate #974, roteiro do gate #1639, roteiro do gate #2404).
6. Achou FAIL: parar o bloco, preservar evidência sanitizada da etapa exata, abrir registro de defeito (modelo no fim) e não repetir mutação às cegas — em especial revogação com resposta ambígua, que se resolve reconsultando antes (roteiro do gate #2404; matriz de aceite web-conta "Se vermelho").

## Critérios de entrada e saída da rodada
- **Entrada (todos obrigatórios):** autorização expressa do dono por ato (publicar legal + virar flag #805; prova credentialled #974; DCR/config + E2E produção #1639; revogação real de PC-A #2404), candidato/versões registrados, contas de prova prontas, destino dos recibos definido (matriz de aceite web-conta Bloco 0; templates templates de gate seção 0 de cada um). Falta qualquer um = rodada não começa.
- **Saída verde:** todos os casos obrigatórios PASS na mesma rodada/deployment + os quatro recibos de gate completos e sanitizados + tabela de veredito do canal (matriz de aceite web-conta item 5.1). Verde parcial se anuncia como parcial, com o que ele **não** prova: recuperação/exportação/encerramento (#805), 16 gates restantes (#974), pareamento/Full Access (#1639), ativação/Project grants (#2404) (roteiro do gate #805, roteiro do gate #974, roteiro do gate #1639, roteiro do gate #2404).
- **Saída vermelha:** qualquer FAIL obrigatório = bloco vermelho, reversão do que foi virado só para o gate (flag de cadastro, cliente/grant de prova) e issue segue BLOCKER (matriz de aceite web-conta).

## Bloco A — Preparação da rodada (antes de qualquer mutação)
| ID | Caso (passo do testador) | Esperado | Evidência |
|---|---|---|---|
| QA-WC-A1 | Registrar data/hora com fuso, executor, ambiente e autorização do dono por ato | Autorização nomeia cada ato; genérica não serve (roteiro do gate #805 seção 0) | Cabeçalho dos 4 recibos |
| QA-WC-A2 | Identificar candidato: commit/deployment do site, versão da Edge Function `ordax-account-gateway`, SHA do disparo #974, deploy de produção (não preview) com `/oauth/consent`, versões do Worker `ordax-mcp` e do Account Gateway | Versões confirmáveis e anotadas; divergência de snapshot (gateway v19 em roteiro do gate #805 × referência v24 em roteiro do gate #2404) resolvida contra o vigente | Cabeçalho de cada recibo (matriz de aceite web-conta item 0.3) |
| QA-WC-A3 | Confirmar contas de prova dedicadas (cadastro #805, não-admin #974, OAuth #1639, Owner #2404) e PC-A descartável/PC-B controle | Nenhuma conta pessoal/produção envolvida | Registro sem identificadores sensíveis |
| QA-WC-A4 | Varrer os `[CONFIRMAR]` dos 4 templates e fechar ou declarar bloqueio | Zero `[CONFIRMAR]` essencial aberto ao iniciar cada bloco | Lista resolvida anexa |
| QA-WC-A5 | Definir destino oficial dos recibos e ferramenta de hash SHA-256 | Destino escrito antes; nada publicado sem revisão de sanitização | Cabeçalho (matriz de aceite web-conta itens 0.4/5.2) |

## Bloco B — Cadastro e login reais (#805, template roteiro do gate #805, Fases A–F)
Estado de partida conhecido, não prova: gateway `ordax-control-plane` ACTIVE_HEALTHY, `PUBLIC_WEB_AUTH_ENABLED=true` em source, cadastro/recuperação/encerramento desativados até a virada autorizada (roteiro do gate #805).
| ID | Caso | Esperado | Evidência |
|---|---|---|---|
| QA-WC-B1 | Abrir Privacidade e Termos publicados (`site/public/privacidade/`, `site/public/termos/` no clone) e conferir versão/data efetiva e imutabilidade | Documentos finais versionados; tela de cadastro referencia exatamente essas versões; onde o aceite é registrado está declarado (se "nenhum", lacuna, não PASS) | URL, versão, data, hash SHA-256 de cada documento (roteiro do gate #805 Fase A) |
| QA-WC-B2 | Pré-voo: conferir flags efetivas em produção antes da virada (`PUBLIC_WEB_REGISTRATION_ENABLED=false`, recuperação/encerramento `false`, auth `true`) e política do provider (senha ≥12, confirmação de e-mail, redirect allowlist, HIBP) | Sem divergência; qualquer divergência = parar, não virar flag (roteiro do gate #805 passo 9) | Flags antes + capturas sem segredos |
| QA-WC-B3 | Virada controlada: habilitar só `PUBLIC_WEB_REGISTRATION_ENABLED` pelo mecanismo oficial, com autorização registrada | Só cadastro virado; recuperação/encerramento seguem desligados | Flag depois + horário (roteiro do gate #805 Fase C) |
| QA-WC-B4 | E2E feliz em navegador limpo: criar conta de prova aceitando o legal → e-mail de confirmação → concluir pelo link (sem colar link/token) → sessão ativa com identidade da conta de prova | Fluxo completo sem intervenção fora do fluxo | Linha do tempo + capturas, e-mail mascarado (roteiro do gate #805 Fase D) |
| QA-WC-B5 | Logout e reuso: sair, confirmar área de conta deslogada e que a sessão antiga não reautentica; login de novo | Sessão revogada no logout; novo login funcional | Capturas dos estados (roteiro do gate #805 Fase D) |
| QA-WC-B6 | "Continuar sem conta" em perfil limpo | Segue first-class, sem forçar cadastro | Captura (roteiro do gate #805) |
| QA-WC-B7 | Negativos: senha <12; senha vazada (HIBP); login com senha errada; cadastro repetido; rate-limit até o limite combinado; origem estranha (same-origin/CSRF) | Todos recusados/bloqueados sem vazar existência de conta além do aprovado; rate-limit com IP real do cliente | Resultado por negativo, IP mascarado (roteiro do gate #805 Fase E) |
| QA-WC-B8 | Encerramento: decisão registrada do dono manter/reverter a flag e destino da conta de prova | Flag nunca aberta sem decisão; conta sem órfã | Decisão, autor, horário (roteiro do gate #805 Fase F) |

Fora do bloco B (não testar como verde): recuperação de senha, exportação e encerramento de conta seguem fail-closed (`ACCOUNT_RECOVERY_*=false`, `ACCOUNT_CLOSE_ENABLED=false`); a página `site/public/recuperar/` existir no clone não é prova do gate (roteiro do gate #805).

## Bloco C — Account Sync Two Client Proof (#974, template roteiro do gate #974)
QA manual aqui é observar e conferir, não rodar script local: o operador dispara o workflow e confere o receipt campo a campo (roteiro do gate #974).
| ID | Caso | Esperado | Evidência |
|---|---|---|---|
| QA-WC-C1 | Pré-condições: conta dedicada não-admin válida p/ login por senha; secrets só como GitHub encrypted repository secrets `ORDAX_PROOF_ACCOUNT_EMAIL`/`ORDAX_PROOF_ACCOUNT_PASSWORD` (presença sim/não, nunca valores); SHA candidato com `.github/workflows/account-sync-two-client-proof.yml` | Tudo confirmado antes; falta = não disparar | Registro do operador (roteiro do gate #974 seção 0) |
| QA-WC-C2 | Disparo único manual de `Account Sync Two Client Proof`, sem inputs e sem colar credenciais; aguardar sem re-disparar em paralelo | Run concluído no SHA registrado; secret ausente/falha/timeout = parar, sem conta alternativa | Data/hora, operador, SHA, link/ID do run |
| QA-WC-C3 | Baixar artefato `account-sync-two-client-proof-<github.sha>` dentro da retenção de 14 dias e conferir `account-sync-two-client-proof.json` sem editar: `status:"pass"`, `proof_scope:"two-independent-sessions-same-account"`, `proof_object_tombstoned:true`, `credentials_persisted:false`, `account_identifier_recorded:false`, `sensitive_auth_material_recorded:false`, `delete_cursor > create_cursor`, `source_commit` = SHA disparado, ausência de `email`/`password`/`access_token`/`refresh_token`/`cookie` | Todos os campos batem e zero material sensível; divergência = FAIL, receipt não se "corrige" | Arquivo + hash; log com `ACCOUNT_SYNC_TWO_CLIENT_RECEIPT=PASS_SANITIZED` (roteiro do gate #974) |
| QA-WC-C4 | Registrar escopo do verde e propor marcar só o gate multi-sessão | Verde = 1 de 17 gates; rollout/cadastro público seguem desligados | Proposta registrada, sem fechar issue (roteiro do gate #974) |

## Bloco D — Consentimento OAuth 2.1 para MCP (#1639, template roteiro do gate #1639)
| ID | Caso | Esperado | Evidência |
|---|---|---|---|
| QA-WC-D1 | Conferir deploy de produção de `ordax.com.br` (não preview), envs do issuer presentes (só nomes) e config salva no Supabase canônico: OAuth Server ativo, Site URL `https://ordax.com.br`, Authorization Path `/oauth/consent`, DCR público habilitado e salvo | Produção + config coerente; rota só em preview/404 ou DCR desabilitado = FAIL | Commit/deploy, host do issuer sem chave, print sanitizado (roteiro do gate #1639 seção 1) |
| QA-WC-D2 | Discovery: obter `<issuer>/.well-known/oauth-authorization-server` e conferir endpoints e `code_challenge_methods_supported` com `S256` | Metadata coerente com D1 | Status + JSON público |
| QA-WC-D3 | Fail-closed sem fluxo: `GET /oauth/consent` sem `authorization_id` e com `authorization_id` inválido | 400/erro sem Aprovar habilitado, sem criar conta; headers `Cache-Control: no-store` e `Referrer-Policy: no-referrer`; 503 não forçado em produção (só preview/staging autorizado, senão declarar) | Saídas `curl -i` status+headers (roteiro do gate #1639 seção 2) |
| QA-WC-D4 | E2E aprovar: registrar cliente DCR descartável com `redirect_uri` exata, fluxo PKCE S256, login com conta de prova sem criação automática, tela com cliente/escopos coerentes, Aprovar → callback exato → tokens → chamada MCP read-only `ordax_session` | 200 → callback exato → tokens esperados → read-only OK; registrar presença/`state`, nunca o código | Status/prints sanitizados, claims mascaradas (roteiro do gate #1639 seções 3–4) |
| QA-WC-D5 | E2E negar: nova autorização, Negar | Callback de erro esperado na URI exata, zero tokens, zero grant | Print/status + evidência de ausência (roteiro do gate #1639 seção 5) |
| QA-WC-D6 | Refresh e revocation: refresh + nova `ordax_session`; revogar e provar que access token e refresh falham | Refresh OK; pós-revogação falha | Status de cada operação (roteiro do gate #1639 seção 6) |
| QA-WC-D7 | Sem PC automático e limpeza: consentimento não pareou/liberou PC; remover cliente DCR de prova e grant residual | Sem acesso automático; resíduos registrados | Declaração/evidência + lista de limpeza (roteiro do gate #1639 seção 7) |

## Bloco E — Conta MCP Owner: devices/authority/revogação (#2404, template roteiro do gate #2404)
Fora do bloco: ativação `POST /account/mcp/device-activate` e a rota superseded `POST /account/mcp/revoke`, que deve seguir inexistente/rejeitada (roteiro do gate #2404).
| ID | Caso | Esperado | Evidência |
|---|---|---|---|
| QA-WC-E1 | Pré-voo: versões publicadas (Worker `ordax-mcp`, Account Gateway) e gates `ORDAX_MCP_OWNER_DEVICE_GRANT_ENABLED`/`ORDAX_MCP_OWNER_PROJECT_GRANT_ENABLED` desligados até prova e aprovação | Coerente; versão não confirmável ou gate ligado sem aprovação = parar antes de mutar | Versões, gates, ambiente/URL (roteiro do gate #2404 seção 1) |
| QA-WC-E2 | Linha de base: sessão Owner dedicada; `GET /account/mcp/devices` (schema `ordax.owner-mcp-devices/1`, ≤200 dispositivos, `cache-control: no-store, max-age=0`, ≤64 KiB, PC-A e PC-B presentes); `GET /account/mcp/authority?device_id=<UUID>` de A e B | Inventário/authority conforme contrato; presença online não é grant | Transcrição sanitizada antes (roteiro do gate #2404) |
| QA-WC-E3 | Fail-closed: sem sessão e de origem não confiável, `GET /account/mcp/devices` não vaza inventário; sessão expirada se houver método aprovado, senão registrar "não exercitado" | Nenhum dado/sucesso indevido | Status/erro de cada caso |
| QA-WC-E4 | Revogar PC-A device-wide via UI publicada com confirmação explícita (`POST /account/mcp/device-revoke` p/ o `device_id` exato); resposta ambígua = reconsultar, não repetir | Revogação aceita p/ A exato | Horário + resposta sanitizada |
| QA-WC-E5 | Reconsulta e isolamento: devices sem A e com B; authority de A encerrada; authority de B idêntica à linha de base | A sumiu, B e clients de B intactos | Antes/depois comparados |
| QA-WC-E6 | Rota proibida e encerramento: `POST /account/mcp/revoke` não oferecido pela UI nem aceito same-origin (sem disparar mutação); logout; nenhum gate ligado nem UI promovida | Rota inexistente/rejeitada; verde não liga gate nem fecha #2404 | Registro da conferência (roteiro do gate #2404) |

## Bloco F — Transversais de QA manual (complementar, não é gate)
Estes casos não constam como critério dos templates de gate; são QA complementar sobre a superfície do clone (`site/public/cadastro|login|conta|privacidade|termos|recuperar/`) e só entram na rodada se o dono aprovar o escopo — FAIL aqui vira defeito registrado, não reprova sozinho um gate, salvo se revelar vazamento/fail-open (aí é FAIL do bloco correspondente).
| ID | Caso | Esperado |
|---|---|---|
| QA-WC-F1 | Navegação cadastro ↔ login ↔ conta ↔ privacidade/termos sem beco sem saída nem link quebrado | Todos os destinos respondem e voltam |
| QA-WC-F2 | Formulários: campos obrigatórios vazios, e-mail malformado, colar senha, voltar/avançar do navegador no meio do fluxo | Erro claro sem criar conta/sessão parcial; sem "fingir login" (matriz de aceite web-conta regra 3) |
| QA-WC-F3 | Janela estreita/mobile e zoom 200% nas telas de cadastro/login/conta/consentimento | Sem corte de botão Aprovar/Negar nem de texto legal |
| QA-WC-F4 | Teclado: Tab/Enter/Esc nos fluxos de login e consentimento; foco visível | Fluxo completável sem mouse; Negar alcançável |
| QA-WC-F5 | Sessão expirada com a aba aberta e recarregar página de conta | Volta p/ deslogado sem exibir dado da conta |

## Registro de defeito (modelo mínimo)
`ID do caso | bloco/gate | severidade (bloqueante = fail-open/vazamento/perda de isolamento; maior = fluxo feliz quebrado; menor = cosmético) | passos p/ reproduzir | esperado × obtido | evidência sanitizada (arquivo+hash) | candidato/deployment | estado (aberto/corrigido/re-testado no novo candidato)`. Re-teste de FAIL reexecuta o bloco inteiro no novo candidato, não só o caso falho (matriz de aceite web-conta "Se vermelho").

## Rastreabilidade (cobertura das fontes)
- roteiro do gate #805 (26 passos, Fases A–F) → Bloco B (B1=A, B2=B, B3=C, B4–B6=D, B7=E, B8=F).
- roteiro do gate #974 (identificação, execução, receipt campo a campo, veredito) → Bloco C.
- roteiro do gate #1639 (seções 1–7 do template) → Bloco D (D1–D2=§1, D3=§2, D4=§3–4, D5=§5, D6=§6, D7=§7).
- roteiro do gate #2404 (passos 1–13, 7 itens de verde) → Bloco E.
- matriz de aceite web-conta (ordem do canal, Bloco 0, veredito 5.1, regra do vermelho) → critérios de entrada/saída e Bloco A.
- Clone somente leitura `repo-ordax-os/site/public/{cadastro,login,conta,privacidade,termos,recuperar}/` e `site/api/{oauth-consent,account-proxy}.mjs` → superfície do Bloco F e existência das telas citadas (existência no clone não é prova em produção).

## Decisões pendentes do dono (registradas, não resolvidas por este checklist)

- Aprovar este checklist como roteiro do testador e decidir se o Bloco F
  (QA complementar) entra na rodada ou fica como backlog de QA.
- Autorizações expressas por ato: publicar legal final + virar
  `PUBLIC_WEB_REGISTRATION_ENABLED` e manter/reverter depois (#805); prova
  credentialled e secrets de prova (#974); habilitar/salvar DCR e config no
  Supabase canônico + E2E em produção (#1639); revogação real de PC-A e,
  depois do recibo, promover UI/ligar gates `ORDAX_MCP_OWNER_*` (#2404).
- Fornecer contas de prova dedicadas, PC-A/PC-B, cliente DCR/`redirect_uri`
  de prova e escopos esperados; resolver os `[CONFIRMAR]` herdados dos
  templates e definir o destino oficial dos recibos.
- Decidir sobre 503 não forçado em produção (#1639) e sessão expirada não
  exercitada se sem método aprovado (#2404).
- Após verde: autorizar anexo dos recibos, atualização/fechamento de
  #805/#974/#1639/#2404 e abertura dos gates seguintes.

## Lacunas (o que este checklist não prova)

- Nenhum estado vivo de produção, Supabase, Vercel ou GitHub foi provado ao
  escrever este roteiro; flags, versões (snapshot do gateway divergia:
  v19 × v24), DCR e gates devem ser reconferidos no pré-voo de cada bloco.
- Verde nos quatro blocos prova só esses quatro gates, no candidato
  registrado: não prova recuperação/exportação/encerramento (#805), os
  outros 16 gates do #974, pareamento/Full Access (#1639) nem
  ativação/Project grants (#2404).
- O Bloco F é proposta de QA complementar, não critério dos templates de
  gate; FAIL nele vira defeito registrado e só reprova um gate se revelar
  vazamento/fail-open.

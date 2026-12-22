# Template de evidência — Gate #974 — Account Sync Two Client Proof (1 de 17 gates; verde não fecha a issue nem abre rollout)

> **Status:** template em branco. Preencher este arquivo **não** é a prova; a prova é a sessão real executada com autorização expressa do dono, no ambiente indicado no corpo do template. Nenhum campo abaixo afirma resultado de prova que não rodou: valores observados nascem em branco e os únicos valores pré-preenchidos são os esperados citados nas fontes.
> **Como usar:** copiar o corpo abaixo (a partir da linha `---8<---`) para um arquivo novo por execução — nome sugerido: `evidencia-974-<AAAA-MM-DD>-<sha-curto>.md` — e preencher durante a sessão, não de memória depois. Resolver todos os `[CONFIRMAR]` antes de agendar/executar; campo obrigatório em branco ou `[CONFIRMAR]` aberto = incompleto, nunca verde. Nunca registrar senha, token, cookie, código, link de confirmação, chave ou identificador além do mascarado previsto no template.
> **Fonte:** roteiro do gate #974 verificado. Se o roteiro-fonte ou o contrato vigente divergir deste texto, prevalece a fonte vigente e este template deve ser atualizado antes do uso.

---8<---
# Evidência — Gate BLOCKER #974 / Account Sync Two Client Proof
> Um arquivo por execução credentialled. Este gate prova só: duas sessões independentes (dois cookie jars) da mesma conta dedicada observam o mesmo stream incremental de Account Sync, com entrega A → B do objeto de prova e tombstone final desse objeto único (roteiro do gate #974; `docs/ACCOUNT-SYNC-AND-PLANS.md:77` e `docs/ACCOUNT-SYNC-AND-PLANS.md:83` no clone somente leitura).
> NUNCA registrar neste arquivo nem em anexo: valor de `ORDAX_PROOF_ACCOUNT_EMAIL`/`ORDAX_PROOF_ACCOUNT_PASSWORD`, e-mail/senha da conta de prova, `access_token`, `refresh_token`, cookie ou qualquer identificador de conta (roteiro do gate #974; `docs/ACCOUNT-SYNC-AND-PLANS.md:81` e `docs/ACCOUNT-SYNC-AND-PLANS.md:83`). Se algum aparecer em log/receipt: parar, não anexar publicamente, tratar como incidente e pedir orientação de rotação ao dono (roteiro do gate #974).

## 0. Identificação da execução
| Campo | Valor |
|---|---|
| Data/hora do disparo (America/Sao_Paulo) | ____ |
| Data/hora da conclusão | ____ |
| Operador que disparou | ____ |
| Quem baixou o artefato | ____ |
| Autorização expressa do dono (data/forma; escopo: esta execução credentialled + onde o receipt será anexado) | ____ |
| SHA exato disparado (40 hex) | ____ |
| Branch/ref do disparo | ____ [CONFIRMAR antes: roteiro do gate #974 não fixa commit/branch e o workflow lido não trava `main`] |
| Workflow disparado | `Account Sync Two Client Proof` (`workflow_dispatch`, sem inputs; `.github/workflows/account-sync-two-client-proof.yml`) |
| Via de disparo aprovada (UI GitHub Actions / CLI) | ____ [CONFIRMAR — fonte só diz "Run `Account Sync Two Client Proof`": roteiro do gate #974] |
| Link/ID do run | ____ [CONFIRMAR formato de registro: roteiro do gate #974] |
| Conta de prova: dedicada, não-admin, válida para login por senha? (sim/não; sem identificador) | ____ |
| Secrets presentes como GitHub encrypted repository secrets? (`ORDAX_PROOF_ACCOUNT_EMAIL` sim/não; `ORDAX_PROOF_ACCOUNT_PASSWORD` sim/não; sem valores) | ____ / ____ |
| Meio de conferir presença dos secrets sem expô-los | ____ [CONFIRMAR: roteiro do gate #974] |
| Quem cadastrou/rotaciona os secrets | ____ [CONFIRMAR: roteiro do gate #974] |
| Destino aprovado do receipt/evidência | ____ [CONFIRMAR antes de publicar; candidato natural: comentário na #974 — roteiro do gate #974] |
| Prazo de download do artefato (retenção de 14 dias no workflow) | baixar até ____ |

Pré-condições conferidas ANTES do disparo (roteiro do gate #974; qualquer falta = não disparar, registrar bloqueio):
- [ ] Autorização expressa do dono registrada acima
- [ ] Conta dedicada não-admin válida para senha (nunca pessoal nem de produção)
- [ ] Secrets presentes só como encrypted repository secrets, nomes exatos acima; nada colado em input/commit/artefato
- [ ] SHA acima contém o wrapper manual `Account Sync Two Client Proof` (`permissions: contents: read`)
- [ ] Rollout público continua desligado e nenhum cadastro público é aberto por causa deste gate
- [ ] Responsável e prazo pelo download do artefato definidos (retenção 14 dias)

## 1. Execução observada (o que o workflow faz; operador não roda script local)
> Sequência esperada no workflow lido localmente (`ubuntu-24.04`, `timeout-minutes: 10`): checkout sem persistir credenciais → checagem de presença dos secrets sem imprimi-los → `python tools/account-sync/prove_two_clients.py` com `ORDAX_PROOF_RECEIPT_PATH` em `account-sync-two-client-proof.json` no diretório temporário do runner → validação da forma sanitizada do receipt → upload só do receipt sanitizado (roteiro do gate #974; `.github/workflows/account-sync-two-client-proof.yml`).

| Passo observado | Resultado (ok/falhou/não observado) | Evidência (trecho de log sanitizado / arquivo) |
|---|---|---|
| Disparo único, sem re-disparo em paralelo | ____ | |
| Log: `ACCOUNT_SYNC_PROOF_CREDENTIALS_PRESENT=YES` | ____ | |
| Log: `ACCOUNT_SYNC_PROOF_CREDENTIALS_PRINTED=NO` | ____ | |
| Passo de prova `prove_two_clients.py` concluído | ____ | |
| Log: `ACCOUNT_SYNC_TWO_CLIENT_RECEIPT=PASS_SANITIZED` | ____ | |
| Upload do artefato `account-sync-two-client-proof-<github.sha>` (`if-no-files-found: error`, retenção 14 dias) | ____ | nome real: ____ |
| Nenhum valor de secret/token/cookie impresso em qualquer passo | ____ | |

Se o passo de secrets falhar (exit 2, mensagem de secret obrigatório): parar, não tentar conta alternativa nem input manual, registrar vermelho de pré-condição na seção 4 e voltar ao dono (roteiro do gate #974).

## 2. Recibo — conferência campo a campo do `account-sync-two-client-proof.json` baixado
> Não editar o receipt: divergência é evidência de vermelho, não rascunho a corrigir (roteiro do gate #974). Transcrever os valores observados (são sanitizados por desenho; se algum campo contiver material sensível, NÃO transcrever o valor — marcar fail e seguir a regra de incidente do topo).

| # | Campo | Valor esperado (pass) | Valor observado | Pass | Fail |
|---|---|---|---|---|---|
| R1 | `$schema` | `prototype-ordax.account-sync-two-client-proof/1` | ____ | [ ] | [ ] |
| R2 | `status` | `pass` | ____ | [ ] | [ ] |
| R3 | `proof_scope` | `two-independent-sessions-same-account` | ____ | [ ] | [ ] |
| R4 | `proof_object_tombstoned` | `true` | ____ | [ ] | [ ] |
| R5 | `credentials_persisted` | `false` | ____ | [ ] | [ ] |
| R6 | `account_identifier_recorded` | `false` | ____ | [ ] | [ ] |
| R7 | `sensitive_auth_material_recorded` | `false` | ____ | [ ] | [ ] |
| R8 | `create_cursor` | inteiro | ____ | [ ] | [ ] |
| R9 | `delete_cursor` | inteiro e `delete_cursor > create_cursor` | ____ | [ ] | [ ] |
| R10 | `source_commit` | 40 caracteres hexadecimais minúsculos, igual ao SHA disparado da seção 0 | ____ | [ ] | [ ] |
| R11 | Ausência no JSON serializado de `email`, `password`, `access_token`, `refresh_token`, `cookie` | nenhum presente | ____ | [ ] | [ ] |

## 3. Recibo — inventário de arquivos do pacote
> Linha não produzida = escrever "NÃO PRODUZIDO — motivo: ____" (evidência faltando impede verde). Fotos não se aplicam: gate sem hardware (roteiro do gate #974).

| # | Registro esperado | Arquivo/local guardado | Hash (algoritmo + valor) |
|---|---|---|---|
| E1 | `account-sync-two-client-proof.json` baixado do artefato `account-sync-two-client-proof-<sha>` dentro da retenção de 14 dias | ____ | ____ [CONFIRMAR algoritmo/ferramenta: roteiro do gate #974] |
| E2 | Log do run com as três linhas esperadas (`...CREDENTIALS_PRESENT=YES`, `...CREDENTIALS_PRINTED=NO`, `ACCOUNT_SYNC_TWO_CLIENT_RECEIPT=PASS_SANITIZED`) e nenhum secret | ____ | ____ |
| E3 | Este template preenchido (identificação, pré-condições, R1–R11, veredito) | ____ | ____ |
| E4 | (Se vermelho) log/receipt preservados como evidência sanitizada + classificação da causa (pré-condição × backend/provider × harness) | ____ | ____ |

## 4. Veredito (preencher ao final, sem reinterpretar; nunca WARN)
- [ ] **VERDE** — todos obrigatórios (roteiro do gate #974): run concluído com sucesso no SHA registrado; artefato baixado dentro da retenção; R1–R11 todos pass (inclui `status: "pass"`, tombstone `true`, cursores crescentes, zero material sensível); log com as três linhas esperadas e nenhum secret impresso; pacote E1–E3 completo.
- [ ] **VERMELHO** — qualquer um basta (roteiro do gate #974): secret ausente (exit 2), conta inválida/sem login por senha, run falho/timeout, artefato ausente, qualquer R1–R11 fail, `source_commit` divergente do SHA disparado, ou material sensível no receipt/log. Causa classificada: [ ] pré-condição [ ] backend/provider [ ] harness [ ] exposição de credencial (incidente). Detalhe sanitizado: ____
- [ ] **NÃO EXECUTADO / BLOQUEADO (≠ verde)** — pré-condição da seção 0 faltou antes do disparo (sem autorização, sem conta dedicada, sem secrets, sem SHA aprovado). Motivo: ____. Não disparar improvisando conta/secret/origem (roteiro do gate #974).

Declarações obrigatórias (roteiro do gate #974/#974):
- [ ] Claims NÃO feitos por este verde: #974 fechada, rollout público/cadastro público abertos, "conta pronta", continuidade Web→USB, prova física Native/USB, ativação pública same-origin, Cloud Memory, User Object Storage, quota/metering, recovery, revogação, export/close. Sync segue "Em breve" na copy pública até decisão própria.
- [ ] Revisão de sanitização feita em receipt/log/template (sem identificador, credencial, cookie ou token): revisor ____, data ____.
- [ ] Nada comentado/publicado/label aplicado/issue fechada sem a palavra do dono; receipt guardado só no destino aprovado da seção 0.

Próximo passo conforme veredito (roteiro do gate #974):
- Verde → propor ao dono marcar **somente** o gate de prova multi-sessão de Account Sync na #974 (1 de 17) e anexar o receipt sanitizado onde ele aprovar; depois roteirizar/executar `Account Session Revocation Proof` (logout invalida sessão A e seu refresh token sem revogar a sessão B). Os outros 16 gates seguem abertos e o rollout continua desligado.
- Vermelho → não re-disparar às cegas nem trocar conta/secret por conta própria; preservar evidência sanitizada, voltar ao dono com diagnóstico; se exposição de credencial, parar e pedir orientação de rotação [CONFIRMAR procedimento: roteiro do gate #974]. Gate permanece aberto e #974 segue BLOCKER do canal web-conta (#974).
- Bloqueado → resolver a pré-condição com o dono e só então agendar nova sessão; não reinterpretar ausência de execução como prova.

# Template de evidência — Gate #586 — Stable/MVP physical boot hardening

> **Status:** template em branco (canal: stable-transversal). Preencher este arquivo **não** é a prova; a prova é a sessão real executada com autorização expressa do dono, no ambiente indicado no corpo do template. Nenhum campo abaixo afirma resultado de prova que não rodou: valores observados nascem em branco e os únicos valores pré-preenchidos são os esperados citados nas fontes.
> **Como usar:** copiar o corpo abaixo (a partir da linha `---8<---`) para um arquivo novo por execução — nome sugerido: `evidencia-586-<AAAA-MM-DD>-<sha-curto>.md` — e preencher durante a sessão, não de memória depois. Resolver todos os `[CONFIRMAR]` antes de agendar/executar; campo obrigatório em branco ou pendência aberta = incompleto, nunca verde. Nunca registrar senha, token, cookie, código, link de confirmação, chave ou identificador além do mascarado previsto no template.
> **Fonte:** roteiro do gate #586 verificado; cabeçalho normalizado na consolidação da revisão documental, sem alteração do corpo. Se o roteiro-fonte ou o contrato vigente divergir deste texto, prevalece a fonte vigente e este template deve ser atualizado antes do uso.

---8<---
# Evidência física — Gate BLOCKER #586 (Stable/MVP physical boot hardening)
> Um arquivo por ciclo físico. Evidência física é separada de QEMU/CI; source verde não substitui este reteste (#586/roteiro do gate #586).
> NUNCA registrar neste arquivo: senha de Wi-Fi, credencial local, senha/token de Conta, dados pessoais. Revisão humana de privacidade obrigatória antes de anexar/publicar (roteiro do gate #586).

## 0. Identificação do ciclo
| Campo | Valor |
|---|---|
| Data/hora de início (com fuso) | ____ |
| Data/hora de fim | ____ |
| Operador | ____ |
| Autorização do dono (data/forma: gravar USB / notebook / rede / conta) | ____ |
| Notebook/hardware suportado (modelo) | ____ |
| Resolução física do display | ____ |
| Pendrive (identificação física) | ____ |
| Commit exato do candidato | ____ |
| Identificador da imagem/mídia | ____ |
| Hash da imagem/mídia (algoritmo + valor) | ____ |
| Candidato é imagem Stable completa e assinada? (sim/não) | ____ |
| Se não assinada: declaração de que nenhum claim Stable é promovido por este ciclo | [ ] declarado |
| Write/readback do USB neste ciclo? (sim/não; se sim, status e arquivo da saída) | ____ |
| Rede Wi-Fi usada (SSID só se o dono autorizar registrar) | ____ |
| Conta usada no passo de Conta (real/teste; sem credenciais) | ____ |
| Destino aprovado da evidência (pasta/issue) | ____ [CONFIRMAR antes da sessão — roteiro do gate #586] |
| Limiar de latência/pressão aprovado antes da sessão | ____ [CONFIRMAR — fonte manda medir, não fixa número: roteiro do gate #586] |
| Tempo máximo esperado de refresh da Conta após reconexão | ____ [CONFIRMAR — roteiro do gate #586] |

Pré-condições conferidas antes do boot (roteiro do gate #586):
- [ ] Correções de source presentes no candidato (logo removido/`logo.nologo`, coldplug Wi-Fi bounded antes da Surface, footer em linha própria, janelas maximizadas por padrão, refresh online de identidade, contrato `docs/DESKTOP-IDENTITY.md`) — método de conferência: ____ [CONFIRMAR: manifesto da imagem × inspeção de source]
- [ ] Câmera/celular e cronômetro disponíveis
- [ ] Destino da evidência e limiares acima preenchidos (sem eles o ciclo é diagnóstico, não fechamento — roteiro do gate #586)

## 1. Tempos medidos
| Medida | Valor | Observação |
|---|---|---|
| Firmware (Enter) → Surface/First Run utilizável | ____ s | Pausas longas (ex.: retry SATA ~50s) e em que momento: ____ |
| Conexão Wi-Fi (início → conectado) | ____ s | |
| Abertura Arquivos | ____ s | |
| Abertura Projetos | ____ s | |
| Abertura Notas | ____ s | |
| Abertura Internet | ____ s | Degradação percebida na sequência: ____ |
| Refresh da Conta após reconexão (sem reiniciar Surface) | ____ s | |

## 2. Veredito por item (pass/fail — nunca WARN; item sem evidência = fail/inconclusivo)
> Marcar exatamente um por linha. "Evidência" = nome do arquivo de foto/vídeo/JSON deste pacote. Critérios objetivos transcritos de roteiro do gate #586 (seção Verde/vermelho).

| # | Item e critério pass | Pass | Fail | Evidência (arquivo) | Observação |
|---|---|---|---|---|---|
| 1 | Wi-Fi real: gerenciamento nativo disponível (sem "Wi-Fi indisponível"), rede real listada e conectada, página HTTPS pública abre no app Internet (URL de teste: ____ [CONFIRMAR]) | [ ] | [ ] | ____ | |
| 2 | OOBE/footer: footer/ações visíveis em todos os passos na resolução física, sem Enter às cegas; política de credencial local >=6 explícita ANTES de submeter; credencial curta (<6) recusada com mensagem (texto observado: ____); OOBE concluído com credencial válida | [ ] | [ ] | ____ | |
| 3 | Conta após reconexão: desconectar/reconectar Wi-Fi e, sem reiniciar a Surface, capacidade de identidade refresca e ações refletem o estado real (nada desabilitado fingindo ser utilizável, nenhum provider falso); login completo incluído? ____ [CONFIRMAR escopo] | [ ] | [ ] | ____ | |
| 4 | Latência/pressão no USB: tempos da seção 1 e amostras de performance registrados e dentro do limiar prévio da seção 0; sem degradação crescente não explicada na sequência de apps | [ ] | [ ] | ____ | Sem limiar prévio => inconclusivo, não pass |
| 5 | Identidade visual: boot normal sem logo Linux/Tux e sem logs verbosos de diagnóstico (diagnóstico é opt-in, sessão separada); OOBE/Surface/apps consistentes no display real; janelas novas maximizadas preservando controles normais | [ ] | [ ] | ____ | |
| 6 | SATA/ATA: boot sem pausa de retry não explicada, ou pausa presente mas caracterizada pela evidência dos coletores, sem mascaramento (proibido rescan/reset/`libata.force`/unload de módulo/parâmetro de kernel); JSONs ATA e boot-storage coletados sem contorno | [ ] | [ ] | ____ | Coletor fail-closed = registrar a falha, não contornar |
| 7 | Boot UEFI real: boot pelo caminho UEFI (não Legacy/CSM) até Surface/First Run, com foto da seleção no firmware e tempo total registrado | [ ] | [ ] | ____ | |
| S | Smoke canônico: `baseline`, `after-tour`, `comparison` e `final` com `FAIL=0`, tour 12/12 `pass`, mesmo `evidence_context` (`stable-mvp` + `verified-erofs-overlay` + `canonical-stable-mvp` + SHA-256 do runtime, quando a afirmação for canônica) | [ ] | [ ] | ____ | Qualquer `FAIL` = recorte não saudável; não converter em WARN |

## 3. Recibo — inventário de arquivos do pacote
> Um pacote único por ciclo, separado de evidência QEMU/CI (roteiro do gate #586). Preencher nome real e hash de cada arquivo; linha não produzida = escrever "NÃO PRODUZIDO — motivo: ____" (evidência faltando impede verde).

### 3.1 Fotos/vídeo
| # | Registro esperado | Arquivo | Hash (algoritmo+valor) |
|---|---|---|---|
| F1 | Seleção de boot do firmware com entrada UEFI escolhida | ____ | ____ |
| F2 | Sequência de boot normal (sem Tux, sem logs verbosos) | ____ | ____ |
| F3 | Primeira tela do First Run/OOBE (resolução física) | ____ | ____ |
| F4 | Passo de segurança local: footer visível + política >=6 explícita | ____ | ____ |
| F5 | Recusa de credencial curta (<6) com mensagem | ____ | ____ |
| F6 | Lista de redes e Wi-Fi conectado (sem senha) | ____ | ____ |
| F7 | Página HTTPS pública aberta no app Internet (sem dados pessoais) | ____ | ____ |
| F8 | Conta offline (antes da reconexão) | ____ | ____ |
| F9 | Conta após reconexão (refresh sem reiniciar Surface) | ____ | ____ |
| F10 | Surface e apps abertos maximizados (identidade visual) | ____ | ____ |

### 3.2 JSONs dos coletores read-only (comandos exatos de roteiro do gate #586; salvar stdout em arquivo)
| # | Coletor / comando | Arquivo | Hash | Resultado (ok / fail-closed + motivo) |
|---|---|---|---|---|
| C1 | `/system/surface/bin/ordax-physical-ata` | ____ | ____ | ____ |
| C2 | `/system/surface/bin/ordax-physical-boot-storage` (evidência `ordax.physical-kernel-log-evidence/1`, `/dev/kmsg` bounded; sem `dmesg`/rescan/reset/IDENTIFY) | ____ | ____ | ____ |
| C3 | `/system/surface/bin/ordax-physical-performance --samples 20 --interval-seconds 0.5` (baseline, antes do tour) | ____ | ____ | ____ |
| C4 | `/system/surface/bin/ordax-physical-performance --samples 20 --interval-seconds 0.5` (pós-tour, sem reiniciar) | ____ | ____ | ____ |
| C5 | (Opcional, só se sintomas novos de storage pós-tour) repetição de C1/C2 — uma vez | ____ | ____ | ____ |
> Nomes de arquivo dos coletores são escolha do operador [CONFIRMAR convenção — roteiro do gate #586]; registrar os nomes reais acima.

### 3.3 JSONs do smoke (caminhos canônicos de roteiro do gate #586)
| # | Arquivo | Comando que o gerou | FAIL= | Hash |
|---|---|---|---|---|
| S1 | `/var/lib/ordax/mvp-smoke/tour.json` (12 itens, só `pass`/`fail`) | `/system/surface/bin/ordax-mvp-smoke tour-template --label mvp-surface-tour --output /var/lib/ordax/mvp-smoke/tour.json` + tour manual | n/a (___/12 pass) | ____ |
| S2 | `/var/lib/ordax/mvp-smoke/baseline.json` | `/system/surface/bin/ordax-mvp-smoke collect --label mvp-surface-baseline --output /var/lib/ordax/mvp-smoke/baseline.json` | ____ | ____ |
| S3 | `/var/lib/ordax/mvp-smoke/after-tour.json` | `/system/surface/bin/ordax-mvp-smoke collect --label mvp-surface-after-tour --output /var/lib/ordax/mvp-smoke/after-tour.json` | ____ | ____ |
| S4 | `/var/lib/ordax/mvp-smoke/comparison.json` | `/system/surface/bin/ordax-mvp-smoke compare --label mvp-surface-same-session --baseline /var/lib/ordax/mvp-smoke/baseline.json --after /var/lib/ordax/mvp-smoke/after-tour.json --output /var/lib/ordax/mvp-smoke/comparison.json` | ____ | ____ |
| S5 | `/var/lib/ordax/mvp-smoke/final.json` | `/system/surface/bin/ordax-mvp-smoke finalize --label mvp-surface-final --baseline /var/lib/ordax/mvp-smoke/baseline.json --after /var/lib/ordax/mvp-smoke/after-tour.json --comparison /var/lib/ordax/mvp-smoke/comparison.json --checklist /var/lib/ordax/mvp-smoke/tour.json --output /var/lib/ordax/mvp-smoke/final.json` | ____ | ____ |
> Tour manual de 12 itens: Surface, Arquivos, Notas, Internet, Ajustes, Sistema, Rede/energia, Teclado físico, Conta/memória, Isolamento de falha, Continuidade, Pós-tour (roteiro do gate #586). `finalize` exige 12/12 `pass` e `FAIL=0`; item pendente/falho produz `FAIL>0` (roteiro do gate #586).
> `evidence_context` observado nos JSONs: ____ (deve ser o mesmo em baseline/after/comparison/final)

### 3.4 Outros registros
| Registro | Arquivo/valor |
|---|---|
| Saída de write/readback do USB (se houve regravação; ferramenta/comando: ____ [CONFIRMAR — não improvisar gravador paralelo]) | ____ |
| Comando de hash/verificação da mídia usado: ____ [CONFIRMAR — roteiro do gate #586] | saída: ____ |
| Segundo boot UEFI / reboot / shutdown (observação separada, fora do `final.json`; só se o dono pedir [CONFIRMAR]) | ____ |
| Sessão de boot diagnóstico, se houve (separada da evidência de boot normal) | ____ |

## 4. Veredito do ciclo (preencher ao final, sem reinterpretar)
- [ ] **VERDE** — itens 1–7 e S todos `pass` no mesmo ciclo, pacote completo (seção 3 sem "NÃO PRODUZIDO" injustificado), candidato identificado na seção 0.
- [ ] **VERMELHO** — algum item `fail`, `FAIL>0`, ou evidência faltando/misturada (ex.: QEMU/CI no pacote, boot diagnóstico como boot normal). Itens falhos: ____. Evidência bruta anexada sem conversão para WARN: [ ] sim.
- [ ] **INCONCLUSIVO (≠ verde)** — ciclo vale como diagnóstico, não fechamento. Motivo: [ ] sem limiar de latência prévio [ ] candidato não identificado/assinatura não declarada [ ] sem destino de evidência [ ] dependência externa falhou (Wi-Fi/backend de Conta) [ ] outro: ____.

Declarações obrigatórias (roteiro do gate #586/#586):
- [ ] Claims NÃO feitos por este ciclo: Secure Boot, Legacy/CSM, compatibilidade universal de hardware, "Stable/MVP pronto para usuários finais" (salvo decisão própria do dono com candidato assinado).
- [ ] Nenhum bypass, capability falsa, provider sintético ou mascaramento de retry foi usado para obter pass.
- [ ] Revisão humana de privacidade feita em fotos/JSONs/logs (sem credenciais, tokens ou dados pessoais): revisor ____, data ____.
- [ ] Pacote anexado ao destino da seção 0 somente após aprovação do dono; issue #586 não comentada/fechada sem a palavra do dono.

Próximo passo conforme veredito (roteiro do gate #586):
- Verde → apresentar pacote ao dono; com a palavra dele, anexar à #586 e propor fechamento/reescrita como checklist cumprido (verde aqui não autoriza sozinho declarar Stable pronto nem claim Secure Boot/Legacy).
- Vermelho → #586 permanece aberta como owner da evidência física; registrar defeito específico do item falho (causa raiz em source + regressão), gerar novo candidato nomeado e repetir o ciclo completo (candidato novo invalida o pacote anterior).
- Inconclusivo → resolver o motivo marcado e repetir a sessão; não reinterpretar sessões diferentes como equivalentes.

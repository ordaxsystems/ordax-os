# Checklist de QA manual — canal owner-dev-usb

> **Status:** checklist em branco (canal: owner-dev-usb). Marcar este arquivo
> **não** é a prova; a prova é a sessão real executada com autorização expressa
> do dono, registrada nos templates de evidência dos gates
> [gate-2613.md](gate-2613.md), [gate-2032.md](gate-2032.md),
> [gate-1932.md](gate-1932.md) e [gate-2005.md](gate-2005.md) (ver também o
> [índice dos templates](README.md)). Este checklist ordena o trabalho manual e
> aponta em qual template registrar cada resultado; ele não substitui nenhum
> template nem afirma resultado de prova que não rodou.
> **Como usar:** copiar este checklist para um arquivo novo por sessão/candidato
> e preencher durante a sessão, não de memória depois. Um único candidato
> nomeado (commit + receipt/`SHA256SUMS`) atravessa todas as fases; prova de
> outro commit não conta. Item sem evidência é fail/inconclusivo, nunca `WARN`
> nem "quase"; inconclusivo nunca conta como evidência. Nunca registrar valor
> de segredo/token/senha em checklist, foto ou recibo.
> **Fonte:** checklist de QA owner-dev-usb verificado (derivado dos templates
> roteiro do gate #2613, roteiro do gate #2032, roteiro do gate #1932, roteiro do gate #2005 e da matriz de aceite owner-dev-usb).
> Se o roteiro-fonte ou o contrato vigente divergir deste texto, prevalece a
> fonte vigente e este checklist deve ser atualizado antes do uso. Pontos
> marcados `[CONFIRMAR]` devem ser resolvidos antes da sessão — não inventar
> comando, limiar ou resultado para fechá-los.

---8<---
# QA manual — owner-dev-usb (sessão)

### Como usar
1. Copiar os 4 templates para arquivos de evidência da sessão (`evidencia-<gate>-<AAAA-MM-DD>-<sha-curto>.md`, convenção de roteiro do gate #2613/roteiro do gate #2032/roteiro do gate #1932/roteiro do gate #2005) e preencher em tempo real, não de memória.
2. Marcar cada item abaixo como `pass` / `fail` / `inconclusivo` / `nao-rodado`, com o caminho do recibo (foto, JSON, serial, hash) ao lado. Verde parcial é registrado por item, não arredondado (matriz de aceite owner-dev-usb).
3. Ao primeiro `fail` fail-closed (token fatal, hash divergente, assinatura inválida, dispositivo de gravação ambíguo), parar a fase, preservar a evidência e abrir defeito pelo modelo da seção "Registro de defeito" — não improvisar correção na sessão (matriz de aceite owner-dev-usb, Fases A–C).
4. Nunca registrar valor de segredo/token/senha em checklist, foto ou recibo; a imagem carrega credenciais semeadas e deve ser apagada após gravar (matriz de aceite owner-dev-usb.

### Critérios de entrada (todos obrigatórios antes do primeiro teste)
- [ ] QA-00.1 Autorizações separadas do dono registradas com data/escopo: dispatch CI, QEMU com NAT/Pull, gravação de USB físico + notebook real (incl. desligar Secure Boot), ensaio offline com ativação/rollback e publicação dos recibos nas issues como ato separado (matriz de aceite owner-dev-usb item 0.1; roteiro do gate #1932 §0.2).
- [ ] QA-00.2 Anti-duplicação conferida fora da fábrica: nenhum recibo válido posterior ao snapshot já prova os gates, ou recibo reaproveitável identificado (matriz de aceite owner-dev-usb item 0.2).
- [ ] QA-00.3 Candidato único nomeado por escrito (SHA completo) antes do primeiro dispatch/boot; o mesmo SHA vale para QEMU, USB físico e pacote assinado (matriz de aceite owner-dev-usb item 0.3; roteiro do gate #1932 §0).
- [ ] QA-00.4 Rota da variante OOBE decidida e registrada (rota 1, 2 ou 3 de roteiro do gate #1932 §0.1 / matriz de aceite owner-dev-usb item 0.4); sem rota, o Welcome físico não é observável com o pipeline lido.
- [ ] QA-00.5 Escopos fixados: tamanho do loop #2613 (proposto 15; opções 10/15/20), fatiar ou não os updates da #1932, `publish_owner_candidate`/`framebuffer_capture` (matriz de aceite owner-dev-usb item 0.5; roteiro do gate #2613 §0.1).
- [ ] QA-00.6 Janela de coleta combinada: artefato da imagem retido 1 dia, evidências de loop/OOBE/cores 7 dias — baixar no mesmo dia (roteiro do gate #2613 pré-condições; matriz de aceite owner-dev-usb).
- [ ] QA-00.7 Proibições confirmadas com quem executa: sem `fast_dev_image=true`, sem gravar imagem de run vermelho, sem escrever em SSD/NVMe/HD interno, sem paliativo no gate de Surface, sem reparo/reset `git`/escrita manual em ponteiros (matriz de aceite owner-dev-usb, "Como usar a matriz").

### Bloco 1 — Estabilidade da Surface no QEMU (gate #2613)
Fonte: roteiro do gate #2613 (template) sobre a issue #2613. É sessão de CI/QEMU, não física: verde aqui não prova notebook/USB (roteiro do gate #2613, Resumo).
- [ ] QA-01.1 Conferir os inputs exatos do dispatch `dev-base-channel` no SHA nomeado (`qemu_graphics=virtio-gpu`, probe ligado, `qemu_loop_boots` = N decidido, `symbol_sidecar=true`, `fast_dev_image=false`) e registrá-los (roteiro do gate #2613 §0.1; matriz de aceite owner-dev-usb item A1).
- [ ] QA-01.2 Confirmar que nenhum outro dispatch no mesmo ref roda em paralelo (`cancel-in-progress` cancelaria o anterior) (roteiro do gate #2613, pré-condições).
- [ ] QA-01.3 Declarar ausência de paliativo: gate fail-closed intacto, sem desligar proteções nem trocar compositor como atalho (roteiro do gate #2613 §5).
- [ ] QA-01.4 Por boot do loop (N linhas): Surface lançada e viva na janela de prova, recibo e serial arquivados, nenhum token fatal (`surface-web-process-terminated`, `surface-boot-probe-unavailable`, `segfault`, `Surface falhou`, `sessao grafica encerrada`) (roteiro do gate #2613 §2).
- [ ] QA-01.5 Agregado confere com `owner-usb-dev-qemu-boot-loop.json`: N/N boots verdes, zero token fatal (roteiro do gate #2613 §2; matriz de aceite owner-dev-usb item A1).
- [ ] QA-01.6 Se houve segfault: core + sidecar preservados, atribuição módulo+offset registrada, simbolização feita ou `[CONFIRMAR]` declarado — nunca descartar o core (roteiro do gate #2613 §3).
- [ ] QA-01.7 Inventário do recibo completo com hashes dos arquivos arquivados (roteiro do gate #2613 §4). **Saída do bloco:** verde libera o Bloco 3; vermelho ⇒ imagem não é candidata a gravar, defeito aberto e loop repetido no commit corrigido; inconclusivo (gate pulado/cancelado/menos boots/evidência expirada) ⇒ repetir, não conta (matriz de aceite owner-dev-usb item A1).

### Bloco 2 — Supervisor após First Run: polling, Pull e rollback (gate #2032)
Fonte: roteiro do gate #2032 sobre a issue #2032. Um ciclo QEMU com overlay descartável sobre artefato SHA-exato, sem disco físico (roteiro do gate #2032, Resumo).
- [ ] QA-02.1 Identificação da sessão preenchida: artefato/SHAs/horários, comando QEMU e config NAT, relógios host/convidado conferidos (roteiro do gate #2032 §0; matriz de aceite owner-dev-usb item A2).
- [ ] QA-02.2 First Run durável confirmado (`first-run.json` com `completed:true`, `accountMode:local-only`) antes de medir polling (matriz de aceite owner-dev-usb item A2).
- [ ] QA-02.3 Aguardar ≥120s após First Run + rede e coletar witness e diagnóstico do mesmo boot (matriz de aceite owner-dev-usb item A2).
- [ ] QA-02.4 Veredito do polling: witness final `git-remote-completed` e `ageSeconds < 90`; witness parado, `git-remote-failed` ou `ageSeconds >= 90` é fail e o estágio nomeia o bloqueio (roteiro do gate #2032 §2; matriz de aceite owner-dev-usb item A2).
- [ ] QA-02.5 Pull controlado só após QA-02.4 verde: SHA alvo conhecido em remoto/branch de teste isolado, aplicado pelo polling normal — sem updater paralelo nem fetch manual substituto (matriz de aceite owner-dev-usb item A3).
- [ ] QA-02.6 Saúde pós-aplicação verificada (`lastAppliedSha` = alvo; reboot no mesmo overlay se exigido, repetindo witness/`checkedAt`) (roteiro do gate #2032 §1; matriz de aceite owner-dev-usb item A3).
- [ ] QA-02.7 Rollback canônico ao SHA anterior com saúde e `checkedAt` fresco; nenhum disco físico tocado (roteiro do gate #2032 §1; matriz de aceite owner-dev-usb item A3).
- [ ] QA-02.8 Recibo por boot arquivado (`first-run.json`, `supervisor-boot-witness.json`, diagnóstico com `checkedAt`/`ageSeconds`/`phase`/`status`/`lastAppliedSha`/`targetSha`/`lastError`) (roteiro do gate #2032 §3). **Saída do bloco:** inconclusivo por relógio dessincronizado/NAT sem remoto/First Run não durável ⇒ corrigir e repetir integral (matriz de aceite owner-dev-usb item A2).

### Bloco 3 — Candidato verde e conferência do artefato (gate #1932, Fase A)
Fonte: roteiro do gate #1932 §1/§4.1 sobre roteiro do gate #1932. Pré-requisito: Blocos 1–2 verdes no mesmo SHA (matriz de aceite owner-dev-usb, Fase A).
- [ ] QA-03.1 Dispatch `dev-base-channel` no SHA nomeado com `qemu_oobe_proof=true` e `fast_dev_image=false`; run verde por inteiro, incluindo os gates internos de dois boots e de OOBE (roteiro do gate #1932 §1; matriz de aceite owner-dev-usb item A4).
- [ ] QA-03.2 Artefatos baixados em ≤1 dia: receipt, `SHA256SUMS`, proof dos dois boots + seriais, proof OOBE + serial (e framebuffer se capturado) (roteiro do gate #1932 §4.1; matriz de aceite owner-dev-usb item A4).
- [ ] QA-03.3 Imagem/receipt conferem contra `SHA256SUMS`; receipt com `source_commit` = SHA nomeado, layout `ORDAX-ESP`+`ORDAX`, `physical_write_authorized=false` (matriz de aceite owner-dev-usb item A5).
- [ ] QA-03.4 Proof OOBE com witness `first-run-pending`, sem receipt de first-run no disco descartável e broker sem device de rede (matriz de aceite owner-dev-usb item A5). **Saída do bloco:** qualquer divergência ⇒ não gravar; baixar de novo na janela ou novo dispatch (matriz de aceite owner-dev-usb item A5).

### Bloco 4 — USB físico e notebook real (gate #1932, Fase B)
Fonte: roteiro do gate #1932 §2/§4.2 sobre roteiro do gate #1932. Pré-requisitos: Bloco 3 verde no mesmo candidato + rota OOBE (QA-00.4) + autorização específica (QA-00.1) (matriz de aceite owner-dev-usb, Fase B).
- [ ] QA-04.1 Pendrive ≥4 GB reais; dispositivo removível exato conferido por modelo/capacidade — parada dura se não for inequívoco; gravação em modo DD (matriz de aceite owner-dev-usb item B1). Foto/print do modelo+capacidade e da conclusão da gravação (roteiro do gate #1932 §4.2).
- [ ] QA-04.2 Readback: reler os primeiros 4.000.000.000 bytes e comparar SHA-256 com o hash da imagem no `SHA256SUMS` (ferramenta no PC é `[CONFIRMAR]`) (matriz de aceite owner-dev-usb item B2).
- [ ] QA-04.3 Higiene: artefato da imagem apagado no GitHub após gravar, exclusão registrada sem valor algum (matriz de aceite owner-dev-usb item B3).
- [ ] QA-04.4 Boot UEFI offline: Secure Boot desligado (imagem não assinada), rede desconectada, boot pelo menu UEFI no pendrive (matriz de aceite owner-dev-usb item B4).
- [ ] QA-04.5 Welcome/OOBE gráfico completado escolhendo a opção offline até Surface utilizável, sem terminal e sem rede (na rota 3, registrar explicitamente que o Welcome físico não foi observado) (roteiro do gate #1932 §2; matriz de aceite owner-dev-usb item B4). Fotos: Secure Boot off, loader→Welcome, opção offline/Wi-Fi, Surface pronta, com tempos por passo (roteiro do gate #1932 §4.2).
- [ ] QA-04.6 Wi-Fi configurável pela Surface até sinal observável na UI, sem terminal e sem registrar senha (sinal exato é `[CONFIRMAR]`) (matriz de aceite owner-dev-usb item B5).
- [ ] QA-04.7 Persistência: marcador observável criado pela UI (marcador suportado é `[CONFIRMAR]`), reboot pela Surface/UI bootando pelo pendrive, volta sem repetir Welcome, marcador e configuração preservados (matriz de aceite owner-dev-usb item B6).
- [ ] QA-04.8 Shutdown limpo pela Surface/UI até desligar por completo, comportamento registrado (matriz de aceite owner-dev-usb item B7).
- [ ] QA-04.9 Declarações da sessão registradas: terminal usado sim/não, rede necessária sim/não, escrita em disco interno: nenhuma (matriz de aceite owner-dev-usb item E1). **Saída do bloco:** firmware recusa pendrive, trava, Surface morre, Welcome ausente fora da rota 3 ou exigência de terminal/rede ⇒ foto do estado final + passo exato, sem improvisar correção (matriz de aceite owner-dev-usb item B4); repetir Welcome/perder marcador é vermelho parcial — boot inicial provado, sustentado não (item B6).

### Bloco 5 — Recuperação/atualização offline por pacote assinado (gate #2005)
Fonte: roteiro do gate #2005 sobre a issue #2005. Mesma sessão física do Bloco 4, reaproveitando USB/hardware (matriz de aceite owner-dev-usb, Fase C). Pré-requisitos: USB bootando offline em `known-good` com SHA ≠ SHA do pacote; bundle canônico em mídia removível separada sem modificar bytes/sem symlink/sem sobrepor root de saída; trust anchor Ed25519 local (chave de teste/dev nunca autoriza release física); sentinela de dados com hash + backup; rede desligável verificável; notebook na tomada (matriz de aceite owner-dev-usb, Fase C).
- [ ] QA-05.1 Identidade e baseline: commit pinado (40 hex) do pacote, schema, SHA de `current`/`known-good` (comando de leitura é `[CONFIRMAR]`), modelo/serial de USB+notebook, hash do sentinela; boot baseline offline até a sessão (roteiro do gate #2005 §0/§2; matriz de aceite owner-dev-usb item C1).
- [ ] QA-05.2 Transporte íntegro: bundle copiado sem modificar bytes, SHA-256 conferido no host, ejeção segura, montagem somente leitura no caminho de `--local-bundle` (montagem/identificação é `[CONFIRMAR]`) (matriz de aceite owner-dev-usb item C2).
- [ ] QA-05.3 Materializar + verificar exato offline pelos comandos do schema (`materialize-portable-v4 --local-bundle … --expected-commit <SHA pinado>` e `verify-portable-v4-exact` equivalente; `--root`/`--trust` reais são `[CONFIRMAR]`), transcrevendo comando, saída completa e código de saída (roteiro do gate #2005 §1; matriz de aceite owner-dev-usb item C3).
- [ ] QA-05.4 Zero rede e zero `git ls-remote` durante QA-05.3, e nenhum toque em `current`/`known-good`/BootNext/ESP antes da ativação (matriz de aceite owner-dev-usb item C3).
- [ ] QA-05.5 Ativação canônica pelo fluxo do layout do candidato (primitiva `activate-exact` vs. transação Portable `prepare`→`select-boot`→`commit` + saúde do Supervisor: `[CONFIRMAR]` antes da sessão), com commit anterior reportado = baseline de QA-05.1 (matriz de aceite owner-dev-usb item C4).
- [ ] QA-05.6 Reboot offline no SHA novo: SHA ativo = commit pinado, Surface sobe, saúde declarada pelo mecanismo de QA-05.5, sentinela íntegro (hash igual) (roteiro do gate #2005 §2; matriz de aceite owner-dev-usb item C5).
- [ ] QA-05.7 Rollback demonstrado para `known-good` (comando/fluxo exato é `[CONFIRMAR]`), reboot offline, SHA de volta ao baseline, sessão saudável, sentinela íntegro (matriz de aceite owner-dev-usb item C6).
- [ ] QA-05.8 Encerramento seguro: USB deixado no baseline, rede religada só após o último registro, mídia ejetada com segurança, declaração do que não foi provado (matriz de aceite owner-dev-usb item C6). **Saída do bloco:** falha de assinatura/hash/tamanho/schema/commit ou tentativa de rede/Git ⇒ parar sem tentar ativação; rollback que não volta ⇒ parar no estado seguro alcançável e devolver como defeito físico com evidência, sem formatar/reparar por improviso (matriz de aceite owner-dev-usb itens C3/C6).

### Bloco 6 — Regressão complementar da mesma sessão (opcional, não-BLOCKER)
Só rodar se não comprometer os Blocos 1–5; veredito separado, nunca somado ao aceite dos 4 gates (matriz de aceite owner-dev-usb, Fase D).
- [ ] QA-06.1 Splash pré-Surface (#1587): splash visível antes da Surface, transição sem tela preta prolongada, áudio registrado (ou ausência registrada), fallbacks forçados chegando a console/TTY sem travar (matriz de aceite owner-dev-usb item D1).
- [ ] QA-06.2 Sessão persistente (#2110, parte física): login + senha local forte (≥16) → cold reboot → unlock local → sessão autenticada; logout → reboot → não autenticado; sem registrar senha (matriz de aceite owner-dev-usb item D2). PIN curto pós-reboot está fora de escopo por decisão de segurança (matriz de aceite owner-dev-usb item D2).

### Testes negativos e de robustez (manual, derivados dos critérios fail-closed das fontes)
Estes itens verificam que o sistema **recusa** o que deve recusar. Rodar apenas os que couberem na autorização da sessão; onde a fonte não fixa o procedimento, o item fica `[CONFIRMAR]` em vez de inventado.
- [ ] QA-07.1 Token fatal presente em qualquer boot do loop veta o verde mesmo com marcadores positivos (fail-closed) — conferir no recibo, não forçar crash (roteiro do gate #2613 §2).
- [ ] QA-07.2 Hash/`source_commit`/layout divergente no artefato baixado bloqueia a gravação (matriz de aceite owner-dev-usb item A5).
- [ ] QA-07.3 Readback divergente após regravar uma vez/trocar pendrive ⇒ mídia não confiável, não bootar para aceite (matriz de aceite owner-dev-usb item B2).
- [ ] QA-07.4 Pacote com symlink, truncado ou commit errado falha fechado e não prossegue para ativação (matriz de aceite owner-dev-usb itens C2/C3). Procedimento seguro de montar o pacote adulterado de teste: `[CONFIRMAR]` — não consta nas fontes.
- [ ] QA-07.5 Chave de teste/dev não autoriza release física: trust anchor da sessão é o de release, registrado por identidade (sem valor de segredo) (matriz de aceite owner-dev-usb, Fase C).
- [ ] QA-07.6 Boot sem rede do início ao fim nos Blocos 4–5: qualquer exigência de rede/terminal é fail do item correspondente, não contorno (matriz de aceite owner-dev-usb itens B4/C3).

### Registro de defeito (modelo mínimo por fail)
- ID do item (QA-xx.y) e gate (#2613/#2032/#1932/#2005); SHA do candidato; data/hora e executor.
- Passo exato onde quebrou, resultado esperado (critério da fonte) × resultado observado, foto/serial/JSON do estado final.
- Severidade sugerida: **bloqueante** = impede o aceite do canal (qualquer fail dos Blocos 1–5); **maior** = vermelho parcial (ex.: B6/B7 de matriz de aceite owner-dev-usb); **menor** = só Bloco 6 ou cosmético sem impacto no boot. A severidade final é decisão do dono.
- Owner provável pelo estágio/módulo nomeado no recibo (ex.: estágio do witness em roteiro do gate #2032, módulo+offset do core em roteiro do gate #2613), sem atribuir culpa além da evidência.
- Estado em que o USB/notebook foi deixado e se a evidência está preservada (core, serial, hashes) com caminho.

### Critérios de saída (aceite do canal neste recorte)
- [ ] QA-08.1 Todos os itens dos Blocos 1–5 `pass` no mesmo SHA, cada um com recibo arquivado; Bloco 6 com veredito separado (matriz de aceite owner-dev-usb, "Como usar a matriz" e Fase D).
- [ ] QA-08.2 Recibo-mestre por item consolidado (não só o geral), amarrado ao SHA, com identificação, hashes, fotos/logs e declarações; recibo sem hash/SHA/foto de item verde devolve o item a inconclusivo (matriz de aceite owner-dev-usb item E1).
- [ ] QA-08.3 Limites do aceite declarados: hardware além do notebook testado, outras células gráficas, taxa zero de crash, Secure Boot/assinatura, certificação Stable (`PHYSICAL_ARTIFACT_AUTHORIZED=NO` segue até decisão do dono), ferramenta Windows e bateria de falhas físicas não estão provados por este checklist verde (matriz de aceite owner-dev-usb item E3; roteiro do gate #2005).
- [ ] QA-08.4 Publicação dos recibos e destino de cada issue só com autorização do dono; sem ela, o gate é reportado como "executado, aguardando publicação" — nunca fechar/etiquetar/comentar por conta própria (matriz de aceite owner-dev-usb item E2).

### Conferência deste checklist (verificação local, sem execução)
- Cobertura: os 4 gates do canal têm bloco próprio (1=#2613, 2=#2032, 3–4=#1932 Fases A/B, 5=#2005), mais entrada (QA-00), regressão opcional (Bloco 6), negativos (QA-07) e saída (QA-08) — espelhando as Fases 0/A/B/C/D/E de matriz de aceite owner-dev-usb sem duplicar a matriz linha a linha.
- Cada item cita a fonte (template templates de gate ou item de matriz de aceite owner-dev-usb); nenhum comando, limiar ou resultado foi inventado — pontos não fechados nas fontes seguem `[CONFIRMAR]` (readback, sinal de Wi-Fi, marcador, leitura de ponteiros, montagem RO, `--root`/`--trust`, ativação/saúde/rollback, pacote adulterado de teste).
- Contagem conferida no arquivo: 9 grupos e 55 itens marcáveis únicos (QA-00: 7, QA-01: 7, QA-02: 8, QA-03: 4, QA-04: 9, QA-05: 8, QA-06: 2, QA-07: 6, QA-08: 4).

## Decisões do dono (pendentes; não travam o uso como molde, travam a sessão)

- Autorizar, separadamente: dispatch CI, QEMU+NAT/Pull controlado, gravação de
  USB físico (apaga o pendrive) + notebook real com Secure Boot desligado,
  ensaio offline com ativação/rollback, testes negativos QA-07 que adulterem
  pacote/mídia, e publicação dos recibos nas issues.
- Nomear o commit candidato único; decidir o tamanho do loop #2613
  (recomendado: 15), os inputs `publish_owner_candidate`/`framebuffer_capture`
  e se fatiar os updates da #1932.
- Escolher a rota da variante OOBE antes de agendar hardware (rota 3 só com
  decisão registrada, pois afrouxa o critério da #1932).
- Confirmar antes da sessão os `[CONFIRMAR]` de execução: ferramenta de
  readback/hash, sinal observável de Wi-Fi, marcador de persistência, comandos
  QEMU/overlay e coleta de witness/diagnóstico, leitura de
  `current`/`known-good`, montagem somente leitura, `--root`/`--trust` reais,
  fluxo de ativação e indicador de saúde, rollback do Supervisor e do pacote
  assinado, procedimento do pacote adulterado de teste (QA-07.4) e destino de
  arquivamento de recibos/cores/fotos.
- Severidade final dos defeitos abertos e, após verde, rebaixar/fechar cada
  gate e fatiar resíduos; após vermelho, priorizar a correção no owner do
  módulo/estágio nomeado pelo recibo.
- PIN curto pós-reboot fora do MVP ou frente TPM separada — só afeta QA-06.2.

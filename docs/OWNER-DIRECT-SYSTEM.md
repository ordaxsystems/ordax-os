# Owner-direct system tools (sem barreiras)

Status: **ferramenta do pendrive do dono** (revisado 2026-12-21) · canal: owner-direct

> "Sem barreiras" vale somente neste canal (pendrive do dono). Não é
> comportamento de produto para usuário final, que segue o modelo de
> conta/entitlement/grants (ver `docs/MCP-SYSTEM-CAPABILITIES.md`).

O pendrive do dono é ferramenta direta: terminal, backup/restore do
`state/`, clipboard do sistema, mídia/captura/compartilhamento LAN, Secure Boot
informativo, apps locais e notas/tarefas locais
funcionam sem conta, sem entitlement e sem authority de catálogo.
Calendário/contatos locais idem: JSON no `state/`, sem sync obrigatório. O host
loopback (`native_host_server.py`) é a autoridade; falha é honesta e
nomeada, nunca sucesso fingido. Todas as rotas owner têm consumidor UI:
painéis `owner-system-controls.mjs` em Ajustes (Rede: DNS/Proxy/WireGuard;
Segurança: dispositivos/impressora/plano de instalação, disco, energia,
backup, Secure Boot, apps locais, contas locais, rotinas; Notificações:
notificações guardadas), ligados via `createOwnerSystemPorts`.

## Endpoints (loopback)

| Rota | Uso |
|---|---|
| `POST /__ordax/native/terminal` | `{command, commandId?}` → `{stdout, stderr, exitCode, cwd, truncated}` (30s; saída em tail de 64 KiB por stream sem coletar sem teto, stdin `/dev/null`, grupo de processos próprio — timeout/interrupção matam filhos; `cd` persiste na sessão e o prompt mostra o cwd). `{action: cancel, commandId}` interrompe (SIGINT no grupo, escalando). Ambiente de sessão do dono: `HOME` é a home persistente (nunca `/root`), `TERM`/`LANG`/`SHELL` ganham padrão e pager/prompt de credencial do git ficam desligados sem tty. UI clicável/OSK na janela Sistema, com busca local na saída (campo + ↑/↓ + Ctrl+F, contagem "atual de total" nomeada, sem ocorrência anunciada — nunca inventada; saída nova invalida as ocorrências calculadas); a saída nunca dobra linha (colunas das tabelas preservadas, linha longa rola na própria caixa); o botão Copiar copia só a seleção quando há texto selecionado dentro da saída, senão a saída inteira, com botão Interromper. A saída é texto puro: sequências de escape ANSI/OSC são removidas e `\r` vale como sobrescrita da linha (a é um log de texto, não um emulador de tty). UI. Cada comando roda num shell novo e limitado, mas o `cwd` final volta no resultado e o host o guarda na sessão (objeto do servidor): o próximo comando começa onde o anterior terminou, então `cd` persiste entre comandos; timeout mantém o diretório de partida e diretório guardado que sumiu volta à raiz de estado; decodificação por linha: UTF-8 exato, linha não-UTF-8 cai para Windows-1252 em vez de virar `�`, e BOM UTF-8 inicial é removido `{action: "list", path?}` → `{path, entries: [{name, directory}], truncated}`: lista um diretório (relativo ao cwd da sessão; teto de 512 entradas com `truncated` honesto; alvo ausente/não-diretório → `terminal-list-not-found`/`terminal-list-not-a-directory`) — é o que permite ao Tab da UI completar nomes reais de arquivo; sem listagem, a completion era só de palavras já digitadas. O tamanho da fonte do painel é ajustável no próprio painel (botões A−/percentual/A+ e Ctrl +/-/0 no campo; escala 0.8–1.6 em passos de 0.1 na variável `--ordax-terminal-font-scale`, persistida fail-soft em `ordax.terminal-font-scale/1`).: acima do teto por resultado, ficam as linhas recentes inteiras — nunca uma linha pela metade — precedidas do marcador `[saída truncada: o início foi omitido]` `{action: "cwd"}` → `{cwd}` sem executar nada: devolve o diretório atual da sessão (o guardado no servidor, ou a raiz de estado), para o prompt da UI mostrar onde a sessão está ao montar/reabrir a janela. O prompt mostra `<cwd> $` a partir do `cwd` que cada resultado traz e do eco dos comandos. Salvar baixa o transcript em `ordax-terminal-output.txt` (arquivo durável; a área de transferência Wayland é volátil e some com o dono da seleção, então copiar não substitui salvar). Comando morto por sinal é reportado na convenção de shell: `exitCode` = 128 + número do sinal e o campo `signal` nomeia o sinal (SIGSEGV/SIGKILL/SIGTERM…) — nunca o returncode negativo cru do subprocess.diretórios base `XDG_CONFIG_HOME`/`XDG_DATA_HOME`/`XDG_CACHE_HOME`/`XDG_STATE_HOME` enraizados na home do host são rebaseados para a home do dono (pela especificação XDG eles vencem o `HOME`; `XDG_RUNTIME_DIR` nunca muda, pois nomeia os sockets da sessão viva),  |
| `POST /__ordax/native/owner-backup` | `{action: list\|export\|inspect\|restore, archive?}`. Export grava `state/ordax/backups/ordax-owner-state-*.tar.gz` 0600 (nome com microssegundos, sem sobrescrever o anterior; retenção dos 5 mais novos) com manifesto sha256 (inclui chave/Wi-Fi/dados; exclui caches/tmp). Export verifica o arquivo gravado (manifesto + hashes) antes de publicar (`verified: true`; falha descarta com `archive_verification_failed`, disco cheio é `insufficient_space`). Restore valida hash/traversal antes de tocar o destino e guarda rollback desfazível (2 mais novos). Sem senha obrigatória — guarde o arquivo como guarda a chave. UI em Ajustes › Cópia e rotinas (`owner-system-controls.mjs`): copiar agora, copiar todo dia (rotina `daily-backup`, também com retenção de 5) e voltar para uma cópia da lista (com confirmação). |
| `GET/POST /__ordax/native/clipboard` | GET devolve status+texto; POST `{text}` copia, `{action:"clear"}` limpa. Backend Wayland `wl-copy`/`wl-paste` (vendorizado, cage expõe data-control); sem sessão/provider, `503` com `reason`. |
| `GET /__ordax/native/owner-media` | Inventário câmera/microfone/alto-falantes (`/dev/video*`, ALSA pcm). |
| `POST /__ordax/native/owner-media` | `{action: screenshot\|record-start\|record-stop\|share-start\|share-stop\|app-updates}`. Capturas em `state/ordax/captures/` (grim/wf-recorder vendorizados); share LAN somente leitura com token em `state/ordax/shared/` (ou diretório dentro do state); ferramenta ausente = erro nomeado. Screenshot é atômico: o grim escreve num staging ao lado e o alvo só é substituído com a captura completa — falha/timeout do grim é erro nomeado (`screenshot-failed-grim-timeout`/`screenshot-failed-grim-exit-N`), não deixa PNG parcial e nunca apaga a captura anterior. |
| `GET/POST /__ordax/native/calendar-contacts` | GET: status + próximos eventos + contatos. POST `{action}`: CRUD de eventos/contatos (título do evento e nome do contato sem nenhum caractere visível — só marcas/formato — são recusados como `calendar-contacts-{title,name}-required` e controle bidirecional neles como `-invalid`; na importação o registro é pulado e contado), `import-ics`/`export-ics`, `import-vcard`/`export-vcard` (dedupe por UID; contatos sem UID casam por identidade de conteúdo — nome normalizado + e-mail/telefone compartilhado — então reimportar export sem UID ou a mesma pessoa vinda de outra fonte atualiza o registro existente em vez de duplicar), `reminders` (fail-soft via `notify-send`; sem notificador fica pendente, nunca finge entrega), `snooze-reminder` (adia a ocorrência devida por 1–1440 min; ao expirar ela volta a ser devida mesmo já entregue uma vez; dedupe do lembrete pertence à agenda dele — início+recorrência+antecedência: reimportação/edição sem mudar a agenda não re-dispara, mudar a antecedência rearma). Dados em `state/ordax/calendar-contacts.json` (0600, coberto pelo backup); recorrência `FREQ=DAILY\|WEEKLY\|MONTHLY\|YEARLY` + `INTERVAL/COUNT/UNTIL/BYDAY` (simples e ordinal)/`BYMONTHDAY/BYMONTH/BYSETPOS/WKST` e `EXDATE`; ICS honra `TZID` (IANA, nomes Windows e `VTIMEZONE` customizado; zona desconhecida falha nomeada), guarda a zona no evento para expandir em hora de parede através do DST e exporta `TZID`+`VTIMEZONE`; override `RECURRENCE-ID` vira evento próprio + `EXDATE` no mestre, nunca sobrescreve a série por UID.a; dedupe do lembrete pertence à agenda dele — início+recorrência+antecedência: reimportação/edição sem mudar a agenda não re-dispara, mudar a antecedência rearm |
| `GET /__ordax/native/secure-boot` | `enabled\|disabled\|unknown` via efivars, `blocksBoot:false` sempre. Imagem atual não assinada: ver `USB-DEV-IMAGE.md` § Secure Boot. |
| `POST /__ordax/native/store-local-install` | Checkout `checkout:system/apps/<id>`, caminho local ou URL http/https `.zip`/`.tar.gz`, sempre `verified:false` + aviso. Teto 2 GiB (download/extraído/diretório) + reserva de 512 MiB livres no disco (`local-install-insufficient-space`); symlink relativo que resolve dentro do app é preservado (criado por último na extração), absoluto/que escapa é recusado. Os nomes transitórios (`.tmp`/`.previous`) carregam o pid do processo nos dois caminhos de instalação (checkout e URL), e toda instalação primeiro roda a recuperação de instalações interrompidas (`reap_interrupted_installs`). Instalar/atualizar/remover do mesmo app é serializado por trava por app; redirect https→http é recusado; diretórios extraídos são 0700 independente do umask. Download tem orçamento total de tempo (graça do timeout por operação + tamanho esperado a 512 KiB/s mínimos sustentados) — servidor pingando bytes falha nomeado `local-install-download-deadline-exceeded` em vez de travar a instalação/atualização para sempre. |
| `GET /__ordax/native/store-local-apps` | Lista apps locais instalados (recibo ou não), com `binDirs`. O `bin/` de cada app local (ou a raiz, se houver executável) entra no `PATH` do terminal e dos devtools: app instalado roda pelo nome. |
| `POST /__ordax/native/store-local-uninstall` | `{appId}` remove e persiste recibo de remoção com `dataFate: "app-directory-removed"` (dados dentro da pasta do app local são apagados; a confirmação na loja diz isso). O recibo é o ponto de commit: instalações/desinstalações primeiro recuperam remoções interrompidas (`reap_interrupted_uninstalls`) — sem recibo, a cópia staged volta (a remoção nunca commitou); com recibo, a cópia staged é apagada. Instalações e desinstalações primeiro recuperam instalações interrompidas (`reap_interrupted_installs`): o destino é o ponto de commit — sem destino, a cópia `.previous` de um processo morto volta (a troca nunca commitou); com destino, os restos `.previous`/`.tmp`/`.download` são apagados.  |
| `GET/POST /__ordax/native/owner-wireguard` | GET status+configs (sem chaves); POST `{action: import\|validate\|up\|down, name?, configText?}`. Import recusa hooks de script; `up`/`down` executam o `wg-quick` do rootfs host (via chroot `/proc/1/root`), idempotentes, erro nomeado sem saída crua. DNS do túnel via adaptador `ordax-resolvconf`, dono único do resolver com túnel no ar: lock `flock` serializa add/delete do túnel e renovação DHCP (`--dhcp-update` do `udhcpc.script`); multi-túnel publica merge (mais novo primeiro, dedupe, teto de 3 nameservers) e delete republica os sobreviventes; snapshot pré-túnel sempre existe (vazio se não havia resolver) e renovação DHCP durante o túnel atualiza o snapshot, sem vazar DNS fora do túnel nem restaurar lease velho; IP de nameserver é validado de verdade (IPv4/IPv6, sem multicast/unspecified). `connected` exige handshake fresco (≤180s); interface no ar sem handshake é `handshakeState: never|stale`, nunca VPN viva. |
| `GET /__ordax/native/power-capabilities` / `POST /__ordax/native/power` | Suspender/hibernar sondados ao vivo. O boot stock provisiona swapfile em `state/ordax/swapfile`, grava o alvo de resume (PARTUUID+offset) em `ordax-resume.tsv` na ESP e arma `/sys/power/resume{,_offset}`; o initramfs retoma antes de montar o ext4. Sem swap/resume, hibernar não é anunciado. |
| `GET /__ordax/native/owner-notes?q=&kind=` | Lista/busca notas e tarefas locais (busca case/acento-insensível, com expansão æ→ae/ø→o/ł→l/ı→i dos dois lados; `kind=notes\|tasks\|all`). Cada tarefa vem anotada com `overdue` calculado na leitura, nunca gravado (data pura só vence no dia seguinte ao prazo; datetime, no instante; feita nunca está atrasada). Sem conta. Na UI, só a listagem mais recente renderiza: resposta (ou erro) atrasado de uma busca anterior nunca sobrescreve a busca vigente. |
| `POST /__ordax/native/owner-notes` | `{action: create-note\|update-note\|delete-note\|create-task\|update-task\|delete-task\|export\|list, ...}`. Tarefa tem `done`/`due` (data ou datetime ISO); título sem nenhum caractere visível (só marcas/formato) é recusado como `notes-title-required` e controle bidirecional no título como `notes-title-invalid`; export grava Markdown em `state/ordax/exports/notas-tarefas-*.md` 0600 e devolve caminho+conteúdo; na renderização, o título é achatado para uma linha só (whitespace colapsado), então título com quebra/tab nunca injeta heading nem linha de tarefa falsa no Markdown — o título gravado nunca é reescrito. Dados em `state/ordax/notes-tasks.json` 0600 (escrita atômica; entra no backup do dono; arquivo corrompido → `notes-store-corrupt`, nunca apagado). UI na janela Sistema, ao lado do terminal. |
| `POST /__ordax/native/owner-apps` | Apps do dono local-first (abas na janela Sistema): `mail.*` (rascunho/envio/import `.eml`; sem SMTP em `state/ordax/apps-data/mail-config.json` o envio fica na caixa de saída local e diz isso; a busca de e-mail dobra acento/caixa — inclusive letras sem decomposição Unicode — e exige todos os tokens da consulta, em qualquer ordem, só sobre remetente/destinatário/assunto/corpo, nunca sobre o registro cru), `chat.*` (conversas/mensagens locais, sem protocolo de rede alegado; campos obrigatórios de uma linha — título da conversa, título de documento, nome de playlist/foto, destinatário — recusam nomeados valor sem nenhum caractere visível, que renderizaria em branco na lista, e qualquer controle bidirecional, que inverteria/esconderia a exibição do restante), `media.list`/`playlist.*`, `photos.list`/`photos.saveEdited` (editor canvas girar/espelhar/P&B; a busca de fotos dobra acento/caixa — inclusive letras sem decomposição Unicode — e exige todos os tokens da consulta, em qualquer ordem, sobre o nome e a pasta do álbum sob a raiz de mídia; uma busca pedida com uma listagem de fotos em voo não é descartada pela guarda de ocupado — roda em seguida com o texto atual do campo, e o resultado substituído nunca é renderizado), `docs.*` (texto/planilha/apresentação: CRUD + export txt/md/html, planilha também csv com neutralização de fórmula — inclusive fórmula escondida atrás de espaços/tabs; célula vazia exporta vazia e número negativo pt-BR `-,5` — inclusive agrupado `-1.234,56` — não é confundido com fórmula). Dados em `state/ordax/apps-data/` 0600, com lock por state root (host threaded cria instância por requisição), escrita atômica com tmp único + fsync e quarentena `*.corrupt-*.json` em vez de apagar store corrompido; import `.eml` deduplica por `Message-ID`, preserva data/anexos (metadados) e converte HTML em texto; mídia/fotos varrem `state/ordax/media` e `state/media` sem duplicar raízes nem listar symlink que o endpoint de arquivo recusaria. — derivado do título, truncado em 255 bytes UTF-8 com a extensão preservada e nunca um nome de dispositivo do Windows (CON/PRN/AUX/NUL/COM1-9/LPT1-9); o título é valor de uma linha só — export md/txt achata quebras e espaços do título, senão uma quebra colada no título injetaria um título falso na estrutura do arquivo exportado; a busca de documentos dobra acento/caixa — inclusive letras sem decomposição Unicode — e exige todos os tokens da consulta, em qualquer ordem, sobre título+corpo; no export HTML, parágrafos são separados por linha em branco, quebras simples dentro do parágrafo viram `<br>`, e corpo/parágrafos vazios nunca geram `<p></p>` (a busca de mídia do host dobra acento/caixa — inclusive letras sem decomposição Unicode — e exige todos os tokens da consulta, em qualquer ordem, sobre o nome e a pasta sob a raiz de mídia) cada item traz `folder`, a pasta relativa à raiz de mídia — vazia na raiz;  sobre nome+pasta, nunca sobre o caminho absoluto (vídeo carrega em `captions` os sidecars WebVTT pareados no disco — `aula.vtt`/`aula.<idioma>.vtt` ao lado de `aula.mp4`, só WebVTT; o painel de Mídia anexa cada um como trilha do elemento e o botão Texto do vídeo cicla desligado → cada idioma → desligado, com falha de carga nomeada no status) (o player mostra duração/posição "atual / total" e um slider de busca alimentados pelo `duration`/`currentTime` do elemento; duração desconhecida ou ao vivo aparece como `--:--` e o slider fica desabilitado, nunca um total inventado) (favoritos de mídia ficam no storage da Surface, resolvidos contra a varredura atual — arquivo apagado/movido some da lista) (vídeo em reprodução ganha botão grande de tela cheia pela API do próprio elemento, com estado pelo evento `fullscreenchange`; API ausente/rejeitada é nomeada no status, nunca fingida; áudio não oferece o botão) (a aba Mídia busca localmente sobre o resultado de `media.list`, com a regra compartilhada `search-match.mjs` — dobra acentos/caixa e exige todos os tokens; digitar não refaz a chamada nem para o player) (o host sempre entrega a ordem da varredura por caminho; a UI ordena a biblioteca por nome/data/tamanho com direção alternável e preferência persistida em storage local) (vídeo em reprodução ganha botão de janela flutuante — PiP do próprio elemento, estado refletido dos eventos dele e falha nomeada no status) (player da aba Mídia toca em fila: biblioteca na ordem da lista ou playlist salva na ordem dos `itemIds`, pulando ids que a varredura não tem mais; `ended` e os botões Anterior/Próxima andam na mesma fila) (recentes de reprodução ficam no storage da Surface, resolvidos contra a varredura atual — arquivo apagado/movido some da lista) (a busca de `media.list` filtra também as playlists: todos os tokens dobrados — caixa/acento e letras sem decomposição Unicode — sobre o nome da playlist e os nomes dos itens que ela contém, resolvidos na varredura; sem busca, todas voltam, e `playlistsTotal` conta as playlists antes do filtro); o título também é conferido — nome que não é string, sem nenhum caractere visível ou com controle bidirecional descarta e conta a entrada, nunca é coagido a vazio nem vaza como playlist em branco para a tela — inclusive fórmula escondida atrás de espaços/tabs; célula vazia exporta vazia e número negativo pt-BR `-,5` não é confundido com fórmula; `docs.importCsv` cria planilha de CSV em base64 — delimitador detectado fora de aspas, desfaz a neutralização da exportação, restaura números com decimal pt-BR, aceita UTF-8 com/sem BOM e Windows-1252 do Excel; célula numérica tem o mesmo teto de tamanho da célula de texto, em dígitos — inteiro além disso é recusado com `document-rows-invalid`, nunca erro cru de conversão; o texto da planilha no editor usa quoting estilo CSV — célula de texto com `;`, tab, quebra de linha, aspas ou espaços nas bordas é renderizada entre aspas e lida verbatim, então abrir e salvar sem editar nunca reparte nem apara texto; o export HTML da apresentação preserva as linhas do corpo com `<br>` — linhas consecutivas formam um parágrafo, corpo vazio não gera parágrafo fantasma; a escrita recusa nomeado o slide que a gramática do editor não representa — quebra de linha no título, linha em branco no corpo — em vez de gravá-lo para ser partido/truncado no próximo abrir→salvar |
| `GET`/`HEAD /__ordax/native/owner-apps-file?path=` | Serve arquivo de mídia/foto só dentro das raízes de mídia (loopback), para `<audio>/<video>/<img>`. URL direta com Range (206/ETag/If-Range, stream por fd): o player busca sem baixar o arquivo inteiro nem usar blob. |
| `GET /__ordax/native/bluetooth` / `POST /__ordax/native/bluetooth` | GET lista/status; POST `{action: scan\|pair\|trust\|connect\|disconnect\|remove\|untrust, address?}` via bluetoothctl bounded contra o bluetoothd que a primeira consulta sobe com o system bus no chroot do runtime (fail-soft nomeado, pareamentos persistentes em state), MAC validado, indisponível nomeado, nunca auto-aceita desconhecido. |
| `GET /__ordax/native/captive-portal` | Probe 204: `online\|captive\|offline` + URL de login quando captive. |
| `GET /__ordax/native/display-outputs` / `GET /__ordax/native/audio-outputs` | Saídas de vídeo/áudio detectadas (layout extend/mirror e rollback na UI; guarda última tela). Teclas de volume/mudo do notebook agem na saída padrão (passo de 5, rota de software corrigida para a saída física); definir volume audível desmuta. |
| `GET /__ordax/native/owner-devices` | Bateria ponderada por capacidade (saúde/ciclos/voltagem/temperatura/minutos, flags low/critical, AC), fail-soft. |
| `POST /__ordax/native/owner-printer` | `{action: status\|print-text, ...}` CUPS `lpstat`/`lp` via stdin bounded, nome validado, erro honesto. |
| `POST /__ordax/native/owner-ocr` | `{action: status\|recognize, path?, language?}` Tesseract sobre imagem do dono (scan em `scans/` ou foto), confinado à raiz do usuário/state, tamanho/magic bounded, loopback e fechado com sessão bloqueada. Idioma explícito não instalado é recusado nomeado (`ocr-language-missing`), nunca substituído em silêncio; sem `por.traineddata` (o Buildroot pinado não oferece português) o padrão cai para `eng` com `warning: portuguese-missing`. |
| `GET /__ordax/native/owner-disk` / `POST /__ordax/native/owner-disk` | Uso por área (cache/dado/sistema) e limpeza allowlist de caches com recibo, dry-run, symlink nunca segue dado. |
| `POST /__ordax/native/owner-installer-plan` | Plano somente leitura de instalação em disco descartável; recusa boot/removível/pequeno, frase `INSTALAR /dev/<disco>`. Executor destrutivo não tem endpoint (CLI local, ver `ARM64-AND-DISK-INSTALLER.md`). |
| `GET/POST /__ordax/native/owner-dns` | DNS custom com backup do DHCP e restore exato; marcador para o resolver_sync não sobrescrever. |
| `GET/POST /__ordax/native/owner-proxy` | Proxy de sistema (http/https/socks5/socks5h) validado, store 0600 sem ecoar senha; gera `proxy.env` (0600) que `ordax-surface` e `ordax-pull` carregam para navegador/host/git saírem pelo mesmo proxy. `POST {action:set\|clear, proxy?}`. |
| `GET/POST /__ordax/native/owner-local-accounts` | Contas locais multiusuário; principal protegido, PIN scrypt em state 0600, criar exige PIN do principal, trocar exige PIN do destino. |
| `GET/POST /__ordax/native/owner-notifications` | Notificações persistentes bounded (64), concorrência segura. |
| `POST /__ordax/native/devtools` | Git UI/editor/containers/VM/SSH/sync do dono (seção Devtools abaixo). Editor: leitura limitada com `revision` sha256; salvar o arquivo aberto manda `expectedRevision` e mudança externa vira `editor-file-changed` 409 sem sobrescrever; escrita atômica com fsync, arquivo novo 0644, create/rename sem clobber; UI guarda dirty (abrir outro arquivo pede segundo toque), restaura CRLF e nomeia lista truncada/symlink. |
| `POST /__ordax/native/routines` | Rotinas do dono `list\|upsert\|delete\|run-due\|history` (histórico auditável em `ordax/routines-history.jsonl`, poda em 200 recibos; seção Rotinas abaixo). O toggle guarda o estado pretendido no card: cada clique inverte o estado mais recente e os `upsert` de uma rotina são serializados na ordem dos cliques (clique duplo rápido pausa e retoma, nunca reenvia o mesmo valor). |
| `POST /__ordax/native/voice` | Status/speak/transcribe local (ver `OWNER-VOICE-AI.md`). |
| `POST /__ordax/native/voice-conversation` | Conversa por voz transcribe→LLM→speak (seção Conversa por voz abaixo). |
| `GET/POST /__ordax/native/local-ai/*` | Bridge same-origin para o llama-server local-ai (loopback 17865, chave efêmera); não confundir com `ORDAX_LLAMA_URL` da conversa por voz. |

## Módulos

- `system/surface/runtime/owner_state_backup.py`
- `system/surface/runtime/owner_local_apps.py`
- `system/surface/runtime/system_clipboard.py` + `system/surface/workspace/lib/clipboard.mjs` (`copyText`/`pasteText`)
- `system/surface/runtime/secure_boot_status.py`
- `system/surface/runtime/owner_media_share.py`
- `system/surface/runtime/owner_network_extras.py` (DNS + WireGuard import/status/up/down)
- Firewall de entrada do host em `bootstrap/dev-base/ordax-network`
  (`apply_inbound_firewall`, chain `ORDAX-IN` v4+v6, instalada já no
  `--init-hardware`): loopback, established/related, DHCP cliente,
  mDNS 5353, ICMP/ICMPv6, MCP LAN autenticado 17641 e LAN share com
  token em 17642–17661 passam; o resto inbound é DROP. Tráfego
  forwarded de container não entra em INPUT. Fail-soft nomeado;
  `ORDAX_FIREWALL=off` desliga. Hardening sysctl junto: rp_filter
  loose, redirects recusados.
- `system/surface/runtime/owner_proxy.py` (proxy de sistema + `proxy.env`)
- `system/surface/runtime/owner_power.py` + provisionamento em `bootstrap/dev-base/ordax-dev-init` / resume em `bootstrap/initramfs/root/init`
- `system/surface/ui/terminal-controls.mjs` + `owner-media-controls.mjs` (labels `terminal.*`/`media.*` no catálogo i18n, 5 locales de catálogo — não launch-complete; ver [LOCALIZATION](LOCALIZATION.md))
- `system/surface/runtime/owner_calendar_contacts.py` + `system/surface/ui/calendar-contacts-controls.mjs` (slot Sistema)
- `system/surface/runtime/owner_notes_tasks.py` + `system/surface/ui/owner-notes-controls.mjs`
- `system/surface/runtime/owner_apps.py` + `system/surface/ui/owner-apps-controls.mjs`
- Portas JS: `createOwnerSystemPorts` em `system/composition/native/owner-direct.mjs`

Prova física (clipboard no cage, terminal no notebook, restore em stick
novo) continua pendente de hardware; testes de host/módulo cobrem o
contrato.

## Devtools (pacotes do runtime Surface)

Sync local (`sync.plan`/`sync.apply`, manifesto sha256, conflito com
base, rsync ou engine python com o mesmo contrato): origem e destino
aninhados um dentro do outro são recusados (`sync-nested-directory` —
com `delete` a origem dentro do destino era apagada como "extra");
diretório symlink no destino e troca arquivo↔diretório recusam nomeado
(`sync-blocked`, sem escrever fora do destino nem apagar árvore sem
pedido); `exclude` é nome/caminho literal, glob é recusado porque rsync
e python divergiriam; `delete` remove também diretórios extras nos
dois engines e verificação que falha volta `sync-verify-failed`, nunca
sucesso fingido.

Símbolos verificados na fonte pinada Buildroot 2026.08 (tarball oficial,
sha256 de `bootstrap/independent-base/source.json` conferido;
`package/<nome>/Config.in` + `<nome>.mk` para símbolo e caminho do
binário) e resolução Kconfig real (`make defconfig` +
`prepare_config.py verify-resolved`): nenhum símbolo selecionado foi
descartado por `depends` não atendido, e `build.py` re-checa a lista no
`.config` resolvido a cada build. Kernel: símbolos conferidos no
Kconfig do Linux 6.6.158 pinado (sha256 de
`bootstrap/kernel/source.json` conferido) em
`bootstrap/kernel/config/ordax.fragment` (namespaces incl. `USER_NS`,
cgroups, seccomp, overlay já existente, veth/bridge/netfilter
iptables+nftables, `FUSE_FS`, KVM Intel+AMD e vhost-net built-in);
resolução `olddefconfig` completa não rodou neste host (sem flex/bison)
— o gate `verify_resolved_config` do build do kernel rejeita símbolo
não resolvido.

Contrato do backend (`owner_devtools.py`, auditado 12/12/2026):
`containers.status` só declara `daemonOk` após round-trip `info`
(`--version` passa com daemon morto); pidfiles de VM/SSH só valem com
identidade conferida no `/proc/<pid>/cmdline` — PID reaproveitado
nunca é reportado como rodando nem sinalizado; Git status usa
porcelain `-z` (espaços/unicode literais, rename com `origPath`),
diff cobre todos os arquivos marcados e untracked, e clone local só
de dentro das raízes do dono; chave SSH não pode usar nome reservado
(`hostkey`, `authorized_keys`, …) e `authorized_keys` só aceita blob
que decodifica com o algoritmo declarado.

Presentes no defconfig (`ordax_surface_defconfig`), com binário
garantido em `required_runtime_paths` de
`bootstrap/surface-runtime/source.json`:

| Ferramenta | Pacote Buildroot 2026.08 | Binário |
|---|---|---|
| OpenSSH cliente+servidor+key-utils 10.5p1 | `BR2_PACKAGE_OPENSSH{,_CLIENT,_SERVER,_KEY_UTILS}` | `usr/bin/ssh`, `usr/sbin/sshd`, `usr/bin/ssh-keygen` |
| rsync 3.5.0 | `BR2_PACKAGE_RSYNC` | `usr/bin/rsync` |
| nano 9.0 (completo, não tiny) + vim 9.2.0943 | `BR2_PACKAGE_NANO`, `BR2_PACKAGE_VIM` | `usr/bin/nano`, `usr/bin/vim` |
| tmux 3.6b | `BR2_PACKAGE_TMUX` | `usr/bin/tmux` |
| curl 8.22.0 + wget 1.25.0 | `BR2_PACKAGE_LIBCURL_CURL`, `BR2_PACKAGE_WGET` | `usr/bin/curl`, `usr/bin/wget` |
| make 4.4.1 | `BR2_PACKAGE_MAKE` | `usr/bin/make` |

`vim`/`wget` exigem `BR2_PACKAGE_BUSYBOX_SHOW_OTHERS=y`
(visibilidade no Kconfig).

**Containers e VM fora do runtime enxuto (decisão do dono,
14/12/2026):** podman+crun, QEMU e o suporte de rede de containers
(`iproute2`, `nftables`, `fuse-overlayfs`) saíram do defconfig da
Surface. O runtime que a imagem de desenvolvimento carrega é o perfil
enxuto (só o caminho crítico de boot/desktop/pull/MCP); o conjunto
completo — Podman v5.7.0 + crun 1.24, QEMU 11.0.0 e a rede rootless —
está preservado em
`bootstrap/surface-runtime/configs/ordax_surface_full_defconfig.txt`
e volta como **camada posterior** instalada sobre o runtime, o mesmo
padrão dos apps do dono em `state/`. O suporte de kernel a
containers/KVM (namespaces, cgroups, netfilter, KVM, vhost) permanece
no fragmento do kernel, pronto para a camada. Sem podman não há alias
`usr/bin/docker` no runtime enxuto; o backend continua detectando
`docker`/`podman`/`nerdctl` no PATH quando a camada estiver presente.

**Um stack de container só (enxugamento 12/12/2026, histórico):**
docker-engine/docker-cli, nerdctl, containerd, runc e iptables
saíram da imagem base — eram um segundo/terceiro stack Go fazendo o
mesmo trabalho do podman. Em 14/12/2026 o próprio podman saiu do
runtime enxuto (parágrafo acima); quando a camada posterior voltar,
volta um stack só (podman), nunca os duplicados. O ciclo de vida
na UI é completo: rodar, iniciar, parar, reiniciar e logs (`--tail`
limitado a 2000) — container parado religa sem recriar. O EROFS da Surface é gerado com
`mkfs.erofs -zlz4hc,12 -C65536`: LZ4HC escreve o mesmo formato LZ4
que o kernel já descomprime (leitura sem custo novo, só o mkfs
demora mais) e o cluster físico de 64 KiB substitui o padrão de
4 KiB, que limitava a razão nos binários grandes. A provenance traz
`rootfs_file_bytes`, `top_level_bytes` e os 25 maiores arquivos
para a próxima decisão de corte ser medida, não estimada.

Indisponível / não selecionado, com motivo verificado na fonte pinada:

- **dropbear** (2026.94, símbolo existe): instala symlinks
  `usr/bin/ssh` e `usr/bin/scp` para o `dropbearmulti`, colidindo com o
  cliente OpenSSH — quem vence depende da ordem de instalação. Fica o
  OpenSSH completo (cliente, `sshd`, `ssh-keygen`); o backend já trata
  `sshd` como fallback do dropbear.
- **libvirt/virsh** (7.10.0, símbolo existe): com `BR2_INIT_NONE`,
  `BR2_PACKAGE_LIBVIRT` faz `select BR2_PACKAGE_CGROUPFS_MOUNT`, que
  bloqueia o `cgroupfs-v2-mount` do podman. VM é via QEMU da camada
  posterior; virsh só volta se o init virar systemd.
- **micro** (editor): sem pacote no Buildroot 2026.08 pinado; não
  vendorizado (build Go com módulos não é o padrão external simples
  existente). nano+vim cobrem edição.
- **gcc no target**: o Buildroot não tem pacote de toolchain para o
  target (só `BR2_PACKAGE_GCC_FINAL` do toolchain de build); o próprio
  help do pacote `make` registra isso. `make` presente, compilador
  indisponível.
- **QEMU display gtk**: sem opção de frontend GTK no pacote pinado;
  `sdl` e `none` são os displays reais. (QEMU hoje está só no perfil
  completo/camada posterior — ver o parágrafo do runtime enxuto.)

VM/SSH do backend (`owner_devtools.py`): o formato da imagem da VM é
o real (sufixo `qcow2`/`vmdk`/`raw`, `.img` por magic QFI/KDMV) —
nunca `raw` chutado sobre qcow2/vmdk; `vm.stop`/`ssh.server.stop` só
reportam `stopped` com o processo morto de verdade (senão
`*-stop-timeout` nomeado, `force` = SIGKILL). O `sshd` sobe em
foreground (`-D`, como o dropbear `-F`): sem isso ele daemoniza e o
start era reportado como falha com o servidor no ar; start sem
nenhuma chave autorizada avisa `ssh-no-authorized-keys`.
`authorized_keys` preserva linhas existentes byte a byte ao
adicionar/remover — opções `restrict,command=...` e comentários
nunca são descartados em silêncio. O servidor SSH nasce desligado; ligado
pelo dono, volta sozinho a cada início até ele desligar (`server.json` na
pasta do SSH guarda a porta), sempre só por chave, e usa por padrão a porta
17659, uma das que o firewall de entrada deixa passar.

Ressalvas honestas:

- Daemon (`sshd`) é binário presente; o runtime Surface é payload
  EROFS sem PID1 (`BR2_INIT_NONE`), então quem sobe daemon é o
  terminal/backend do dono, não um init. Podman é daemonless e é o
  runtime primário do backend quando a camada posterior está
  instalada; no runtime enxuto ele não está presente.
- tmux pede locale UTF-8; `BR2_GENERATE_LOCALE` não existe para musl
  no pinado (só uClibc/glibc) — musl traz `C.UTF-8` nativo, a provar
  no boot real.
- Tamanho: fechamento medido na resolução do defconfig (Buildroot
  pinado, 12/12/2026): 541 símbolos de pacote após o enxugamento
  (555 antes). O corte enxuto de 14/12/2026 removeu do build, entre
  outros, justamente os blocos estimados em 120–170 MB crus
  (podman+crun, QEMU+blobs) e os demais blocos de abrangência
  (jogos/multimídia/impressão/OCR). No primeiro build enxuto,
  registrar aqui o `size-stats.csv` (`make graph-size`) e o tamanho
  do EROFS do provenance, trocando estimativa por medição.

## Rotinas do dono (agendador)

`state/routines/routines.json` (`ordax.routines/1`): lista de
`{id, enabled, intervalSeconds|null, nextRunAt, command:[argv], timeoutSeconds}`.
`intervalSeconds:null` roda uma vez e desliga. O supervisor chama
`system/services/routines/scheduler.py run-due` ~1×/min em background
(sempre pelo chroot do runtime gráfico, único lugar com python3 — o
rootfs host estático não tem interpretador; dentro do chroot o
scheduler é `/srv/ordax-system/services/routines/scheduler.py` e o
state `/state/...` vira `/ordax/state/...`), com lock anti-duplicação, timeout
por rotina, recibo em `state/routines/history.jsonl` e estado regravado
atomicamente após cada execução. Os recibos são lidos de volta por
`scheduler.py history` (`ordax.routines-history/1`, filtro `--routine`,
`--limit` pelos mais recentes; linha corrompida é contada em
`corruptLines` e pulada, nunca derruba a leitura). Sem arquivo/sem python3: pula com log,
nunca bloqueia boot/update. Períodos perdidos são pulados, sem rajada.
Falhas consecutivas (exit ≠ 0, timeout ou spawn) são contadas em
`consecutiveFailures` no estado e no recibo; sucesso zera o contador.
Ao atingir 5 falhas consecutivas a rotina entra em quarentena: é
desativada com `quarantined: true` no estado, o recibo da execução que
dispara a quarentena a nomeia (`quarantined: consecutive-failures`) e
ela só volta quando o dono a reativar no arquivo — a reativação dá uma
execução de prova: sucesso limpa contador e flag, nova falha
requarentena na hora.
Cada comando roda em grupo de processos próprio: o timeout encerra o
grupo inteiro (SIGTERM, graça vigiada pela existência do grupo, depois
SIGKILL) — nenhum neto sobrevive a uma rotina dada como expirada — e o
recibo do timeout guarda a saída parcial capturada até a morte junto de
`timeoutSeconds`. A saída do comando é decodificada como UTF-8 com
substituição: bytes em outra codificação nunca derrubam o `run-due` nem
envenenam a agenda das rotinas seguintes.
O mesmo poll também é o reserva das rotinas diárias da UI
(`state/ordax/routines.json`, `owner_routines.py run-due --state-root`):
só assume a ocorrência com 2 min de atraso, quando a thread do host já
deveria tê-la executado, com as mesmas ações e o mesmo catch-up de 3h.

Rotinas diárias da UI (`ordax/routines.json`, `HH:MM` + dias da semana,
ações falar/comando/backup/update-check) têm gatilho próprio: thread do
host (`ordax-routines`) chama `run-due` a cada 30s sem nenhuma tela
aberta, com catch-up de 3h medido da ocorrência real — a janela cruza a
meia-noite (rotina das 23:50 dispara ao acordar às 00:20; o filtro de
dias usa o dia da ocorrência e o marcador grava a data dela, sem suprimir
a ocorrência do dia seguinte), no máximo 1×/ocorrência, marcador gravado
antes de executar (crash não repete) e lock anti-duplicação entre thread
e botão manual.

## Conversa por voz

Botão **Falar** na Aura: microfone → `POST /__ordax/native/voice-conversation`
`{audioBase64, mimeType}` (ou `{text}`) → transcrição whisper.cpp local
(`ORDAX_WHISPER_BIN`/`ORDAX_WHISPER_MODEL`, ffmpeg converte webm→wav) →
llama.cpp local OpenAI-compatível (`ORDAX_LLAMA_URL`, padrão
`127.0.0.1:17865` com a chave de `/run/ordax/local-ai-auth/key`;
modelos whisper/piper resolvem em `state/ordax/voice/` por padrão) →
fala Piper/espeak (`ORDAX_PIPER_BIN`/`ORDAX_PIPER_MODEL` sobrescrevem)
em wav base64; sem TTS, a UI lê a resposta com `speechSynthesis` pt-BR.
Cada etapa falha nomeada (`whisper-unavailable`, `llama-unavailable`,
`tts-unavailable`); áudio não sai do aparelho. Módulo:
`system/surface/runtime/voice_conversation.py`.

## Inventário completo de rotas do host (loopback)

Gerado dos constantes `*_PATH` de `native_host_server.py` (74 rotas `__ordax/native` + prefixo local-ai, conferido em `93a254e5e`, 2026-12-12); método e payload de cada rota estão no handler correspondente. Rotas owner-direct estão detalhadas na tabela acima; as demais são superfície interna da Surface (sessão, arquivos, rede, update, loja, diagnóstico).

- `/__ordax/native/audio-outputs`
- `/__ordax/native/bluetooth`
- `/__ordax/native/calendar-contacts`
- `/__ordax/native/captive-portal`
- `/__ordax/native/client-diagnostic`
- `/__ordax/native/clipboard`
- `/__ordax/native/component-runtime`
- `/__ordax/native/component-state`
- `/__ordax/native/device-profile`
- `/__ordax/native/devtools`
- `/__ordax/native/diagnostic-journal`
- `/__ordax/native/display-outputs`
- `/__ordax/native/document-preview`
- `/__ordax/native/file-content`
- `/__ordax/native/file-export`
- `/__ordax/native/file-import`
- `/__ordax/native/files`
- `/__ordax/native/first-run`
- `/__ordax/native/first-run-cursor`
- `/__ordax/native/hardware-inventory`
- `/__ordax/native/health`
- `/__ordax/native/image-preview`
- `/__ordax/native/intelligence-memory`
- `/__ordax/native/keyboard-layout`
- `/__ordax/native/keyboard-layout/apply`
- `/__ordax/native/local-session`
- `/__ordax/native/media-preview`
- `/__ordax/native/metrics`
- `/__ordax/native/network-management`
- `/__ordax/native/network-status`
- `/__ordax/native/owner-apps`
- `/__ordax/native/owner-apps-file`
- `/__ordax/native/owner-backup`
- `/__ordax/native/owner-devices`
- `/__ordax/native/owner-disk`
- `/__ordax/native/owner-dns`
- `/__ordax/native/owner-installer-plan`
- `/__ordax/native/owner-local-accounts`
- `/__ordax/native/owner-media`
- `/__ordax/native/owner-notes`
- `/__ordax/native/owner-notifications`
- `/__ordax/native/owner-printer`
- `/__ordax/native/owner-ocr`
- `/__ordax/native/owner-wireguard`
- `/__ordax/native/power`
- `/__ordax/native/power-capabilities`
- `/__ordax/native/power-status`
- `/__ordax/native/preferences`
- `/__ordax/native/product-connector`
- `/__ordax/native/profile-activation-command`
- `/__ordax/native/profile-activation-state`
- `/__ordax/native/profile-component-inventory`
- `/__ordax/native/profile-content-context`
- `/__ordax/native/profile-content-context-capability`
- `/__ordax/native/project-state`
- `/__ordax/native/recovery-status`
- `/__ordax/native/routines`
- `/__ordax/native/secure-boot`
- `/__ordax/native/session`
- `/__ordax/native/space-selection`
- `/__ordax/native/store-catalog` — snapshot inclui `catalogAgeSeconds` (observação do host, não conteúdo assinado): segundos desde a última verificação remota bem-sucedida do catálogo, carimbada no watermark (`lastVerifiedAtEpoch`) só no promote remoto; `null` = idade desconhecida (nunca verificado remotamente ou relógio incompatível com o carimbo). A Loja avisa quando o catálogo tem 1 dia ou mais.
- `/__ordax/native/store-lifecycle`
- `/__ordax/native/store-local-apps`
- `/__ordax/native/store-local-install`
- `/__ordax/native/store-erase-app-data`
- `/__ordax/native/store-local-uninstall`
- `/__ordax/native/surface-heartbeat`
- `/__ordax/native/sync-checkpoint`
- `/__ordax/native/sync-state`
- `/__ordax/native/terminal`
- `/__ordax/native/trash`
- `/__ordax/native/update`
- `/__ordax/native/update-check`
- `/__ordax/native/update-history`
- `/__ordax/native/voice`
- `/__ordax/native/voice-conversation`
- `/__ordax/native/local-ai/*` (prefixo, bridge local-ai)

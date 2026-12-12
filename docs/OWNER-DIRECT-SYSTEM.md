# Owner-direct system tools (sem barreiras)

O pendrive do dono é ferramenta direta: terminal, backup/restore do
`state/`, clipboard do sistema, mídia/captura/compartilhamento LAN, Secure Boot
informativo, apps locais e notas/tarefas locais
funcionam sem conta, sem entitlement e sem authority de catálogo.
Calendário/contatos locais idem: JSON no `state/`, sem sync obrigatório. O host
loopback (`native_host_server.py`) é a autoridade; falha é honesta e
nomeada, nunca sucesso fingido.

## Endpoints (loopback)

| Rota | Uso |
|---|---|
| `POST /__ordax/native/terminal` | `{command}` → `{stdout, stderr, exitCode}` (30s, saída limitada). UI clicável/OSK na janela Sistema. |
| `POST /__ordax/native/owner-backup` | `{action: export\|inspect\|restore, archive?}`. Export grava `state/ordax/backups/ordax-state-*.tar.gz` 0600 com manifesto sha256 (inclui chave/Wi-Fi/dados; exclui caches/tmp). Restore valida hash/traversal antes de tocar o destino e guarda rollback. Sem senha obrigatória — guarde o arquivo como guarda a chave. |
| `GET/POST /__ordax/native/clipboard` | GET devolve status+texto; POST `{text}` copia, `{action:"clear"}` limpa. Backend Wayland `wl-copy`/`wl-paste` (vendorizado, cage expõe data-control); sem sessão/provider, `503` com `reason`. |
| `GET /__ordax/native/owner-media` | Inventário câmera/microfone/alto-falantes (`/dev/video*`, ALSA pcm). |
| `POST /__ordax/native/owner-media` | `{action: screenshot\|record-start\|record-stop\|share-start\|share-stop\|app-updates}`. Capturas em `state/ordax/captures/` (grim/wf-recorder vendorizados); share LAN somente leitura com token em `state/ordax/shared/` (ou diretório dentro do state); ferramenta ausente = erro nomeado. |
| `GET/POST /__ordax/native/calendar-contacts` | GET: status + próximos eventos + contatos. POST `{action}`: CRUD de eventos/contatos, `import-ics`/`export-ics`, `import-vcard`/`export-vcard` (dedupe por UID), `reminders` (fail-soft via `notify-send`; sem notificador fica pendente, nunca finge entrega). Dados em `state/ordax/calendar-contacts.json` (0600, coberto pelo backup); recorrência básica `FREQ=DAILY\|WEEKLY\|MONTHLY\|YEARLY` + `INTERVAL/COUNT/UNTIL`. |
| `GET /__ordax/native/secure-boot` | `enabled\|disabled\|unknown` via efivars, `blocksBoot:false` sempre. Imagem atual não assinada: ver `USB-DEV-IMAGE.md` § Secure Boot. |
| `POST /__ordax/native/store-local-install` | Checkout `checkout:system/apps/<id>`, caminho local ou URL http/https `.zip`/`.tar.gz`, sempre `verified:false` + aviso. |
| `GET /__ordax/native/store-local-apps` | Lista apps locais instalados (recibo ou não). |
| `POST /__ordax/native/store-local-uninstall` | `{appId}` remove e persiste recibo de remoção. |
| `GET/POST /__ordax/native/owner-wireguard` | GET status+configs (sem chaves); POST `{action: import\|validate\|up\|down, name?, configText?}`. Import recusa hooks de script; `up`/`down` executam o `wg-quick` do rootfs host (via chroot `/proc/1/root`), idempotentes, erro nomeado sem saída crua. DNS do túnel via adaptador `ordax-resolvconf` (snapshot/restaura o DNS do DHCP). |
| `GET /__ordax/native/power-capabilities` / `POST /__ordax/native/power` | Suspender/hibernar sondados ao vivo. O boot stock provisiona swapfile em `state/ordax/swapfile`, grava o alvo de resume (PARTUUID+offset) em `ordax-resume.tsv` na ESP e arma `/sys/power/resume{,_offset}`; o initramfs retoma antes de montar o ext4. Sem swap/resume, hibernar não é anunciado. |
| `GET /__ordax/native/owner-notes?q=&kind=` | Lista/busca notas e tarefas locais (busca case/acento-insensível; `kind=notes\|tasks\|all`). Sem conta. |
| `POST /__ordax/native/owner-notes` | `{action: create-note\|update-note\|delete-note\|create-task\|update-task\|delete-task\|export\|list, ...}`. Tarefa tem `done`/`due` (data ou datetime ISO); export grava Markdown em `state/ordax/exports/notas-tarefas-*.md` 0600 e devolve caminho+conteúdo. Dados em `state/ordax/notes-tasks.json` 0600 (escrita atômica; entra no backup do dono; arquivo corrompido → `notes-store-corrupt`, nunca apagado). UI na janela Sistema, ao lado do terminal. |
| `POST /__ordax/native/owner-apps` | Apps do dono local-first (abas na janela Sistema): `mail.*` (rascunho/envio/import `.eml`; sem SMTP em `state/ordax/apps-data/mail-config.json` o envio fica na caixa de saída local e diz isso), `chat.*` (conversas/mensagens locais, sem protocolo de rede alegado), `media.list`/`playlist.*`, `photos.list`/`photos.saveEdited` (editor canvas girar/espelhar/P&B), `docs.*` (CRUD + export txt/md/html). Dados em `state/ordax/apps-data/` 0600; mídia/fotos varrem `state/ordax/media` e `state/media`. |
| `GET /__ordax/native/owner-apps-file?path=` | Serve arquivo de mídia/foto só dentro das raízes de mídia (loopback), para `<audio>/<video>/<img>`. |

## Módulos

- `system/surface/runtime/owner_state_backup.py`
- `system/surface/runtime/owner_local_apps.py`
- `system/surface/runtime/system_clipboard.py` + `system/surface/workspace/lib/clipboard.mjs` (`copyText`/`pasteText`)
- `system/surface/runtime/secure_boot_status.py`
- `system/surface/runtime/owner_media_share.py`
- `system/surface/runtime/owner_network_extras.py` (DNS + WireGuard import/status/up/down)
- `system/surface/runtime/owner_power.py` + provisionamento em `bootstrap/dev-base/ordax-dev-init` / resume em `bootstrap/initramfs/root/init`
- `system/surface/ui/terminal-controls.mjs` + `owner-media-controls.mjs` (labels `terminal.*`/`media.*` no catálogo i18n, 5 locales)
- `system/surface/runtime/owner_calendar_contacts.py` + `system/surface/ui/calendar-contacts-controls.mjs` (slot Sistema)
- `system/surface/runtime/owner_notes_tasks.py` + `system/surface/ui/owner-notes-controls.mjs`
- `system/surface/runtime/owner_apps.py` + `system/surface/ui/owner-apps-controls.mjs`
- Portas JS: `createOwnerSystemPorts` em `system/composition/native/owner-direct.mjs`

Prova física (clipboard no cage, terminal no notebook, restore em stick
novo) continua pendente de hardware; testes de host/módulo cobrem o
contrato.

## Devtools (pacotes do runtime Surface)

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

Presentes no defconfig (`ordax_surface_defconfig`), com binário
garantido em `required_runtime_paths` de
`bootstrap/surface-runtime/source.json`:

| Ferramenta | Pacote Buildroot 2026.08 | Binário |
|---|---|---|
| OpenSSH cliente+servidor+key-utils 10.5p1 | `BR2_PACKAGE_OPENSSH{,_CLIENT,_SERVER,_KEY_UTILS}` | `usr/bin/ssh`, `usr/sbin/sshd`, `usr/bin/ssh-keygen` |
| rsync 3.5.0 | `BR2_PACKAGE_RSYNC` | `usr/bin/rsync` |
| Podman v5.7.0 (rede rootless via passt) | `BR2_PACKAGE_PODMAN`, `BR2_PACKAGE_PODMAN_NET_PASST` | `usr/bin/podman` |
| Docker engine+CLI 28.5.2 | `BR2_PACKAGE_DOCKER_ENGINE`, `BR2_PACKAGE_DOCKER_CLI` | `usr/bin/dockerd`, `usr/bin/docker` |
| nerdctl 1.7.3 + containerd 2.0.11 | `BR2_PACKAGE_NERDCTL`, `BR2_PACKAGE_CONTAINERD` | `usr/bin/nerdctl`, `usr/bin/containerd` |
| runc 1.3.6 + crun 1.24 | `BR2_PACKAGE_RUNC`, `BR2_PACKAGE_CRUN` | `usr/bin/runc`, `usr/bin/crun` |
| QEMU system x86_64 11.0.0 (KVM+TCG, tools, SLIRP, SDL) | `BR2_PACKAGE_QEMU{,_SYSTEM,_SYSTEM_KVM,_SYSTEM_TCG,_CHOOSE_TARGETS,_TARGET_X86_64,_TOOLS,_SLIRP,_SDL}` | `usr/bin/qemu-system-x86_64`, `usr/bin/qemu-img` |
| nano 9.0 (completo, não tiny) + vim 9.2.0943 | `BR2_PACKAGE_NANO`, `BR2_PACKAGE_VIM` | `usr/bin/nano`, `usr/bin/vim` |
| tmux 3.6b | `BR2_PACKAGE_TMUX` | `usr/bin/tmux` |
| curl 8.22.0 + wget 1.25.0 | `BR2_PACKAGE_LIBCURL_CURL`, `BR2_PACKAGE_WGET` | `usr/bin/curl`, `usr/bin/wget` |
| make 4.4.1 | `BR2_PACKAGE_MAKE` | `usr/bin/make` |

Suporte de rede de containers/VM também selecionado: `iproute2`,
`nftables`, `iptables` com compat nft (`BR2_PACKAGE_IPTABLES_NFTABLES`,
um backend só: docker usa iptables-compat, netavark usa nftables) e
`fuse-overlayfs` (overlay rootless). `vim`/`wget` exigem
`BR2_PACKAGE_BUSYBOX_SHOW_OTHERS=y` (visibilidade no Kconfig).

Indisponível / não selecionado, com motivo verificado na fonte pinada:

- **dropbear** (2026.94, símbolo existe): instala symlinks
  `usr/bin/ssh` e `usr/bin/scp` para o `dropbearmulti`, colidindo com o
  cliente OpenSSH — quem vence depende da ordem de instalação. Fica o
  OpenSSH completo (cliente, `sshd`, `ssh-keygen`); o backend já trata
  `sshd` como fallback do dropbear.
- **libvirt/virsh** (7.10.0, símbolo existe): com `BR2_INIT_NONE`,
  `BR2_PACKAGE_LIBVIRT` faz `select BR2_PACKAGE_CGROUPFS_MOUNT`, que o
  `docker-engine` proíbe (`depends on !BR2_PACKAGE_CGROUPFS_MOUNT`) e
  que bloqueia o `cgroupfs-v2-mount` do podman. VM é via QEMU direto;
  virsh só volta se o init virar systemd ou o docker-engine sair.
- **micro** (editor): sem pacote no Buildroot 2026.08 pinado; não
  vendorizado (build Go com módulos não é o padrão external simples
  existente). nano+vim cobrem edição.
- **gcc no target**: o Buildroot não tem pacote de toolchain para o
  target (só `BR2_PACKAGE_GCC_FINAL` do toolchain de build); o próprio
  help do pacote `make` registra isso. `make` presente, compilador
  indisponível.
- **QEMU display gtk**: sem opção de frontend GTK no pacote pinado;
  `sdl` e `none` são os displays reais.

Ressalvas honestas:

- Daemons (`dockerd`, `containerd`, `sshd`) são binários presentes; o
  runtime Surface é payload EROFS sem PID1 (`BR2_INIT_NONE`), então
  quem sobe daemon é o terminal/backend do dono, não um init. Podman é
  daemonless e é o runtime primário do backend.
- tmux pede locale UTF-8; `BR2_GENERATE_LOCALE` não existe para musl
  no pinado (só uClibc/glibc) — musl traz `C.UTF-8` nativo, a provar
  no boot real.
- Tamanho: +77 símbolos de pacote no `.config` resolvido (462 → 539,
  incl. host-go/host-rustc de build). Estimativa, não medição (build
  completo não rodou): binários Go (podman/docker/containerd/nerdctl/
  runc), QEMU+blobs e runtime do vim (~11 MB) somam ordem de
  150–300 MB crus, talvez 80–180 MB no EROFS LZ4. Medir no próximo
  build do runtime e registrar aqui.

## Rotinas do dono (agendador)

`state/routines/routines.json` (`ordax.routines/1`): lista de
`{id, enabled, intervalSeconds|null, nextRunAt, command:[argv], timeoutSeconds}`.
`intervalSeconds:null` roda uma vez e desliga. O supervisor chama
`system/services/routines/scheduler.py run-due` ~1×/min em background
(host python3 ou chroot do runtime), com lock anti-duplicação, timeout
por rotina, recibo em `state/routines/history.jsonl` e estado regravado
atomicamente após cada execução. Sem arquivo/sem python3: pula com log,
nunca bloqueia boot/update. Períodos perdidos são pulados, sem rajada.

## Conversa por voz

Botão **Falar** na Aura: microfone → `POST /__ordax/native/voice-conversation`
`{audioBase64, mimeType}` (ou `{text}`) → transcrição whisper.cpp local
(`ORDAX_WHISPER_BIN`/`ORDAX_WHISPER_MODEL`, ffmpeg converte webm→wav) →
llama.cpp local OpenAI-compatível (`ORDAX_LLAMA_URL`, padrão
`127.0.0.1:8080`) → fala Piper/espeak-ng (`ORDAX_PIPER_BIN`/`ORDAX_PIPER_MODEL`)
em wav base64; sem TTS, a UI lê a resposta com `speechSynthesis` pt-BR.
Cada etapa falha nomeada (`whisper-unavailable`, `llama-unavailable`,
`tts-unavailable`); áudio não sai do aparelho. Módulo:
`system/surface/runtime/voice_conversation.py`.

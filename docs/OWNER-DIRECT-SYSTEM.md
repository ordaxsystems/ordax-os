# Owner-direct system tools (sem barreiras)

O pendrive do dono é ferramenta direta: terminal, backup/restore do
`state/`, clipboard do sistema, mídia/captura/compartilhamento LAN, Secure Boot
informativo e apps locais
funcionam sem conta, sem entitlement e sem authority de catálogo. O host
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
| `GET /__ordax/native/secure-boot` | `enabled\|disabled\|unknown` via efivars, `blocksBoot:false` sempre. Imagem atual não assinada: ver `USB-DEV-IMAGE.md` § Secure Boot. |
| `POST /__ordax/native/store-local-install` | Checkout `checkout:system/apps/<id>`, caminho local ou URL http/https `.zip`/`.tar.gz`, sempre `verified:false` + aviso. |
| `GET /__ordax/native/store-local-apps` | Lista apps locais instalados (recibo ou não). |
| `POST /__ordax/native/store-local-uninstall` | `{appId}` remove e persiste recibo de remoção. |
| `GET/POST /__ordax/native/owner-wireguard` | GET status+configs (sem chaves); POST `{action: import\|validate\|up\|down, name?, configText?}`. Import recusa hooks de script; `up`/`down` executam o `wg-quick` do rootfs host (via chroot `/proc/1/root`), idempotentes, erro nomeado sem saída crua. DNS do túnel via adaptador `ordax-resolvconf` (snapshot/restaura o DNS do DHCP). |
| `GET /__ordax/native/power-capabilities` / `POST /__ordax/native/power` | Suspender/hibernar sondados ao vivo. O boot stock provisiona swapfile em `state/ordax/swapfile`, grava o alvo de resume (PARTUUID+offset) em `ordax-resume.tsv` na ESP e arma `/sys/power/resume{,_offset}`; o initramfs retoma antes de montar o ext4. Sem swap/resume, hibernar não é anunciado. |

## Módulos

- `system/surface/runtime/owner_state_backup.py`
- `system/surface/runtime/owner_local_apps.py`
- `system/surface/runtime/system_clipboard.py` + `system/surface/workspace/lib/clipboard.mjs` (`copyText`/`pasteText`)
- `system/surface/runtime/secure_boot_status.py`
- `system/surface/runtime/owner_media_share.py`
- `system/surface/runtime/owner_network_extras.py` (DNS + WireGuard import/status/up/down)
- `system/surface/runtime/owner_power.py` + provisionamento em `bootstrap/dev-base/ordax-dev-init` / resume em `bootstrap/initramfs/root/init`
- `system/surface/ui/terminal-controls.mjs` + `owner-media-controls.mjs` (labels `terminal.*`/`media.*` no catálogo i18n, 5 locales)
- Portas JS: `createOwnerSystemPorts` em `system/composition/native/owner-direct.mjs`

Prova física (clipboard no cage, terminal no notebook, restore em stick
novo) continua pendente de hardware; testes de host/módulo cobrem o
contrato.

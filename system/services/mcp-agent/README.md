# Stick MCP agent (Owner USB Dev)

Ferramenta do dono, não produto. Sobe sozinha com a sessão Surface
(`ensure_mcp_agent` em `system/surface/bin/ordax-surface`, fail-soft)
sempre que houver chave semeada — a chave é o portão, não o perfil;
sem chave, fica desligado e nada escuta. Conecta para fora por
long-poll HTTP na ponte `tools/mcp-relay/` (Cloudflare Worker
`ordax-stick-mcp`) e expõe a mão completa do agente no stick:
system_info, terminal_exec, process_start/process_log/process_kill/
process_list (comando longo em background, sem travar a fila; o
registro de cada processo é persistido em `processes/<id>.json` ao
lado do log, então um restart do agente recupera log/lista/kill dos
processos que sobrevivem em sessão própria — a identidade recuperada
é o par pid+instante de início de `/proc`, pid reutilizado nunca é
sinalizado, e o código de saída de processo recuperado já encerrado
é reportado como desconhecido, nunca inventado; process_kill com
TERM ignorado escala para SIGKILL no grupo inteiro — a chamada só
volta com o processo morto ou reportado rodando),
list_directory, read_text_file (offset/limit), write_text_file
(append) — a escrita de texto é atômica (staging ao lado do alvo +
fsync + `os.replace`, preservando o modo do arquivo e a semântica
de escrita através de symlink): uma escrita interrompida (corte de
energia, ENOSPC) nunca destrói o conteúdo bom anterior —,
git_status, commit_and_push (commit + push main, nunca
forçado; token GitHub opcional semeado, sem ele falha honesto),
screenshot (grim via **wlr-screencopy**, click via wlrctl/
**virtual-pointer**, key/type_text via wtype/**virtual-keyboard** —
o cage/wlroots cria esses três managers incondicionalmente, sem flag
nem opção de build; o launcher usa só `cage -s` = VT switching.
Ambiente Wayland da sessão descoberto em `/proc` do cage ou socket em
`/run/ordax-surface`/`/run/user/*` — display só é adotado com o socket
vivo: resto de compositor morto (arquivo de socket sem ninguém
escutando, inclusive no próprio ambiente herdado do agente) é
ignorado e a descoberta segue até a sessão viva; erro honesto se
ferramenta/sessão ausentes; `click` valida x/y/botão antes de
qualquer lookup — coordenada é inteira exata de 0 a 100000 (float
integral como 640.0 vale; bool, string, fração, NaN/inf e fora da
faixa são erro nomeado do chamador, nunca coagidos a um clique em
outro lugar) e timeout de ferramenta de entrada é nomeado
(`{tool} failed: ... timed out after 15s`), nunca `TimeoutExpired`
cru), restart_surface (mata a Surface, o
supervisor relança, verificação de morte/relançamento), update_now
(escreve `manual-check-request` do supervisor), network_status
(IP/rota/SSID, sem senha) e logs (update, launcher do MCP, broker de
rede, host, http, time_sync) e crash_bundle (1 clique: JSON limitado a 256 KiB com
logs conhecidos + guardian, estado allowlist — healthy-sha, saúde/
heartbeat da Surface sem bootId, load/memória/disco — e boot timing
de `/proc/uptime`+`btime` com idade/`seconds_after_boot` de cada log;
todo texto passa por redação de segredo: PSK/senha/token/secret/
Authorization/Bearer, userinfo de URL e o valor exato da chave
semeada e do token GitHub opcional, que são lidos só para serem
removidos; `logs` usa a mesma redação). Além dessas: `file_watch` (start/poll com espera opcional/stop/list,
diff de metadados até 500 arquivos, caminho sensível recusado/pulado),
`clipboard` (status/get/set/clear via wl-copy/wl-paste, texto por
stdin/stdout nunca argv, teto 1 MiB; falha de set/clear nomeia o
motivo do wl-copy — o stderr dele vai para um arquivo temporário,
não para um pipe que o filho que serve a seleção travaria nem para
o DEVNULL que descartava o motivo; get com prazo nomeado de 5s —
no estouro o grupo inteiro do wl-paste é morto, porque um filho
dele segurando o pipe manteria a leitura presa), `notify` (post/list/dismiss/clear
na mesma store persistente 0600 do centro de notificações da Surface,
schema `ordax.owner-notifications/1`), `power` (status com capacidade
suspend/hibernate — swap utilizável + resume, igual ao `owner_power` —
e bateria; suspend/hibernate com recusa nomeada antes de escrever —
a chamada só retorna depois do resume, então pelo relay a resposta pode
estourar o timeout enquanto a máquina dorme; a ação aconteceu),
`wifi_connect` (connect/reconnect/disconnect/forget pelo mesmo broker
de rede da UI: SSID/PSK em hex no request 0600, senha nunca em argv,
log ou resultado) e `update_status` (estado detalhado do supervisor:
state.json allowlist, SHAs atual/anterior/pinado/rejeitado, saúde,
heartbeat, motivo do remote-check e histórico, com redação). São
**29 ferramentas** no total, idênticas na ponte e no LAN
(`tools/list` igual nos dois). Na LAN a chave mestra nunca trafega:
bearer é derivada HMAC e o transporte é TLS com certificado pinado
(seção LAN abaixo).
Ferramenta nova na ponte exige redeploy do Worker
(`wrangler deploy` em `tools/mcp-relay/`); sem redeploy, o relay
responde `unknown tool: <nova>` e só o LAN direto a expõe.

Roda **dentro do chroot do runtime gráfico** (python3 só existe lá; o
rootfs owner é estático e não tem python), lançado depois dos bind
mounts: enxerga a partição em `/ordax` (state em `/ordax/state/ordax`,
checkout em `/ordax/workspace/ordax`), `/proc`, `/sys`, `/dev` e `/run`
do host. `terminal_exec` é o shell desse chroot; para o shell do
**host**, `host_exec` faz `busybox chroot /proc/1/root /bin/sh -c ...`
(PID 1 é o init do host, `/proc` é o do host), com ambiente mínimo —
nada herdado, nenhum segredo vaza para o shell do host. Transferência
binária byte-exata em chunks: `read_binary_chunk`/`write_binary_chunk`
(base64, até 1 MiB por chunk, offset/next_offset/eof, sha256 do chunk;
na escrita o sha256 esperado é verificado antes de gravar e
`truncate` reinicia o arquivo no offset). Chunk que cria o arquivo
(ou pastas pai novas) é acompanhado de fsync dos diretórios que
guardam essas entradas — fsync só do arquivo não persiste o nome, e
o chunk confirmado sumiria inteiro num corte de energia. Caminho sensível é recusado
nos dois sentidos (`.env*`, `id_rsa*`, `*.pem`/`*.key`, `*token*`/
`*secret*`/credencial, `.ssh`/`.gnupg`/`.aws`, a chave e o token
provisionados — inclusive via symlink); erro nunca carrega conteúdo.
Execução síncrona (`terminal_exec`/`host_exec` e internos) guarda só a
cauda da saída em memória (conta o total, descarta o resto —
`output_bytes`/`output_truncated` no resultado), roda em grupo de
processos próprio com stdin fechado e, no timeout, mata o grupo inteiro
(TERM→KILL) em vez de deixar filhos órfãos; a saída de timeout passa
pela mesma redação de segredos do caminho normal.

## Chave: gravada só no pendrive

A imagem publicada pelo CI **não leva chave**: o repositório é público e
o artifact pode ser baixado por qualquer conta do GitHub. O dono grava a
chave no próprio pendrive, em `state/ordax/mcp/key` (0600). A mesma
chave é o segredo do Worker e a credencial do conector no Muse.
Sem o arquivo, o agente fica desligado e o resto do sistema segue igual.

Deploy da ponte: `wrangler deploy` em `tools/mcp-relay/` +
`wrangler secret put ORDAX_STICK_MCP_KEY`.

## MCP direto na rede local (LAN, porta 17641)

Além do long-poll para a ponte, o agente escuta **direto na rede local**
na porta fixa **17641** (IPv4 + IPv6 quando disponível, todas as
interfaces), com o mesmo protocolo MCP JSON-RPC da ponte (`initialize`,
`ping`, `tools/list`, `tools/call` em `POST /mcp`). Assim o PC do dono
acessa o notebook pela Wi-Fi, computador↔notebook, sem depender do
relay — útil para corrigir o notebook mesmo se a ponte/internet estiver
fora. O relay continua funcionando em paralelo; se a porta 17641
estiver ocupada ou o bind falhar, o servidor LAN não sobe, o agente
registra no log e o long-poll segue normalmente (fail-soft).

### Chave derivada: a chave mestra nunca trafega na LAN

A autenticação LAN **não** usa a chave mestra (a do relay): usa uma
derivada por HMAC-SHA256 com separação de domínio,
`hex(HMAC_SHA256(chave_mestra, "ordax-mcp-lan-v1"))`, comparação em
tempo constante. Quem capturar o bearer da LAN (Wi-Fi com PSK
compartilhada, rede pública, ARP spoof, `ordax.local` falsificado por
mDNS) ganha só acesso LAN — nunca a ponte/relay de qualquer lugar — e
a chave mestra continua só no stick, no Worker e no PC do dono. O PC
calcula a derivada da chave que já tem, sem digitar nada no notebook:

```sh
ORDAX_MCP_LAN_KEY=$(python3 -c 'import hashlib,hmac,os;print(hmac.new(os.environ["ORDAX_STICK_MCP_KEY"].encode(),b"ordax-mcp-lan-v1",hashlib.sha256).hexdigest())')
```

### TLS com certificado pinado (TOFU pelo canal confiável)

O transporte é **HTTPS** (TLS ≥ 1.2) com certificado EC P-256
autoassinado gerado uma vez no primeiro start pelo binário `openssl`
do runtime gráfico (`BR2_PACKAGE_OPENSSL_BIN`), persistido em
`state/ordax/mcp/lan-tls/` (diretório 0700, chave 0600, validade
3650 dias, SAN `ordax.local`/`localhost`/`127.0.0.1`). Par
corrompido/expirado é regenerado automaticamente (o fingerprint muda).
O fingerprint SHA-256 e o pin SPKI são públicos e saem em
`network_status` (`lan_tls_fingerprint_sha256`,
`lan_tls_spki_pin_sha256`) e no TXT do mDNS (`scheme=https`,
`auth=derived-hmac-sha256-v1`, `fp=...`). **mDNS não é autenticado**:
confirme o fingerprint por um canal confiável — `network_status` pela
ponte (relay HTTPS) ou a tela do notebook — antes de pinar; depois
disso um `ordax.local` falsificado não passa. Exemplo do PC:

```sh
curl -s https://ordax.local:17641/mcp \
  --pinnedpubkey "sha256//$ORDAX_MCP_LAN_SPKI_PIN" -k \
  -H "Authorization: Bearer $ORDAX_MCP_LAN_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

(`-k` + `--pinnedpubkey`: o pin SPKI é a verificação; ignora CA, nome
e validade — importante porque o relógio do notebook pode estar errado
antes do NTP. Sem pin, `-k` sozinho aceita qualquer certificado e
volta a confiar só na chave derivada.)

Se o TLS não puder subir (binário `openssl` ausente, geração falhou,
ou `ORDAX_MCP_LAN_TLS=off`), o servidor LAN **não trava**: sobe HTTP
puro só com a chave derivada — a mestra continua recusada — e registra
`WARNING lan tls unavailable (...)` no log e `lan_tls_error` no
`network_status`. É degradação nomeada para a mão do dono nunca ficar
sem acesso local; a imagem normal traz o `openssl` e sobe HTTPS.

Limites do servidor LAN: corpo até 16 MiB, timeout de socket de 30 s
por leitura/escrita, no máximo 8 requisições executando e 16 conexões
aceitas simultâneas (excesso é fechado/`503`), framing ambíguo
(`Content-Length` duplicado divergente, `Transfer-Encoding`) recusado
com `400`, e throttle de autenticação por IP (30 falhas/min → `429`,
com atraso de 0,25 s por falha). Sem chave na imagem, nada escuta —
nem relay, nem LAN.

Descobrir o IP do notebook: na lista de dispositivos conectados do
roteador, no painel de rede da Surface (`https://ordax.local:17641`),
ou `network_status` pela ponte.

Segurança: quem tem a chave derivada tem `terminal_exec` no notebook
pela LAN, ou seja, acesso total local — trate-a como senha de root
local e a mestra como senha de root global. Não faça port-forward da
17641 no roteador nem exponha essa porta à internet; para acesso de
fora da rede local, use a ponte (relay HTTPS).

## Acesso pelo Forge (`forge_link.py`)

Segundo caminho de acesso remoto, sem segredo em imagem: o dono abre
**Acesso remoto** na barra do USB dev e digita um código de uso único gerado
no Forge (Segurança → Adicionar outro computador). A chave do computador fica
só no pendrive, em `state/ordax/forge/device.json` (0600). Com esse arquivo, a
sessão Surface mantém uma conexão de saída com o relay do Forge e as IAs do
dono chamam este computador pelo nome, `OrdaX USB`.

Ferramentas: `system.info`, `shell.run`, `artifact.push|fetch` (galeria do Forge ↔ este computador, até 2 GB), `fs.read|write|list|stat`,
`process.start|stop|list|logs|list_all` e `git.status|log|diff`; o resto se faz
por `shell.run`. Os comandos rodam no hospedeiro. O PARAR remoto só trava;
liberar é feito na janela, neste computador.

A pessoa também pode ver esta tela e mexer nela pelo próprio celular (`forge_screen.py`).
É desligado até ela marcar em Acesso remoto; nenhuma IA alcança, e um aviso aparece aqui
quando a tela é aberta de longe.

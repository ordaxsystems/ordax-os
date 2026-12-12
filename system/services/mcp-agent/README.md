# Stick MCP agent (Owner USB Dev)

Ferramenta do dono, não produto. Sobe sozinha com a sessão Surface
(`ensure_mcp_agent` em `system/surface/bin/ordax-surface`, fail-soft)
sempre que houver chave semeada — a chave é o portão, não o perfil;
sem chave, fica desligado e nada escuta. Conecta para fora por
long-poll HTTP na ponte `tools/mcp-relay/` (Cloudflare Worker
`ordax-stick-mcp`) e expõe a mão completa do agente no stick:
system_info, terminal_exec, process_start/process_log/process_kill/
process_list (comando longo em background, sem travar a fila),
list/read (offset/limit)/write (append) arquivos, git_status,
screenshot (grim via **wlr-screencopy**, click via wlrctl/
**virtual-pointer**, key/type_text via wtype/**virtual-keyboard** —
o cage/wlroots cria esses três managers incondicionalmente, sem flag
nem opção de build; o launcher usa só `cage -s` = VT switching.
Ambiente Wayland da sessão descoberto em `/proc` do cage ou socket em
`/run/ordax-surface`/`/run/user/*`; erro honesto se ferramenta/sessão
ausentes), restart_surface (mata a Surface, o
supervisor relança, verificação de morte/relançamento), update_now
(escreve `manual-check-request` do supervisor), network_status
(IP/rota/SSID, sem senha) e logs (update, launcher do MCP, broker de
rede, host) e crash_bundle (1 clique: JSON limitado a 256 KiB com
logs conhecidos + guardian, estado allowlist — healthy-sha, saúde/
heartbeat da Surface sem bootId, load/memória/disco — e boot timing
de `/proc/uptime`+`btime` com idade/`seconds_after_boot` de cada log;
todo texto passa por redação de segredo: PSK/senha/token/secret/
Authorization/Bearer, userinfo de URL e o valor exato da chave
semeada e do token GitHub opcional, que são lidos só para serem
removidos; `logs` usa a mesma redação). Além dessas: `file_watch` (start/poll com espera opcional/stop/list,
diff de metadados até 500 arquivos, caminho sensível recusado/pulado),
`clipboard` (status/get/set/clear via wl-copy/wl-paste, texto por
stdin/stdout nunca argv, teto 1 MiB), `notify` (post/list/dismiss/clear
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
(`tools/list` igual nos dois).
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
`truncate` reinicia o arquivo no offset). Caminho sensível é recusado
nos dois sentidos (`.env*`, `id_rsa*`, `*.pem`/`*.key`, `*token*`/
`*secret*`/credencial, `.ssh`/`.gnupg`/`.aws`, a chave e o token
provisionados — inclusive via symlink); erro nunca carrega conteúdo.

## Chave: zero digitação

A chave vem pré-provisionada na imagem: o workflow de publish lê o
segredo do GitHub **`ORDAX_STICK_MCP_KEY`** e o builder semeia em
`state/ordax/mcp/key` (0600), sem aparecer em receipt nem log. A mesma
chave é o segredo do Worker e a credencial do conector no Muse.
Sem segredo no build, a imagem sai sem chave e o agente fica desligado.
O dono não digita nem cola nada em lugar nenhum.

Deploy da ponte: `wrangler deploy` em `tools/mcp-relay/` +
`wrangler secret put ORDAX_STICK_MCP_KEY`.

## MCP direto na rede local (LAN, porta 17641)

Além do long-poll para a ponte, o agente escuta **direto na rede local**
na porta fixa **17641** (IPv4, todas as interfaces), com o mesmo
protocolo MCP JSON-RPC da ponte (`initialize`, `ping`, `tools/list`,
`tools/call` em `POST /mcp`). Assim o PC do dono acessa o notebook pela
Wi-Fi, computador↔notebook, sem depender do relay — útil para corrigir
o notebook mesmo se a ponte/internet estiver fora. O relay continua
funcionando em paralelo; se a porta 17641 estiver ocupada ou o bind
falhar, o servidor LAN não sobe, o agente registra no log e o long-poll
segue normalmente (fail-soft).

Autenticação obrigatória: `Authorization: Bearer <chave>`, a **mesma**
chave pré-provisionada de `/state/ordax/mcp/key` (comparação em tempo
constante). Sem chave na imagem, nada escuta — nem relay, nem LAN.
Limites do servidor LAN: corpo da requisição até 16 MiB, timeout de
socket de 30 s por leitura/escrita e no máximo 8 requisições
simultâneas (excesso recebe `503`).

Descobrir o IP do notebook: na lista de dispositivos conectados do
roteador, ou no próprio notebook com `ip addr` (endereço `inet` da
interface Wi-Fi, ex.: `192.168.0.42`). Exemplo do PC (a chave é a mesma
do segredo `ORDAX_STICK_MCP_KEY`; não cole a chave real em documento
nenhum):

```sh
curl -s http://192.168.0.42:17641/mcp \
  -H "Authorization: Bearer $ORDAX_STICK_MCP_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Segurança: é HTTP sem TLS, pensado **só para a LAN confiável de casa**.
Quem tem a chave tem `terminal_exec` no notebook, ou seja, acesso
total — trate a chave como senha de root. Não faça port-forward da
17641 no roteador nem exponha essa porta à internet; para acesso de
fora da rede local, use a ponte (relay HTTPS). Em Wi-Fi pública ou de
terceiros, considere o notebook alcançável por qualquer um na rede
(a chave continua obrigatória, mas o tráfego não é cifrado).

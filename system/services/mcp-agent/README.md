# Stick MCP agent (Owner USB Dev)

Ferramenta do dono, não produto. Sobe sozinha com a sessão Surface
(`ensure_mcp_agent` em `system/surface/bin/ordax-surface`, fail-soft,
só no perfil owner-development), conecta para fora por long-poll HTTP
na ponte `tools/mcp-relay/` (Cloudflare Worker `ordax-stick-mcp`) e
expõe: system_info, terminal_exec, list/read/write arquivos,
process_list, git_status, screenshot (se houver grim no host).

## Chave: zero digitação

A chave vem pré-provisionada na imagem: o workflow de publish lê o
segredo do GitHub **`ORDAX_STICK_MCP_KEY`** e o builder semeia em
`state/ordax/mcp/key` (0600), sem aparecer em receipt nem log. A mesma
chave é o segredo do Worker e a credencial do conector no Muse.
Sem segredo no build, a imagem sai sem chave e o agente fica desligado.
O dono não digita nem cola nada em lugar nenhum.

Deploy da ponte: `wrangler deploy` em `tools/mcp-relay/` +
`wrangler secret put ORDAX_STICK_MCP_KEY`.

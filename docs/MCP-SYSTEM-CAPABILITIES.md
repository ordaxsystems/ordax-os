# MCP e capacidades compartilhadas do OrdaX OS

Status: **fronteira de arquitetura + preflight compartilhado implementado; OrdaX MCP (Platform) é a única superfície MCP externa de produto para ChatGPT; despacho geral de apps NÃO ativado. Separado disso existe o stick MCP owner-direct do dono (seção própria abaixo), que não é superfície de produto.** (revisado 2026-12-21) · canal: produto (stick: owner-direct)

## As três superfícies MCP × estado

| Superfície | Canal | Estado |
|---|---|---|
| Product MCP da Platform (`mcp.ordax.com.br/mcp`) | produto | Única superfície MCP externa de produto. O OS hoje só anuncia presença (`capability_digest=null`, sem executor de ações — ver `docs/INTELLIGENCE.md`); despacho geral de apps NÃO ativado. "MCP conectado" ≠ "OS executável remotamente". |
| Stick MCP do pendrive do dono (29 ferramentas) | owner-direct | Ferramenta pessoal do dono, sem grant/entitlement/policy da Platform por desenho; não é superfície de produto (seção própria abaixo). |
| Device Agent (`docs/DEVICE-AGENT-PROJECTS-WEB-MCP.md`) | produto (futuro) | Fundação source em implementação; não é claim de disponibilidade pública. |

## Decisão de ownership

O MCP **não é um aplicativo** e o OrdaX OS não depende do Studio para funcionar.
É uma interface/protocolo para clientes autorizados consumirem capacidades do
sistema e, quando permitido, de apps instalados. O servidor remoto MCP pertence
à Platform e o broker local/permits ao OrdaX OS. No Windows, o Runtime fornece
o host equivalente; Studio apresenta telas administrativas Owner no Windows,
sem se tornar a autoridade.

```text
ChatGPT / Grok / cliente MCP externo     Intelligence local
                 |                              |
                 v                              v
             Product MCP                 System tool contract
          (Platform + OAuth)                     |
                 |                               |
                 +-------> OrdaX capability boundary <-------+
                                   |                          |
                        system identity / policies        apps autorizados
                        Space / project / device          Pedidos, Notas,
                        local + remote grants             Files, impressão 3D...
                                   |
                             canonical Action Gateway
                                   |
                           adapter instalado/verificado
                                   |
                             receipt + audit
```

Cada consumidor tem identidade independente: **conta/actor + cliente OAuth
externo ou appId instalado + deviceId + Space + projeto/escopo + capability
+ modo de acesso**. A identidade da IA, o nome do app, o manifesto de intents
ou a presença na Loja não conferem permissão.

## Superfície MCP externa única

Para clientes ChatGPT e integrações externas do usuário, existe um único servidor MCP público: **OrdaX MCP**, em `https://mcp.ordax.com.br/mcp`, cujo owner é a Platform. O catálogo do Forge pode ser projetado dinamicamente dentro dessa sessão autenticada; isso não cria um segundo servidor, cadastro OAuth, endpoint público ou autoridade de grants.

O Forge continua sendo um aplicativo do owner `ordax-apps`: conserva seu catálogo App-owned, interface, protocolo interno, executor, estado de projeto/Task e recibos. A Platform hospeda o gateway interno e conserva as ações/recibos PostgreSQL já existentes; o Runtime nativo continua como executor local do Forge. A integração usa a identidade OAuth OrdaX conectada, seleção explícita de instância e os mesmos fences/recibos. Não copiar Tasks para o SQLite do Runtime nem criar uma segunda fila.

O endpoint MCP público histórico `https://forge-mcp.ordax.com.br/mcp` e os caminhos OAuth discovery estão aposentados (`410`); o único servidor MCP do ChatGPT é `https://mcp.ordax.com.br/mcp`. Até a atualização física do cliente Forge estar comprovada, o hostname antigo mantém somente uma ponte temporária para as rotas nativas autenticadas `/v1/forge/instance/*`, roteadas ao mesmo gateway canônico; quaisquer outros caminhos respondem `410`. Remover essa compatibilidade em mudança separada após presença e receipts comprovados pela rota canônica. Não apagar instâncias, projetos, Tasks, SQLite, auditoria ou receipts.

Essa integração é específica do Forge e **não** ativa um broker genérico para execução de qualquer aplicativo. Os gates de identidade de pacote, Space, capability, permissão local, grant remoto e receipt continuam obrigatórios para cada capacidade nativa.

## Stick MCP (owner-direct) — ferramenta do dono, não produto

Além do Product MCP da Platform acima, o pendrive Owner Development roda um
agente MCP próprio do dono: `system/services/mcp-agent/agent.py` (README do
serviço é a referência operacional completa). São **29 ferramentas**,
incluindo `terminal_exec`, `host_exec`, `commit_and_push` e `crash_bundle`,
expostas por dois transportes a partir da chave semeada na imagem (zero
digitação): relay HTTPS `tools/mcp-relay/worker.mjs` (Cloudflare Worker,
long-poll, chave mestra) e LAN direta na porta **17641**
(`https://ordax.local:17641` via mDNS) com TLS de certificado
autoassinado pinado por fingerprint/SPKI e bearer **derivado** por
HMAC-SHA256 (`ordax-mcp-lan-v1`) — a chave mestra nunca trafega nem é
aceita na LAN, então captura na rede local não vira acesso ao relay.
Sem `openssl` no runtime, a LAN degrada nomeada para HTTP só com a
derivada. Detalhes operacionais no README do serviço.

Por desenho owner-direct, esse caminho **não** passa por grant, entitlement,
policy review ou quota da Platform: a chave do dono é a autoridade, igual ao
terminal local. Isso não enfraquece o Product MCP: são fronteiras distintas —
produto/usuário final usa Platform + grants; o stick do dono é ferramenta
pessoal dele. Auditoria de segurança deve tratar o stick MCP como terminal
remoto do dono: quem tem a chave tem a máquina; sem chave semeada, nada
escuta (nem relay, nem LAN). Segredo nunca é versionado nem impresso.

## Responsabilidades

- **OrdaX OS**: políticas e execução local nativa, registro/identidade dos apps
  verificados, contexto de Space, painel de permissões do sistema e composição dos
  ports. Studio, Pedidos, Files ou qualquer outro app são consumidores.
- **Platform/Product MCP**: OAuth, grants remotos vigentes, cliente, conta,
  device, Space/projeto e auditoria/receipts remotos. Um token OAuth nunca substitui
  a permissão local do dispositivo.
- **Runtime Windows**: implementa Device Agent, enforcement/execução no Windows;
  o Studio Windows pode apresentar UI Owner, mas não armazena nem cunha grants.
- **Apps**: descobrem somente capacidades autorizadas, enviam ações tipadas ao
  host e recebem receipts; não recebem tokens, grants assináveis, raw execute ou
  acesso universal à máquina. Remover Studio não pode revogar capacidades dos
  outros apps nem interromper o MCP de sistema.

## Estado efetivamente implementado

- `system/contracts/device-agent.mjs` e
  `system/contracts/device-action-envelope-v2.mjs` são contratos canônicos de
  capabilities, conta, Space, projeto, dispositivo, cliente e request/receipt.
- `system/services/device-agent/action-preflight.mjs` compartilha com apps e
  consumidores MCP a validação de um grant apresentado e de capabilities atuais,
  **sem** executar, conceder ou provar a proveniência do grant
  (`dispatchAuthority: "none"`). A adaptação legada do Studio delega a ele.
- `system/services/device-agent/installed-app-capability-reader.mjs` projeta
  **somente descoberta** para um app de cada vez, usando duas dependências
  estritamente OS-private: o resolvedor da identidade real do pacote/processo
  e o leitor de permissões locais vigentes. A cada leitura, compara identidade
  (appId + publisher do pacote verificado + SHA-256 do pacote + conta + Space + dispositivo), cruza modos
  permitidos com as capabilities efetivamente disponíveis e não reutiliza
  cache após revogação ou troca de Space. Não expõe métodos de concessão,
  execução, seleção de outro app ou alteração de escopo. **O host ainda deve
  implementar e conectar os dois resolvedores confiáveis**: não aceitar
  conteúdo de renderer, manifesto ou modelo como atestação.
- `system/composition/native/installed-app-capability-context.mjs`
  implementa o **provider opcional de contexto Native** que injeta o leitor
  anterior na composição de componentes de slot verificado. A identidade do
  aplicativo vem de `resolveCurrentInstalledApp` privado do host, que deve
  provar publisher, pacote atual, appId e escopos. Ausência de comprovação
  não injeta o port, e atualização, troca de Space ou revogação são
  rechecadas a cada consulta. A porta é **fixada na identidade exata da
  montagem**, incluindo `runtimeInstanceId` (UUID v4 recém-emitido pelo
  host para cada instância ativa). O `packageSha256` ou o digest do recibo
  não substituem esse identificador: reinstalar o mesmo pacote não pode
  ressuscitar um leitor de capacidades retido por um módulo antigo.
  O host deve identificar a instância real em seu contexto privilegiado,
  jamais aceitar UUID informado pelo app, manifesto ou IA; sem esse
  resolvedor, o provider continua sem registro no boot. Assim, um módulo
  antigo continua bloqueado mesmo que a política
  passe a autorizar um pacote novo ou outro Space; a composição deve criar
  uma nova porta depois da mudança. O provider não é registrado automaticamente
  na Surface enquanto o bootstrap Native não fornecer resolvers
  autenticados e conectados ao Settings/Permissions. Seu contrato é testado
  com contextos independentes de dois aplicativos.
- **A posse da porta termina junto com a montagem**, e não apenas quando
  mudam pacote, conta ou Space: o `current-slot-loader.mjs` revoga a
  projeção específica do app ao receber `destroy()`, e também se o slot
  estiver ausente, mudar durante a montagem ou a importação falhar.
  `revokeInstalledAppCapabilityReader` somente invalida leitores
  conhecidos pelo mesmo serviço; nunca concede nem executa ações.
  Leituras de permissão ainda em andamento negam o resultado após o
  teardown, sem reutilizar snapshots. A prova exercita o loader real em
  `tests/test_native_capability_mount_lifecycle.mjs`.
- A consulta revalida a identidade depois das leituras assíncronas para
  recusar uma resposta autorizada por um Space/pacote que mudou durante
  a operação. Sessões de convidado usam `accountId: null` e `spaceId: null`
  **somente quando o host tiver resolvido esse escopo de fato**; isso não
  infere permissões de conta inexistente.
- O host Python ganhou `read_current_boot_verified_app_provenance()` em
  `native_app_data_session_binding.py`: uma **consulta privada e somente
  leitura** dos comprovantes de instalação *system-release-bundled* e do índice
  atual, confrontados com o handoff do release e o inventário verificado. A
  função reutiliza o mesmo validador que já precede a admissão App Data e
  não emite bindings, endpoints ou grants. Os campos `sourceDigest`
  identificam **o release inteiro**, não o binário individual de cada app;
  o `receiptSha256` identifica o comprovante, não uma concessão de
  execução. Essa prova ainda não identifica processo chamador nem a conta,
  Space ou permissão efetiva, e **não está ligada** à porta JS do app.
  A aquisição de apps externos por slots assinados continua exigindo a
  identidade de pacote específica do slot e não deve ser confundida com
  o inventário first-party bundled.
- Manifestos de App Intelligence são declarativos (`authority=none`).
  A ligação de um intent a um adapter tipado exige autorização posterior.

**Não entregue ainda:** um broker nativo geral que autentique o appId do
processo chamador, obtenha a decisão local do Settings/Permissions e a concessão
remota do PostgreSQL, revalide imediatamente antes do dispatch e produza receipt.
Não confundir a existência do preflight ou do catálogo MCP externo com suporte
executável de todo app; a composição nativa em produção permanece fail-closed.

## Gates obrigatórios antes de ativar ações de apps

1. Identificar app chamador **pelo processo/pacote verificado**, nunca por
   `appId` vindo da requisição ou do modelo. Associar Conta e Space atuais.
2. Construir um port de consumo público único que não exponha
   `grant()`, `authorize()` ou `execute()`. Um app recebe um port limitado
   às capabilities pertinentes, não o Device Agent privado.
3. Para cada chamada, confrontar identidade do chamador, capability,
   modo read/write, escopo exato (Space/projeto/recurso), permissões locais e,
   quando remota, grant vigente de OAuth/Platform. Sem conectividade ou estado
   confiável, negar mutação; leitura offline é uma política separada e explícita.
4. Adaptadores de Pedidos, Notes, Files, Studio e terceiros passam pelo **mesmo**
   serviço. Uninstall/update do app não apaga permissões de outros apps;
   versão e identidade do pacote devem ser revalidadas.
5. Provar E2E: ações entre dois apps e dois Spaces não podem cruzar dados;
   remoção/revogação impede novas ações; receipt é ligado a caller, device,
   Space, project, capability e request_id; evitar retry cego após timeout.
6. Terminal device-wide, processos e automação gráfica pertencem ao mesmo
   grant `full-computer-control`, ativado uma vez na Conta para o dispositivo.
   Não existe consentimento adicional por ação nem `full_access` local. O
   terminal executa como o usuário Windows atual, sem elevar UAC; o sistema
   operacional, suas ACLs e as credenciais/arquivos de revogação do Runtime
   continuam protegidos.

A ativação explícita do computador na Conta habilita o conjunto device-wide
canônico do MCP, inclusive terminal nativo, edição de arquivos, processos e
controle de janelas. A execução só ocorre no dispositivo atestado e enquanto
o grant da Platform estiver ativo; não cria um segundo MCP, Runtime, serviço
de autorização ou Store. O terminal não recebe elevação administrativa e o
Runtime preserva os arquivos privados necessários à identidade e revogação.

# OrdaX Intelligence

Status: **MVP SYSTEM FOUNDATION** (revisado 2026-12-21) · canal: produto

> "MVP" aqui nomeia o perfil alvo (`stable-mvp`), não um canal entregue:
> ainda não há imagem Stable assinada e o Stable permanece desativado
> (ver `docs/CURRENT-STATE.md` e ADR-032).

**Capability Fabric v1 (2026-11-04):** a descoberta Native de serviços,
Application Actions e ações do Personal já está integrada à `ordax-os/main`
([PR #2406](https://github.com/ordaxsystems/ordax-os/pull/2406)).
A Aura consome a mesma projeção de leitura e valida `CURRENT`/revisão antes
ou durante a inferência e streaming. Isso **não** a torna executora de tools
MCP. Visão canônica do fluxo, owners e limites: [Capability Fabric](CAPABILITY-FABRIC.md).
As notas antigas abaixo são evidências datadas, não o estado atual de integração.

**SSOT das ações (04/11/2026):** o catálogo de ferramentas Product
no `ordax-runtime` **não é** o catálogo de ações da Aura. O Runtime
define as Product Actions que conhece e anuncia no Device somente
o subconjunto suportado; a Aura recebe leitura do Fabric/App Actions
e mantém `toolExecution=false`. O Personal tem gate próprio de
aprovação de operações Native. O modelo alvo compartilha a **mesma
operação canônica de domínio** entre clientes, não duas cópias de
um executor nem grant implícito. Contratos, diferenças e gates
reais: [Capability Fabric — SSOT Aura/MCP](CAPABILITY-FABRIC.md#ssot-entre-aura-apps-e-mcp--regra-de-compartilhamento-da-mesma-ação).

## OrdaX OS Native Product Connector — implementação Owner/Development (2026-10-17)

O **Product MCP é uma porta de entrada autorizada de clientes de IA externos**, não
uma segunda IA ou inferência para a Surface. O ChatGPT usa o MCP do
`ordax-platform`; o OrdaX Intelligence (`ordax.intelligence/1`) e seu model
router continuam sendo os serviços do sistema para modelos, contexto, Memory
e compreensão de capacidades. O login na Conta OrdaX, isoladamente, não
ativa o computador. O Owner concede a única autorização de controle local ao
confirmar **Ativar computador** para o dispositivo exato; essa ativação
emite o grant completo do MCP na Platform até revogação do dispositivo.

O OS Owner/Development USB já reutiliza o login Native e
`ProductDeviceIdentityStore` para matricular uma identidade de dispositivo
na autoridade PostgreSQL do **mesmo Product MCP**. Após login autenticado,
`product_device_presence.py` compõe um único worker HTTPS no Native Host,
com credencial lida de arquivo privado, sem PowerShell, token em argumentos,
porta local pública, inferência remota ou Runtime paralelo. Logout e shutdown
encerram o worker e solicitam presença offline. Falhas de rede são opcionais,
nunca dependência de boot, Local AI, conta ou health da Surface.

O Worker atende o canal de dispositivo canônico
`https://ordax-mcp.ordaxsystems.workers.dev`, enquanto o ChatGPT continua
configurado **somente** com `https://mcp.ordax.com.br/mcp`. Ambos pertencem
à mesma autoridade PostgreSQL, não a dois servidores MCP.

**Limite de segurança da fatia:** presence envia
`capability_digest=null` e não anuncia executor de ações. O OS só será um
target executável quando tiver Runtime canônico instalado e homologado,
client OAuth consentido, grants explícitos e sessão atestada. A Surface
não recebe secrets, comandos ou a responsabilidade pelo Connector.
A prova física do USB e o rollout do ingresso de presença são gates
separados da prova de código/CI. Stable permanece desativado.

## Decisão transversal — OrdaX Web, OS, Studio e ChatGPT (2026-10-10)

**OrdaX Intelligence é um serviço sistêmico, não uma funcionalidade isolada do Studio.** Os clientes Web/OS/Studio/aplicativos devem reutilizar `ordax.intelligence/1`, model router e os atuais contratos de contexto e ações sem reconstruir identidade, histórico autoritativo, memória, grants ou catálogo. Para checkpoints antigos, consulte o [snapshot histórico](https://github.com/ordaxsystems/ordax-os/blob/d4027cd6d4c2458b735946767043d6ba49526dad/INTELLIGENCE-HANDOFF.md); este documento e os contracts atuais são a rota vigente.

A conexão opcional com ChatGPT tem dois fluxos *distintos*:

- **Chat OrdaX → modelo:** o painel nativo usa um provider adapter autorizado e um port tipado para enviar/receber conversas, seja IA local, serviço remoto aprovado ou futura ponte ChatGPT Web suportada. O plugin MCP conectado a um cliente ChatGPT externo **não** é uma API de inferência para o painel OrdaX. A ponte Web em desenvolvimento nas PRs `ordax-apps#192` e `ordax-runtime#63` é experimental e não provou sessão ChatGPT real.
- **ChatGPT externo → OrdaX:** o conector `ordax-chatgpt` em `ordax-platform` expõe Product MCP e serviços autorizados a um cliente ChatGPT compatível. OAuth, grants, contexto owner/Space/projeto/dispositivo, status e receipts continuam canônicos; o Studio não é gateway obrigatório nem dono do plugin.

O usuário deve enxergar um painel Intelligence coerente e o estado de conexão/consentimento; não precisa ver detalhes técnicos do MCP, mas deve sempre poder revisar efeitos sensíveis. Nem login ChatGPT nem instalação de plugin concedem execução. A descoberta de apps vem de manifests e bindings verificados; intents e propostas são `authority=none`. O Action Catalog/approval/grants/Action Gateway/Runtime existente valida qualquer side effect. Interação visual por screenshots/mouse pode ser fallback de apps externos sem contrato, **não** o caminho normal dos first-party.

**Status documental:** decisão de arquitetura/documentação; este documento, por si só, não ativa provider ChatGPT Web, não homologa cliente Web completo, não cria grant/consentimento nem concede acesso externo a Memory/arquivos. A disponibilidade atual deve ser confirmada no source, contratos, recibos e PRs vivos; `docs/CURRENT-STATE.md` é somente índice para localizar owners e fontes.



### Web client boundary (source, Phase 1 — 2026-10-13)

The current canonical Web composition now consumes an injected, provider-neutral
client for the existing `ordax.intelligence/1` contract. The default Web adapter
implements that same contract as an honest fail-closed boundary; it does not
discover endpoints, call providers, read credentials, import Native/local-AI
adapters, own Memory or create execution authority. `WindowContent` routes the
Aura/Intelligence window to `AuraContent`, which consumes only the injected client.

When no supported transport is composed, Web reports `state=degraded` with
`inferenceAvailable=false` and requests fail closed. When a real authorized port is
provided later, the presentation client accepts only canonical bounded responses,
drops provider-specific extras and rejects malformed or authority-bearing output.
Repeated equivalent status events retain snapshot identity so React consumers do
not synthesize state churn.

The superseded WebShell/session/demo graph is still source-preserved but is not
mounted by the canonical Web composition. Its hardcoded preview `503` path is not
the active Aura transport and must not be mistaken for the status of the canonical
client. Retirement of that preserved graph remains a separate Phase 5 migration
with builder/provenance coverage.

This Phase 1 source closure does **not** activate a supported Web inference
transport, OpenAI/xAI/ChatGPT provider adapters, remote Memory/context transport,
voice/files input, grants/tool execution or Stable physical proof. Those remain
independent gates.
### Native device-local host bridge (source — 2026-10-14)

The Native composition now has a bounded host-callable path over the existing final
`selectedSpaceIntelligence` consumer port. `createNativeIntelligenceService` is composed
with the canonical Identity and Space-selection owners, then reached through the existing
privileged `ordaxBrowser` WebKit bridge plus a private Unix socket. Python is transport-only:
it owns no provider/model selection, credentials, Memory, router, grants or execution authority.

The socket is local-only, mode `0600`, bounded to 1 MiB per UTF-8 JSON message and is not
opened until JavaScript reports `intelligence.host.ready`. A Surface reload suspends the
listener and resolves pending work as `outcome=unknown`; only a new ready signal can expose
the socket again. Host nonce and service `requestId` are correlated independently, and a
failed/uncertain bridge does not claim retry safety or leak provider/model error detail.

This is a **device-local source/CI boundary**, not remote inference activation. Runtime/Product
routing to the socket, Platform capability advertisement, credentialed remote E2E, external
provider activation and physical Stable/USB proof remain separate gates. Project context also
remains fail-closed until a canonical selected-project owner exists for this path.

### Conversa: disponibilidade verificável e descarte de resultado (corte de source)

O contrato de projeção de UX `ordax.intelligence-conversation-capabilities/1`
(`system/contracts/intelligence-conversation-capabilities.mjs`,
`docs/contracts/intelligence-conversation-capabilities.json`) **lê** o snapshot
de `ordax.intelligence/1`; não é outro router, provedor, histórico ou gateway.
Atualmente mostra apenas o modelo **local** quando a inferência existente está
`ready|busy`; sem backend pronto, expõe `unavailable`. Não presume ChatGPT
Web, plugin MCP ou API remota conectados.

#### Cancelamento do transporte local (source)

O caminho de cancelamento agora passa um `AbortSignal` **fora do payload do
modelo**, do Assistant pelo port `ordax.intelligence/1` e seus wrappers
existentes (Application Context, Memory com fences Identity/Space, Profile
verificado), até `ordax.local-ai/1`. O adaptador de HTTP local aborta **apenas**
o POST de inferência em andamento; não toca em probes, outras requisições,
tool grants ou hosts remotos. Há proteção contra sinal já abortado, corpo
stream em leitura, resposta atrasada de adapter que ignora o sinal e limpeza
de listener/timer; uma falha real mantém o recheck de saúde.

Descartar, sair do contexto de conta/Space/perfil ou desmontar Assistant
aborta o transporte e mantém os fences de contexto/Memory. O usuário
não ganha autoridade sobre o processo de modelo, que pode continuar executando
até que o host reconheça a desconexão. Não há garantia de abort do motor nem streaming de tokens disponível na interface. A projeção de capabilities diferencia
`transportCancellationSupported=true` quando o modelo local está disponível
de `backendCancellationSupported=false`, sem prometer fim da computação.

#### Transporte incremental SSE local (source, opt-in)

O próprio `ordax.local-ai/1` agora aceita opcionalmente `onDelta` em
`generate(request, { onDelta, signal })`. Com `onDelta`, solicita
`stream: true` ao backend HTTP loopback; sem `onDelta`, preserva o POST
`stream: false` e o contrato de resposta que os consumidores atuais usam.
Um leitor SSE único e limitado processa frames `data:` em UTF-8,
valida a identidade de modelo reportada, o limite de bytes/eventos/texto,
proíbe tool calls e exige `finish_reason` e `[DONE]` antes de
retornar uma resposta final válida. O `finish_reason=length` indica
resposta truncada e é recusado, ainda que o backend envie `[DONE]`.
O cancelamento interrompe a espera por `reader.read()` e callbacks
assíncronos mesmo quando um adaptador ignora `AbortSignal` ou não conclui
`reader.cancel()`; a liberação do recurso é best-effort, sem bloquear a
solicitação. Timeout e erros de callback mantêm a revalidação de saúde.

Os deltas notificados por `onDelta` são **provisórios** e só se tornam
uma resposta validada após a terminação correta da sessão SSE; não podem
ser usados como receipts, ações ou Memory antes disso. A mesma opção `onDelta` já é encaminhada pela porta sistêmica
`ordax.intelligence/1` e pelos wrappers existentes de Awareness de Apps,
Memory autorizada por conta/Space e Profile Content verificado. Os deltas
são conferidos antes/depois dos callbacks com contexto de identidade,
Space e Profile atuais, evitando divulgar um novo fragmento após uma
mudança de autoridade. Em falha do callback ou cancelamento, o resultado
final não é promovido a resposta válida. Sem callback, o fluxo legado
continua buffered e inalterado.

O streaming do
port de conversa/Assistant continua `false` e não foi ativado no
OrdaX Web/Studio ou nos providers externos. Não foi feito E2E com
llama.cpp real nem certificação de parada do motor.

A conversa Assistant continua sendo uma sessão limitada e vinculada aos owners
de Identity/Space/Profile existentes, sem projeto inferido. A fonte canônica da sessão é `ordaxsystems/ordax-apps/apps/assistant/src/conversation.mjs`; a projeção de resultado é `ordaxsystems/ordax-apps/apps/assistant/src/ui/result-view-model.mjs`. O OS mantém contratos/serviços de Intelligence e não deve recriar a UI/sessão do Assistant. O controle
**Descartar resposta** só está disponível enquanto a inferência está pendente:
bloqueia novos envios até a operação terminar, descarta o resultado tardio e
não executa Memory capture para o turno descartado. **Não interrompe a geração
no provedor**: streaming e backend cancellation continuam declarados
`false`. Quando Memory capture já começou depois de uma resposta,
descartar fica indisponível, pois isso não seria um rollback de persistência.

Esse corte não adiciona storage, grants, actions, egress, conversa remota
ou distribuição; Web sem backend permanece indisponível. Regressões de
contrato, estado, resposta tardia e Memory vivem nos testes da Intelligence.

### Canvas read-only de Work/Activity/Result (P0 de #1572)

A primeira composição funcional de resultado adaptativo está em
`system/services/intelligence/work-canvas.mjs`, consumida pelo app canônico
`ordaxsystems/ordax-apps/apps/activity/src/view-model.mjs` e por sua UI. O OS
mantém o serviço neutro de plataforma; a projeção e a interface Activity têm
fonte única em Apps.
Seu input é somente o snapshot validado de `ordax.personal-runtime/1`;
ela não cria um novo Work, store, ação, router, autorização ou receipt.
Os contratos canônicos permanecem `ordax.personal-work-item/1`,
`ordax.personal-activity/1` e `ordax.personal-work-result/1`.

- O consumidor deve fornecer owner (kind/ID), Space, project e workItemId
  explícitos, lidos do contexto autorizado pelo owner do runtime. Um mismatch
  resulta em `unavailable`, sem texto nem eventos. A projeção, por si só,
  **não é um grant** e não substitui autorização do runtime.
- Estados visuais `idle|working|requires-action|result|failed|unavailable`
  provêm exclusivamente de Work e tentativas/approvals canônicos. As etapas
  vêm dos eventos Activity validados, em ordem de sequência, com máximo de
  32 itens visíveis; não são criadas por texto do modelo.
- O único bloco emitido neste corte é **texto puro** de Work Result
  `kind=intelligence-response`, com `resultId`, modelo e proveniência real.
  A UI usa `textContent`. Documentos, receitas estruturadas, galerias,
  gráficos, imagens e URLs/artefatos ficam indisponíveis até existir o port
  de dados correspondente com validação e grants de leitura. Referências
  presentes no resultado não são expostas como links.
- Trabalho completado sem Result retido não vira sucesso visual. Tentativa
  incerta não vira sucesso visual. Percentual e `requestId` são `null`
  quando o SSOT não fornece essas informações. O estado consultativo mantém
  `authority=none`, `toolExecution=false`.
- O teste `tests/test_intelligence_work_canvas.mjs` cobre o ciclo real
  Personal OrdaX com inferência injetada localmente, projeção em Activity,
  ausência de backend, schemas/payloads inválidos, contexto trocado,
  eventos duplicados, approvals e tentativas incertas. A suíte roda pelo
  workflow `Intelligence Foundation`. Não é prova de E2E físico ou deploy.

Esta é a **fatia P0**, não a Surface minimalista final de Intelligence.
Os próximos cortes de #1572 devem integrar componentes de Canvas na Surface
com contexto autorizado e resolver dados multimodais por seus próprios owners,
sem tratar protótipos Lovable como fonte de verdade nem inferir ações de texto.

OrdaX Intelligence is a system capability, not an application.

The first-party Assistant may later provide a conversational Surface, but it is
only a client. Files, Notes, Search, Settings, diagnostics and future automation
may consume the same system intelligence contract without opening an Assistant
window.


## Aquisição signed v4 no Owner/Development

A entrega do `local-ai-runtime.erofs` usa o release-agent do Base owner,
o mesmo envelope Ed25519 e a prova v4 canônica. A Surface não busca nem
instala modelos. O owner tenta adquirir o artefato somente após a conclusão
do First Run e quando não há atualização Base pendente, por um processo
opcional e cancelável do seu próprio `agent.sh`, **depois** das operações
críticas de Base/ESP e suspenso se `boot-refresh-required` estiver pendente.
A espera de parada é limitada e não bloqueia indefinidamente o owner.
Uma falha permanece restrita à IA local, com status
privado separado (`aura-status.json`). Um receipt privado autoriza
reaproveitamento eficiente e o watcher do `ordax-run` pode iniciar o
launcher Native depois da entrega, preservando validação independente do
digest da imagem antes da execução.

Isto não promove Stable e não adiciona dependências Alpine. Inferência
funcional no USB físico precisa de validação separada.

## Owner/Development USB — lifecycle local source (2026-10-21)

O caminho Native mantém o mesmo `ordax.local-ai/1` e
`ordax.intelligence/1`. O supervisor `ordax-run` pode agora anexar o
`owner-dev-runtime.sh` quando **e somente quando** o EROFS candidato
assinado já foi materializado no content-addressed staging local; confere
hash/tamanho, source lock e arquitetura, monta read-only e mantém token
efêmero na mesma rota do Native Host. Não introduz modelo paralelo,
inferência remota ou dependência de boot.

O wiring de entrega governada já está em source (Base Update owner:
`run_aura_once`/`_acquire_owner_dev_aura`, com check de espaço em disco,
receipt verificado e `aura-status.json` sem autoridade de boot; detalhe em
`bootstrap/release-acquisition/README.md`). Isto **não** prova o payload instalado no USB Dev físico:
publicação/staging reais, receipts de rollback/recovery em hardware e
prova física de inferência continuam em #2071. A composição Web e
providers externos permanecem fail-closed. Na ausência do EROFS válido,
a Aura continua indisponível sem simulação de resposta.

## Layering

```text
Surface / applications
 -> shared OrdaX services and Workspace context
 -> OrdaX Intelligence
 -> model router
 -> AI Runtime / local inference backend
 -> llama.cpp + verified local model (initial implementation)
```

`ordax.intelligence/1` owns product intelligence semantics. The inference
backend remains behind `ordax.local-ai/1`. Engine and model may therefore be
replaced without redefining the OrdaX Intelligence contract.

## MVP policy

The target `stable-mvp` profile distribution is expected to include local inference by default
as part of the product. It is **not** an installation-time omission toggle.

This does not make AI boot-critical. A missing, incompatible or failed model
must degrade Intelligence while the operating system, recovery, files and
updates remain usable. The signed engine/model payload and its actual Stable USB
materialization are separate release gates and must not be claimed merely
because the source contract exists.

The initial source lock targets a small Qwen3.5 GGUF profile served by
`llama.cpp`, so the first MVP does not assume a discrete GPU. A later signed
update may replace the model, quantization or inference engine without changing
the stable Intelligence API.

### Troca de modelo, atualização e distribuição comercial

O contrato `ordax.intelligence/1` é estável em relação a modelos. O MVP fixa
**um** motor e **um** modelo no `source-lock.json` para reprodutibilidade,
não por imposição de permanência. O builder inicial valida especificamente
`llama.cpp` + `Qwen3.5-0.8B-Q4_0.gguf`; aceitar outro engine, quantização
ou modelo requer atualizar o builder e os gates de compatibilidade com
revisão de contrato. Hoje a substituição deve ser distribuída como release
assinado do sistema. Seleção arbitrária de modelos na interface, download em
runtime e atualização por component-slot são **capacidade futura**, não recurso
liberado do MVP. O Memory SSOT persiste separado do modelo; índices derivados
de embeddings devem ser invalidados/recriados quando a identidade mudar.

O candidato de inferência inclui `llama.cpp` sob MIT e o GGUF Qwen3.5-0.8B
sob Apache-2.0, com origem, commit/revisão, hash e tamanho fixados. Ambas
são licenças permissivas para distribuição comercial, condicionadas à
preservação dos textos de licença e avisos aplicáveis; não concedem
direitos de marca e não cobrem automaticamente dependências, plugins ou
modelos opcionais futuros. O builder copia a licença MIT da fonte exata
do motor e `third_party/licenses/Apache-2.0.txt` para o EROFS assinado
em `licenses/`. A validação do candidato MVP exige coincidência exata
entre `model.license=Apache-2.0` e o texto vendorizado; uma futura escolha
de outra licença exige uma revisão explícita, não renomear um manifesto.
Revisar quaisquer NOTICE/copyright adicionais, dependências transitivas
e textos exibidos ao usuário é um gate de distribuição do **produto inteiro**,
não uma alegação de aprovação jurídica automática.

O contrato declarativo de `ai/manifest.json` é documentado em [`docs/APP-INTELLIGENCE-MANIFEST.md`](APP-INTELLIGENCE-MANIFEST.md); ele descreve identidade/intents e nunca concede execução.

Para apps: `ai/manifest.json` e `actions/manifest.json` verificados alimentam
somente conhecimento, intents e propostas. A presença de módulos de provider
no pacote não equivale a execução autorizada: grants, confirmação, executor
e recibos continuam governados pelo Personal OrdaX/Action Gateway. Apps sem
slot instalado/verificado não ganham capacidades fictícias. O CI valida
manifestos e identidades, mas a operação ponta a ponta com um pacote físico
e uma conta/sessão real permanece gate separado.

The release layer has a dedicated v4 source contract for this payload.
`prototype-ordax.release-manifest/4` keeps the system image and Surface runtime
semantics from v3, adds `local-ai-runtime.erofs`, and signs a binding to the
canonical engine/model source lock. Surface and AI runtimes are independently
content-addressed and verified. The real engine/model EROFS is reproducibly proven
in CI, and the Portable v2/Stable Base handoff now supports exact v4 verification,
read-only mounting at `/run/ordax/runtime/local-ai`, and non-boot-critical loopback
backend startup. A dedicated non-promotional CI gate now signs a v4 envelope with
an ephemeral CI-only key, materializes the three artifacts over loopback HTTPS using
the real built AI EROFS, revalidates the release offline and byte-compares the
content-addressed stored AI runtime. This still does not claim a promoted Stable/MVP
artifact: canonical-key Stable v4 signing/materialization plus disposable v4 boot and
physical proof remain release gates.

## Memory and model routing

The pre-MVP foundation separates persistent product memory from inference providers:

```text
ordax.intelligence/1
  +-- ordax.memory/1
  +-- ordax.model-router/1
        +-- ordax.local-ai/1
        +-- OpenAI adapter (future)
        +-- xAI adapter (future)
        +-- future providers
```

The source-level model router is active in the Intelligence runtime. MVP requests map the
Intelligence intent to a provider-neutral purpose and resolve the active local model through
`ordax.model-router/1`. A route is executable only while the local backend is actually `ready`;
`busy`, `stopped`, `error` and `unavailable` fail closed. External providers remain fail-closed
even when an egress approval is present because their runtime adapters are not enabled yet. A
local route binds both `engineId` and `modelId`; the result must match both identities, so a silent
engine or model change between routing and inference fails closed while normal engine/model
migration between releases remains behind the same stable Intelligence boundary.

Memory belongs to OrdaX. llama.cpp, GPT, Grok or another model may receive authorized context, but none of them becomes the owner of persistent memory.

Memory scopes are device, account, Space, project and session. Ownership is an explicit pair:
`ownerKind=device` has no account `subjectId`, while `ownerKind=account` requires the authenticated
account subject. This lets local-only/offline mode own device, Space, project and session memory
without inventing a fake account identity. Device-owned memory cannot request the `account` scope
and is never eligible for implicit cloud sync; account-scoped memory requires an account owner.
Update, delete, review and retrieval compare both owner kind and owner id.

Signing in adds an account owner; it does **not** replace the device owner or migrate device memory.
The owner resolver always keeps the trusted device owner available and exposes the authenticated
account owner only while the identity session is actually signed in. Signing out drops the account
owner and review state falls back to device memory. Any future migration/copy between those owners
must therefore be an explicit product operation, not a side effect of authentication.

Persistent items carry provenance, source timestamp and sensitivity. The source-level memory
runtime implements bounded `search`, `remember`, `forget` and `flush` over `ordax.memory/1`, with a
bounded `ordax.memory-store/1` snapshot boundary. Search applies owner/Space/project filters before
local lexical ranking, restricted items require explicit inclusion, item IDs cannot change owner,
and device stores never persist session-scoped memory. Search is paginated through a bounded
offset instead of raising the result cap, so user review can reach older items without creating an
unbounded read.

Manual Memory entry is also explicit and user-owned. Account → Memory may create a new item only for the currently selected personal owner boundary: device owner creates `scope=device`, authenticated account owner creates `scope=account`. Manual entry cannot silently create Space/project/session memory, and persistence still passes through the same `flush()` durability confirmation.

A dedicated memory-review runtime owns the user-review semantics above the stable port. It can
list, edit and remove only inside one explicit owner/Space/project boundary. The user may also
clear every item for the currently selected owner after an explicit destructive confirmation; the
operation preflights the complete bounded owner set before the first delete, never crosses owners,
and routes each deletion through the same durable mutation boundary. It does not claim a
multi-item transaction. Editing may change
content, provenance and sensitivity, but cannot silently change item identity, owner kind, owner
id, kind, scope, Space or project. Review of more than one page walks the same bounded search API
instead of gaining a privileged bypass. A review-session layer switches explicitly between the
currently available device/account owners, and a Surface-ready view model adds bounded search,
one-item pagination lookahead and generic `idle/pending/saved/error` persistence state. That is
presentation plumbing only; a visual review surface is still not claimed as mounted in the MVP.

Secret material is not memory. The contract rejects explicit secret items and known private-key
or token-shaped material in both **content and provenance** before either can enter persistence or
model context. Semantic embeddings remain derived indexes: replacing an embedding model does not
change the identity of the underlying memory item.

The source foundation now defines `ordax.semantic-index/1`. The index is explicitly
not a source of truth: each vector is bound to a source kind/id plus exact content
SHA-256, and the index descriptor binds the embedding model artifact SHA-256,
dimensions and distance metric. A model/artifact/dimension/metric change invalidates
the index and requires rebuild; it never migrates or rewrites Memory items. Structured
owner/Space/project authorization must still run before semantic ranking. Deleting or
rebuilding the index must not delete Memory. Secret material remains forbidden, and
cloud embedding generation would require explicit egress policy.

No semantic runtime is enabled yet; current retrieval remains lexical until an approved
embedding runtime and persistence owner are implemented and proven. The MVP model
router therefore rejects `purpose=embedding` rather than advertising text-generation
inference as an embedding service. This does not change the generic router contract:
an embedding route requires an independently verified implementation before enabling it.

The source also has explicit persistence and retrieval boundaries. Web uses a local browser
memory store. If persistent browser storage is unavailable, its fallback is explicitly
**session-only**: it may keep only `scope=session` items and rejects device/account/Space/project
memory instead of pretending that an ephemeral in-memory value is durable. Native has a dedicated
device-store adapter plus a bounded private state owner for
`/var/lib/ordax/intelligence-memory.json`; that helper rejects session-scoped state, invalid owner
metadata, malformed item fields, duplicate IDs, non-canonical timestamps, secret-shaped content or
provenance, symlinks, non-private targets and oversized payloads. It writes through `0600`
temporary files with file+directory `fsync` and atomic replacement. The JS snapshot contract and
the Native owner share an exact **8 MiB** serialized ceiling, so the runtime cannot accept a
durable snapshot that the host would later reject solely because of payload size.

Store acceptance and durable completion are separate. A synchronous store rejection does not
mutate the memory runtime state. Every store exposes `flush()`: Web/session stores confirm
immediately after their synchronous save path, while the Native adapter waits for its queued POST
and surfaces a host persistence failure instead of swallowing it. Native persistence tracks desired
and durable revisions. If a queued POST fails, `flush()` retries the current desired snapshot once;
a newer successful revision supersedes an older failure, so a redundant retry cannot report a
false failure after the current state is already durable. This keeps `remember()` and `forget()`
synchronous without pretending an asynchronous Native write is already durable.

Authorized memory-to-Intelligence context is a separate boundary. `ordax.memory-context-auth/1`
accepts only authorization produced by the composition layer, including the exact owner kind/id
and allowed device/account/Space/project/session scopes. Retrieval re-checks owner kind/id, Space,
project and restricted sensitivity even after the memory port returns results, caps the context to
eight items and excerpts each item to the existing Intelligence context bounds. Canonical memory
IDs are preserved without adding a prefix, so a valid 160-character memory ID cannot overflow the
Intelligence context-ID bound.

When both device and account context are desired, composition must supply a separate authorization
for each owner. The multi-owner helper never infers the second grant from login state: it retrieves
each authorized owner independently and round-robins the shared bounded context budget, preventing
one owner from silently replacing or starving the other. A user prompt therefore cannot grant
itself access to another owner, Space or project.

Native persistence is now wired end-to-end at the platform boundary: the loopback-only Native host
owns `GET/POST /__ordax/native/intelligence-memory`, delegates validation and private atomic state
ownership to the dedicated memory endpoint/helper, and Native composition probes the device store
fail-soft before creating `ordax.memory/1`. If persistence is unavailable or corrupt, the Surface
and local inference still mount without memory. Native ordinary Intelligence requests now
receive **automatically retrieved but explicitly composition-authorized** Memory context when the
Memory runtime is available: device Memory is always eligible locally, account Memory is added only
for the current authenticated subject, and Space Memory is added only for the exact selected Space
owned by that subject. This is not prompt-granted or model-selected access. Project/session and
restricted Memory are not inferred, and consumer-supplied context keeps priority over Memory within
the shared bounded context budget.

The identity-bound and selected-Space Memory compositions observe the existing
Identity/Space ports for the whole consultation. They revalidate the captured
owner/Space before inference (including after synchronous Memory retrieval) and
before returning its completion. A change invalidates that request even if the
user returns to the original account or Space; display-name changes alone do
not change ownership. Observers are released on success and failure, and an
observer setup/cleanup failure cannot publish a completion. Requests are never
retargeted or replayed automatically. The Intelligence runtime also rejects an
in-flight completion after disposal; this does not claim backend cancellation.
These guards use the same composition authorities and Memory/Intelligence
ports, without another identity store, permission system or inference router.

This local composition is not a remote plugin grant. A Studio/provider connector
still requires a public authenticated transport, an exact client/device binding
and explicit context/egress authorization before it can consume OS Intelligence.
An app semantic catalog or device-presence response does not authorize access
to account Memory or imply an available inference/execution service.

External routes require an explicit egress decision. Local AI remains the offline baseline when an external provider is unavailable or not authorized.

Professional Profile Packs may influence retrieval sources and preferred model purpose, but they cannot bypass Space membership, memory authorization or tool permissions.

Native composition now uses one identity-bound Memory composition with a shared budget. Device memory remains eligible offline and while signed in through an explicit device authorization; a real signed-in identity adds a separate account authorization; an explicitly selected Space adds a third authorization for that exact account-owned Space. No project/session/restricted scope is inferred, and a selected Space whose subject differs from the current authenticated identity fails closed. Native composition now also derives a narrow selected Space Memory authorization from the identity-bound Space selection. It authorizes only account-owned `scope=space` memory for the current `subjectId + selectedSpace.id`, excludes restricted memory, and performs no Memory read while selection is unavailable or absent. This is composition authority, not prompt or Profile authority. Consumer-supplied context keeps priority in the Intelligence budget; selected-Space Memory is supplemental, and Profile content remains supplemental after it.

The source runtime now has a Profile-content context bridge for verified active Knowledge/Skill components. Native revalidates the active component against inventory/receipt, requires the exact immutable content-addressed payload hash, rechecks bounded pack structure and rejects Skill entries carrying tools or authority. The Surface receives only a bounded context projection. Consumers must bind the bridge to an explicit real `spaceId`; no global/current Space is inferred. Existing app-selected context keeps priority in the Intelligence budget. The selected-Space composition now binds Profile content to the explicit identity-bound Space selection at each request; when no Space is selected, Intelligence continues without Profile content rather than inferring a Space. This bridge is currently Owner/Development-only and does not publish or promote any Profile content: the canonical Profile-content trust anchor is still unpinned, and the target `stable-mvp` profile exposes no Profile-content context endpoint.

## Authority and input boundary

The MVP Intelligence runtime is consultative:

- no implicit file writes;
- no implicit command or shell execution;
- no implicit external network access;
- no package installation;
- no system or disk mutation;
- no silent cloud fallback;
- no privilege gained from prompt text.

The local backend receives these immutable Intelligence rules as an OpenAI-compatible `system`
message, while the user request and authorized provenance-bearing context remain in the `user`
message. This does not make prompt injection impossible, but it stops ordinary context text from
sharing the same message role as the system authority policy. The Local AI client enforces the
runtime endpoint literally before URL canonicalization: only lower-case `http://127.0.0.1` with an
optional valid port is accepted. Hostname aliases, integer/octal/hex loopback forms, trailing-dot
hosts, userinfo, external addresses and HTTPS endpoints are rejected for this local-only port.
Configured `engineId`/`modelId` are validated before any network work, and discovered model identity
uses the same bounded validator.

The Local AI user-message ceiling is 32,768 characters. Intelligence reserves a small render margin
by limiting the direct user request to 32,000 characters, then fits supplemental authorized context
inside the remaining backend budget. The user request is preserved; context is clipped or omitted
first and receives an explicit local-input-budget marker when that happens. A valid large context
can therefore no longer accidentally overflow `ordax.local-ai/1` after Intelligence adds intent,
purpose, provenance and framing metadata.

Backend responses are bounded before JSON parsing in the production fetch path. Model discovery is
limited to **256 KiB** and the OpenAI-compatible completion envelope to **1 MiB**; the accepted
completion text is then limited again to **131,072 characters** and rejects NUL. Streaming body
consumption remains inside the same probe/inference timeout, so a server that sends headers and
then stalls the body cannot bypass the deadline. Oversized/malformed completion data is treated as
an inference failure and receives the same bounded health revalidation as other backend failures.

Backend request failure is not treated as permanent service death. After an inference failure the
runtime performs a bounded `/health` revalidation: a healthy backend returns to `ready`, while a
missing backend degrades to `stopped`. It does not silently retry the failed generation. `probe()`
will not reset a currently `busy` inference, and `dispose()` aborts active fetches and refuses new
probe/generate work so shutdown cannot leave hidden inference requests running.

Memory capture is a separate write boundary from retrieval, but it does **not** require a confirmation dialog for every item. Intelligence may automatically capture a bounded memory draft when trusted composition has enabled capture for the current owner/scope. The model cannot choose owner, account, Space, project or persistent id; composition supplies the exact `ordax.memory-capture-auth/1` target. Initial automatic capture is limited to device/account/Space targets, normal/private preference|fact|instruction|summary items, and secrets remain rejected by the Memory contract. Project/session/restricted capture stays disabled. A capture is considered successful only after `memory.flush()` confirms durability. The user retains control through Account → Memory to review, edit and delete stored items; disabling capture can stop future automatic writes without deleting existing memory.

Context supplied to Intelligence is bounded and carries provenance. Tool execution, agents and broader capability bridges require explicit contracts and permissions before activation. The memory runtime does not grant tool authority and does not bypass current authorization.

The source foundation now defines `ordax.intelligence-tool/1` and
`ordax.intelligence-tool-grant/1`. A tool declares typed read/write actions,
sandbox kind, resource limits and narrow filesystem/network needs. Authority is
a separate grant owned by trusted composition/policy and scoped to an owner plus
optional Space/project. Prompt text and model output cannot mint grants. Write
actions require explicit approval, while generic shell, raw-disk access,
release-key access, trust-anchor mutation and physical-write authorization are
forbidden by contract. The preferred future portable sandbox is a WASI Component
runtime; Native brokers remain possible for genuinely platform-specific
capabilities. This is a source foundation only: tool execution, agent loops and
autonomous mutation remain disabled.

## Nova OrdaX reference

The legacy `novo-ordax-os` architecture correctly separated **OrdaX
Intelligence** from the **AI Runtime / Inference Broker** and treated Surface
apps as clients. This prototype reimplements those architecture invariants
clean-room; it does not copy the legacy runtime, agents or permission system.
The exact reuse decision is recorded in `docs/SOURCE-MIGRATION.md`.


### Automatic Memory preference

Native/USB exposes `memory.auto-capture` as an OrdaX preference. It defaults to `on`, is persisted through the canonical preference store, and is read dynamically by the Memory capture runtime before every write. Turning it `off` prevents future automatic Memory capture without deleting existing items. Exact automatic duplicates are coalesced only when owner, scope, Space, kind, sensitivity and normalized stored content are identical; provenance/timestamp differences do not mint another id, and the existing item still must pass `flush()` before success is reported. This is intentionally not semantic supersession: different wording remains distinct until a structured Assistant contract can identify continuity safely. Account → Memory remains the user control surface for review, editing, deletion and manual entry. Automatic capture does **not** require per-item confirmation: the preference is the user's coarse control, while review remains available afterward. The first-party Assistant now invokes an OrdaX-owned automatic extraction boundary only after a successful conversation turn. Memory ownership/Space authorization is bound synchronously at the start of the Assistant turn, before inference, so an account or `Space em uso` change during inference cannot retarget that turn's Memory. The extractor receives only the user's turn; Assistant-generated response text is deliberately excluded as a persistence source. The extraction model can return a small strict JSON candidate set, but every candidate must also carry a bounded verbatim evidence quote copied from the exact user-turn text supplied to the extractor. Composition verifies that quote against the extractor input before capture. For automatic Memory, the candidate `content` must also be exactly identical to that evidence; any model-authored paraphrase, normalization or added fact fails closed. The persisted content is therefore the user's verbatim evidence, while the evidence field itself is discarded as transport metadata rather than stored separately. The candidate output remains data rather than authority: composition chooses device/account/selected-Space ownership, sensitivity is forced to `private`, extra authority-shaped fields are rejected, credential-like candidates are discarded, and `memory.auto-capture=off` skips extraction entirely. Capture failure never turns a valid Assistant answer into a failed answer. Manual deletion is intentionally different because it is destructive: the Surface requires an explicit per-item confirmation before calling the existing owner-scoped remove path. In the MVP this preference is intentionally device-local and is not included in account preference sync; changing that requires a separate privacy/synchronization policy rather than silently making a local Memory decision portable.


## Isolamento das conversas do Assistente Native

O Assistente é um consumidor de `ordax.intelligence/1`; seu transcript é somente de
sessão, não é Memory nem uma fonte de autorização. O componente recebe da
composição Native os ports canônicos de Identity, Space Selection e, quando
disponível, Profile Activation State. A chave privada de contexto delimita
`device/signed-out` ou `account/subjectId/Space/profile-revision`.
Nenhuma dessas identidades é enviada à UI ou transformada em grant.

Na troca de conta, Space ou revisão do Profile ativo, o transcript é descartado,
mesmo que a pessoa retorne imediatamente ao Space anterior. A geração em voo
continua sujeita aos limites do Local AI, mas sua resposta tardia não aparece
nem é reciclada como contexto de outra sessão. Enquanto o trabalho anterior
estiver pendente, uma nova geração é recusada. Space inconsistente ou leitura
inválida suspendem o envio (fail-closed). Quando a conta está explicitamente
`unavailable` **e** a seleção de Space também está `unavailable`, a IA
continua utilizável em uma conversa `device:identity-unavailable` isolada:
nenhum histórico anterior de conta/Space é reaproveitado e a captura automática
em Memory fica indisponível. A recuperação de identidade recria o escopo da
conversa; o modo local nunca simula uma sessão autenticada.

A captura automática de Memory recebe um verificador da geração da conversa,
além da autorização de proprietário já atribuída no `bindTurn()`. Ela
revalida Identity/Space após a extração assíncrona e antes de cada gravação:
um turno revogado não pode iniciar novas mutações no proprietário anterior.
Uma mutação durável que já tenha começado não é reversível por esse verificador;
cancelamento transacional/revogação dentro do mutation owner continua assunto
independente de segurança. Nenhum segundo Memory ou cadastro de conversas é criado.

**Limites do corte:** o Assistente global não recebe contexto de projeto ativo;
por isso esta composição não afirma isolamento de transcript *por projeto*.
Um consumidor futuro que injete material de projeto deverá vincular também o
identificador de projeto autorizado e a revisão de acesso antes de liberar
histórico/geração. O runtime atual também não oferece cancelamento de inferência
Native por mudança de escopo: ele descarta a resposta, mas o pedido em execução
pode consumir recursos até encerrar. Testes Source/CI não são homologação de
hardware, Native/USB ou do empacotamento Stable v4.

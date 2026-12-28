# IA do "Peça ao OrdaX": como ligar e o que falta no Forge

Situação em 27/12/2026. Vale só para o pendrive do dono (owner-development).

## O que já existe no OrdaX

As regras atendem primeiro, sem rede. Só o que elas não entendem vai para a IA,
e só se o dono tiver escolhido uma. A IA recebe o texto do pedido, a hora, o
volume, a lista de ações e até as 3 últimas trocas; nunca arquivos, nomes de rede
ou o estado do aparelho. As trocas ficam só na memória da tela e somem com Esc.
Ela devolve uma resposta curta ou **uma** ação de
`system/services/ask/actions.mjs`. O que estiver fora da lista não roda, e Wi-Fi
ou site que não seja um dos conhecidos espera um clique.

O dono liga, troca ou desliga a IA na própria tela inicial: "Ligar uma IA", ou
pedindo "ligar uma IA". A chave digitada só é gravada se a IA responder a uma
pergunta mínima, e nunca volta para a tela. Endereços, modelos e avisos de
privacidade ficam em `system/services/ask/setup.mjs`, conferidos na documentação
de cada provedor em 27/12/2026. A sugerida é a Groq, pelo plano grátis; a tabela
dela mostra 10 pedidos por minuto e 100 por dia para `openai/gpt-oss-120b`.

A escolha é um arquivo privado no pendrive (`chmod 600`), lido a cada pedido:

`/state/ordax/credentials/ask-brain.json`

```json
{"url": "https://…/v1/chat/completions", "model": "…", "key": "…"}
```

Serve qualquer endereço https no formato "chat completions". Sem o arquivo nada
é enviado. A chave não passa pela tela nem pelos registros.

## Voz

O microfone do campo grava só entre o toque do dono e o fim da fala (2 s de
silêncio, segundo toque ou 30 s), com `pw-record`, na memória do servidor local.
O som vai para a transcrição do provedor ligado e é descartado em seguida:
`whisper-large-v3` na Groq, `gpt-transcribe` na OpenAI. Outros provedores ainda
não servem. O aceite do dono fica no mesmo arquivo da chave e é pedido de novo
quando ele troca de IA.

## Caminhos avaliados

| Caminho | Situação |
|---|---|
| Provedor direto, com chave do dono no pendrive | Funciona sem mexer no Forge. A chave fica no pendrive. |
| Forge, com a credencial que o notebook já tem | **Recomendado.** Falta o endereço descrito abaixo. |
| Forge como está hoje | Não serve para conversar. A chave de computador é recusada em `/v1/tools`; em `/v1/triggers` ela cria uma mensagem que o próprio aparelho teria de digitar no site da IA. |
| IA local (`ordax.local-ai/1`) | O contrato existe, mas 4 GB e um Celeron não rodam um modelo bom. |

## Contrato necessário no Forge

`POST {relayUrl}/v1/chat/completions`, com `Authorization: Bearer <chave do computador>`
(papel `device`, a mesma de `/v1/agent`).

Pedido, com exatamente estes campos:

```json
{"model": "forge", "stream": false, "max_completion_tokens": 1500,
 "messages": [{"role": "system", "content": "…"}, {"role": "user", "content": "…"}]}
```

Entre `system` e o último `user` podem vir até 3 pares `user`/`assistant`.

Resposta 200 em até 20 s: `{"choices": [{"message": {"content": "<texto>"}}]}`

| Código | Quando |
|---|---|
| 401 | chave inválida ou revogada |
| 402 | sem crédito no provedor |
| 429 | limite do dono atingido; `Retry-After` em segundos, se souber |
| 503 | provedor fora do ar |

Do lado do Forge:

- a chave do provedor fica só no servidor, e o servidor escolhe o modelo;
- limite por computador e por dia, com teto de gasto definido pelo dono;
- corpo de até 32 KB; nenhuma ferramenta e nenhum acesso à fila por esse endereço;
- o texto não entra em atividade, histórico ou registro; só contagem e custo;
- sem redirecionamento: o OrdaX não segue nenhum.

Com isso no ar, o OrdaX só precisa preencher o arquivo acima com o endereço e a
chave de `forge/device.json`; o resto já está pronto.

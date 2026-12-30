# IA do "Peça ao OrdaX": como ligar e o contrato com o Forge

Situação em 27/12/2026. Vale só para o pendrive do dono (owner-development).

## O que já existe no OrdaX

As regras atendem primeiro, sem rede. Só o que elas não entendem vai para a IA,
e só se o dono tiver escolhido uma. A IA recebe o texto do pedido, a hora, o
volume, a lista de ações e até as 3 últimas trocas; nunca nomes de rede ou o estado
do aparelho, e texto de arquivo só como descrito em "Arquivos". As trocas ficam só na memória da tela e somem com Esc.
Ela devolve uma resposta curta ou **uma** ação de
`system/services/ask/actions.mjs`. O que estiver fora da lista não roda, e Wi-Fi
ou site que não seja um dos conhecidos espera um clique.

Há dois jeitos de ligar, os dois na tela "Ligar uma IA":

1. **Pelo Forge, no PC (sugerido).** O dono liga a Groq em Segurança > Conexões do
   Forge; o notebook usa a credencial que já tem em `forge/device.json`. Nenhuma
   chave de IA fica no pendrive. Para desligar, também é no app do PC.
2. **Chave colada aqui.** Fica em `/state/ordax/credentials/ask-brain.json` (0600)
   e só é gravada se a IA responder. Quando existe, vale antes do Forge.

```json
{"url": "https://…/v1/chat/completions", "model": "…", "key": "…"}
```

Nenhuma credencial volta para a tela, nem aparece nos registros. Endereços,
modelos e avisos de privacidade ficam em `system/services/ask/setup.mjs`,
conferidos na documentação de cada provedor em 27/12/2026.

## Arquivos

A IA pode pedir: listar pasta, criar pasta, mover, renomear, mandar para a Lixeira,
organizar Downloads por tipo e ler um texto. Quem acha o item, monta a lista e executa
é o servidor local (`owner_ask_files.py`), só em Documentos, Imagens e Downloads. Itens
ocultos, atalhos e arquivos com cara de senha ou chave ficam fora; discos USB também.

- **Mudar** mostra antes cada item, de onde e para onde. O botão leva um bilhete que
  vale uma vez, por 5 minutos. Se qualquer item mudou nesse meio, nada é feito. Nunca
  substitui e nunca apaga de vez.
- **Listar** não envia nada para a IA.
- **Ler** envia até 20 KB do texto, depois do sim do dono para aquele arquivo e aquela
  IA (`credentials/ask-files.json` guarda só um código, sem o nome). Texto com cara de
  senha não vai. A resposta aparece como texto, nunca vira ação nem entra nas trocas
  seguintes; dali até o Esc, toda ação da IA que muda algo pede um clique.

## Notas e lembretes

Criar nota e acrescentar no fim de uma nota gravam nos dados do app Notas, no formato
dele; a janela das Notas precisa estar fechada. Lembrete é um evento do calendário
local e aparece no sino. Os três mostram o texto exato antes e usam o mesmo bilhete.

## Em outro aparelho do dono

“No notebook, abre o bloco de notas” age no aparelho citado: notebook, computador ou celular da
mesma conta do Forge. `system/services/ask/devices.mjs` reconhece o aparelho no começo ou no fim da frase,
sem IA. Para este mesmo, as regras daqui resolvem sem rede; para outro, o pedido vai ao Forge, que o
entrega e devolve uma frase. “Meus aparelhos” guarda o aparelho padrão e os apelidos.

O que chega de fora entra por `owner_ask_remote.py` (o contrato está lá) e passa pela mesma lista de
ações. O que não se desfaz espera um botão nesta tela; tela bloqueada, PARAR ou demora de alguns
segundos encerram o pedido, que nunca roda depois. Só o dono manda, nunca uma IA.

## Vários passos

A IA pode devolver `{"steps": [...]}` com até 5 ações da mesma lista. Um passo inválido
recusa o plano todo; ler, listar e cortar o Wi-Fi não entram; dois passos não mexem no
mesmo item. Aparece uma lista só, com um botão só, na ordem em que será feita: primeiro
arquivos, notas e lembretes, depois som e páginas. Se um passo falha, os seguintes não rodam.

## Registro e desfazer

`/state/ordax/ask-log.json` (0600) guarda as últimas 60 entradas, até 200 KB: hora, tipo
do passo, nomes e lugares. Nunca o texto de arquivo ou nota, o pedido nem chave. "O que já
fiz" mostra as 20 mais novas; "desfazer" pega a última. Desfazer também mostra antes e
espera o botão; o que mudou depois fica como está. Pasta criada só vai para a Lixeira se
estiver vazia; nota criada vai para a lixeira das Notas; lembrete para de avisar e
continua no calendário. Som, página e Wi-Fi ficam só anotados.

## Voz

O microfone do campo grava só entre o toque do dono e o fim da fala (2 s de
silêncio, segundo toque ou 30 s), com `pw-record`, na memória do servidor local.
O som vai para a transcrição do provedor ligado e é descartado em seguida:
`whisper-large-v3` na Groq, `gpt-transcribe` na OpenAI; pelo Forge, ele escolhe.
Outros provedores ainda não servem. O aceite do dono fica em
`credentials/ask-voice.json` e é pedido de novo quando quem recebe a voz muda.

## Contrato com o relay do Forge

Sempre com `Authorization: Bearer <chave do computador>` (a mesma de `/v1/agent`),
sobre `relayUrl`. O OrdaX não segue redirecionamento.

| Pedido | Resposta |
|---|---|
| `GET /v1/ia` | `{"ligada": false}` ou `{"ligada": true, "nome": "Groq", "modelo": "…", "voz": true}` |
| `POST /v1/chat/completions` | `{"choices": [{"message": {"content": "…"}}]}` |
| `POST /v1/audio/transcriptions` | `{"text": "…"}` |

- O pedido do dono só sai depois de `/v1/ia` dizer `ligada: true`. A resposta vale
  10 minutos se ligada e 1 minuto se desligada. Relay antigo responde 404 e conta
  como desligada; sem contato com o relay, também.
- A conversa vai com `system`, até 3 pares `user`/`assistant` e o último `user`, em
  até 32 KB. O áudio vai em `multipart/form-data`, só com o campo `file` (WAV, até
  30 s). O Forge escolhe modelo e idioma.
- 404 no pedido: a IA foi desligada no PC; o OrdaX avisa e esquece o que sabia. 401 ou 403:
  o notebook precisa ser conectado de novo em Acesso remoto. 429 com `Retry-After`:
  limite. 503: serviço fora do ar.

IA local (`ordax.local-ai/1`): o contrato existe, mas 4 GB e um Celeron não rodam
um modelo bom.

## Minha IA do Forge, sem abrir o chat

Em "Quem responde", abaixo do campo, o dono troca a API pela IA principal da conta
dele (ChatGPT, Muse, Claude). A linha só aparece num computador ligado ao Forge.
As regras continuam atendendo primeiro; o que elas não entendem vai como pedido:

- `GET /v1/pedidos`, `POST /v1/pedidos` e `PUT /v1/pedidos/principal`, com a chave
  deste aparelho, que não sai de `owner_ask_forge.py`. Vai só o texto do pedido.
- A resposta leva minutos. A tela fica livre; o computador guarda os números dos
  pedidos em andamento (por até 24 horas) e pergunta a cada 10 segundos só enquanto
  houver algum. Ela aparece no lugar do pedido ou vira aviso, e fica em "Meus pedidos".
- Pedido grande vira `tarefa`, feita por várias IAs: a tela diz "3 de 8 etapas" e
  acompanha até ficar pronta ou parar.
- A resposta é texto e só é mostrada: não passa pela lista de ações. Pedido de
  apagar algo espera um clique antes de sair, porque essa IA pode ter ferramentas próprias.
- Servidor antigo (404), recusa ou falta de contato: a tela explica e oferece a API.
- A fala continua virando texto pela IA da API; depois o pedido segue a escolha acima.

# IA local + voz + rotinas do dono (sem barreiras)

Status: **ferramenta do pendrive do dono** (revisado 2026-12-21) · canal: owner-direct

> "Sem barreiras" vale somente neste canal. Parte da capacidade de voz
> depende de binário/modelo que o dono coloca em `state/ordax/voice/`
> (piper + `.onnx`, whisper `ggml-*.bin`): não é capacidade entregue
> pronta na imagem.

Três motores, um caminho só, nada bloqueia boot/Surface:

| Peça | Motor | Onde vive | Símbolo confirmado |
|---|---|---|---|
| LLM | llama.cpp `llama-server` | EROFS local-ai existente, loopback 17865, bridge `/__ordax/native/local-ai` | `BR2_PACKAGE_LLAMA_CPP` existe no Buildroot 2026.08 pinado (tarball sha256 em `bootstrap/independent-base/source.json`); não duplicado na imagem Surface |
| STT | whisper.cpp `whisper-cli` v1.7.5 MIT | vendorizado `bootstrap/surface-runtime/external/package/ordax-whisper-cpp` (hash pinado do archive) | ausente do Buildroot pinado (verificado: sem whisper/piper/onnx em `package/`) |
| TTS | piper (preferido) / espeak (fallback) | piper+voz `.onnx` do dono em `state/ordax/voice/`; espeak na imagem | `BR2_PACKAGE_ESPEAK` confirmado no pinado; piper precisa onnxruntime, ausente do pinado — por isso binário do dono, sem fingir build |

## Modelos (dono coloca, sistema registra sha256)

Em `state/ordax/voice/`:
- `ggml-*.bin` — modelo whisper (ex.: ggml-tiny/base do repositório ggml-org/whisper.cpp no Hugging Face)
- `piper` (binário) + `*.onnx` (voz, ex.: pt_BR do rhasspy/piper-voices) — opcional; sem ele, espeak pt-br fala

Voz piper é **monolíngue**: com mais de um `*.onnx` na pasta, o `speak`
escolhe a voz do idioma pedido (`language`, padrão: primeira da pasta) —
o idioma de cada voz vem do `language.code` do `.onnx.json` ao lado, ou do
prefixo do nome (`pt_BR-...`). Idioma sem voz piper correspondente cai para
o espeak naquele idioma em vez de ler o texto com os fonemas de outra
língua; o `status` lista as vozes com seus idiomas em `piper_voices`.

Status honesto em `POST /__ordax/native/voice {"action":"status"}` diz o que
falta pelo nome. Binário solto na pasta só conta se for executável (cópia de
mídia FAT/exFAT perde o bit `+x` — sem ele o status mentia "pronto" e toda
chamada morria com `PermissionError`), e descoberta de modelo/voz só aceita
arquivo regular (diretório com nome de modelo não derruba o status).
`speak` e `transcribe` no mesmo endpoint; áudio só dentro
do state. A reprodução do `speak` é uma cadeia de fallback de verdade
(`pw-play` → `aplay`): player instalado que falha, quebra ou estoura o
timeout não encerra a cadeia — só um player que toca com sucesso encerra,
e falha de reprodução nunca vira erro da fala (`played: false` no retorno).

**Um caminho de LLM:** a conversa por voz da Aura
(`POST /__ordax/native/voice-conversation`, `voice_conversation.py`) fala
com o mesmo `llama-server` local-ai em loopback **17865**
(`ORDAX_LLAMA_URL` sobrescreve), enviando a chave efêmera de
`/run/ordax/local-ai-auth/key` como Bearer quando presente. Whisper e
Piper também resolvem por padrão em `state/ordax/voice/` — o mesmo lugar
que o status reporta; `ORDAX_WHISPER_*`/`ORDAX_PIPER_*` sobrescrevem.
(Antes o padrão era `127.0.0.1:8080` sem chave e modelos só por env que
nada semeava: a conversa nunca funcionava no stick.) Piper exige a voz
`*.onnx` **e** o `*.onnx.json` ao lado para reportar pronto.
Conversa completa: transcribe → LLM → speak.

## Rotinas do dono

`POST /__ordax/native/routines` — `list|upsert|delete|run-due|history`.
JSON simples em `state/ordax/routines.json` (0600):
`{id, time:"HH:MM", days:[0-6], action:{type:"speak|command|backup|update-check", text?, command?}}`.
Roda no máximo 1×/dia por rotina, resultado gravado, falha de uma não
derruba as outras. Rotina gravada com agenda malformada (`time` fora de
"HH:MM" ou `days` fora de lista de 0–6 — edição manual, escritor antigo)
nunca roda nem derruba o `run-due`: volta nomeada em `skipped` como
`routine-schedule-invalid` até o dono corrigir a entrada. Cada execução
anexa um recibo ao histórico auditável
`state/ordax/routines-history.jsonl` (poda em 200 linhas), lido de volta
pela action `history` (`ordax.owner-routines-history/1`, filtro por
rotina, `limit` pelos mais recentes; linha corrompida é contada em
`corruptLines` e pulada, nunca derruba a leitura) — o `last_result` do
registro é sobrescrito pela execução seguinte e some no delete, então
não é trilha de auditoria; o histórico é arquivo próprio e sobrevive ao
delete da rotina. Sem grant, sem conta, sem aprovação. O supervisor
chama `owner_routines.py run-due` pelo chroot ~1×/min (mesmo poll das
rotinas de intervalo), com janela de recuperação de 120 min após o
horário — suspensão ou poll esticado não perde mais a rotina do dia.
Arquivo corrompido nunca é sobrescrito por upsert/delete.
Os campos de execução (`last_run_date`/`last_result`) pertencem ao
`run-due`: o `upsert` de edição/pausa preserva o par gravado sempre que
ele não for mais antigo que o eco do chamador — eco defasado (renderizado
antes de uma execução do supervisor) nunca regride a execução nem faz a
rotina rodar 2× no mesmo dia.
O gatilho revalida cada rotina na sua vez de executar: rotina removida,
desativada, já executada hoje ou alterada (horário/dias/ação) desde o
início da passada não dispara com a cópia velha — é nomeada em
`skipped` (`routine-removed-before-run`, `routine-disabled-before-run`,
`routine-already-run-today`, `routine-changed-before-run`) — e o
resultado é gravado sobre o estado relido, nunca sobre a cópia do
início da passada (que ressuscitaria rotina apagada e desfaria edição
feita durante a execução).
Comando roda em grupo de processos próprio: timeout encerra o grupo
inteiro (SIGTERM, depois SIGKILL após a graça), nunca só o shell —
rotina encerrada por timeout não deixa netos órfãos rodando. O
resultado grava o fim do stdout **e** do stderr (é no stderr que fica o
erro de verdade; antes ele era capturado e descartado, sobrando só o
código de saída), e timeout volta nomeado `routine-command-timeout`
com a saída parcial, não a exceção crua.

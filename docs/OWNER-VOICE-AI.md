# IA local + voz + rotinas do dono (sem barreiras)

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

Status honesto em `POST /__ordax/native/voice {"action":"status"}` diz o que
falta pelo nome. `speak` e `transcribe` no mesmo endpoint; áudio só dentro
do state.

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

`POST /__ordax/native/routines` — `list|upsert|delete|run-due`.
JSON simples em `state/ordax/routines.json` (0600):
`{id, time:"HH:MM", days:[0-6], action:{type:"speak|command|backup|update-check", text?, command?}}`.
Roda no máximo 1×/dia por rotina, resultado gravado, falha de uma não
derruba as outras. Sem grant, sem conta, sem aprovação. O supervisor
chama `owner_routines.py run-due` pelo chroot ~1×/min (mesmo poll das
rotinas de intervalo), com janela de recuperação de 120 min após o
horário — suspensão ou poll esticado não perde mais a rotina do dia.
Arquivo corrompido nunca é sobrescrito por upsert/delete.

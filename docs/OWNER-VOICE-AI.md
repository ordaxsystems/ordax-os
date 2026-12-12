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

**Dois caminhos de LLM, não confundir:** (1) o backend local-ai do produto —
`llama-server` loopback **17865** atrás da bridge same-origin
`/__ordax/native/local-ai/*` (`native_local_ai_bridge.py`, chave efêmera em
`/run/ordax/local-ai-auth/key`); (2) a conversa por voz da Aura
(`POST /__ordax/native/voice-conversation`, `voice_conversation.py`), que
fala com um llama.cpp OpenAI-compatível em `ORDAX_LLAMA_URL` (padrão
`http://127.0.0.1:8080`). São endpoints distintos por desenho: apontar
`ORDAX_LLAMA_URL` para a bridge/17865 é configuração do dono, não padrão.
Conversa completa: transcribe → LLM (caminho 2) → speak.

## Rotinas do dono

`POST /__ordax/native/routines` — `list|upsert|delete|run-due`.
JSON simples em `state/ordax/routines.json` (0600):
`{id, time:"HH:MM", days:[0-6], action:{type:"speak|command|backup|update-check", text?, command?}}`.
Roda no máximo 1×/dia por rotina, resultado gravado, falha de uma não
derruba as outras. Sem grant, sem conta, sem aprovação.

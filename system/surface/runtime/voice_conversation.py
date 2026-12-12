"""Owner voice conversation: transcribe -> llama -> speak, sem barreiras.

One bounded pipeline behind ``POST /__ordax/native/voice-conversation``:

1. **Transcribe** with a local whisper.cpp binary
   (``ORDAX_WHISPER_BIN``/``whisper-cli`` + ``ORDAX_WHISPER_MODEL``,
   defaulting to the owner voice dir ``<state>/ordax/voice`` -- the same
   place ``owner_voice.status`` reports, so a model the owner dropped
   there is the model this pipeline actually uses).
   Browser audio (webm/opus) is converted to 16 kHz wav with ``ffmpeg``
   when present; plain wav passes through.
2. **Answer** with the local llama.cpp server, OpenAI-compatible
   (``ORDAX_LLAMA_URL``, default ``http://127.0.0.1:17865`` -- the
   local-ai EROFS port every other consumer uses -- with the boot-scoped
   bearer key from ``/run/ordax/local-ai-auth/key`` when present,
   ``ORDAX_LLAMA_MODEL``).
3. **Speak** with Piper (``ORDAX_PIPER_BIN`` + ``ORDAX_PIPER_MODEL``,
   defaulting to the owner voice dir) or ``espeak``/``espeak-ng``; when neither exists the answer still returns as text
   with ``speakReason`` named and the UI falls back to speechSynthesis.

Every stage fails honest and named (``whisper-unavailable``,
``llama-unavailable``, ...); nothing is faked. Audio never leaves the
device and temp files are removed. ``{text}`` payloads skip transcription
so the same pipeline serves typed questions with spoken answers.
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request

MAX_AUDIO_BYTES = 8 * 1024 * 1024
MAX_TEXT_CHARS = 4000
MAX_SPEAK_BYTES = 16 * 1024 * 1024
SCHEMA = "ordax.voice-conversation/1"


class VoiceError(ValueError):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def _which(env_name, *names):
    configured = os.environ.get(env_name)
    if configured:
        return configured if os.path.isfile(configured) and os.access(configured, os.X_OK) else None
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    return None


def _voice_dir(state_root):
    return os.path.join(str(state_root), "ordax", "voice") if state_root else None


def _first_file(directory, patterns):
    if not directory or not os.path.isdir(directory):
        return None
    import glob as _glob
    for pattern in patterns:
        hits = sorted(_glob.glob(os.path.join(directory, pattern)))
        if hits:
            return hits[0]
    return None


def _state_binary(state_root, name):
    directory = _voice_dir(state_root)
    candidate = os.path.join(directory, name) if directory else None
    return candidate if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK) else None


def _whisper_language(locale=None):
    """UI locale (pt-BR) -> whisper language (pt); env wins, junk -> pt."""
    raw = os.environ.get("ORDAX_WHISPER_LANGUAGE") or locale or "pt"
    lang = str(raw).strip().lower().replace("_", "-").split("-")[0]
    return lang if lang.isalpha() and 2 <= len(lang) <= 3 else "pt"


def transcribe(audio_bytes, mime_type="audio/wav", *, runner=None,
               state_root=None, locale=None):
    runner = runner or subprocess.run
    if not audio_bytes or len(audio_bytes) > MAX_AUDIO_BYTES:
        raise VoiceError("audio-invalid")
    whisper = (_which("ORDAX_WHISPER_BIN", "whisper-cli", "whisper-cpp", "main")
               or _state_binary(state_root, "whisper-cli"))
    model = (os.environ.get("ORDAX_WHISPER_MODEL")
             or _first_file(_voice_dir(state_root), ("ggml-*.bin", "whisper*.bin")))
    if not whisper or not model or not os.path.isfile(model):
        raise VoiceError("whisper-unavailable")
    with tempfile.TemporaryDirectory(prefix="ordax-voice-") as tmp:
        raw = os.path.join(tmp, "input.audio")
        wav = os.path.join(tmp, "input.wav")
        with open(raw, "wb") as handle:
            handle.write(audio_bytes)
        is_wav = "wav" in (mime_type or "") or audio_bytes[:4] == b"RIFF"
        ffmpeg = _which("ORDAX_FFMPEG_BIN", "ffmpeg")
        if ffmpeg:
            # whisper.cpp wants 16 kHz mono; a browser wav is usually
            # 44.1/48 kHz stereo, so normalize wav too instead of feeding
            # it raw and transcribing garbage.
            try:
                converted = runner([ffmpeg, "-y", "-i", raw, "-ar", "16000", "-ac", "1", wav],
                                   capture_output=True, timeout=60, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise VoiceError("audio-convert-failed") from exc
            if converted.returncode != 0 or not os.path.isfile(wav):
                if not is_wav:
                    raise VoiceError("audio-convert-failed")
                os.replace(raw, wav)
        elif is_wav:
            os.replace(raw, wav)
        else:
            raise VoiceError("audio-convert-unavailable")
        try:
            result = runner([whisper, "-m", model, "-f", wav, "-l", _whisper_language(locale),
                             "--no-timestamps", "-otxt", "-of", os.path.join(tmp, "out")],
                            capture_output=True, text=True, errors="replace",
                            timeout=180, check=False)
        except subprocess.TimeoutExpired as exc:
            raise VoiceError("transcribe-timeout") from exc
        except OSError as exc:
            raise VoiceError("transcribe-failed") from exc
        text_path = os.path.join(tmp, "out.txt")
        text = ""
        if os.path.isfile(text_path):
            with open(text_path, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read().strip()
        if result.returncode != 0 or not text:
            raise VoiceError("transcribe-failed")
        return text[:MAX_TEXT_CHARS]


def ask_llama(text, *, opener=None, locale=None):
    opener = opener or urllib.request.urlopen
    base = os.environ.get("ORDAX_LLAMA_URL", "http://127.0.0.1:17865").rstrip("/")
    # The transcript is the owner's speech: it never leaves the device,
    # so a remote ORDAX_LLAMA_URL is refused named, not silently used.
    parsed = urllib.parse.urlparse(base)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise VoiceError("llama-unavailable")
    model = os.environ.get("ORDAX_LLAMA_MODEL", "llama")
    body = json.dumps({
        "model": model,
        "messages": [
            {"role": "system", "content": "Você é a Aura do OrdaX OS. Responda em português, direto e curto, para ser ouvido."},
            {"role": "user", "content": text[:MAX_TEXT_CHARS]},
        ],
        "max_tokens": 512,
        "temperature": 0.7,
    }).encode()
    headers = {"Content-Type": "application/json"}
    api_key = os.environ.get("ORDAX_LLAMA_API_KEY")
    if not api_key:
        auth_file = os.environ.get(
            "ORDAX_LOCAL_AI_AUTH_FILE", "/run/ordax/local-ai-auth/key")
        try:
            with open(auth_file, encoding="ascii") as handle:
                api_key = handle.read().strip() or None
        except OSError:
            api_key = None
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(
        f"{base}/v1/chat/completions", data=body,
        headers=headers, method="POST")
    try:
        with opener(request, timeout=120) as response:
            payload = json.loads(response.read(1024 * 1024).decode("utf-8", "replace"))
    except (OSError, urllib.error.URLError, json.JSONDecodeError) as exc:
        raise VoiceError("llama-unavailable") from exc
    try:
        answer = payload["choices"][0]["message"]["content"].strip()
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise VoiceError("llama-response-invalid") from exc
    if not answer:
        raise VoiceError("llama-response-invalid")
    return answer[:MAX_TEXT_CHARS], model


def speak(text, *, runner=None, state_root=None):
    """Return (wav_bytes, engine) or (None, reason). Never raises."""
    runner = runner or subprocess.run
    piper = _which("ORDAX_PIPER_BIN", "piper") or _state_binary(state_root, "piper")
    piper_model = (os.environ.get("ORDAX_PIPER_MODEL")
                   or _first_file(_voice_dir(state_root), ("*.onnx",)))
    if piper_model and not os.path.isfile(piper_model + ".json"):
        piper_model = None  # piper cannot load a voice without its config
    espeak = _which("ORDAX_ESPEAK_BIN", "espeak", "espeak-ng")
    try:
        with tempfile.TemporaryDirectory(prefix="ordax-speak-") as tmp:
            wav = os.path.join(tmp, "answer.wav")
            if piper and piper_model and os.path.isfile(piper_model):
                result = runner([piper, "--model", piper_model, "--output_file", wav],
                                input=text, capture_output=True, text=True,
                                errors="replace", timeout=60, check=False)
                engine = "piper"
            elif espeak:
                # Text via stdin, never argv: an answer starting with
                # "-" would be parsed as an espeak option.
                result = runner([espeak, "-v", os.environ.get("ORDAX_ESPEAK_VOICE", "pt-br"),
                                 "-w", wav, "--stdin"],
                                input=text, capture_output=True, text=True,
                                errors="replace",
                                timeout=60, check=False)
                engine = "espeak-ng"
            else:
                return None, "tts-unavailable"
            if result.returncode != 0 or not os.path.isfile(wav):
                return None, "tts-failed"
            if os.path.getsize(wav) > MAX_SPEAK_BYTES:
                return None, "tts-failed"
            with open(wav, "rb") as handle:
                return handle.read(), engine
    except (OSError, subprocess.TimeoutExpired):
        return None, "tts-failed"


def voice_conversation(payload, *, transcriber=None, asker=None, speaker=None,
                       state_root=None):
    if not isinstance(payload, dict):
        raise VoiceError("payload-invalid")
    text = payload.get("text")
    if isinstance(text, str) and text.strip():
        transcript = text.strip()[:MAX_TEXT_CHARS]
    else:
        encoded = payload.get("audioBase64")
        if not isinstance(encoded, str) or not encoded:
            raise VoiceError("audio-missing")
        if len(encoded) > (MAX_AUDIO_BYTES * 4 // 3) + 4:
            raise VoiceError("audio-invalid")
        try:
            audio = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError) as exc:
            raise VoiceError("audio-invalid") from exc
        locale = payload.get("locale") if isinstance(payload.get("locale"), str) else None
        if transcriber is not None:
            transcript = transcriber(audio, payload.get("mimeType") or "audio/wav")
        else:
            transcript = transcribe(audio, payload.get("mimeType") or "audio/wav",
                                    state_root=state_root, locale=locale)
    answer, model = (asker or ask_llama)(transcript)
    audio_out, engine_or_reason = (speaker(answer) if speaker
                                   else speak(answer, state_root=state_root))
    return {
        "schema": SCHEMA,
        "transcript": transcript,
        "answer": answer,
        "modelId": model,
        "audioBase64": base64.b64encode(audio_out).decode() if audio_out else None,
        "audioMimeType": "audio/wav" if audio_out else None,
        "speakEngine": engine_or_reason if audio_out else None,
        "speakReason": None if audio_out else engine_or_reason,
    }

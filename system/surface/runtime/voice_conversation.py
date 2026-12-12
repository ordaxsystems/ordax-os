"""Owner voice conversation: transcribe -> llama -> speak, sem barreiras.

One bounded pipeline behind ``POST /__ordax/native/voice-conversation``:

1. **Transcribe** with a local whisper.cpp binary
   (``ORDAX_WHISPER_BIN``/``whisper-cli`` + ``ORDAX_WHISPER_MODEL``,
   defaulting to the owner voice dir ``<state>/ordax/voice`` -- the same
   place ``owner_voice.status`` reports, so a model the owner dropped
   there is the model this pipeline actually uses).
   whisper.cpp only reads 16 kHz mono 16-bit PCM wav, so every capture
   is normalized to exactly that with ``ffmpeg``; a wav that already
   matches passes through untouched (no ffmpeg needed), and a wav in
   any other rate/channels without ffmpeg fails named
   ``audio-convert-unavailable`` instead of dying inside whisper as an
   opaque ``transcribe-failed``.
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

Whisper answers silence, noise or music with an annotation instead of a
transcript (``[BLANK_AUDIO]``, ``[ Silence ]``, ``(silence)``,
``[Music]``). Those are not speech: treated as a transcript they would
fabricate a voice command nobody gave, and the LLM would answer -- aloud
-- a question nobody asked. ``clean_transcript`` strips the annotations;
a capture with no spoken word left fails named ``transcribe-no-speech``.
"""
import base64
import json
import os
import re
import shutil
import struct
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


# The OS ships five locales; these are the voice languages they map to.
VOICE_LANGUAGES = ("pt", "en", "es", "de", "fr")

# espeak voice per language (Portuguese keeps its Brazilian voice).
ESPEAK_VOICES = {"pt": "pt-br", "en": "en", "es": "es", "de": "de", "fr": "fr"}


def voice_language(*candidates):
    """First candidate naming a shipped voice language, else None.

    Accepts BCP-47 (``es-ES``) or a bare code (``es``); non-strings, empty
    strings and unshipped languages are skipped so resolution falls
    through to the next source instead of handing whisper/espeak a code
    they reject (whisper wants ``es``, never ``es-ES``).
    """
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        primary = candidate.strip().replace("_", "-").split("-", 1)[0].lower()
        if primary in VOICE_LANGUAGES:
            return primary
    return None


def resolve_voice_language(payload_language=None, locale=None):
    """Owner's voice language: payload > owner locale > operator env > pt."""
    return voice_language(
        payload_language, locale, os.environ.get("ORDAX_WHISPER_LANGUAGE")) or "pt"


# whisper.cpp non-speech annotations, bracketed/parenthesized/starred:
# "[BLANK_AUDIO]", "[ Silence ]", "(silence)", "[Music]", "*inaudible*".
_NON_SPEECH_ANNOTATION = re.compile(
    r"[\[\(\*]\s*(?:blank[ _-]?audio|silence|silent|silêncio|music|música|"
    r"noise|ruído|inaudible|ininteligível|laughter|risos|applause|aplausos|"
    r"background[ _-]?noise|no[ _-]?speech)\s*[\]\)\*]",
    re.IGNORECASE)
_NON_SPEECH_WORDS = frozenset({
    "blankaudio", "silence", "silent", "silencio", "music", "musica",
    "noise", "ruido", "inaudible", "nospeech",
})


def clean_transcript(text):
    """Strip whisper non-speech annotations; "" when nothing was spoken."""
    cleaned = _NON_SPEECH_ANNOTATION.sub(" ", text or "")
    cleaned = " ".join(cleaned.split()).strip(" .")
    if not any(ch.isalnum() for ch in cleaned):
        return ""
    if "".join(ch for ch in cleaned.lower() if ch.isalnum()) in _NON_SPEECH_WORDS:
        return ""
    return cleaned


def _wav_format(audio_bytes):
    """(format, channels, rate, bits) from the RIFF fmt chunk, or None.

    Only the header is read; a truncated or non-RIFF payload returns
    None and is treated as needing conversion, never trusted as-is.
    """
    if len(audio_bytes) < 44 or audio_bytes[:4] != b"RIFF" or audio_bytes[8:12] != b"WAVE":
        return None
    offset = 12
    while offset + 8 <= len(audio_bytes):
        chunk_id = audio_bytes[offset:offset + 4]
        (chunk_size,) = struct.unpack_from("<I", audio_bytes, offset + 4)
        body = offset + 8
        if chunk_id == b"fmt " and chunk_size >= 16 and body + 16 <= len(audio_bytes):
            fields = struct.unpack_from("<HHIIHH", audio_bytes, body)
            return fields[0], fields[1], fields[2], fields[5]
        offset = body + chunk_size + (chunk_size % 2)
    return None


def _whisper_ready_wav(audio_bytes, mime_type):
    """True only for the one wav shape whisper.cpp reads: PCM 16 kHz mono 16-bit."""
    if "wav" not in (mime_type or "") and audio_bytes[:4] != b"RIFF":
        return False
    return _wav_format(audio_bytes) == (1, 1, 16000, 16)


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
    return voice_language(os.environ.get("ORDAX_WHISPER_LANGUAGE"), locale) or "pt"


def _piper_voice_language(path):
    """Language a dropped piper voice speaks: the sibling .onnx.json
    config's language code is authoritative, the standard
    "<lang>_<REGION>-<name>-<quality>.onnx" filename is the fallback.
    Mirrors owner_voice.piper_voice_language for the state-dir layout."""
    config = str(path) + ".json"
    if os.path.isfile(config):
        try:
            with open(config, encoding="utf-8") as handle:
                data = json.load(handle)
            code = voice_language((data.get("language") or {}).get("code"))
            if code:
                return code
        except (OSError, ValueError):
            pass
    return voice_language(os.path.basename(str(path)).split("-", 1)[0])


def _select_piper_model(state_root, language):
    """The dropped *.onnx voice for `language`, or the first one when no
    language is named. A language with no matching voice yields None:
    piper would read the text with the wrong phonemes, so the caller
    falls back to espeak (which takes a voice per language) instead."""
    directory = _voice_dir(state_root)
    if not directory or not os.path.isdir(directory):
        return None
    voices = sorted(name for name in os.listdir(directory)
                    if name.endswith(".onnx")
                    and os.path.isfile(os.path.join(directory, name)))
    if not voices:
        return None
    wanted = voice_language(language)
    if wanted is None:
        return os.path.join(directory, voices[0])
    for name in voices:
        candidate = os.path.join(directory, name)
        if _piper_voice_language(candidate) == wanted:
            return candidate
    return None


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
        ffmpeg = _which("ORDAX_FFMPEG_BIN", "ffmpeg")
        if _whisper_ready_wav(audio_bytes, mime_type):
            os.replace(raw, wav)
        elif ffmpeg:
            # whisper.cpp wants 16 kHz mono; a browser wav is usually
            # 44.1/48 kHz stereo, so normalize wav too instead of feeding
            # it raw and transcribing garbage.
            try:
                converted = runner([ffmpeg, "-y", "-i", raw, "-ar", "16000", "-ac", "1", wav],
                                   capture_output=True, timeout=60, check=False)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise VoiceError("audio-convert-failed") from exc
            if converted.returncode != 0 or not os.path.isfile(wav):
                raise VoiceError("audio-convert-failed")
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
        text = clean_transcript(text)
        if not text:
            raise VoiceError("transcribe-no-speech")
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


def speak(text, *, runner=None, state_root=None, language=None):
    """Return (wav_bytes, engine) or (None, reason). Never raises.

    Engines are tried in order -- piper first, espeak as its fallback:
    a configured piper that fails to run (or writes an empty wav) must
    not silence the answer while a working espeak exists, and an empty
    wav is never a successful utterance. The piper voice is the one
    selected for `language` among the dropped voices; espeak takes the
    voice of the same language from ESPEAK_VOICES.
    """
    runner = runner or subprocess.run
    piper = _which("ORDAX_PIPER_BIN", "piper") or _state_binary(state_root, "piper")
    piper_model = (os.environ.get("ORDAX_PIPER_MODEL")
                   or _select_piper_model(state_root, language))
    espeak = _which("ORDAX_ESPEAK_BIN", "espeak", "espeak-ng")
    espeak_voice = (os.environ.get("ORDAX_ESPEAK_VOICE")
                    or ESPEAK_VOICES[voice_language(language) or "pt"])
    attempts = []
    if piper and piper_model and os.path.isfile(piper_model):
        attempts.append(("piper", [piper, "--model", piper_model,
                                   "--output_file", "{wav}"]))
    if espeak:
        # Text via stdin, never argv: an answer starting with
        # "-" would be parsed as an espeak option.
        attempts.append(("espeak-ng", [espeak, "-v", espeak_voice,
                                       "-w", "{wav}", "--stdin"]))
    if not attempts:
        return None, "tts-unavailable"
    try:
        with tempfile.TemporaryDirectory(prefix="ordax-speak-") as tmp:
            wav = os.path.join(tmp, "answer.wav")
            for engine, template in attempts:
                argv = [wav if part == "{wav}" else part for part in template]
                try:
                    result = runner(argv, input=text, capture_output=True,
                                    text=True, errors="replace",
                                    timeout=60, check=False)
                except (OSError, subprocess.TimeoutExpired):
                    continue
                if result.returncode != 0 or not os.path.isfile(wav):
                    continue
                if os.path.getsize(wav) == 0 or os.path.getsize(wav) > MAX_SPEAK_BYTES:
                    continue
                with open(wav, "rb") as handle:
                    return handle.read(), engine
            return None, "tts-failed"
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
    if speaker is not None:
        audio_out, engine_or_reason = speaker(answer)
    else:
        # One resolution for the spoken answer: the payload's language,
        # then the owner's locale, then the operator env, then pt.
        language = resolve_voice_language(
            payload.get("language"),
            payload.get("locale") if isinstance(payload.get("locale"), str) else None)
        audio_out, engine_or_reason = speak(answer, state_root=state_root,
                                            language=language)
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

"""Owner voice assistant path: whisper.cpp STT, piper/espeak TTS, llama chat.

No barriers for the owner: models live in state/ordax/voice/ (owner drops
the files, sha256 recorded on status), piper binary likewise (onnxruntime
is absent from pinned Buildroot 2026.08, so piper cannot be built into the
runtime yet -- espeak, confirmed BR2_PACKAGE_ESPEAK in the pinned source,
is the in-image fallback). whisper-cli is vendored (ordax-whisper-cpp).
Every failure is a named reason, never a boot/surface blocker.
"""
from __future__ import annotations
import hashlib, json, os, re, shutil, subprocess, tempfile
from pathlib import Path

# Sibling import, the host pattern: voice_language is the one BCP-47 ->
# shipped-language normalizer for every voice path, so this module never
# hands whisper a raw "es-ES" (it wants "es") nor speaks Spanish text
# with the hardcoded Brazilian espeak voice.
from voice_conversation import ESPEAK_VOICES, voice_language

MAX_TEXT = 4000
TIMEOUT = 120

_SHA_CACHE = {}

def _sha(path):
    # Status is polled by the UI; hashing a multi-GB ggml model on every
    # poll stalls the host. Cache on (path, size, mtime_ns): a replaced
    # model changes at least one of them and is re-hashed.
    try:
        info = os.stat(path)
        key = (str(path), info.st_size, info.st_mtime_ns)
    except OSError:
        return None
    if key not in _SHA_CACHE:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _SHA_CACHE.clear()
        _SHA_CACHE[key] = h.hexdigest()
    return _SHA_CACHE[key]

def _executable(path):
    return str(path) if path and os.path.isfile(path) and os.access(path, os.X_OK) else None

def voice_dir(state_root):
    return Path(state_root) / "ordax" / "voice"

def _first(directory, patterns):
    if not directory.is_dir():
        return None
    for pat in patterns:
        hits = sorted(p for p in directory.glob(pat) if p.is_file())
        if hits:
            return hits[0]
    return None

def _primary_language(raw):
    """Primary subtag of a BCP-47-ish tag ("pt-BR"/"pt_BR"/"es") or None."""
    if not isinstance(raw, str):
        return None
    primary = raw.strip().replace("_", "-").split("-", 1)[0].lower()
    return primary if primary.isalpha() and 2 <= len(primary) <= 3 else None

def piper_voice_language(path):
    """Language a piper voice speaks. Piper models are single-language, so
    this is a fact of the file, not a preference: the sibling .onnx.json
    config ("language": {"code": "pt_BR"}) is authoritative, the standard
    "<lang>_<REGION>-<name>-<quality>.onnx" filename is the fallback."""
    config = Path(str(path) + ".json")
    if config.is_file():
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
            code = _primary_language((data.get("language") or {}).get("code"))
            if code:
                return code
        except (OSError, ValueError):
            pass
    return _primary_language(Path(path).name.split("-", 1)[0])

def select_piper_voice(directory, language=None):
    """Pick the piper voice for `language` among the dropped *.onnx files.

    Without a language, the historical first-sorted voice wins. With one,
    only a voice that actually speaks it is returned: picking any other
    voice makes piper read the owner's text with the wrong phonemes, so a
    language with no matching voice yields None and the caller falls back
    to espeak (which takes a voice per language) instead."""
    if not directory.is_dir():
        return None
    voices = sorted(p for p in directory.glob("*.onnx") if p.is_file())
    if not voices:
        return None
    wanted = _primary_language(language)
    if wanted is None:
        return voices[0]
    for voice in voices:
        if piper_voice_language(voice) == wanted:
            return voice
    return None

def status(state_root, language=None):
    d = voice_dir(state_root)
    whisper_bin = shutil.which("whisper-cli") or _executable(d / "whisper-cli")
    whisper_model = _first(d, ("ggml-*.bin", "whisper*.bin"))
    piper_bin = shutil.which("piper") or _executable(d / "piper")
    piper_voice = select_piper_voice(d, language)
    piper_voices = ([{"path": str(v), "language": piper_voice_language(v)}
                     for v in sorted(p for p in d.glob("*.onnx") if p.is_file())]
                    if d.is_dir() else [])
    # Piper refuses a voice without its <voice>.onnx.json config; a lone
    # .onnx must not report ready and then fail at speak time.
    piper_ready = bool(piper_bin and piper_voice
                       and Path(str(piper_voice) + ".json").is_file())
    espeak = shutil.which("espeak") or shutil.which("espeak-ng")
    return {
        "schema": "ordax.owner-voice/1",
        "voice_dir": str(d),
        "stt": {"engine": "whisper.cpp", "binary": whisper_bin,
                "model": str(whisper_model) if whisper_model else None,
                "model_sha256": _sha(whisper_model) if whisper_model else None,
                "ready": bool(whisper_bin and whisper_model),
                "reason": None if whisper_bin and whisper_model else
                    ("whisper-binary-missing" if not whisper_bin else "whisper-model-missing-drop-ggml-model-in-voice-dir")},
        "tts": {"engine": "piper" if piper_ready else ("espeak" if espeak else None),
                "piper_binary": piper_bin,
                "piper_voice": str(piper_voice) if piper_voice else None,
                "piper_voices": piper_voices,
                "espeak_fallback": bool(espeak),
                "ready": bool(piper_ready or espeak),
                "reason": None if piper_ready or espeak else
                    ("piper-voice-config-missing" if piper_bin and piper_voice else
                     "piper-voice-language-mismatch" if piper_bin and piper_voices
                     and _primary_language(language) is not None else "tts-missing")},
        "llm": {"engine": "llama.cpp", "path": "local-ai EROFS llama-server loopback 17865 via /__ordax/native/local-ai",
                "buildroot_symbol_confirmed": "BR2_PACKAGE_LLAMA_CPP"},
    }

# whisper.cpp non-speech annotations, bracketed/parenthesized/starred:
# "[BLANK_AUDIO]", "[ Silence ]", "(silence)", "[Music]", "*inaudible*".
_NON_SPEECH_ANNOTATION = re.compile(
    r"[\[\(\\*]\s*(?:blank[ _-]?audio|silence|silent|silêncio|music|música|"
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


def transcribe(state_root, wav_path, language="pt"):
    # The host passes the owner's persisted locale ("es-ES"); whisper
    # takes the bare shipped code ("es"). Unknown/absent -> Portuguese.
    language = voice_language(language) or "pt"
    st = status(state_root)["stt"]
    if not st["ready"]:
        return {"ok": False, "reason": st["reason"], "text": None}
    wav = Path(wav_path)
    if not wav.is_file():
        return {"ok": False, "reason": "audio-missing", "text": None}
    try:
        r = subprocess.run([st["binary"], "-m", st["model"], "-f", str(wav),
                            "-l", language, "--no-timestamps", "-nt"],
                           capture_output=True, text=True, errors="replace", timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "reason": f"whisper-failed:{type(exc).__name__}", "text": None}
    if r.returncode != 0:
        return {"ok": False, "reason": "whisper-exit-nonzero", "text": None, "stderr": r.stderr[-500:]}
    # whisper prints an annotation ("[BLANK_AUDIO]", "[ Silence ]") for
    # silence/noise: that is not a transcript and never a spoken command.
    text = clean_transcript(r.stdout)
    if not text:
        return {"ok": False, "reason": "whisper-no-speech", "text": None}
    return {"ok": True, "reason": None, "text": text}

def _tts_attempts(st, language=None):
    """Ordered TTS attempts: the status engine first, the fallback second.

    status() advertises espeak as the fallback (``espeak_fallback``), so
    speak() must actually try it: a piper binary/model that exists but
    fails at run time must not silence the owner while a healthy espeak
    is installed. Each attempt is (engine, argv template, text via
    stdin); ``{wav}`` in the template is replaced by the output path.
    Both engines read the text on stdin (espeak via ``--stdin``), never
    as an argv item.
    """
    piper = None
    if st.get("piper_binary") and st.get("piper_voice"):
        piper = ("piper", [st["piper_binary"], "--model", st["piper_voice"],
                           "--output_file", "{wav}"], True)
    espeak_bin = shutil.which("espeak") or shutil.which("espeak-ng")
    espeak_voice = ESPEAK_VOICES[voice_language(language) or "pt"]
    espeak = ("espeak", [espeak_bin, "-v", espeak_voice, "-w", "{wav}", "--stdin"],
              True) if espeak_bin else None
    ordered = (espeak, piper) if st.get("engine") == "espeak" else (piper, espeak)
    return [attempt for attempt in ordered if attempt]

def speak(state_root, text, play=True, language=None):
    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "reason": "text-empty"}
    text = text[:MAX_TEXT]
    st = status(state_root, language=language)["tts"]
    if not st["ready"]:
        return {"ok": False, "reason": st["reason"]}
    d = voice_dir(state_root); d.mkdir(parents=True, exist_ok=True)
    # Unique output per call: a shared last-speech.wav let a failed TTS
    # "succeed" on the previous utterance's file and raced concurrent
    # speaks (routine + conversation) into each other's audio.
    fd, wav_name = tempfile.mkstemp(dir=str(d), prefix=".speech-", suffix=".wav")
    os.close(fd); wav = Path(wav_name)
    attempts = _tts_attempts(st, language)
    if not attempts:
        wav.unlink(missing_ok=True)
        return {"ok": False, "reason": st["reason"] or "tts-missing"}
    engine = None
    last_error = None
    for engine, argv_template, via_stdin in attempts:
        # A failed or empty attempt must never be masked by audio a
        # previous attempt left in this call's file.
        wav.unlink(missing_ok=True)
        argv = [str(wav) if part == "{wav}" else part for part in argv_template]
        try:
            r = subprocess.run(argv,
                               input=text if via_stdin else None,
                               capture_output=True, text=True,
                               errors="replace", timeout=TIMEOUT)
        except (OSError, subprocess.TimeoutExpired) as exc:
            last_error = {"ok": False, "reason": f"tts-failed:{type(exc).__name__}"}
            continue
        if r.returncode == 0 and wav.is_file() and wav.stat().st_size > 0:
            break
        last_error = {"ok": False, "reason": "tts-exit-nonzero",
                      "stderr": (r.stderr or "")[-500:]}
    else:
        wav.unlink(missing_ok=True)
        return last_error
    played = False
    if play:
        # The player chain is a fallback, not a first match: a player that
        # is installed but fails (pw-play with no live PipeWire session,
        # a broken binary, a player killed by the timeout) must not
        # silence the utterance while the next player could still play
        # it. Only a successful player ends the chain, and a playback
        # failure never turns a spoken answer into an error.
        for player in (["pw-play", str(wav)], ["aplay", str(wav)]):
            if not shutil.which(player[0]):
                continue
            try:
                played = subprocess.run(player, capture_output=True,
                                        timeout=TIMEOUT).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                played = False
            if played:
                break
    # Keep last-speech.wav as the stable "hear it again" artifact.
    last = d / "last-speech.wav"
    os.replace(wav, last)
    return {"ok": True, "reason": None, "engine": engine, "wav": str(last), "played": played}

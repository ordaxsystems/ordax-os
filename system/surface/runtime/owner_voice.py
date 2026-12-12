"""Owner voice assistant path: whisper.cpp STT, piper/espeak TTS, llama chat.

No barriers for the owner: models live in state/ordax/voice/ (owner drops
the files, sha256 recorded on status), piper binary likewise (onnxruntime
is absent from pinned Buildroot 2026.08, so piper cannot be built into the
runtime yet -- espeak, confirmed BR2_PACKAGE_ESPEAK in the pinned source,
is the in-image fallback). whisper-cli is vendored (ordax-whisper-cpp).
Every failure is a named reason, never a boot/surface blocker.
"""
from __future__ import annotations
import hashlib, os, shutil, subprocess, tempfile
from pathlib import Path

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
        hits = sorted(directory.glob(pat))
        if hits:
            return hits[0]
    return None

def status(state_root):
    d = voice_dir(state_root)
    whisper_bin = shutil.which("whisper-cli") or _executable(d / "whisper-cli")
    whisper_model = _first(d, ("ggml-*.bin", "whisper*.bin"))
    piper_bin = shutil.which("piper") or _executable(d / "piper")
    piper_voice = _first(d, ("*.onnx",))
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
                "espeak_fallback": bool(espeak),
                "ready": bool(piper_ready or espeak),
                "reason": None if piper_ready or espeak else
                    ("piper-voice-config-missing" if piper_bin and piper_voice else "tts-missing")},
        "llm": {"engine": "llama.cpp", "path": "local-ai EROFS llama-server loopback 17865 via /__ordax/native/local-ai",
                "buildroot_symbol_confirmed": "BR2_PACKAGE_LLAMA_CPP"},
    }

def transcribe(state_root, wav_path, language="pt"):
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
    return {"ok": True, "reason": None, "text": r.stdout.strip()}

def speak(state_root, text, play=True):
    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "reason": "text-empty"}
    text = text[:MAX_TEXT]
    st = status(state_root)["tts"]
    if not st["ready"]:
        return {"ok": False, "reason": st["reason"]}
    d = voice_dir(state_root); d.mkdir(parents=True, exist_ok=True)
    # Unique output per call: a shared last-speech.wav let a failed TTS
    # "succeed" on the previous utterance's file and raced concurrent
    # speaks (routine + conversation) into each other's audio.
    fd, wav_name = tempfile.mkstemp(dir=str(d), prefix=".speech-", suffix=".wav")
    os.close(fd); wav = Path(wav_name)
    try:
        if st["engine"] == "piper":
            r = subprocess.run([st["piper_binary"], "--model", st["piper_voice"],
                                "--output_file", str(wav)],
                               input=text, capture_output=True, text=True,
                               errors="replace", timeout=TIMEOUT)
        else:
            r = subprocess.run([shutil.which("espeak") or shutil.which("espeak-ng"),
                                "-v", "pt-br", "-w", str(wav), "--stdin"],
                               input=text, capture_output=True, text=True,
                               errors="replace", timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        wav.unlink(missing_ok=True)
        return {"ok": False, "reason": f"tts-failed:{type(exc).__name__}"}
    if r.returncode != 0 or not wav.is_file() or wav.stat().st_size == 0:
        wav.unlink(missing_ok=True)
        return {"ok": False, "reason": "tts-exit-nonzero", "stderr": (r.stderr or "")[-500:]}
    played = False
    if play:
        for player in (["pw-play", str(wav)], ["aplay", str(wav)]):
            if shutil.which(player[0]):
                try:
                    played = subprocess.run(player, capture_output=True,
                                            timeout=TIMEOUT).returncode == 0
                except (OSError, subprocess.TimeoutExpired):
                    played = False
                break
    # Keep last-speech.wav as the stable "hear it again" artifact.
    last = d / "last-speech.wav"
    os.replace(wav, last)
    return {"ok": True, "reason": None, "engine": st["engine"], "wav": str(last), "played": played}

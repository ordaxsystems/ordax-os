"""Owner voice assistant path: whisper.cpp STT, piper/espeak TTS, llama chat.

No barriers for the owner: models live in state/ordax/voice/ (owner drops
the files, sha256 recorded on status), piper binary likewise (onnxruntime
is absent from pinned Buildroot 2026.08, so piper cannot be built into the
runtime yet -- espeak, confirmed BR2_PACKAGE_ESPEAK in the pinned source,
is the in-image fallback). whisper-cli is vendored (ordax-whisper-cpp).
Every failure is a named reason, never a boot/surface blocker.
"""
from __future__ import annotations
import hashlib, os, shutil, subprocess
from pathlib import Path

MAX_TEXT = 4000
TIMEOUT = 120

def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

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
    whisper_bin = shutil.which("whisper-cli") or (str(d / "whisper-cli") if (d / "whisper-cli").is_file() else None)
    whisper_model = _first(d, ("ggml-*.bin", "whisper*.bin"))
    piper_bin = shutil.which("piper") or (str(d / "piper") if (d / "piper").is_file() else None)
    piper_voice = _first(d, ("*.onnx",))
    espeak = shutil.which("espeak")
    return {
        "schema": "ordax.owner-voice/1",
        "voice_dir": str(d),
        "stt": {"engine": "whisper.cpp", "binary": whisper_bin,
                "model": str(whisper_model) if whisper_model else None,
                "model_sha256": _sha(whisper_model) if whisper_model else None,
                "ready": bool(whisper_bin and whisper_model),
                "reason": None if whisper_bin and whisper_model else
                    ("whisper-binary-missing" if not whisper_bin else "whisper-model-missing-drop-ggml-model-in-voice-dir")},
        "tts": {"engine": "piper" if piper_bin and piper_voice else ("espeak" if espeak else None),
                "piper_binary": piper_bin,
                "piper_voice": str(piper_voice) if piper_voice else None,
                "espeak_fallback": bool(espeak),
                "ready": bool((piper_bin and piper_voice) or espeak),
                "reason": None if (piper_bin and piper_voice) or espeak else "tts-missing"},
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
                           capture_output=True, text=True, timeout=TIMEOUT)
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
    wav = d / "last-speech.wav"
    try:
        if st["engine"] == "piper":
            r = subprocess.run([st["piper_binary"], "--model", st["piper_voice"],
                                "--output_file", str(wav)],
                               input=text, capture_output=True, text=True, timeout=TIMEOUT)
        else:
            r = subprocess.run([shutil.which("espeak"), "-v", "pt-br", "-w", str(wav), text],
                               capture_output=True, text=True, timeout=TIMEOUT)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "reason": f"tts-failed:{type(exc).__name__}"}
    if r.returncode != 0 or not wav.is_file():
        return {"ok": False, "reason": "tts-exit-nonzero", "stderr": r.stderr[-500:]}
    played = False
    if play:
        for player in (["pw-play", str(wav)], ["aplay", str(wav)]):
            if shutil.which(player[0]):
                played = subprocess.run(player, capture_output=True, timeout=TIMEOUT).returncode == 0
                break
    return {"ok": True, "reason": None, "engine": st["engine"], "wav": str(wav), "played": played}

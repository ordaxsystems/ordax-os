#!/usr/bin/env python3
"""One spoken request for "Peça ao OrdaX", on the Owner USB only.

The microphone opens when the owner presses the button and closes at the
second press, after two quiet seconds, at 30 seconds, or when the screen
locks. The sound stays in this process's memory, never in a file, and is
dropped as soon as it was turned into text or cancelled.
"""
from __future__ import annotations

from array import array
import io
import os
import secrets
import select
import subprocess
import threading
import time
import urllib.request
import wave

import owner_ai
import owner_brain
from owner_brain import BrainError

PATH = "/__ordax/native/dev-ask-voice"
ACTIONS = ("allow", "start", "wait", "finish", "transcribe", "cancel")
RATE = 16_000
CHUNK = RATE // 10 * 2  # 100 ms of 16-bit mono
MAX_CHUNKS = 300
QUIET_CHUNKS = 20
NOBODY_CHUNKS = 80
SETTLE_CHUNKS = 2  # the click of the microphone opening
STALLED_SECONDS = 4
KEEP_SECONDS = 20
AUDIO_DIR = "/run/ordax-surface/audio"
# The chat address the owner chose, and how that provider hears Portuguese.
SPEECH = {
    "https://api.groq.com/openai/v1/chat/completions":
        ("https://api.groq.com/openai/v1/audio/transcriptions", {"model": "whisper-large-v3", "language": "pt"}),
    "https://api.openai.com/v1/chat/completions":
        ("https://api.openai.com/v1/audio/transcriptions", {"model": "gpt-transcribe", "languages[]": "pt"}),
}


def level(chunk: bytes) -> float:
    """Mean distance from the chunk's own centre: a cheap loudness."""
    samples = array("h")
    samples.frombytes(chunk)
    centre = sum(samples) / len(samples)
    return sum(abs(sample - centre) for sample in samples) / len(samples)


class Ear:
    """Decides, one chunk at a time, whether someone spoke and stopped."""

    def __init__(self) -> None:
        self.chunks = 0
        self.floor = None
        self.loudest = 0.0
        self.spoken = 0
        self.last = 0

    def hear(self, chunk: bytes) -> str | None:
        self.chunks += 1
        if self.chunks <= SETTLE_CHUNKS:
            return None
        loud = level(chunk)
        self.loudest = max(self.loudest, loud)
        self.floor = loud if self.floor is None else min(self.floor, loud)
        if loud > max(60, self.floor * 3):
            self.spoken += 1
            self.last = self.chunks
        if self.chunks >= MAX_CHUNKS or (self.spoken >= 3 and self.chunks - self.last >= QUIET_CHUNKS):
            return self.verdict()
        return self.verdict() if self.spoken < 3 and self.chunks >= NOBODY_CHUNKS else None

    def verdict(self, asked: bool = False) -> str:
        """The owner's own press trusts a weaker voice."""
        if self.spoken >= 3 or (asked and self.loudest > 200):
            return "recorded"
        return "muted" if self.loudest < 1 and self.chunks >= 10 else "silent"


class Take:
    def __init__(self, target: str, is_locked, popen) -> None:
        self.command = ["pw-record", "--raw", "--rate", str(RATE), "--channels", "1", "--format", "s16",
                        "--target", target, "-"]
        self.is_locked = is_locked
        self.popen = popen
        self.audio = bytearray()
        self.outcome = None
        self.live, self.over, self.finish, self.dropped = (threading.Event() for _ in range(4))
        self.thread = threading.Thread(target=self.run, name="ordax-ask-voice", daemon=True)

    def run(self) -> None:
        try:
            self.outcome = self.record()
        except (OSError, ValueError):
            self.outcome = "no-microphone"
        if self.outcome == "recorded":
            self.over.set()
            self.dropped.wait(KEEP_SECONDS)
        self.audio.clear()
        self.live.set()
        self.over.set()

    def record(self) -> str:
        environment = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                       "PIPEWIRE_RUNTIME_DIR": os.environ.get("PIPEWIRE_RUNTIME_DIR", AUDIO_DIR)}
        process = self.popen(self.command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, env=environment)
        try:
            ear, used, heard_at = Ear(), 0, time.monotonic()
            while True:
                if self.dropped.is_set() or self.is_locked():
                    return "cancelled"
                if self.finish.is_set():
                    return ear.verdict(asked=True)
                if not select.select([process.stdout], [], [], 0.1)[0]:
                    if time.monotonic() - heard_at > STALLED_SECONDS:
                        return "no-microphone"
                    continue
                data = os.read(process.stdout.fileno(), CHUNK)
                if not data:
                    return "no-microphone"
                heard_at = time.monotonic()
                self.live.set()
                self.audio += data
                while len(self.audio) - used >= CHUNK:
                    verdict = ear.hear(bytes(self.audio[used:used + CHUNK]))
                    used += CHUNK
                    if verdict:
                        return verdict
        finally:
            process.kill()
            process.wait()
            process.stdout.close()


class Recorder:
    """At most one recording exists; a new one drops the one before."""

    def __init__(self, microphone, is_locked, popen=subprocess.Popen) -> None:
        self.microphone = microphone
        self.is_locked = is_locked
        self.popen = popen
        self.lock = threading.Lock()
        self.take: Take | None = None

    def start(self) -> None:
        with self.lock:
            self._drop()
            source = self.microphone()
            if source is None:
                raise BrainError("no-microphone")
            if source["muted"] or source["volumePercent"] == 0:
                raise BrainError("muted")
            take = self.take = Take(source["id"], self.is_locked, self.popen)
            take.thread.start()
        take.live.wait(STALLED_SECONDS + 1)
        if take.outcome not in (None, "recorded"):
            raise BrainError(take.outcome)

    def wait(self) -> None:
        take = self.take
        if take is None:
            raise BrainError("cancelled")
        take.over.wait(MAX_CHUNKS / 10 + STALLED_SECONDS + 1)
        if take.outcome != "recorded":
            raise BrainError(take.outcome or "no-microphone")

    def finish(self) -> None:
        if self.take is not None:
            self.take.finish.set()

    def collect(self) -> bytes:
        """The recording as WAV, once."""
        with self.lock:
            sound = bytes(self.take.audio) if self.take is not None and self.take.outcome == "recorded" else b""
            self._drop()
        if not sound:
            raise BrainError("cancelled")
        packed = io.BytesIO()
        with wave.open(packed, "wb") as writer:
            writer.setnchannels(1)
            writer.setsampwidth(2)
            writer.setframerate(RATE)
            writer.writeframes(sound[:len(sound) // 2 * 2])
        return packed.getvalue()

    def cancel(self) -> None:
        with self.lock:
            self._drop()

    def _drop(self) -> None:
        if self.take is not None:
            self.take.dropped.set()
            self.take.thread.join(3)
            self.take = None


def speech(choice: dict) -> tuple[str, dict] | None:
    """Where the chosen AI listens. The Forge picks model and language itself."""
    if "forge" in choice:
        return (choice["url"].replace("/chat/completions", "/audio/transcriptions"), {}) if choice["voice"] else None
    return SPEECH.get(choice["url"])


def transcribe(config: dict, sound: bytes, opener=None) -> str:
    address, fields = speech(config)
    boundary = secrets.token_hex(16)
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n' for name, value in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="pedido.wav"\r\nContent-Type: audio/wav\r\n\r\n')
    request = urllib.request.Request(
        address, method="POST", data="".join(parts).encode("ascii") + sound + f"\r\n--{boundary}--\r\n".encode("ascii"),
        headers={"Authorization": f"Bearer {config['key']}", "Content-Type": f"multipart/form-data; boundary={boundary}",
                 "User-Agent": "ordax-ask/1"})
    text = owner_brain.exchange(request, lambda answer: owner_brain.text_of(answer["text"]), opener)
    if not text.strip():
        raise BrainError("silent")
    return text.strip()


def serve(recorder: Recorder, assistant: owner_ai.Assistant, state_root: str | os.PathLike, action: str) -> dict | None:
    """One step of a spoken request. None: no AI is connected yet."""
    if action in ("cancel", "finish", "wait"):
        getattr(recorder, action)()
        return {}
    if action == "transcribe":
        def work(choice: dict) -> str:
            if speech(choice) is None or not owner_ai.agreed(state_root, choice):
                raise BrainError("cancelled")  # another AI took over during the recording
            return transcribe(choice, recorder.collect(), assistant.forge.opener)
        try:
            text = assistant.use(state_root, work)
        finally:
            recorder.cancel()
        return None if text is None else {"text": text}
    choice = assistant.choose(state_root)
    if choice is None:
        return None
    if speech(choice) is None:
        raise BrainError("provider")
    if action == "allow":
        owner_ai.agree(state_root, choice)
    elif not owner_ai.agreed(state_root, choice):
        raise BrainError("consent", provider=owner_ai.provider(choice))
    else:
        recorder.start()
    return {}

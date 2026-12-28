import http.client
import importlib.util
import io
import json
import math
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("ordax_ask_voice_host", ROOT / "system/surface/runtime/native_host_server.py")
host = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(host)
import owner_ai  # noqa: E402
import owner_ask_voice as voice  # noqa: E402
import owner_brain  # noqa: E402

GROQ = {"url": "https://api.groq.com/openai/v1/chat/completions", "model": "m", "key": "chave-de-teste"}
MICROPHONE = {"id": "mic", "name": "Microfone", "muted": False, "volumePercent": 80}


def sound(*parts):
    """(seconds, amplitude) pairs as 16-bit mono."""
    samples = []
    for seconds, amplitude in parts:
        samples += [int(amplitude * math.sin(index / 5)) for index in range(int(seconds * voice.RATE))]
    return struct.pack(f"<{len(samples)}h", *samples)


def verdict(raw):
    ear = voice.Ear()
    for start in range(0, len(raw) - voice.CHUNK + 1, voice.CHUNK):
        answer = ear.hear(raw[start:start + voice.CHUNK])
        if answer:
            return answer, ear.chunks / 10
    return None, ear.chunks / 10


class Source:
    """Stands in for pw-record: a real process that writes the sound and stays open."""

    def __init__(self, raw, stay=True):
        self.file = tempfile.NamedTemporaryFile()
        self.file.write(raw)
        self.file.flush()
        self.stay = stay
        self.commands, self.processes = [], []

    def __call__(self, command, **options):
        self.commands.append(command)
        code = "import sys,time;sys.stdout.buffer.write(open(sys.argv[1],'rb').read());sys.stdout.flush();time.sleep(60 if sys.argv[2]=='1' else 0)"
        process = subprocess.Popen([sys.executable, "-c", code, self.file.name, "1" if self.stay else "0"], **options)
        self.processes.append(process)
        return process


class EarTests(unittest.TestCase):
    def test_stops_two_quiet_seconds_after_the_voice(self):
        self.assertEqual(verdict(sound((1, 40), (2, 4000), (5, 40))), ("recorded", 5.0))
        self.assertEqual(verdict(sound((1, 900), (2, 9000), (5, 900)))[0], "recorded")  # a noisy room

    def test_a_pause_inside_the_sentence_does_not_cut_it(self):
        self.assertEqual(verdict(sound((0.5, 40), (1, 4000), (1.5, 40), (1, 4000), (4, 40))), ("recorded", 6.0))

    def test_nobody_muted_and_the_ceiling(self):
        self.assertEqual(verdict(sound((12, 40))), ("silent", 8.0))
        self.assertEqual(verdict(sound((12, 0))), ("muted", 8.0))
        self.assertEqual(verdict(sound(*[(1, 40), (1, 4000)] * 20)), ("recorded", 30.0))


class RecorderTests(unittest.TestCase):
    def recorder(self, raw, microphone=MICROPHONE, locked=lambda: False, stay=True):
        source = Source(raw, stay)
        self.addCleanup(source.file.close)
        recorder = voice.Recorder(lambda: microphone, locked, source)
        self.addCleanup(recorder.cancel)
        return recorder, source

    def reason(self, action):
        with self.assertRaises(owner_brain.BrainError) as caught:
            action()
        return str(caught.exception)

    def test_records_once_and_leaves_nothing(self):
        recorder, source = self.recorder(sound((1, 40), (1, 4000), (3, 40)))
        recorder.start()
        take = recorder.take
        recorder.wait()
        with wave.open(io.BytesIO(recorder.collect())) as packed:
            self.assertEqual((packed.getframerate(), packed.getnchannels(), packed.getsampwidth()), (16000, 1, 2))
            self.assertAlmostEqual(packed.getnframes() / 16000, 4, delta=0.3)
        self.assertEqual(source.commands, [["pw-record", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "--target", "mic", "-"]])
        self.assertIsNotNone(source.processes[0].poll())
        self.assertEqual(len(take.audio), 0)
        self.assertEqual(self.reason(recorder.collect), "cancelled")
        self.assertEqual(self.reason(recorder.wait), "cancelled")

    def test_the_second_press_ends_it(self):
        recorder, _source = self.recorder(sound((1, 40), (1, 4000)))
        recorder.start()
        time.sleep(0.5)
        recorder.finish()
        recorder.wait()
        self.assertGreater(len(recorder.collect()), 32000)

    def test_cancel_lock_and_a_new_recording_close_the_microphone(self):
        recorder, source = self.recorder(sound((1, 4000)))
        recorder.start()
        take = recorder.take
        recorder.cancel()
        self.assertEqual((take.outcome, len(take.audio)), ("cancelled", 0))
        recorder.start()
        recorder.start()
        self.assertEqual([process.poll() is None for process in source.processes], [False, False, True])
        locked = threading.Event()
        recorder, source = self.recorder(sound((1, 4000)), locked=locked.is_set)
        recorder.start()
        locked.set()
        self.assertEqual(self.reason(recorder.wait), "cancelled")
        self.assertIsNotNone(source.processes[0].poll())

    def test_says_what_is_wrong_with_the_microphone(self):
        self.assertEqual(self.reason(self.recorder(b"", None)[0].start), "no-microphone")
        self.assertEqual(self.reason(self.recorder(b"", {**MICROPHONE, "muted": True})[0].start), "muted")
        self.assertEqual(self.reason(self.recorder(b"", {**MICROPHONE, "volumePercent": 0})[0].start), "muted")
        self.assertEqual(self.reason(self.recorder(b"", stay=False)[0].start), "no-microphone")
        recorder, _source = self.recorder(sound((9, 0)))
        recorder.start()
        self.assertEqual(self.reason(recorder.wait), "muted")


class SpeechTests(unittest.TestCase):
    def test_sends_portuguese_audio_to_the_chosen_provider(self):
        for url, model, language in ((GROQ["url"], b"whisper-large-v3", b'name="language"'),
                                     ("https://api.openai.com/v1/chat/completions", b"gpt-transcribe", b'name="languages[]"')):
            sent = []

            def opener(request, timeout):
                sent.append(request)
                return io.BytesIO(json.dumps({"text": " abrir ajustes "}).encode())

            self.assertEqual(voice.transcribe({**GROQ, "url": url}, b"RIFFxx", opener), "abrir ajustes")
            self.assertEqual(sent[0].full_url, url.replace("chat/completions", "audio/transcriptions"))
            self.assertEqual(sent[0].get_header("Authorization"), "Bearer chave-de-teste")
            boundary = sent[0].get_header("Content-type").split("boundary=")[1].encode()
            fields = sent[0].data.split(b"--" + boundary)
            self.assertEqual((len(fields), fields[-1]), (5, b"--\r\n"))
            self.assertTrue(any(model in field for field in fields) and any(language in field and b"pt" in field for field in fields))
            self.assertTrue(fields[3].endswith(b"\r\n\r\nRIFFxx\r\n"))
        sent = []
        forge = {"url": "https://relay.example/v1/chat/completions", "key": "aparelho", "forge": "Groq", "voice": True}
        voice.transcribe(forge, b"RIFFxx", lambda request, timeout: sent.append(request) or io.BytesIO(b'{"text": "oi"}'))
        self.assertEqual(sent[0].full_url, "https://relay.example/v1/audio/transcriptions")
        self.assertEqual(sent[0].data.count(b"Content-Disposition"), 1)  # the relay picks model and language
        self.assertIsNone(voice.speech({**forge, "voice": False}))
        with self.assertRaises(owner_brain.BrainError) as caught:
            voice.transcribe(GROQ, b"x", lambda _r, timeout: io.BytesIO(b'{"text": " "}'))
        self.assertEqual(str(caught.exception), "silent")


class HostTests(unittest.TestCase):
    def test_asks_first_and_only_answers_the_unlocked_owner_profile(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        state = Path(temporary.name)
        source = Source(sound((1, 40), (1, 4000), (3, 40)))
        self.addCleanup(source.file.close)
        server = host.NativeHostServer(
            ("127.0.0.1", 0), partial(host.NativeHostHandler, directory=str(state)), user_root=str(state),
            power_request_path=str(state / "power-request"), network_session_dir=str(state))
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        server.owner_state_roots = (str(state),)
        server.local_session_locked = False
        server.ask_recorder = voice.Recorder(lambda: MICROPHONE, lambda: server.local_session_locked, source)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def post(body, headers=None):
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
            connection.request("POST", voice.PATH, json.dumps(body), {"Content-Type": "application/json", **(headers or {})})
            response = connection.getresponse()
            data = response.read()
            connection.close()
            return response.status, json.loads(data) if data else None

        act = lambda action: post({"action": action})
        self.assertEqual(act("start")[0], 404)  # any other profile
        server.owner_dev_apps = object()
        self.assertEqual(act("start"), (204, None))
        choose = lambda config: owner_brain.write_private(state / owner_brain.CONFIG, config)
        choose({**GROQ, "url": "https://ia.example/v1/chat/completions"})
        self.assertEqual(act("start")[1]["reason"], "provider")
        choose(GROQ)
        self.assertEqual(act("start"), (502, {"reason": "consent", "retryAfter": None, "provider": GROQ["url"]}))
        self.assertEqual(source.processes, [])
        self.assertEqual(act("allow"), (200, {}))
        for broken in ({}, {"action": "record"}, {"action": "start", "file": "/etc/passwd"}, {"action": ["start"]}):
            self.assertEqual(post(broken)[0], 400)
        self.assertEqual(post({"action": "start"}, {"Origin": "https://pagina.example"})[0], 403)
        self.assertEqual((act("start"), act("wait")), ((200, {}), (200, {})))
        original, voice.transcribe = voice.transcribe, lambda config, recording, _opener=None: f"{recording[:4].decode()} {config['model']}"
        self.addCleanup(setattr, voice, "transcribe", original)
        self.assertEqual(act("transcribe"), (200, {"text": "RIFF m"}))
        choose({**GROQ, "url": "https://api.openai.com/v1/chat/completions"})
        self.assertEqual(act("start")[1]["reason"], "consent")  # another AI asks again
        server.local_session_locked = True
        self.assertEqual(act("start")[0], 423)
        self.assertEqual(sorted(path.name for path in state.rglob("*") if path.is_file()), ["ask-brain.json", "ask-voice.json"])


if __name__ == "__main__":
    unittest.main()

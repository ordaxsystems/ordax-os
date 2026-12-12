import os, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_voice, owner_routines

class VoiceRoutines(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_status_honest_missing_model(self):
        st = owner_voice.status(self.root)
        self.assertEqual(st["llm"]["buildroot_symbol_confirmed"], "BR2_PACKAGE_LLAMA_CPP")
        if not st["stt"]["ready"]:
            self.assertIn("missing", st["stt"]["reason"])
        self.assertFalse(owner_voice.transcribe(self.root, self.root/"x.wav")["ok"])
        self.assertEqual(owner_voice.speak(self.root, "")["reason"], "text-empty")
    def test_model_discovery_sha(self):
        d = owner_voice.voice_dir(self.root); d.mkdir(parents=True)
        (d/"ggml-tiny.bin").write_bytes(b"model")
        st = owner_voice.status(self.root)
        self.assertTrue(st["stt"]["model"].endswith("ggml-tiny.bin"))
        self.assertEqual(len(st["stt"]["model_sha256"]), 64)
    def test_transcribe_silence_marker_is_no_speech(self):
        d = owner_voice.voice_dir(self.root); d.mkdir(parents=True)
        (d/"ggml-tiny.bin").write_bytes(b"model")
        fake = d/"whisper-cli"
        fake.write_text("#!/bin/sh\necho '[BLANK_AUDIO]'\n"); fake.chmod(0o755)
        wav = self.root/"a.wav"; wav.write_bytes(b"RIFF")
        out = owner_voice.transcribe(self.root, wav)
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "whisper-no-speech")
        self.assertIsNone(out["text"])
    def test_routine_lifecycle_once_per_day(self):
        r = {"id":"bom-dia","time":"07:00","days":[0,1,2,3,4],
             "action":{"type":"speak","text":"bom dia"}}
        self.assertTrue(owner_routines.upsert(self.root, r)["ok"])
        self.assertFalse(owner_routines.upsert(self.root, {"id":"x","action":{"type":"nope"}})["ok"])
        monday = datetime(2026,12,14,7,0)  # Monday
        out = owner_routines.run_due(self.root, now=monday,
            speak_fn=lambda root, text: {"ok": True, "text": text})
        self.assertEqual(len(out["ran"]), 1)
        again = owner_routines.run_due(self.root, now=monday,
            speak_fn=lambda root, text: {"ok": True})
        self.assertEqual(again["ran"], [])
        self.assertEqual(owner_routines.delete(self.root, "bom-dia")["deleted"], 1)
    def test_upsert_preserves_execution_state(self):
        r = {"id":"bom-dia","time":"07:00","days":[0,1,2,3,4],
             "action":{"type":"speak","text":"bom dia"}}
        self.assertTrue(owner_routines.upsert(self.root, r)["ok"])
        monday = datetime(2026,12,14,7,0)  # Monday
        speak = lambda root, text: {"ok": True, "text": text}
        owner_routines.run_due(self.root, now=monday, speak_fn=speak)
        stored = owner_routines.load(self.root)["routines"][0]
        self.assertEqual(stored["last_run_date"], "2026-12-14")
        self.assertTrue(stored["last_result"]["ok"])
        # Pause+resume from a snapshot rendered before the run echoes
        # yesterday's execution state: it must not regress the stored
        # pair, and the routine must not run a second time today.
        stale = dict(r, last_run_date="2026-12-13",
                     last_result={"ok": False, "reason": "speak-unavailable"})
        owner_routines.upsert(self.root, dict(stale, enabled=False))
        owner_routines.upsert(self.root, dict(stale, enabled=True))
        stored = owner_routines.load(self.root)["routines"][0]
        self.assertEqual(stored["last_run_date"], "2026-12-14")
        self.assertTrue(stored["last_result"]["ok"])
        again = owner_routines.run_due(self.root, now=monday, speak_fn=speak)
        self.assertEqual(again["ran"], [])
        # An edit that omits the execution fields preserves them too.
        owner_routines.upsert(self.root, dict(r, name="editada"))
        stored = owner_routines.load(self.root)["routines"][0]
        self.assertEqual(stored["name"], "editada")
        self.assertEqual(stored["last_run_date"], "2026-12-14")
        self.assertTrue(stored["last_result"]["ok"])
        # A strictly newer execution state is accepted as-is.
        owner_routines.upsert(self.root, dict(r, last_run_date="2026-12-15",
            last_result={"ok": True, "text": "novo"}))
        stored = owner_routines.load(self.root)["routines"][0]
        self.assertEqual(stored["last_run_date"], "2026-12-15")
        self.assertEqual(stored["last_result"]["text"], "novo")
    def test_command_routine(self):
        owner_routines.upsert(self.root, {"id":"c","time":"08:00",
            "action":{"type":"command","command":"echo oi"}})
        out = owner_routines.run_due(self.root, now=datetime(2026,12,14,8,0))
        self.assertTrue(out["ran"][0]["result"]["ok"])
        self.assertIn("oi", out["ran"][0]["result"]["stdout"])

_WRITE_WAV = ('out=""; prev=""; for a in "$@"; do if [ "$prev" = "%s" ]; '
              'then out="$a"; fi; prev="$a"; done; %s; exit 0\n')

class SpeakFallback(unittest.TestCase):
    """speak() must try the advertised espeak fallback when piper fails,
    and a 0-byte wav must never count as spoken."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"; self.bin.mkdir()
        d = owner_voice.voice_dir(self.root); d.mkdir(parents=True)
        (d / "voz.onnx").write_bytes(b"fake-voice")
    def tearDown(self): self.tmp.cleanup()
    def _fake(self, name, body):
        p = self.bin / name; p.write_text("#!/bin/sh\n" + body); p.chmod(0o755)
    def _speak(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            return owner_voice.speak(self.root, "ola dono", play=False)
    def test_piper_failure_falls_back_to_espeak(self):
        self._fake("piper", "exit 3\n")
        self._fake("espeak", _WRITE_WAV % ("-w", "printf 'RIFFfake' > \"$out\""))
        out = self._speak()
        self.assertTrue(out["ok"]); self.assertEqual(out["engine"], "espeak")
        self.assertGreater(Path(out["wav"]).stat().st_size, 0)
    def test_piper_empty_wav_falls_back_to_espeak(self):
        self._fake("piper", _WRITE_WAV % ("--output_file", ": > \"$out\""))
        self._fake("espeak", _WRITE_WAV % ("-w", "printf 'RIFFfake' > \"$out\""))
        out = self._speak()
        self.assertTrue(out["ok"]); self.assertEqual(out["engine"], "espeak")
    def test_both_engines_fail_named(self):
        self._fake("piper", "exit 3\n")
        self._fake("espeak", "exit 3\n")
        out = self._speak()
        self.assertFalse(out["ok"]); self.assertEqual(out["reason"], "tts-exit-nonzero")
    def test_piper_success_stays_piper(self):
        self._fake("piper", _WRITE_WAV % ("--output_file", "printf 'RIFFfake' > \"$out\""))
        self._fake("espeak", "exit 3\n")
        out = self._speak()
        self.assertTrue(out["ok"]); self.assertEqual(out["engine"], "piper")

    def test_catch_up_window_and_validation(self):
        r = {"id":"tarde","time":"07:00","days":None,
             "action":{"type":"speak","text":"bom dia"}}
        self.assertTrue(owner_routines.upsert(self.root, r)["ok"])
        # 90 minutes late (suspend / stretched poll) still runs, once.
        out = owner_routines.run_due(self.root, now=datetime(2026,12,14,8,30),
            speak_fn=lambda root, text: {"ok": True})
        self.assertEqual(len(out["ran"]), 1)
        # Beyond the window it does not fire stale.
        r2 = {"id":"velha","time":"07:00","action":{"type":"speak","text":"x"}}
        owner_routines.upsert(self.root, r2)
        out = owner_routines.run_due(self.root, now=datetime(2026,12,15,12,0),
            speak_fn=lambda root, text: {"ok": True})
        self.assertEqual(out["ran"], [])
        for bad, reason in [
            ({"id":"a","time":"25:99","action":{"type":"speak","text":"x"}}, "routine-time-invalid"),
            ({"id":"a","time":"07:00","days":[7],"action":{"type":"speak","text":"x"}}, "routine-days-invalid"),
            ({"id":"a","time":"07:00","action":{"type":"speak","text":" "}}, "routine-text-required"),
            ({"id":"a","time":"07:00","action":{"type":"command","command":""}}, "routine-command-required"),
        ]:
            self.assertEqual(owner_routines.upsert(self.root, bad)["reason"], reason)
    def test_corrupt_file_never_overwritten(self):
        f = self.root/"ordax"/"routines.json"; f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("{corrupt", encoding="utf-8")
        out = owner_routines.upsert(self.root,
            {"id":"a","time":"07:00","action":{"type":"speak","text":"x"}})
        self.assertEqual(out["reason"], "routines-file-invalid")
        self.assertEqual(f.read_text(encoding="utf-8"), "{corrupt")
    def test_piper_voice_without_config_not_ready(self):
        d = owner_voice.voice_dir(self.root); d.mkdir(parents=True, exist_ok=True)
        (d/"piper").write_bytes(b"x"); (d/"piper").chmod(0o755)
        (d/"voz.onnx").write_bytes(b"x")
        st = owner_voice.status(self.root)
        if not st["tts"]["espeak_fallback"]:
            self.assertFalse(st["tts"]["ready"])
            self.assertEqual(st["tts"]["reason"], "piper-voice-config-missing")
        (d/"voz.onnx.json").write_text("{}")
        self.assertEqual(owner_voice.status(self.root)["tts"]["engine"], "piper")

class PiperVoiceLanguage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        d = owner_voice.voice_dir(self.root); d.mkdir(parents=True)
        piper = d / "piper"; piper.write_bytes(b"#!/bin/sh\n"); piper.chmod(0o755)
        # en_US ordena antes de pt_BR: a primeira alfabetica NAO e a do dono.
        for name in ("en_US-lessac-medium.onnx", "pt_BR-faber-medium.onnx"):
            (d / name).write_bytes(b"v")
            (d / (name + ".json")).write_text("{}")
        self.seen = []
        class Done: returncode = 0; stdout = ""; stderr = ""
        self._orig_run = owner_voice.subprocess.run
        self._orig_which = owner_voice.shutil.which
        def fake_run(argv, **kw):
            self.seen.append(argv)
            for flag in ("--output_file", "-w"):
                if flag in argv:
                    Path(argv[argv.index(flag) + 1]).write_bytes(b"RIFF")
            return Done()
        owner_voice.subprocess.run = fake_run
        owner_voice.shutil.which = lambda name: None
    def tearDown(self):
        owner_voice.subprocess.run = self._orig_run
        owner_voice.shutil.which = self._orig_which
        self.tmp.cleanup()
    def _model_used(self):
        argv = self.seen[-1]
        return Path(argv[argv.index("--model") + 1]).name
    def test_speak_picks_voice_of_the_language_not_alphabetical(self):
        out = owner_voice.speak(self.root, "bom dia", play=False, language="pt-BR")
        self.assertTrue(out["ok"])
        self.assertEqual(self._model_used(), "pt_BR-faber-medium.onnx")
        out = owner_voice.speak(self.root, "good morning", play=False, language="en")
        self.assertEqual(self._model_used(), "en_US-lessac-medium.onnx")
        # Sem idioma pedido, o comportamento historico (primeira) fica.
        owner_voice.speak(self.root, "bom dia", play=False)
        self.assertEqual(self._model_used(), "en_US-lessac-medium.onnx")
    def test_config_json_language_wins_over_filename(self):
        d = owner_voice.voice_dir(self.root)
        (d / "zz-custom.onnx").write_bytes(b"es")
        (d / "zz-custom.onnx.json").write_text('{"language": {"code": "es_ES"}}')
        self.assertEqual(owner_voice.piper_voice_language(d / "zz-custom.onnx"), "es")
        out = owner_voice.speak(self.root, "buenos dias", play=False, language="es-ES")
        self.assertTrue(out["ok"])
        self.assertEqual(self._model_used(), "zz-custom.onnx")
    def test_language_without_piper_voice_falls_back_to_espeak(self):
        owner_voice.shutil.which = lambda name: "/usr/bin/espeak" if name == "espeak" else None
        out = owner_voice.speak(self.root, "buenos dias", play=False, language="es")
        self.assertTrue(out["ok"])
        self.assertEqual(out["engine"], "espeak")
        st = owner_voice.status(self.root, language="es")
        self.assertEqual(st["tts"]["engine"], "espeak")
        self.assertEqual({v["language"] for v in st["tts"]["piper_voices"]}, {"en", "pt"})
    def test_language_mismatch_named_when_no_fallback(self):
        st = owner_voice.status(self.root, language="fr")
        self.assertFalse(st["tts"]["ready"])
        self.assertEqual(st["tts"]["reason"], "piper-voice-language-mismatch")
        self.assertIsNone(st["tts"]["piper_voice"])

class PlayerFallback(unittest.TestCase):
    """The pw-play -> aplay chain is a fallback, not a first match: an
    installed player that fails or cannot even exec must not silence the
    utterance while the next player could still play it."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.bin = self.root / "bin"; self.bin.mkdir()
        self.log = self.root / "players.log"
        # espeak is the TTS engine here: writes the wav named after -w.
        self._fake("espeak",
            'out=""; prev=""; for a in "$@"; do if [ "$prev" = "-w" ]; '
            'then out="$a"; fi; prev="$a"; done; '
            "printf 'RIFFfake' > \"$out\"; exit 0\n")
    def tearDown(self): self.tmp.cleanup()
    def _fake(self, name, body, interpreter="#!/bin/sh"):
        p = self.bin / name
        p.write_text(interpreter + "\n" + body); p.chmod(0o755)
    def _player(self, name, code):
        self._fake(name, f'echo {name} >> "{self.log}"; exit {code}\n')
    def _speak(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}):
            return owner_voice.speak(self.root, "ola dono", play=True)
    def _tried(self):
        return self.log.read_text().split() if self.log.exists() else []
    def test_failed_pw_play_falls_back_to_aplay(self):
        self._player("pw-play", 1)  # installed, but no PipeWire session
        self._player("aplay", 0)
        out = self._speak()
        self.assertTrue(out["ok"]); self.assertTrue(out["played"])
        self.assertEqual(self._tried(), ["pw-play", "aplay"])
    def test_broken_pw_play_falls_back_to_aplay(self):
        self._fake("pw-play", "exit 0\n", interpreter="#!/definitely/missing/interp")
        self._player("aplay", 0)
        out = self._speak()  # the exec failure must not raise out of speak
        self.assertTrue(out["ok"]); self.assertTrue(out["played"])
        self.assertEqual(self._tried(), ["aplay"])
    def test_all_players_fail_is_played_false_not_error(self):
        self._player("pw-play", 1)
        self._player("aplay", 1)
        out = self._speak()
        self.assertTrue(out["ok"]); self.assertFalse(out["played"])
        self.assertEqual(self._tried(), ["pw-play", "aplay"])
    def test_successful_pw_play_ends_the_chain(self):
        self._player("pw-play", 0)
        self._player("aplay", 0)
        out = self._speak()
        self.assertTrue(out["ok"]); self.assertTrue(out["played"])
        self.assertEqual(self._tried(), ["pw-play"])

class StatusDiscovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()
    def test_status_dropped_binary_must_be_executable(self):
        # A binary copied from FAT/exFAT media loses its exec bit; status
        # must not call it ready (every call would die PermissionError).
        d = owner_voice.voice_dir(self.root); d.mkdir(parents=True)
        (d/"ggml-tiny.bin").write_bytes(b"model")
        (d/"pt_BR-faber-medium.onnx").write_bytes(b"voice")
        (d/"pt_BR-faber-medium.onnx.json").write_text("{}")
        for name in ("whisper-cli", "piper"):
            p = d/name; p.write_bytes(b"#!/bin/sh\n"); os.chmod(p, 0o644)
        st = owner_voice.status(self.root)
        self.assertIsNone(st["stt"]["binary"])
        self.assertFalse(st["stt"]["ready"])
        self.assertEqual(st["stt"]["reason"], "whisper-binary-missing")
        self.assertIsNone(st["tts"]["piper_binary"])
        self.assertNotEqual(st["tts"]["engine"], "piper")
        # With the exec bit set, the same dropped files count as ready.
        for name in ("whisper-cli", "piper"):
            os.chmod(d/name, 0o755)
        st = owner_voice.status(self.root)
        self.assertTrue(st["stt"]["ready"])
        self.assertEqual(st["tts"]["engine"], "piper")
        self.assertTrue(st["tts"]["ready"])
    def test_status_ignores_directory_matching_model_glob(self):
        # A directory named like a model is not a model: status must not
        # crash hashing it nor report it as the whisper model.
        d = owner_voice.voice_dir(self.root); d.mkdir(parents=True)
        (d/"ggml-dir.bin").mkdir()
        st = owner_voice.status(self.root)
        self.assertIsNone(st["stt"]["model"])
        self.assertIsNone(st["stt"]["model_sha256"])
        (d/"ggml-real.bin").write_bytes(b"model")
        st = owner_voice.status(self.root)
        self.assertTrue(st["stt"]["model"].endswith("ggml-real.bin"))

if __name__ == "__main__":
    unittest.main()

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

if __name__ == "__main__":
    unittest.main()

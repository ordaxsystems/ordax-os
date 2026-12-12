import sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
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

if __name__ == "__main__":
    unittest.main()

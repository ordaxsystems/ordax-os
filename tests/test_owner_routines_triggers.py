import sys, tempfile, threading, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines

MONDAY = datetime(2026, 12, 14)  # Monday

class RoutineTriggers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self):
        self.tmp.cleanup()
    def add(self, **kw):
        routine = {"id": "r", "time": "07:00", "action": {"type": "speak", "text": "oi"}}
        routine.update(kw)
        return owner_routines.upsert(self.root, routine)

    def test_catch_up_after_missed_minute_once(self):
        self.assertTrue(self.add()["ok"])
        calls = []
        out = owner_routines.run_due(self.root, now=MONDAY.replace(hour=9, minute=30),
            speak_fn=lambda root, text: calls.append(text) or {"ok": True})
        self.assertEqual(len(out["ran"]), 1)  # 2h30 late still fires
        again = owner_routines.run_due(self.root, now=MONDAY.replace(hour=9, minute=31),
            speak_fn=lambda root, text: calls.append(text) or {"ok": True})
        self.assertEqual(again["ran"], [])
        self.assertEqual(calls, ["oi"])

    def test_outside_catch_up_window_does_not_fire_late_night(self):
        self.assertTrue(self.add()["ok"])
        out = owner_routines.run_due(self.root, now=MONDAY.replace(hour=23, minute=0),
            speak_fn=lambda root, text: {"ok": True})
        self.assertEqual(out["ran"], [])
        early = owner_routines.run_due(self.root, now=MONDAY.replace(hour=6, minute=59),
            speak_fn=lambda root, text: {"ok": True})
        self.assertEqual(early["ran"], [])

    def test_concurrent_polls_run_once(self):
        self.assertTrue(self.add(action={"type": "command", "command": "sleep 0.3; echo x"})["ok"])
        results = []
        threads = [threading.Thread(target=lambda: results.append(
            owner_routines.run_due(self.root, now=MONDAY.replace(hour=7))))
            for _ in range(4)]
        [t.start() for t in threads]; [t.join() for t in threads]
        self.assertEqual(sum(len(r["ran"]) for r in results), 1)

    def test_validation_named(self):
        self.assertEqual(self.add(time="25:99")["reason"], "routine-time-invalid")
        self.assertEqual(self.add(time=None)["reason"], "routine-time-invalid")
        self.assertEqual(self.add(days=[])["reason"], "routine-days-invalid")
        self.assertEqual(self.add(days=[7])["reason"], "routine-days-invalid")
        self.assertEqual(self.add(action={"type": "speak", "text": " "})["reason"],
                         "routine-text-required")
        self.assertEqual(self.add(action={"type": "command", "command": ""})["reason"],
                         "routine-command-required")
        self.assertTrue(self.add(days=[4, 0, 0])["ok"])
        self.assertEqual(owner_routines.load(self.root)["routines"][0]["days"], [0, 4])

    def test_marker_not_spoofable_and_reschedule_rearms(self):
        self.assertTrue(self.add(last_run_date="2026-12-14")["ok"])
        out = owner_routines.run_due(self.root, now=MONDAY.replace(hour=7),
            speak_fn=lambda root, text: {"ok": True})
        self.assertEqual(len(out["ran"]), 1)  # spoofed marker ignored
        self.assertTrue(self.add(time="08:00")["ok"])  # reschedule same day
        out = owner_routines.run_due(self.root, now=MONDAY.replace(hour=8),
            speak_fn=lambda root, text: {"ok": True})
        self.assertEqual(len(out["ran"]), 1)

    def test_backup_action_wired(self):
        self.assertTrue(self.add(action={"type": "backup"})["ok"])
        out = owner_routines.run_due(self.root, now=MONDAY.replace(hour=7),
            backup_fn=lambda root: {"ok": True, "archive": "x"})
        self.assertTrue(out["ran"][0]["result"]["ok"])

    def test_grace_leaves_the_occurrence_unclaimed_for_the_host(self):
        self.assertTrue(self.add(action={"type": "backup"})["ok"])
        calls = []
        def backup(root):
            calls.append(root)
            return {"ok": True}
        early = owner_routines.run_due(self.root, now=MONDAY.replace(hour=7, minute=1),
            backup_fn=backup, min_late_seconds=120)
        self.assertEqual(early["ran"], [])
        self.assertNotIn("last_run_date", owner_routines.load(self.root)["routines"][0])
        late = owner_routines.run_due(self.root, now=MONDAY.replace(hour=7, minute=2),
            backup_fn=backup, min_late_seconds=120)
        self.assertEqual(len(late["ran"]), 1)
        self.assertEqual(len(calls), 1)

    def test_host_trigger_wiring(self):
        host = (Path(__file__).resolve().parents[1]
                / "system/surface/runtime/native_host_server.py").read_text()
        self.assertIn("start_owner_routines_thread(server)", host)
        self.assertIn("backup_fn=_routines_backup", host)

if __name__ == "__main__":
    unittest.main()

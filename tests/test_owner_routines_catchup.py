import sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines

MONDAY = datetime(2026, 12, 14)   # Monday
TUESDAY = datetime(2026, 12, 15)  # Tuesday


class RoutineCatchUpAcrossMidnight(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.calls = []
    def tearDown(self):
        self.tmp.cleanup()
    def speak(self, root, text):
        self.calls.append(text)
        return {"ok": True}
    def add(self, **kw):
        routine = {"id": "r", "time": "23:50", "action": {"type": "speak", "text": "oi"}}
        routine.update(kw)
        return owner_routines.upsert(self.root, routine)

    def test_late_night_routine_fires_after_midnight_within_window(self):
        self.assertTrue(self.add()["ok"])
        out = owner_routines.run_due(self.root, now=TUESDAY.replace(hour=0, minute=20),
                                     speak_fn=self.speak)
        self.assertEqual(len(out["ran"]), 1)  # 30 min late, window is 180
        self.assertEqual(self.calls, ["oi"])
        stored = owner_routines.load(self.root)["routines"][0]
        self.assertEqual(stored["last_run_date"], "2026-12-14")  # occurrence date

    def test_cross_midnight_claim_does_not_suppress_todays_occurrence(self):
        self.assertTrue(self.add()["ok"])
        owner_routines.run_due(self.root, now=TUESDAY.replace(hour=0, minute=20),
                               speak_fn=self.speak)
        again = owner_routines.run_due(self.root, now=TUESDAY.replace(hour=0, minute=25),
                                       speak_fn=self.speak)
        self.assertEqual(again["ran"], [])  # same occurrence never replays
        tonight = owner_routines.run_due(self.root, now=TUESDAY.replace(hour=23, minute=50),
                                         speak_fn=self.speak)
        self.assertEqual(len(tonight["ran"]), 1)  # today's own occurrence still fires
        self.assertEqual(self.calls, ["oi", "oi"])

    def test_weekday_filter_uses_occurrence_day_not_wake_day(self):
        self.assertTrue(self.add(days=[0])["ok"])  # Mondays only
        out = owner_routines.run_due(self.root, now=TUESDAY.replace(hour=0, minute=20),
                                     speak_fn=self.speak)
        self.assertEqual(len(out["ran"]), 1)  # Monday 23:50 fires on Tuesday 00:20
        root2 = Path(self.tmp.name) / "other"
        owner_routines.upsert(root2, {"id": "t", "time": "23:50", "days": [1],
                                      "action": {"type": "speak", "text": "ter"}})
        out = owner_routines.run_due(root2, now=TUESDAY.replace(hour=0, minute=20),
                                     speak_fn=self.speak)
        self.assertEqual(out["ran"], [])  # Tuesday routine is not due Monday night

    def test_window_still_bounded_across_midnight(self):
        self.assertTrue(self.add()["ok"])
        out = owner_routines.run_due(self.root, now=TUESDAY.replace(hour=3, minute=0),
                                     speak_fn=self.speak)
        self.assertEqual(out["ran"], [])  # 190 min late: outside the window
        self.assertEqual(self.calls, [])

    def test_malformed_days_never_due_and_never_crashes(self):
        self.assertTrue(self.add()["ok"])
        data = owner_routines.load(self.root)
        data["routines"][0]["days"] = "segunda"  # hand-edited store
        owner_routines.save(self.root, data)
        out = owner_routines.run_due(self.root, now=TUESDAY.replace(hour=0, minute=20),
                                     speak_fn=self.speak)
        self.assertEqual(out["ran"], [])

    def test_same_day_catch_up_unchanged(self):
        self.assertTrue(self.add(time="07:00")["ok"])
        out = owner_routines.run_due(self.root, now=MONDAY.replace(hour=9, minute=30),
                                     speak_fn=self.speak)
        self.assertEqual(len(out["ran"]), 1)
        stored = owner_routines.load(self.root)["routines"][0]
        self.assertEqual(stored["last_run_date"], "2026-12-14")


if __name__ == "__main__":
    unittest.main()

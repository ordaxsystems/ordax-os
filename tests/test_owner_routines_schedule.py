import sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines

MONDAY = datetime(2026, 12, 14, 8, 0)  # Monday 08:00


def _speak(root, text):
    return {"ok": True, "text": text}


class RoutineScheduleInvalid(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()

    def _store(self, routines):
        owner_routines.save(self.root,
                            {"schema": "ordax.owner-routines/1", "routines": routines})

    def _good(self):
        return {"id": "boa", "enabled": True, "time": "08:00", "days": None,
                "action": {"type": "speak", "text": "bom dia"}}

    def test_string_days_does_not_starve_the_others(self):
        bad = {"id": "ruim", "enabled": True, "time": "08:00", "days": "segunda",
               "action": {"type": "speak", "text": "oi"}}
        self._store([bad, self._good()])
        out = owner_routines.run_due(self.root, now=MONDAY, speak_fn=_speak)
        self.assertEqual([r["id"] for r in out["ran"]], ["boa"])
        self.assertEqual(out["skipped"],
                         [{"id": "ruim", "reason": "routine-schedule-invalid"}])
        # The invalid routine was not marked as run: it stays visibly
        # broken (and re-named) on the next poll instead of going silent.
        stored = {r["id"]: r for r in owner_routines.load(self.root)["routines"]}
        self.assertNotIn("last_run_date", stored["ruim"])
        again = owner_routines.run_due(self.root, now=MONDAY, speak_fn=_speak)
        self.assertEqual(again["ran"], [])
        self.assertEqual(again["skipped"],
                         [{"id": "ruim", "reason": "routine-schedule-invalid"}])

    def test_malformed_schedule_variants_are_named_not_run(self):
        variants = [
            {"id": "dias-int", "days": 1},
            {"id": "dias-fora", "days": [0, 7]},
            {"id": "dias-vazio", "days": []},
            {"id": "dias-bool", "days": [True]},
            {"id": "hora-curta", "time": "8:00"},
            {"id": "hora-texto", "time": "cedo"},
            {"id": "sem-hora", "time": None},
        ]
        routines = []
        for v in variants:
            r = {"id": v["id"], "enabled": True, "time": "08:00", "days": None,
                 "action": {"type": "speak", "text": "oi"}}
            r.update({k: v[k] for k in ("days", "time") if k in v})
            routines.append(r)
        self._store(routines)
        out = owner_routines.run_due(self.root, now=MONDAY, speak_fn=_speak)
        self.assertEqual(out["ran"], [])
        self.assertEqual({s["id"] for s in out["skipped"]},
                         {v["id"] for v in variants})
        self.assertTrue(all(s["reason"] == "routine-schedule-invalid"
                            for s in out["skipped"]))
        # Nothing ran, so nothing is persisted: the file is untouched.
        stored = owner_routines.load(self.root)["routines"]
        self.assertTrue(all("last_run_date" not in r for r in stored))

    def test_disabled_invalid_routine_is_not_reported(self):
        bad = {"id": "off", "enabled": False, "time": "08:00", "days": "segunda",
               "action": {"type": "speak", "text": "oi"}}
        self._store([bad])
        out = owner_routines.run_due(self.root, now=MONDAY, speak_fn=_speak)
        self.assertEqual(out, {"ok": True, "ran": []})

    def test_valid_days_still_gate_the_weekday(self):
        r = self._good(); r["days"] = [0]  # Mondays only
        self._store([r])
        out = owner_routines.run_due(self.root, now=MONDAY, speak_fn=_speak)
        self.assertEqual(len(out["ran"]), 1)
        self.assertNotIn("skipped", out)
        tuesday = datetime(2026, 12, 15, 8, 0)
        out = owner_routines.run_due(self.root, now=tuesday, speak_fn=_speak)
        self.assertEqual(out["ran"], [])


if __name__ == "__main__":
    unittest.main()

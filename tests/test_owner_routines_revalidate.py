import sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines

MONDAY = datetime(2026, 12, 14, 7, 0)  # Monday 07:00


def _add(root, rid, action):
    return owner_routines.upsert(root, {"id": rid, "time": "07:00", "days": None,
                                        "action": action})


class RoutineTriggerRevalidation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        _add(self.root, "a", {"type": "speak", "text": "oi"})
        _add(self.root, "b", {"type": "backup"})

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, speak_side_effect=None, backup_calls=None):
        def speak(root, text):
            if speak_side_effect:
                speak_side_effect()
            return {"ok": True}
        def backup(root):
            if backup_calls is not None:
                backup_calls.append(root)
            return {"ok": True}
        return owner_routines.run_due(self.root, now=MONDAY,
                                      speak_fn=speak, backup_fn=backup)

    def test_deleted_mid_pass_never_fires_and_stays_deleted(self):
        calls = []
        out = self._run(speak_side_effect=lambda: owner_routines.delete(self.root, "b"),
                        backup_calls=calls)
        self.assertEqual([r["id"] for r in out["ran"]], ["a"])
        self.assertEqual(out["skipped"], [{"id": "b", "reason": "routine-removed-before-run"}])
        self.assertEqual(calls, [])  # the deleted routine never executed
        stored = owner_routines.load(self.root)["routines"]
        self.assertEqual([r["id"] for r in stored], ["a"])  # not resurrected by the pass's save

    def test_disabled_mid_pass_never_fires_and_edit_survives(self):
        def disable_b():
            owner_routines.upsert(self.root, {"id": "b", "time": "07:00", "days": None,
                                              "enabled": False, "action": {"type": "backup"}})
        calls = []
        out = self._run(speak_side_effect=disable_b, backup_calls=calls)
        self.assertEqual([r["id"] for r in out["ran"]], ["a"])
        self.assertEqual(out["skipped"], [{"id": "b", "reason": "routine-disabled-before-run"}])
        self.assertEqual(calls, [])
        stored = {r["id"]: r for r in owner_routines.load(self.root)["routines"]}
        self.assertIs(stored["b"]["enabled"], False)  # the owner's edit was not clobbered
        self.assertNotIn("last_run_date", stored["b"])

    def test_rescheduled_mid_pass_does_not_fire_with_stale_snapshot(self):
        def move_b():
            owner_routines.upsert(self.root, {"id": "b", "time": "09:00", "days": None,
                                              "action": {"type": "backup"}})
        calls = []
        out = self._run(speak_side_effect=move_b, backup_calls=calls)
        self.assertEqual(out["skipped"], [{"id": "b", "reason": "routine-changed-before-run"}])
        self.assertEqual(calls, [])
        stored = {r["id"]: r for r in owner_routines.load(self.root)["routines"]}
        self.assertEqual(stored["b"]["time"], "09:00")
        self.assertNotIn("last_run_date", stored["b"])  # its new schedule is evaluated on its own

    def test_already_run_today_by_a_completed_pass_is_skipped(self):
        def mark_b():
            data = owner_routines.load(self.root)
            for r in data["routines"]:
                if r["id"] == "b":
                    r["last_run_date"] = "2026-12-14"
            owner_routines.save(self.root, data)
        calls = []
        out = self._run(speak_side_effect=mark_b, backup_calls=calls)
        self.assertEqual(out["skipped"], [{"id": "b", "reason": "routine-already-run-today"}])
        self.assertEqual(calls, [])

    def test_unchanged_routines_run_and_record_as_before(self):
        calls = []
        out = self._run(backup_calls=calls)
        self.assertEqual([r["id"] for r in out["ran"]], ["a", "b"])
        self.assertEqual(out.get("skipped", []), [])
        self.assertEqual(len(calls), 1)
        stored = {r["id"]: r for r in owner_routines.load(self.root)["routines"]}
        self.assertEqual(stored["b"]["last_run_date"], "2026-12-14")
        self.assertTrue(stored["b"]["last_result"]["ok"])


if __name__ == "__main__":
    unittest.main()

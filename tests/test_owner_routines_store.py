import json, sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines


def _routine(rid, **over):
    base = {"id": rid, "name": rid, "enabled": True, "time": "23:59",
            "days": None, "action": {"type": "backup"}}
    base.update(over)
    return base


class RoutinesStoreSanitize(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.file = self.root / "ordax" / "routines.json"
        self.file.parent.mkdir(parents=True)

    def tearDown(self): self.tmp.cleanup()

    def _write(self, routines):
        self.file.write_text(json.dumps(
            {"schema": "ordax.owner-routines/1", "routines": routines}),
            encoding="utf-8")

    def test_load_drops_malformed_and_duplicate_entries_named(self):
        self._write([_routine("boa"), "lixo", {"name": "sem-id"}, 42,
                     _routine("boa", name="duplicada"), None,
                     _routine("outra")])
        data = owner_routines.load(self.root)
        self.assertEqual([r["id"] for r in data["routines"]], ["boa", "outra"])
        self.assertEqual(data["routines"][0]["name"], "boa")  # first wins
        self.assertEqual(data["reason"], "routines-entries-invalid")
        self.assertEqual(data["droppedEntries"], 5)

    def test_clean_file_has_no_drop_bookkeeping(self):
        self._write([_routine("boa")])
        data = owner_routines.load(self.root)
        self.assertNotIn("reason", data)
        self.assertNotIn("droppedEntries", data)

    def test_upsert_delete_survive_malformed_entries(self):
        self._write([_routine("boa"), "lixo", {"name": "sem-id"}])
        out = owner_routines.upsert(self.root, _routine("nova"))
        self.assertTrue(out["ok"])
        self.assertEqual([r["id"] for r in out["routines"]], ["boa", "nova"])
        out = owner_routines.delete(self.root, "boa")
        self.assertEqual(out["deleted"], 1)
        # The save after a sanitized load persists only usable entries and
        # no transient bookkeeping keys.
        stored = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual([r["id"] for r in stored["routines"]], ["nova"])
        self.assertNotIn("droppedEntries", stored)
        self.assertNotIn("reason", stored)

    def test_run_due_runs_valid_and_skips_garbage(self):
        due = _routine("devida", time="10:30")
        self._write([due, "lixo", {"name": "sem-id"}, _routine("devida")])
        calls = []
        out = owner_routines.run_due(
            self.root, now=datetime(2026, 12, 12, 10, 30),
            backup_fn=lambda root: calls.append(root) or {"ok": True})
        self.assertEqual([r["id"] for r in out["ran"]], ["devida"])
        self.assertEqual(len(calls), 1)  # duplicate id does not run twice


if __name__ == "__main__":
    unittest.main()

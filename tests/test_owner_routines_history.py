import sys, tempfile, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines


class OwnerRoutinesHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()

    def test_history_records_every_run_not_just_the_last(self):
        owner_routines.upsert(self.root, {"id": "falha", "time": "08:00",
            "action": {"type": "command", "command": "echo dia1; exit 1"}})
        owner_routines.run_due(self.root, now=datetime(2026, 12, 14, 8, 0))
        owner_routines.upsert(self.root, {"id": "falha", "time": "08:00",
            "action": {"type": "command", "command": "echo dia2"}})
        owner_routines.run_due(self.root, now=datetime(2026, 12, 15, 8, 0))
        history = owner_routines.history(self.root)
        self.assertEqual(history["schema"], "ordax.owner-routines-history/1")
        self.assertEqual(history["corruptLines"], 0)
        self.assertEqual(len(history["entries"]), 2)
        # The day-1 failure receipt survives the day-2 success that
        # overwrote last_result in the routine record.
        self.assertEqual(history["entries"][0]["result"]["exit"], 1)
        self.assertEqual(history["entries"][0]["date"], "2026-12-14")
        self.assertEqual(history["entries"][1]["result"]["exit"], 0)
        record = owner_routines.load(self.root)["routines"][0]
        self.assertEqual(record["last_result"]["exit"], 0)

    def test_history_survives_routine_delete_and_filters(self):
        owner_routines.upsert(self.root, {"id": "a", "time": "08:00",
            "action": {"type": "command", "command": "true"}})
        owner_routines.upsert(self.root, {"id": "b", "time": "08:00",
            "action": {"type": "command", "command": "true"}})
        owner_routines.run_due(self.root, now=datetime(2026, 12, 14, 8, 0))
        owner_routines.delete(self.root, "a")
        self.assertEqual([e["id"] for e in owner_routines.history(self.root)["entries"]],
                         ["a", "b"])
        only_a = owner_routines.history(self.root, routine_id="a")
        self.assertEqual([e["id"] for e in only_a["entries"]], ["a"])
        recent = owner_routines.history(self.root, limit=1)
        self.assertEqual([e["id"] for e in recent["entries"]], ["b"])
        self.assertEqual(owner_routines.history(self.root, limit=0)["reason"],
                         "history-limit-invalid")
        self.assertEqual(owner_routines.history(self.root, limit="2")["reason"],
                         "history-limit-invalid")

    def test_history_missing_file_and_corrupt_lines(self):
        history = owner_routines.history(self.root)
        self.assertEqual(history["entries"], [])
        self.assertEqual(history["corruptLines"], 0)
        owner_routines.upsert(self.root, {"id": "a", "time": "08:00",
            "action": {"type": "command", "command": "true"}})
        owner_routines.run_due(self.root, now=datetime(2026, 12, 14, 8, 0))
        f = self.root / "ordax" / "routines-history.jsonl"
        with f.open("a", encoding="utf-8") as h:
            h.write("not json\n[1,2]\n")
        history = owner_routines.history(self.root)
        self.assertEqual(history["corruptLines"], 2)
        self.assertEqual(len(history["entries"]), 1)

    def test_history_is_trimmed_to_the_cap(self):
        f = self.root / "ordax" / "routines-history.jsonl"
        f.parent.mkdir(parents=True)
        f.write_text("".join('{"id": "old", "n": %d}\n' % i
                             for i in range(owner_routines.MAX_HISTORY_LINES)),
                     encoding="utf-8")
        owner_routines.upsert(self.root, {"id": "nova", "time": "08:00",
            "action": {"type": "command", "command": "true"}})
        owner_routines.run_due(self.root, now=datetime(2026, 12, 14, 8, 0))
        lines = f.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), owner_routines.MAX_HISTORY_LINES)
        history = owner_routines.history(self.root)
        self.assertEqual(history["entries"][-1]["id"], "nova")


if __name__ == "__main__":
    unittest.main()

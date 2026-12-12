import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines


class RoutineEditSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.file = self.root / "ordax" / "routines.json"

    def tearDown(self): self.tmp.cleanup()

    def _routine(self, rid, time="07:00"):
        return {"id": rid, "time": time, "days": None,
                "action": {"type": "backup"}}

    def test_edit_replaces_in_place_preserving_order(self):
        for rid in ("a", "b", "c"):
            self.assertTrue(owner_routines.upsert(self.root, self._routine(rid))["ok"])
        edited = self._routine("b", time="09:30")
        out = owner_routines.upsert(self.root, edited)
        self.assertTrue(out["ok"])
        self.assertEqual([r["id"] for r in out["routines"]], ["a", "b", "c"])
        self.assertEqual(out["routines"][1]["time"], "09:30")

    def test_upsert_on_corrupt_file_refuses_and_preserves(self):
        self.file.parent.mkdir(parents=True)
        corrupt = b'{"routines": [{"id": "a", "time": "07:0'
        self.file.write_bytes(corrupt)
        out = owner_routines.upsert(self.root, self._routine("new"))
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "routines-file-invalid")
        # Original bytes untouched and a recovery copy preserved.
        self.assertEqual(self.file.read_bytes(), corrupt)
        backup = self.root / "ordax" / "routines.json.corrupt"
        self.assertEqual(backup.read_bytes(), corrupt)

    def test_delete_on_corrupt_file_refuses(self):
        self.file.parent.mkdir(parents=True)
        corrupt = b'not json at all'
        self.file.write_bytes(corrupt)
        out = owner_routines.delete(self.root, "a")
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "routines-file-invalid")
        self.assertEqual(self.file.read_bytes(), corrupt)

    def test_wrong_shape_file_refuses_write(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text('{"routines": {"a": 1}}', encoding="utf-8")
        out = owner_routines.upsert(self.root, self._routine("new"))
        self.assertFalse(out["ok"])
        self.assertEqual(out["reason"], "routines-file-invalid")

    def test_missing_file_still_creates(self):
        out = owner_routines.upsert(self.root, self._routine("first"))
        self.assertTrue(out["ok"])
        self.assertEqual([r["id"] for r in out["routines"]], ["first"])
        # The in-memory invalid marker never leaks into the saved file.
        self.assertNotIn("reason", self.file.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

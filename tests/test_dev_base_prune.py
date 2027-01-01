"""Old development Bases leave the disk; the ones a start can still need do not."""
from pathlib import Path
import subprocess
import tempfile
import unittest

AGENT = (Path(__file__).resolve().parents[1] / "system/services/base-update/agent.sh").read_text(encoding="utf-8")
RUNNING, OTHER_SLOT, READY, OLD, OLDER = (letter * 40 for letter in "abcde")


def function(name: str) -> str:
    start = AGENT.index(f"\n{name}() {{") + 1
    return AGENT[start:AGENT.index("\n}\n", start) + 3]


class PruneTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.state = self.root / "state"
        self.base = self.state / "base-update"
        for place in (self.base / "dev-candidates", self.root / "versions"):
            for name in (RUNNING, OTHER_SLOT, READY, OLD, OLDER, ".new-thing", "seed"):
                (place / name).mkdir(parents=True)
                (place / name / "file").touch()
        (self.base / "rootfs").mkdir()
        (self.base / "rootfs/slot-a").write_text(RUNNING + "\n")
        (self.base / "rootfs/slot-b").write_text(OTHER_SLOT + "\n")
        (self.state / "dev-base-ready-sha").write_text(f"{READY}\n{'f' * 40}\n")
        self.mounts = self.root / "mountinfo"
        self.mounts.write_text(f"34 1 179:2 /versions/{RUNNING} / rw - ext4 /dev/x rw\n")

    def prune(self, times: int = 1) -> None:
        body = "\n".join(("set -eu", "log() { :; }", f"HOST_STATE_ROOT={self.state}", f"DEV_VERSIONS_DIR={self.root}/versions",
                          f"ROOT_MOUNTINFO={self.mounts}", f"DEV_BASE_FETCHING_FILE={self.state}/fetching",
                          function("is_sha"), function("prune_dev_bases"), *["prune_dev_bases"] * times))
        subprocess.run(["sh", "-c", body], check=True, timeout=30)

    def left(self, place: Path) -> set[str]:
        return {entry.name for entry in place.iterdir()} - {".new-thing", "seed"}

    def test_both_slots_and_what_receipts_name_stay(self):
        self.prune(10)
        self.assertEqual(self.left(self.root / "versions"), {RUNNING, OTHER_SLOT, READY})
        self.assertEqual(self.left(self.base / "dev-candidates"), {RUNNING, READY})
        self.assertTrue((self.root / "versions/seed/file").exists())
        self.assertTrue((self.base / "dev-candidates/.new-thing/file").exists())

    def test_one_goes_at_a_time(self):
        self.prune()
        self.assertEqual(len(self.left(self.base / "dev-candidates")) + len(self.left(self.root / "versions")), 9)

    def test_nothing_goes_while_one_arrives_or_when_the_running_one_is_unknown(self):
        (self.state / "fetching").touch()
        self.prune(10)
        (self.state / "fetching").unlink()
        self.mounts.write_text("34 1 179:2 / / rw - ext4 /dev/x rw\n")
        self.prune(10)
        self.assertEqual(len(self.left(self.root / "versions")), 5)


if __name__ == "__main__":
    unittest.main()

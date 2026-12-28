"""The readahead list describes what was read, and a doubtful list does nothing."""
import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = ROOT / "system/services/boot-readahead"
SPEC = importlib.util.spec_from_file_location("boot_readahead_record", DIRECTORY / "record.py")
RECORD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RECORD)
SHA = "a" * 64


class BootReadahead(unittest.TestCase):
    def test_extents_join_small_gaps_only(self):
        block = bytes([1] + [0] * 15)
        empty = bytes(16)
        self.assertEqual(RECORD.extents(block + empty * 2 + block + empty * 3 + block), [(0, 4), (7, 1)])

    @unittest.skipUnless(Path("/bin/busybox").exists(), "needs BusyBox")
    def test_replay_reads_the_listed_pieces_of_the_exact_image(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary)
            runtime = state / "runtime/native-surface"
            (runtime / "offline").mkdir(parents=True)
            image = runtime / "offline/native-surface-runtime.erofs"
            image.write_bytes(os.urandom(4 << 20))
            (state / "stat").write_text("1 0 100 0 0 0 0 0 0 0 0\n")
            trace = state / "trace"
            replay = (DIRECTORY / "replay.sh").read_text().replace("$idle /bin/busybox dd", f"echo >>{trace}")
            (state / "replay.sh").write_text(replay)
            env = {"PATH": os.environ["PATH"], "ORDAX_STATE_DIR": str(state), "ORDAX_SURFACE_RUNTIME_SHA256": SHA,
                   "ORDAX_READAHEAD_DISK_STAT": str(state / "stat")}

            def pieces(content):
                (runtime / "boot-readahead.list").write_text(content)
                trace.unlink(missing_ok=True)
                subprocess.run(["/bin/busybox", "sh", str(state / "replay.sh")], env=env, check=True, timeout=20)
                return [line.split("bs=65536 ")[1] for line in trace.read_text().splitlines()] if trace.exists() else []

            self.assertEqual(pieces(f"ordax.boot-readahead/1 {SHA}\n0 40\n50 3\n"),
                             ["skip=0 count=32", "skip=32 count=8", "skip=50 count=3"])
            self.assertEqual(pieces(f"ordax.boot-readahead/1 {'b' * 64}\n0 40\n"), [])
            self.assertEqual(pieces(f"ordax.boot-readahead/1 {SHA}\n0 40; reboot\n"), [])


if __name__ == "__main__":
    unittest.main()

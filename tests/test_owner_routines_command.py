import os, sys, tempfile, time, unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import owner_routines

MONDAY_8AM = datetime(2026, 12, 14, 8, 0)  # Monday 08:00


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


class OwnerRoutinesCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
    def tearDown(self): self.tmp.cleanup()

    def _run_one(self, command, **kwargs):
        owner_routines.upsert(self.root, {"id": "c", "time": "08:00",
            "action": {"type": "command", "command": command}})
        out = owner_routines.run_due(self.root, now=MONDAY_8AM, **kwargs)
        self.assertEqual(len(out["ran"]), 1)
        return out["ran"][0]["result"]

    def test_command_result_keeps_stderr(self):
        # The diagnosis lives on stderr; dropping it left only an exit code.
        result = self._run_one("echo saida; echo diagnostico-real 1>&2; exit 3")
        self.assertFalse(result["ok"])
        self.assertEqual(result["exit"], 3)
        self.assertIn("saida", result["stdout"])
        self.assertIn("diagnostico-real", result["stderr"])

    def test_command_success_has_empty_stderr(self):
        result = self._run_one("echo oi")
        self.assertTrue(result["ok"])
        self.assertIn("oi", result["stdout"])
        self.assertEqual(result["stderr"], "")

    def test_command_timeout_kills_whole_process_group(self):
        pid_file = self.root / "child.pid"
        result = self._run_one(
            f"sleep 120 & echo $! > {pid_file}; echo parcial; wait",
            command_timeout=2)
        # Named reason with the partial output, not a raw TimeoutExpired.
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "routine-command-timeout")
        self.assertEqual(result["timeoutSeconds"], 2)
        self.assertIn("parcial", result["stdout"])
        # The grandchild must not survive as an orphan.
        pid = int(pid_file.read_text().strip())
        self.assertFalse(_alive(pid), f"grandchild {pid} survived the timeout")

    def test_command_timeout_escalates_to_sigkill(self):
        pid_file = self.root / "stubborn.pid"
        # The grandchild ignores SIGTERM (ignored disposition survives exec).
        result = self._run_one(
            f"(trap '' TERM; exec sleep 120) & echo $! > {pid_file}; wait",
            command_timeout=2)
        self.assertEqual(result["reason"], "routine-command-timeout")
        pid = int(pid_file.read_text().strip())
        self.assertFalse(_alive(pid), f"SIGTERM-ignoring grandchild {pid} survived")


if __name__ == "__main__":
    unittest.main()

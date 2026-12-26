"""ordax-run must never follow the Guardian log into itself."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "bootstrap/dev-base/ordax-run").read_text(encoding="utf-8")


class GuardianTailTests(unittest.TestCase):
    def run_tail(self, to_log):
        marker = "start_guardian_tail() {"
        self.assertEqual(SOURCE.count(marker), 1)
        function = marker + SOURCE.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "guardian.log"
            log.write_text("start\n", encoding="utf-8")
            target = log if to_log else Path(folder) / "console"
            script = (
                "bb() { \"$@\"; }\nTAIL_PID=\n" + function
                + "start_guardian_tail\nsleep 0.3\n"
                "echo line >>\"$GUARDIAN_LOG\"\nsleep 1.5\n"
                '[ -z "$TAIL_PID" ] || kill "$TAIL_PID"\n')
            with target.open("ab") as output:
                subprocess.run(["/bin/sh", "-c", script], stdout=output, check=True,
                               timeout=30, env={"PATH": "/usr/bin:/bin",
                                                "GUARDIAN_LOG": str(log)})
            return target.read_text(encoding="utf-8")

    def test_console_still_follows_the_log(self):
        self.assertIn("line", self.run_tail(to_log=False))

    def test_log_is_not_followed_into_itself(self):
        self.assertEqual(self.run_tail(to_log=True), "start\nline\n")


if __name__ == "__main__":
    unittest.main()

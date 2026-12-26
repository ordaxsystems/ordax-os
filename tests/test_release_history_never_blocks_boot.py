"""Rebuilding the release history once starved the Supervisor heartbeat.

On a slow machine the Guardian killed the Supervisor mid-rebuild, the next one
started from zero, and the Surface was never launched.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

SOURCE = (Path(__file__).resolve().parents[1] / "system/supervisor").read_text(encoding="utf-8")


class ReleaseHistoryTests(unittest.TestCase):
    def refresh(self, directory, shas):
        body = SOURCE.split("\nrefresh_release_history() {\n", 1)[1].split("\n}\n", 1)[0]
        script = '''
bb() { command "$@"; }
supervisor_heartbeat() { echo beat >>"$LOG"; }
delivery_number_for_sha() { echo "walk $1" >>"$LOG"; echo 7; }
release_title_for_sha() { echo title; }
fake_git() { case "$3" in rev-list) echo "$SHAS" ;; show) echo date ;; esac; }
GIT_BIN=fake_git
refresh_release_history() {
''' + body + "\n}\nrefresh_release_history\n"
        log = Path(directory) / "log"
        log.write_text("")
        subprocess.run(["/bin/sh", "-eu", "-c", script], check=True, env={
            **os.environ, "LOG": str(log), "SHAS": " ".join(shas), "WORKTREE": "/x",
            "DISTRIBUTION_PROFILE": "owner-development", "RELEASE_HISTORY_MAX_ENTRIES": "80",
            "RELEASE_HISTORY_FILE": str(Path(directory) / "history.tsv")})
        return log.read_text().splitlines()

    def test_rebuild_is_incremental_and_keeps_the_supervisor_alive(self):
        a, b, c = ("a" * 40, "b" * 40, "c" * 40)
        with tempfile.TemporaryDirectory() as directory:
            stale = Path(directory) / "history.tsv.tmp.123"
            stale.write_text("partial")
            self.assertEqual(self.refresh(directory, [b, a]),
                             ["beat", f"walk {b}", "beat", f"walk {a}"])
            self.assertFalse(stale.exists())
            self.assertEqual(self.refresh(directory, [c, b, a]),
                             ["beat", f"walk {c}", "beat", "beat"])
            lines = (Path(directory) / "history.tsv").read_text().splitlines()
            self.assertEqual([line.split("\t")[2] for line in lines], [c, b, a])

    def test_boot_starts_the_surface_before_the_history(self):
        startup = SOURCE.split("\ninitial_sha=$(current_sha)\n", 1)[1]
        self.assertNotIn("refresh_release_history", startup.split("if ! start_surface; then", 1)[0])
        self.assertLess(SOURCE.index("ORDAX_SURFACE_HEALTH=READY sha=%s"),
                        SOURCE.index("must not delay the first screen"))


if __name__ == "__main__":
    unittest.main()

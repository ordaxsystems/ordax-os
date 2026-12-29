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
    def test_one_walk_lists_every_delivery_with_what_it_brings(self):
        body = SOURCE.split("\nrefresh_release_history() {\n", 1)[1].split("\n}\n", 1)[0]
        with tempfile.TemporaryDirectory() as directory:
            def git(*arguments):
                return subprocess.run(["git", "-C", directory, "-c", "user.name=t", "-c", "user.email=t@t", *arguments],
                                      check=True, capture_output=True, text=True).stdout.strip()
            def commit(name, *message):
                path = Path(directory) / name
                path.parent.mkdir(exist_ok=True)
                path.write_text(name)
                git("add", name)
                git("commit", "-q", *[part for text in message for part in ("-m", text)])
                return git("rev-parse", "HEAD")
            git("init", "-q", ".")
            first = commit("system/a", "Primeira")
            commit("docs", "Fora da contagem")
            second = commit("system/b", "Merge pull request #1 from x/y", "Título\tque a pessoa lê\nresto", "mais")
            third = commit("system/c", "Merge pull request #2 from x/z")
            history = Path(directory) / "history.tsv"
            stale = Path(directory) / "history.tsv.tmp.123"
            stale.write_text("partial")
            script = '''
bb() { command "$@"; }
supervisor_heartbeat() { temporary=/nowhere; }
current_sha() { echo x; }
delivery_number_for_sha() { echo 9; }
GIT_BIN=git
refresh_release_history() {
''' + body + "\n}\nrefresh_release_history\n"
            subprocess.run(["/bin/sh", "-eu", "-c", script], check=True, env={
                **os.environ, "WORKTREE": directory, "DISTRIBUTION_PROFILE": "owner-development",
                "RELEASE_HISTORY_MAX_ENTRIES": "80", "RELEASE_HISTORY_FILE": str(history)})
            self.assertFalse(stale.exists())
            lines = [line.split("\t") for line in history.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([(line[0], line[2], line[3]) for line in lines], [
                ("9", third, "Atualização OrdaX"), ("8", second, "Título que a pessoa lê"), ("7", first, "Primeira")])

    def test_boot_starts_the_surface_before_the_history(self):
        startup = SOURCE.split("\ninitial_sha=$(current_sha)\n", 1)[1]
        self.assertNotIn("refresh_release_history", startup.split("if ! start_surface; then", 1)[0])
        self.assertLess(SOURCE.index("ORDAX_SURFACE_HEALTH=READY sha=%s"),
                        SOURCE.index("must not delay the first screen"))


if __name__ == "__main__":
    unittest.main()

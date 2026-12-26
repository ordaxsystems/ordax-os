"""Scripts running since boot must keep a name after an update replaces them.

ext4 refuses the read-only power seal (EBUSY) while an open inode is
unlinked. ordax-run and the Guardian read their script for the whole boot, so
the first update used to block every later shutdown and restart.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def function(path, name):
    source = (ROOT / path).read_text(encoding="utf-8")
    marker = f"\n{name}() {{\n"
    assert source.count(marker) == 1, name
    return marker + source.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"


class RunningScriptsKeepANameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def replace_helper(self, helper, content):
        body = 'bb() { command "$@"; }\n' + "".join(
            function("system/services/base-update/dev-helpers.sh", name)
            for name in ("helper_is_open", "keep_running_helper"))
        fresh = self.root / "fresh"
        fresh.write_text(content, encoding="utf-8")
        subprocess.run(["/bin/sh", "-eu", "-c", body + 'keep_running_helper "$1"\nmv -f "$2" "$1"\n',
                        "sh", str(helper), str(fresh)], check=True)

    def kept(self):
        return sorted(p.name for p in self.root.glob(".ordax-run.running.*"))

    def test_open_helper_survives_repeated_refreshes_until_it_exits(self):
        helper = self.root / "ordax-run"
        helper.write_text("first", encoding="utf-8")
        with helper.open(encoding="utf-8") as running:
            for content in ("second", "third"):
                self.replace_helper(helper, content)
                self.assertEqual(os.fstat(running.fileno()).st_nlink, 1)
                self.assertEqual(len(self.kept()), 1)
        self.assertEqual(helper.read_text(encoding="utf-8"), "third")
        self.replace_helper(helper, "fourth")
        self.assertEqual(self.kept(), [])

    def test_guardian_script_survives_the_retired_checkout(self):
        system = self.root / "workspace/ordax/system"
        system.mkdir(parents=True)
        entrypoint = system / "entrypoint"
        entrypoint.write_text("guardian", encoding="utf-8")
        body = function("system/entrypoint", "pin_running_guardian").replace(
            "/bin/busybox ln", "ln")
        with entrypoint.open(encoding="utf-8") as running:
            subprocess.run(["/bin/sh", "-eu", "-c", body + "pin_running_guardian\n"], check=True, env={
                **os.environ, "DISTRIBUTION_PROFILE": "owner-development", "PRODUCT_MODE": "usb",
                "SYSTEM_ENTRYPOINT": str(entrypoint), "GUARDIAN_LOG": "/dev/null",
                "WORKTREE": str(self.root / "workspace/ordax")})
            entrypoint.unlink()
            self.assertEqual(os.fstat(running.fileno()).st_nlink, 1)
        source = (ROOT / "system/entrypoint").read_text(encoding="utf-8")
        self.assertLess(source.index("\npin_running_guardian ||"),
                        source.index("    start_supervisor || fail_closed"))


if __name__ == "__main__":
    unittest.main()

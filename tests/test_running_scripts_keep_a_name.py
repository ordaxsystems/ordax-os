"""An update must not leave boot-long scripts reading from deleted files.

ext4 refuses the read-only power seal (EBUSY) while a process holds a deleted
file or its deleted directory. ordax-run and the Guardian read their script for
the whole boot, so the first update used to block every later power-off.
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

    @unittest.skipUnless(os.access("/bin/busybox", os.X_OK), "BusyBox required")
    def test_guardian_runs_from_memory_and_not_from_the_checkout(self):
        source = (ROOT / "system/entrypoint").read_text(encoding="utf-8")
        head = source.split("# PID 1 protection is installed before startup", 1)[0]
        system = self.root / "ordax/system"
        system.mkdir(parents=True)
        entrypoint = system / "entrypoint"
        entrypoint.write_text(head + 'echo "$$ ${GUARDIAN_SOURCE%/*}"\nreadlink /proc/$$/fd/*\n',
                              encoding="utf-8")
        entrypoint.chmod(0o755)
        for mode, held in (("usb", False), ("installed", True)):
            process = subprocess.Popen([str(entrypoint)], text=True, stdout=subprocess.PIPE, env={
                **os.environ, "ORDAX_PRODUCT_MODE": mode,
                "ORDAX_DISTRIBUTION_PROFILE": "owner-development",
                "ORDAX_UPDATE_RUN_DIR": str(self.root / "run")})
            output = process.communicate(timeout=20)[0].splitlines()
            self.assertEqual(output[0], f"{process.pid} {system}")
            self.assertEqual(str(entrypoint) in output, held, output)


if __name__ == "__main__":
    unittest.main()

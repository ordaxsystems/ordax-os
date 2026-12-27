"""A restart in the middle of a write leaves nothing behind on the stick."""
from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system/surface/runtime"
sys.path.insert(0, str(RUNTIME))

import native_host_server as host  # noqa: E402

TOKEN = "0123456789abcdef"


class NativeStateTemporariesTests(unittest.TestCase):
    def test_only_this_hosts_unfinished_copies_go(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            stale = [f"diagnostic-journal.json.tmp.{TOKEN}", f"projects.json.tmp.4321.{TOKEN}"]
            kept = ["diagnostic-journal.json", "release-history.tsv.tmp.1862", f"notes.tmp.{TOKEN}.txt",
                    "a.json.tmp.xyz"]
            for name in stale + kept:
                (root / name).write_text("x", encoding="utf-8")
            (root / f"folder.tmp.{TOKEN}").mkdir()
            (root / f"link.tmp.{TOKEN}").symlink_to(root / "diagnostic-journal.json")
            self.assertEqual(host.remove_state_temporaries(directory), 2)
            self.assertEqual(sorted(os.listdir(root)),
                             sorted(kept + [f"folder.tmp.{TOKEN}", f"link.tmp.{TOKEN}"]))
        self.assertEqual(host.remove_state_temporaries(directory), 0)

    def test_sigterm_during_the_flush_keeps_the_old_journal_and_no_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Path(directory, "diagnostic-journal.json")
            journal.write_text("old", encoding="utf-8")
            program = (
                "import sys, threading, time\n"
                f"sys.path.insert(0, {str(RUNTIME)!r})\n"
                "import native_host_server as host\n"
                f"host.DIAGNOSTIC_JOURNAL_FILE = {str(journal)!r}\n"
                "host.valid_diagnostic_journal_payload = lambda payload: True\n"
                "def slow_stick(_fd):\n"
                "    print('flushing', flush=True)\n"
                "    time.sleep(30)\n"
                "host.os.fsync = slow_stick\n"
                "host.install_termination_cleanup()\n"
                "threading.Thread(target=host.write_diagnostic_journal_payload, args=('new',), daemon=True).start()\n"
                "time.sleep(30)\n")
            with subprocess.Popen([sys.executable, "-c", program], stdout=subprocess.PIPE, text=True) as child:
                self.assertEqual(child.stdout.readline().strip(), "flushing")
                self.assertEqual(len(os.listdir(directory)), 2)
                child.terminate()
                self.assertEqual(child.wait(timeout=10), -signal.SIGTERM)
            self.assertEqual(os.listdir(directory), ["diagnostic-journal.json"])
            self.assertEqual(journal.read_text(encoding="utf-8"), "old")

    def test_the_running_host_uses_both(self):
        source = (RUNTIME / "native_app_data_runtime.py").read_text(encoding="utf-8")
        held = source.split("with hold_native_host_instance():", 1)[1]
        self.assertLess(held.index("remove_state_temporaries()"), held.index("_serve_native_host(args)"))
        self.assertLess(held.index("install_termination_cleanup()"), held.index("_serve_native_host(args)"))


if __name__ == "__main__":
    unittest.main()

import json
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "system", "services", "routines"))
import scheduler  # noqa: E402


def write_state(state_dir, routines):
    path = os.path.join(state_dir, "routines", "routines.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"schema": scheduler.SCHEMA, "routines": routines}, handle)
    return path


def process_running(pid):
    """True only for a live process; a zombie counts as dead."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as handle:
            state = handle.read().rsplit(b")", 1)[-1].split()[0]
        return state != b"Z"
    except OSError:
        return False


def wait_until_dead(pid, seconds=5.0):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not process_running(pid):
            return True
        time.sleep(0.05)
    return not process_running(pid)


class RoutinesSchedulerCommandTest(unittest.TestCase):
    def test_timeout_kills_whole_group_and_keeps_partial_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = os.path.join(tmp, "grandchild.pid")
            script = (
                "import subprocess, sys, time;"
                "print('saida-parcial', flush=True);"
                "print('diag-parcial', file=sys.stderr, flush=True);"
                "p = subprocess.Popen(['sleep', '120']);"
                f"open({pidfile!r}, 'w').write(str(p.pid));"
                "time.sleep(120)"
            )
            write_state(tmp, [{"id": "lenta", "enabled": True, "intervalSeconds": 60,
                               "nextRunAt": 1, "timeoutSeconds": 1,
                               "command": [sys.executable, "-c", script]}])
            receipts = scheduler.run_due(tmp, now=100)
            receipt = receipts[0]
            self.assertEqual(receipt["error"], "timeout")
            self.assertEqual(receipt["timeoutSeconds"], 1)
            self.assertIn("saida-parcial", receipt["stdoutTail"])
            self.assertIn("diag-parcial", receipt["stderrTail"])
            with open(pidfile) as handle:
                grandchild = int(handle.read())
            self.assertTrue(wait_until_dead(grandchild),
                            "grandchild survived the routine timeout")

    def test_timeout_escalates_to_sigkill_for_term_ignoring_member(self):
        with tempfile.TemporaryDirectory() as tmp:
            pidfile = os.path.join(tmp, "stubborn.pid")
            stubborn = (
                "import signal, time;"
                "signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                "time.sleep(120)"
            )
            script = (
                "import subprocess, sys, time;"
                f"p = subprocess.Popen([sys.executable, '-c', {stubborn!r}]);"
                f"open({pidfile!r}, 'w').write(str(p.pid));"
                "time.sleep(120)"
            )
            write_state(tmp, [{"id": "teimosa", "enabled": True, "intervalSeconds": 60,
                               "nextRunAt": 1, "timeoutSeconds": 1,
                               "command": [sys.executable, "-c", script]}])
            started = time.monotonic()
            receipts = scheduler.run_due(tmp, now=100)
            elapsed = time.monotonic() - started
            self.assertEqual(receipts[0]["error"], "timeout")
            with open(pidfile) as handle:
                stubborn_pid = int(handle.read())
            self.assertTrue(wait_until_dead(stubborn_pid),
                            "SIGTERM-ignoring member survived the timeout")
            self.assertLess(elapsed, 30)

    def test_non_utf8_output_does_not_poison_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [
                {"id": "latin", "enabled": True, "intervalSeconds": 60,
                 "nextRunAt": 1,
                 "command": [sys.executable, "-c",
                             "import sys; sys.stdout.buffer.write(b'relat\\xe7\\xe3o\\n')"]},
                {"id": "depois", "enabled": True, "intervalSeconds": 60,
                 "nextRunAt": 1, "command": ["/bin/true"]},
            ])
            receipts = scheduler.run_due(tmp, now=100)
            self.assertEqual([r["id"] for r in receipts], ["latin", "depois"])
            self.assertEqual(receipts[0]["exitCode"], 0)
            self.assertIn("relat", receipts[0]["stdoutTail"])
            self.assertEqual(receipts[1]["exitCode"], 0)
            saved = {r["id"]: r for r in scheduler.load_routines(path)}
            self.assertGreater(saved["latin"]["nextRunAt"], 100)

    def test_failure_keeps_stderr_tail(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_state(tmp, [{"id": "falha", "enabled": True, "intervalSeconds": 60,
                               "nextRunAt": 1,
                               "command": ["/bin/sh", "-c",
                                           "echo saida; echo diagnostico-real 1>&2; exit 3"]}])
            receipts = scheduler.run_due(tmp, now=100)
            self.assertEqual(receipts[0]["exitCode"], 3)
            self.assertIn("saida", receipts[0]["stdoutTail"])
            self.assertIn("diagnostico-real", receipts[0]["stderrTail"])


if __name__ == "__main__":
    unittest.main()

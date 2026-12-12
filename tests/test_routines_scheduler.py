import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "system", "services", "routines"))
import scheduler  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def write_state(state_dir, routines):
    path = os.path.join(state_dir, "routines", "routines.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"schema": scheduler.SCHEMA, "routines": routines}, handle)
    return path


class RoutinesSchedulerTest(unittest.TestCase):
    def test_due_runs_and_reschedules_skipping_missed_periods(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [{
                "id": "eco", "enabled": True, "intervalSeconds": 3600,
                "nextRunAt": 1000, "command": [sys.executable, "-c", "print('oi')"],
            }])
            receipts = scheduler.run_due(tmp, now=1000 + 3600 * 3 + 10)
            self.assertEqual(len(receipts), 1)
            self.assertEqual(receipts[0]["exitCode"], 0)
            self.assertIn("oi", receipts[0]["stdoutTail"])
            saved = scheduler.load_routines(path)[0]
            self.assertGreater(saved["nextRunAt"], 1000 + 3600 * 3 + 10)
            self.assertEqual(saved["lastExitCode"], 0)
            self.assertTrue(os.path.exists(os.path.join(tmp, "routines", "history.jsonl")))

    def test_not_due_disabled_and_one_shot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [
                {"id": "depois", "enabled": True, "intervalSeconds": 3600,
                 "nextRunAt": 99999, "command": ["/bin/true"]},
                {"id": "off", "enabled": False, "intervalSeconds": 3600,
                 "nextRunAt": 1, "command": ["/bin/true"]},
                {"id": "uma-vez", "enabled": True, "intervalSeconds": None,
                 "nextRunAt": 1, "command": ["/bin/false"]},
            ])
            receipts = scheduler.run_due(tmp, now=5000)
            self.assertEqual([r["id"] for r in receipts], ["uma-vez"])
            self.assertEqual(receipts[0]["exitCode"], 1)
            saved = {r["id"]: r for r in scheduler.load_routines(path)}
            self.assertFalse(saved["uma-vez"]["enabled"])
            self.assertEqual(scheduler.run_due(tmp, now=6000), [])

    def test_missing_file_and_lock_and_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(scheduler.run_due(tmp, now=1), [])
            write_state(tmp, [{"id": "lenta", "enabled": True, "intervalSeconds": 60,
                               "nextRunAt": 1, "timeoutSeconds": 1,
                               "command": [sys.executable, "-c", "import time; time.sleep(5)"]}])
            receipts = scheduler.run_due(tmp, now=100)
            self.assertEqual(receipts[0]["error"], "timeout")
            lock = os.path.join(tmp, "routines", "run-due.lock")
            with open(lock, "w") as handle:
                handle.write("1\n")
            self.assertEqual(scheduler.run_due(tmp, now=200),
                             [{"id": None, "skipped": "already-running"}])

    def test_invalid_routine_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [{"id": "x", "enabled": True, "intervalSeconds": 5,
                                      "nextRunAt": 1, "command": ["/bin/true"]}])
            # The strict listing path still fails closed on a bad file.
            with self.assertRaises(scheduler.RoutineError):
                scheduler.load_routines(path)

    def test_one_invalid_routine_quarantined_others_still_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = {"id": "quebrada", "enabled": True, "intervalSeconds": 5,
                   "nextRunAt": 1, "command": ["/bin/true"], "notes": "do dono"}
            path = write_state(tmp, [
                bad,
                {"id": "backup-bom", "enabled": True, "intervalSeconds": 3600,
                 "nextRunAt": 1, "command": ["/bin/true"]},
            ])
            receipts = scheduler.run_due(tmp, now=5000)
            by_id = {r["id"]: r for r in receipts}
            # The bad routine never runs and is named; the good one ran.
            self.assertEqual(by_id["quebrada"]["error"],
                             "routine-invalid:routine-interval-invalid:quebrada")
            self.assertNotIn("exitCode", by_id["quebrada"])
            self.assertEqual(by_id["backup-bom"]["exitCode"], 0)
            # The raw bad entry survives the save verbatim (owner fixes
            # it, the scheduler never silently drops it).
            with open(path, encoding="utf-8") as handle:
                saved_raw = json.load(handle)["routines"]
            self.assertEqual(saved_raw[0], bad)
            self.assertEqual(saved_raw[1]["lastExitCode"], 0)
            self.assertGreater(saved_raw[1]["nextRunAt"], 5000)
            # A second run-due names the quarantine again in receipts
            # but does not spam the history with a duplicate line.
            scheduler.run_due(tmp, now=5001)
            history = open(os.path.join(
                tmp, "routines", "history.jsonl"), encoding="utf-8").read()
            self.assertEqual(history.count("routine-invalid:"), 1)

    def test_supervisor_calls_run_due_fail_soft(self):
        with open(os.path.join(ROOT, "system", "supervisor"), encoding="utf-8") as handle:
            supervisor = handle.read()
        self.assertIn("run_due_routines()", supervisor)
        self.assertIn("run-due --state-dir", supervisor)
        self.assertIn("routines: python3 unavailable, run-due skipped", supervisor)
        # Interpreter contract: the host rootfs has no python3, so the
        # supervisor must never try one from PATH; run-due goes through
        # the graphical runtime chroot, where SYSTEM_ROOT is bound at
        # /srv/ordax-system in both profiles (not the owner-only
        # /ordax/workspace/ordax checkout path).
        self.assertNotIn("command -v python3", supervisor)
        self.assertIn(
            'chroot "$SURFACE_RUNTIME_ROOT" /usr/bin/python3', supervisor)
        self.assertIn(
            "/srv/ordax-system/services/routines/scheduler.py", supervisor)
        self.assertNotIn(
            "/ordax/workspace/ordax/system/services/routines", supervisor)
        # The chroot state dir is derived from STATE_DIR (/state ->
        # /ordax/state), never hardcoded to one owner's layout.
        self.assertIn("routines_state_dir=/ordax$STATE_DIR", supervisor)
        # Daily UI routines get an unattended runner too, same chroot.
        self.assertIn("/srv/ordax-system/surface/runtime/owner_routines.py", supervisor)
        self.assertIn("run-due --state-root", supervisor)
        self.assertIn('"$STATE_DIR/ordax/routines.json"', supervisor)
        self.assertNotIn("--state-dir /ordax/state/ordax", supervisor)


    def test_epoch_next_run_arithmetic_and_non_utf8_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [{
                "id": "desde-zero", "enabled": True, "intervalSeconds": 60,
                "nextRunAt": 0, "name": "preservado",
                "command": [sys.executable, "-c",
                            "import sys; sys.stdout.buffer.write(b'\\xff\\xfe oi')"],
            }])
            receipts = scheduler.run_due(tmp, now=1_800_000_000)
            self.assertEqual(receipts[0]["exitCode"], 0)
            self.assertIn("oi", receipts[0]["stdoutTail"])
            saved = scheduler.load_routines(path)[0]
            self.assertGreater(saved["nextRunAt"], 1_800_000_000)
            self.assertLessEqual(saved["nextRunAt"], 1_800_000_000 + 60)
            self.assertEqual(saved["name"], "preservado")
    def test_live_lock_owner_never_stolen(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_state(tmp, [{"id": "x", "enabled": True,
                               "intervalSeconds": 60, "nextRunAt": 1,
                               "command": ["/bin/true"]}])
            lock = os.path.join(tmp, "routines", "run-due.lock")
            with open(lock, "w") as handle:
                handle.write(f"{os.getpid()}\n")
            old = 1_700_000_000
            os.utime(lock, (old, old))  # stale mtime, live owner
            self.assertEqual(scheduler.run_due(tmp, now=old + 10000),
                             [{"id": None, "skipped": "already-running"}])

if __name__ == "__main__":
    unittest.main()

from datetime import datetime, timedelta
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

    def test_history_reads_back_receipts_written_by_run_due(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_state(tmp, [
                {"id": "falha", "enabled": True, "intervalSeconds": 3600,
                 "nextRunAt": 1, "command": ["/bin/false"]},
                {"id": "eco", "enabled": True, "intervalSeconds": 3600,
                 "nextRunAt": 1, "command": [sys.executable, "-c", "print('oi')"]},
            ])
            scheduler.run_due(tmp, now=100)
            history = scheduler.read_history(tmp)
            self.assertEqual(history["schema"], "ordax.routines-history/1")
            self.assertEqual(history["corruptLines"], 0)
            self.assertEqual([e["id"] for e in history["entries"]], ["falha", "eco"])
            self.assertEqual(history["entries"][0]["exitCode"], 1)
            self.assertEqual(history["entries"][1]["exitCode"], 0)
            # Filter to one routine and keep only the most recent entries.
            only = scheduler.read_history(tmp, routine_id="eco")
            self.assertEqual([e["id"] for e in only["entries"]], ["eco"])
            recent = scheduler.read_history(tmp, limit=1)
            self.assertEqual([e["id"] for e in recent["entries"]], ["eco"])
            with self.assertRaises(scheduler.RoutineError):
                scheduler.read_history(tmp, limit=0)

    def test_history_missing_file_and_corrupt_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = scheduler.read_history(tmp)
            self.assertEqual(empty["entries"], [])
            self.assertEqual(empty["corruptLines"], 0)
            path = os.path.join(tmp, "routines", "history.jsonl")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"id": "eco", "startedAt": 1, "exitCode": 0}\n')
                handle.write('{"id": "eco", "startedAt": 2, "exi\n')  # torn line
                handle.write('[1, 2]\n')  # valid JSON, not a receipt
                handle.write('\n')
                handle.write('{"id": "eco", "startedAt": 3, "exitCode": 1}\n')
            history = scheduler.read_history(tmp)
            self.assertEqual([e["startedAt"] for e in history["entries"]], [1, 3])
            self.assertEqual(history["corruptLines"], 2)

    def test_history_cli_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_state(tmp, [{"id": "eco", "enabled": True, "intervalSeconds": 3600,
                               "nextRunAt": 1, "command": ["/bin/true"]}])
            scheduler.run_due(tmp, now=100)
            script = os.path.join(ROOT, "system", "services", "routines", "scheduler.py")
            out = subprocess.run([sys.executable, script, "history",
                                  "--state-dir", tmp, "--routine", "eco"],
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            payload = json.loads(out.stdout)
            self.assertEqual(payload["schema"], "ordax.routines-history/1")
            self.assertEqual([e["id"] for e in payload["entries"]], ["eco"])

    def test_failing_routine_quarantined_after_consecutive_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [
                {"id": "quebrada", "enabled": True, "intervalSeconds": 60,
                 "nextRunAt": 1000, "command": ["/bin/false"]},
                {"id": "boa", "enabled": True, "intervalSeconds": 60,
                 "nextRunAt": 1000, "command": ["/bin/true"]},
            ])

            def runner(cmd, **_kw):
                return subprocess.CompletedProcess(
                    cmd, 1 if cmd == ["/bin/false"] else 0, stdout="", stderr="")

            now, tripped = 1000, None
            for i in range(scheduler.MAX_CONSECUTIVE_FAILURES):
                by_id = {r["id"]: r for r in scheduler.run_due(tmp, now=now, runner=runner)}
                self.assertEqual(by_id["quebrada"]["consecutiveFailures"], i + 1)
                self.assertEqual(by_id["boa"]["consecutiveFailures"], 0)
                tripped = by_id["quebrada"]
                now += 60
            # The tripping run names the quarantine in its own receipt.
            self.assertEqual(tripped.get("quarantined"), "consecutive-failures")
            saved = {r["id"]: r for r in scheduler.load_routines(path)}
            self.assertFalse(saved["quebrada"]["enabled"])
            self.assertTrue(saved["quebrada"]["quarantined"])
            self.assertEqual(saved["quebrada"]["consecutiveFailures"],
                             scheduler.MAX_CONSECUTIVE_FAILURES)
            # Quarantined: it never runs again; the healthy one keeps its
            # schedule and its counter stays at zero.
            receipts = scheduler.run_due(tmp, now=now, runner=runner)
            self.assertEqual([r["id"] for r in receipts], ["boa"])

    def test_success_resets_counter_and_spawn_failure_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [
                {"id": "instavel", "enabled": True, "intervalSeconds": 60,
                 "nextRunAt": 1000, "command": ["/bin/true"]},
            ])
            outcomes = [1, 1, 0]

            def runner(cmd, **_kw):
                return subprocess.CompletedProcess(cmd, outcomes.pop(0), stdout="", stderr="")

            now = 1000
            scheduler.run_due(tmp, now=now, runner=runner)
            scheduler.run_due(tmp, now=now + 60, runner=runner)
            self.assertEqual(scheduler.load_routines(path)[0]["consecutiveFailures"], 2)
            receipts = scheduler.run_due(tmp, now=now + 120, runner=runner)
            self.assertEqual(receipts[0]["consecutiveFailures"], 0)
            self.assertEqual(scheduler.load_routines(path)[0]["consecutiveFailures"], 0)

            def spawn_fail(cmd, **_kw):
                raise OSError(2, "No such file or directory")

            receipts = scheduler.run_due(tmp, now=now + 180, runner=spawn_fail)
            self.assertEqual(receipts[0]["consecutiveFailures"], 1)
            self.assertTrue(receipts[0]["error"].startswith("spawn-failed:"))

    def test_reenabled_quarantine_gets_one_probationary_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = {"id": "condicional", "enabled": True, "intervalSeconds": 60,
                    "nextRunAt": 1000, "command": ["/bin/true"],
                    "consecutiveFailures": scheduler.MAX_CONSECUTIVE_FAILURES,
                    "quarantined": True}
            path = write_state(tmp, [base])

            def ok_runner(cmd, **_kw):
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

            scheduler.run_due(tmp, now=1000, runner=ok_runner)
            saved = scheduler.load_routines(path)[0]
            self.assertEqual(saved["consecutiveFailures"], 0)
            self.assertFalse(saved["quarantined"])
            # Re-break it past the threshold and re-enable: one failed
            # probationary run re-quarantines it immediately.
            base.update({"nextRunAt": 2000, "quarantined": True,
                         "consecutiveFailures": scheduler.MAX_CONSECUTIVE_FAILURES})
            write_state(tmp, [base])

            def bad_runner(cmd, **_kw):
                return subprocess.CompletedProcess(cmd, 3, stdout="", stderr="")

            receipts = scheduler.run_due(tmp, now=2000, runner=bad_runner)
            self.assertEqual(receipts[0].get("quarantined"), "consecutive-failures")
            saved = scheduler.load_routines(path)[0]
            self.assertFalse(saved["enabled"])
            self.assertTrue(saved["quarantined"])

    def test_invalid_failure_counter_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_state(tmp, [{"id": "x", "enabled": True, "intervalSeconds": 60,
                                      "nextRunAt": 1, "command": ["/bin/true"],
                                      "consecutiveFailures": -1}])
            # The strict listing path fails closed on the bad counter...
            with self.assertRaises(scheduler.RoutineError):
                scheduler.load_routines(path)
            # ...and run-due quarantines the entry by name instead of
            # running it (the tolerant per-routine load owns run-due).
            receipts = scheduler.run_due(tmp, now=100)
            self.assertEqual(receipts[0]["error"],
                             "routine-invalid:routine-failures-invalid:x")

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
        # STATE_DIR already ends in /ordax: a second ordax/ segment
        # points at a file no writer ever creates.
        self.assertIn('"$STATE_DIR/routines.json"', supervisor)
        self.assertNotIn("$STATE_DIR/ordax/routines.json", supervisor)
        self.assertNotIn("--state-dir /ordax/state/ordax", supervisor)


    def test_supervisor_runs_the_file_the_ui_writes(self):
        # End to end over the real supervisor function and the real CLI:
        # only the absolute prefixes and the chroot call are replaced.
        with open(os.path.join(ROOT, "system", "supervisor"), encoding="utf-8") as handle:
            supervisor = handle.read()
        start = "run_due_routines() {"
        function = start + supervisor.split(start, 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        function = function.replace("/state|/state/*)", '"$FAKE"/state/*)')
        function = function.replace("/ordax$STATE_DIR", "/ordax${STATE_DIR#\"$FAKE\"}")
        self.assertIn('"$FAKE"/state/*)', function)
        self.assertIn('${STATE_DIR#"$FAKE"}', function)
        with tempfile.TemporaryDirectory() as tmp:
            runtime = os.path.join(tmp, "runtime")
            ordax_state = os.path.join(tmp, "state", "ordax")
            os.makedirs(ordax_state)
            os.makedirs(os.path.join(runtime, "usr/bin"))
            os.makedirs(os.path.join(runtime, "srv"))
            os.symlink(sys.executable, os.path.join(runtime, "usr/bin/python3"))
            os.symlink(os.path.join(ROOT, "system"), os.path.join(runtime, "srv/ordax-system"))
            os.symlink(tmp, os.path.join(runtime, "ordax"))
            # "chroot ROOT PYTHON SCRIPT run-due --state-root PATH"
            fake_chroot = os.path.join(tmp, "chroot-bin")
            with open(fake_chroot, "w", encoding="utf-8") as handle:
                handle.write(
                    '#!/bin/sh\nexec "$2$3" "$2$4" "$5" "$6" "$2$7"\n')
            os.chmod(fake_chroot, 0o755)
            # Due ten minutes ago: inside the catch-up, past the grace.
            due = datetime.now() - timedelta(minutes=10)
            store = os.path.join(ordax_state, "routines.json")
            with open(store, "w", encoding="utf-8") as handle:
                json.dump({"schema": "ordax.owner-routines/1", "routines": [
                    {"id": "copia", "enabled": True, "days": None,
                     "time": due.strftime("%H:%M"), "action": {"type": "backup"}},
                ]}, handle)
            script = (
                "set -eu\n"
                "monotonic_seconds() { echo 1000; }\nlog() { echo \"$*\" >&2; }\n"
                "ROUTINES_LAST_CHECK=0\n" + function + "run_due_routines\nwait\n")
            result = subprocess.run(
                ["/bin/sh", "-c", script], text=True, capture_output=True,
                timeout=60, env={
                    **os.environ, "FAKE": tmp, "STATE_DIR": ordax_state,
                    "SURFACE_RUNTIME_ROOT": runtime, "CHROOT_BIN": fake_chroot,
                    "UPDATE_RUN_DIR": tmp})
            with open(os.path.join(tmp, "routines.log"), encoding="utf-8") as handle:
                output = handle.read()
            self.assertEqual(result.returncode, 0, result.stderr)
            with open(store, encoding="utf-8") as handle:
                routine = json.load(handle)["routines"][0]
            self.assertEqual(routine["last_run_date"], due.strftime("%Y-%m-%d"), output)
            # The fallback runner really takes the backup it claimed.
            self.assertTrue(routine["last_result"]["ok"], output)
            self.assertEqual(len(os.listdir(os.path.join(ordax_state, "backups"))), 1)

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

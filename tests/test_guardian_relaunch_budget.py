"""F386 regression tests: the Guardian fail-closed automatic recovery
chain (Guardian -> recovery entrypoint -> ordax-run -> new Guardian)
must be bounded per boot, and the failure evidence must be mirrored to
durable state where a shell in any boot stage can read it.

The harness mirrors tests/test_system_runtime_contract.py: it extracts
fail_closed()/pid1_exit_guard() from the real system/entrypoint and runs
them with stubbed helpers, so the shipped text is what executes here.
"""

import os
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYSTEM_ENTRYPOINT = ROOT / "system" / "entrypoint"

BUSYBOX_STUB = (
    "#!/bin/sh\n"
    'case "$1" in\n'
    '  sleep) shift; /bin/sleep "$@" ;;\n'
    '  mkdir) shift; /bin/mkdir "$@" ;;\n'
    '  tail) shift; /bin/tail "$@" ;;\n'
    "  sh) exit 0 ;;\n"
    "  *) exit 1 ;;\n"
    "esac\n"
)


def _extract(text, name):
    return text.split(f"{name}() {{", 1)[1].split("\n}\n", 1)[0]


class GuardianRelaunchBudgetTests(unittest.TestCase):
    def _start_fail_closed(self, root, depth):
        text = SYSTEM_ENTRYPOINT.read_text(encoding="utf-8")
        function = _extract(text, "fail_closed")
        exit_guard = _extract(text, "pid1_exit_guard")

        busybox = root / "busybox"
        busybox.write_text(BUSYBOX_STUB, encoding="utf-8")
        busybox.chmod(0o755)

        marker = root / "recovery-calls.log"
        recovery = root / "recovery-entrypoint"
        recovery.write_text(
            "#!/bin/sh\n"
            f"echo \"depth=${{ORDAX_GUARDIAN_RELAUNCH_DEPTH:-unset}}\" >> '{marker}'\n"
            "exit 1\n",
            encoding="utf-8",
        )
        recovery.chmod(0o755)

        log_path = root / "guardian.log"
        log_path.write_text(
            "2026-01-01T00:00:00Z ordax-guardian: guardian started pid=1\n"
            "2026-01-01T00:01:00Z ordax-guardian: supervisor exited rc=1\n",
            encoding="utf-8",
        )
        state_dir = root / "state" / "base-update"

        function = function.replace("/bin/busybox", str(busybox))
        exit_guard = exit_guard.replace("/bin/busybox", str(busybox))
        harness = root / "pid1-relaunch-test.sh"
        harness.write_text(
            "\n".join(
                [
                    "#!/bin/sh",
                    "set -eu",
                    f"RECOVERY_ENTRYPOINT='{recovery}'",
                    f"GUARDIAN_LOG='{log_path}'",
                    f"BASE_UPDATE_STATE_DIR='{state_dir}'",
                    "RELAUNCH_LIMIT=3",
                    f"SUPERVISOR_PID_FILE='{root / 'supervisor.pid'}'",
                    f"GUARDIAN_PID_FILE='{root / 'guardian.pid'}'",
                    "HOST_POWER_REQUEST='unused'",
                    'log() { echo "$*" >> "$GUARDIAN_LOG"; }',
                    "terminate_supervisor() { :; }",
                    "stop_acpi_button_listener() { :; }",
                    "close_host_power_channel() { :; }",
                    "fail_closed() {",
                    function,
                    "}",
                    "pid1_exit_guard() {",
                    exit_guard,
                    "}",
                    "trap pid1_exit_guard EXIT",
                    "exit 1",
                ]
            )
            + "\n",
            encoding="utf-8",
        )
        env = dict(os.environ)
        env["ORDAX_GUARDIAN_RELAUNCH_DEPTH"] = str(depth)
        process = subprocess.Popen(
            ["/bin/sh", str(harness)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
        return process, marker, log_path, state_dir

    def _stop(self, process):
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)

    @unittest.skipIf(os.name == "nt", "PID1 recovery process test requires POSIX shell")
    def test_budget_exhausted_skips_automatic_recovery_and_keeps_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            process, marker, log_path, state_dir = self._start_fail_closed(root, depth=3)
            try:
                time.sleep(2.5)
                # PID 1 stays alive in the local-shell loop...
                self.assertIsNone(process.poll())
                # ...but the automatic recovery entrypoint is never run.
                self.assertFalse(marker.exists())
                log = log_path.read_text(encoding="utf-8")
                self.assertIn("automatic recovery relaunch budget exhausted (depth=3)", log)
                # The failure evidence was mirrored to durable state.
                snapshot = state_dir / "guardian-last-failure.log"
                self.assertTrue(snapshot.is_file())
                self.assertIn("supervisor exited rc=1", snapshot.read_text(encoding="utf-8"))
            finally:
                self._stop(process)

    @unittest.skipIf(os.name == "nt", "PID1 recovery process test requires POSIX shell")
    def test_budget_available_invokes_recovery_with_incremented_depth(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            process, marker, log_path, state_dir = self._start_fail_closed(root, depth=1)
            try:
                deadline = time.time() + 10
                while time.time() < deadline:
                    if marker.exists() and "depth=2" in marker.read_text(encoding="utf-8"):
                        break
                    time.sleep(0.1)
                self.assertTrue(marker.exists(), "recovery entrypoint was not invoked")
                self.assertIn("depth=2", marker.read_text(encoding="utf-8"))
                self.assertIsNone(process.poll())
                snapshot = state_dir / "guardian-last-failure.log"
                self.assertTrue(snapshot.is_file())
            finally:
                self._stop(process)

    def test_entrypoint_declares_bounded_relaunch_contract(self):
        text = SYSTEM_ENTRYPOINT.read_text(encoding="utf-8")
        self.assertIn("RELAUNCH_LIMIT=${ORDAX_GUARDIAN_RELAUNCH_LIMIT:-3}", text)
        self.assertIn('RELAUNCH_LIMIT=$(normalize_number "$RELAUNCH_LIMIT" 3 1)', text)
        function = _extract(text, "fail_closed")
        self.assertIn("ORDAX_GUARDIAN_RELAUNCH_DEPTH=$((relaunch_depth + 1))", function)
        self.assertIn("guardian-last-failure.log", function)
        # The fail-closed invariants the existing contract pins still hold.
        self.assertNotIn('exec "$RECOVERY_ENTRYPOINT"', function)
        self.assertIn("while :; do", function)
        self.assertIn("PID1 remains alive", function)


if __name__ == "__main__":
    unittest.main()

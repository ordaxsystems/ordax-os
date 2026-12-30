#!/usr/bin/env python3
"""Defect 14 (boot no. 4) regression tests: the inevitable liveness verdict.

Boot no. 4's Guardian started and stayed alive, but the Supervisor was
condemned as "heartbeat stale for 406s" after 10 seconds of life: the
child never published its first beat (its own liveness checkpoint failed
once, with no retry) and the Guardian aged the *inherited* mtime of
state.json -- written before the child existed -- against the child.
These tests pin the four pieces of the correction:

(a) an absent active-slot record is a pre-promotion boot, not an
    unverifiable one; a present-but-invalid record still fails closed;
(b) supervisor_heartbeat retries a failed publish (recreating the run
    directory) and names the failing step when the failure persists;
(c) the compatibility fallback can never produce a stale verdict: a
    child that has published no beat gets the startup grace measured
    from its own start, then a distinct named verdict -- never the
    inherited age; a real beat keeps the exact stale semantics;
(d) the Guardian fail-closed loop has a round budget aligned with
    RELAUNCH_LIMIT, and the Supervisor's recovery exec carries the
    relaunch-depth increment like every other automatic relaunch.
"""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "system" / "entrypoint"
SUPERVISOR = ROOT / "system" / "supervisor"


def extract_function(text: str, name: str) -> str:
    body = text.split(name + "() {", 1)[1].split("\n}", 1)[0]
    return name + "() {" + body + "\n}"


def verdict_segment(text: str) -> str:
    start = text.index("        heartbeat=$(state_epoch)")
    marker = 'log "supervisor heartbeat stale for ${age}s; restarting child"'
    end = text.index(marker, start)
    end = text.index("\n        fi\n", end) + len("\n        fi\n")
    return text[start:end]


class AbsentVsInvalidRecordTests(unittest.TestCase):
    def setUp(self):
        self.entrypoint_text = ENTRYPOINT.read_text(encoding="utf-8")

    def run_heartbeat(self, root: Path, record: bytes | None):
        state = root / "state"
        run = root / "run"
        (state / "base-update").mkdir(parents=True)
        (state / "base").mkdir(parents=True)
        run.mkdir(parents=True)
        if record is not None:
            (state / "base" / "active-slot.json").write_bytes(record)
        cmdline = root / "cmdline"
        cmdline.write_text(
            "console=tty0 ordax.mode=normal ordax.base_slot=b", encoding="utf-8"
        )
        functions = "\n".join(
            extract_function(self.entrypoint_text, name)
            for name in (
                "is_sha",
                "cmdline_value",
                "promoted_base_release_sha",
                "write_base_update_heartbeat",
            )
        ).replace("/bin/busybox ", "")
        harness = "\n".join(
            [
                "GUARDIAN_LOG=" + str(run / "guardian.log"),
                "BASE_UPDATE_STATE_DIR=" + str(state / "base-update"),
                "BASE_HEARTBEAT_FILE=$BASE_UPDATE_STATE_DIR/base-heartbeat.json",
                "BASE_BOOT_ID_FILE=" + str(run / "base-boot-id"),
                "BASE_ACTIVE_RECORD_FILE=" + str(state / "base" / "active-slot.json"),
                "CMDLINE_FILE=" + str(cmdline),
                "log() { printf '%s\\n' \"$*\" >>\"$GUARDIAN_LOG\"; }",
                "runtime_source_sha() { printf '%s' '" + "b" * 40 + "'; }",
                functions,
                "write_base_update_heartbeat",
                "",
            ]
        )
        script = root / "heartbeat-harness.sh"
        script.write_text(harness, encoding="utf-8")
        completed = subprocess.run(
            ["sh", str(script)], capture_output=True, text=True, timeout=30
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        log_file = run / "guardian.log"
        log = log_file.read_text(encoding="utf-8") if log_file.exists() else ""
        heartbeat = state / "base-update" / "base-heartbeat.json"
        return log, heartbeat.exists()

    def test_absent_record_is_pre_promotion_not_unverifiable(self):
        with tempfile.TemporaryDirectory() as temporary:
            log, published = self.run_heartbeat(Path(temporary), None)
            self.assertFalse(published)
            self.assertIn("no active-slot record (pre-promotion boot)", log)
            self.assertNotIn("rejected unverifiable", log)

    def test_present_invalid_record_still_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            log, published = self.run_heartbeat(
                Path(temporary), b'{"bogus":true}\n'
            )
            self.assertFalse(published)
            self.assertIn(
                "promoted base heartbeat rejected unverifiable active-slot record",
                log,
            )
            self.assertNotIn("pre-promotion boot", log)


class SupervisorHeartbeatRetryTests(unittest.TestCase):
    def setUp(self):
        self.supervisor_text = SUPERVISOR.read_text(encoding="utf-8")

    def run_harness(self, root: Path, lines: list[str]) -> subprocess.CompletedProcess:
        script = root / "beat-harness.sh"
        script.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return subprocess.run(
            ["sh", str(script)], capture_output=True, text=True, timeout=30
        )

    def test_retry_recovers_when_run_directory_is_missing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run-missing"
            beat = run_dir / "supervisor-heartbeat"
            functions = "\n".join(
                extract_function(self.supervisor_text, name)
                for name in ("bb", "supervisor_heartbeat")
            )
            completed = self.run_harness(
                root,
                [
                    "UPDATE_RUN_DIR=" + str(run_dir),
                    "SUPERVISOR_HEARTBEAT_FILE=" + str(beat),
                    "log() { printf '%s\\n' \"$*\" >>\"" + str(root / "sup.log") + "\"; }",
                    functions,
                    "supervisor_heartbeat",
                    'printf "rc=%s\\n" "$?"',
                    'cat "$SUPERVISOR_HEARTBEAT_FILE"',
                    'printf "%s\\n" "$$"',
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            lines = completed.stdout.strip().splitlines()
            self.assertEqual(lines[0], "rc=0")
            self.assertEqual(lines[1], lines[2])
            self.assertTrue(beat.exists())

    def test_persistent_printf_failure_is_named_after_retries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            blocker = root / "blocker"
            blocker.write_text("not a directory", encoding="utf-8")
            beat = blocker / "supervisor-heartbeat"
            functions = "\n".join(
                extract_function(self.supervisor_text, name)
                for name in ("bb", "supervisor_heartbeat")
            )
            log_file = root / "sup.log"
            completed = self.run_harness(
                root,
                [
                    "UPDATE_RUN_DIR=" + str(blocker),
                    "SUPERVISOR_HEARTBEAT_FILE=" + str(beat),
                    "log() { printf '%s\\n' \"$*\" >>\"" + str(log_file) + "\"; }",
                    functions,
                    "supervisor_heartbeat",
                    'printf "rc=%s\\n" "$?"',
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("rc=1", completed.stdout)
            self.assertIn(
                "supervisor heartbeat publish failed at step printf after 3 attempts",
                log_file.read_text(encoding="utf-8"),
            )

    def test_persistent_mv_failure_is_named_after_retries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            run_dir.mkdir()
            beat = run_dir / "supervisor-heartbeat"
            function = extract_function(self.supervisor_text, "supervisor_heartbeat")
            log_file = root / "sup.log"
            completed = self.run_harness(
                root,
                [
                    "UPDATE_RUN_DIR=" + str(run_dir),
                    "SUPERVISOR_HEARTBEAT_FILE=" + str(beat),
                    "log() { printf '%s\\n' \"$*\" >>\"" + str(log_file) + "\"; }",
                    'bb() { case "$1" in mv) return 1 ;; *) shift; "$@" ;; esac }',
                    function,
                    "supervisor_heartbeat",
                    'printf "rc=%s\\n" "$?"',
                ],
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertIn("rc=1", completed.stdout)
            self.assertIn(
                "supervisor heartbeat publish failed at step mv after 3 attempts",
                log_file.read_text(encoding="utf-8"),
            )


class FallbackNeverKillsTests(unittest.TestCase):
    NOW = 1_700_000_000

    def setUp(self):
        self.entrypoint_text = ENTRYPOINT.read_text(encoding="utf-8")

    def run_verdict(self, root: Path, *, started_at: int, beat_mtime=None):
        run_dir = root / "run"
        run_dir.mkdir(parents=True)
        state_file = run_dir / "state.json"
        state_file.write_text("{}\n", encoding="utf-8")
        inherited = self.NOW - 406
        os.utime(state_file, (inherited, inherited))
        beat_file = run_dir / "supervisor-heartbeat"
        if beat_mtime is not None:
            beat_file.write_text("4242\n", encoding="utf-8")
            os.utime(beat_file, (beat_mtime, beat_mtime))
        functions = "\n".join(
            extract_function(self.entrypoint_text, name)
            for name in ("state_epoch", "supervisor_beat_present")
        ).replace("/bin/busybox ", "")
        segment = verdict_segment(self.entrypoint_text).replace("/bin/busybox ", "")
        log_file = run_dir / "guardian.log"
        marker = run_dir / "terminated"
        harness = "\n".join(
            [
                "GUARDIAN_LOG=" + str(log_file),
                "SUPERVISOR_HEARTBEAT_FILE=" + str(beat_file),
                "UPDATE_STATE=" + str(state_file),
                "SUPERVISOR_PID=4242",
                "STALE_SECONDS=120",
                "SUPERVISOR_STARTUP_GRACE_SECONDS=120",
                "RESUME_GRACE_UNTIL=0",
                "now=" + str(self.NOW),
                "started_at=" + str(started_at),
                "stale_restart=0",
                "log() { printf '%s\\n' \"$*\" >>\"$GUARDIAN_LOG\"; }",
                "terminate_supervisor() { printf 'terminated\\n' >>\"" + str(marker) + "\"; }",
                functions,
                "rounds=0",
                'while [ "$rounds" -lt 3 ]; do',
                "    rounds=$((rounds + 1))",
                segment,
                "done",
                "",
            ]
        )
        script = root / "verdict-harness.sh"
        script.write_text(harness, encoding="utf-8")
        completed = subprocess.run(
            ["sh", str(script)], capture_output=True, text=True, timeout=30
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        log = log_file.read_text(encoding="utf-8") if log_file.exists() else ""
        return log, marker.exists()

    def test_inherited_fallback_within_startup_grace_never_kills(self):
        with tempfile.TemporaryDirectory() as temporary:
            log, terminated = self.run_verdict(
                Path(temporary), started_at=self.NOW - 10
            )
            self.assertFalse(terminated)
            self.assertNotIn("stale", log)
            self.assertNotIn("never published", log)

    def test_inherited_fallback_past_grace_is_a_distinct_verdict(self):
        with tempfile.TemporaryDirectory() as temporary:
            log, terminated = self.run_verdict(
                Path(temporary), started_at=self.NOW - 1000
            )
            self.assertTrue(terminated)
            self.assertIn(
                "supervisor heartbeat never published within 120s startup grace",
                log,
            )
            self.assertNotIn("heartbeat stale for", log)

    def test_real_beat_stale_verdict_is_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary:
            log, terminated = self.run_verdict(
                Path(temporary),
                started_at=self.NOW - 1000,
                beat_mtime=self.NOW - 406,
            )
            self.assertTrue(terminated)
            self.assertIn("supervisor heartbeat stale for 406s", log)

    def test_real_beat_fresh_never_kills(self):
        with tempfile.TemporaryDirectory() as temporary:
            log, terminated = self.run_verdict(
                Path(temporary),
                started_at=self.NOW - 1000,
                beat_mtime=self.NOW - 5,
            )
            self.assertFalse(terminated)
            self.assertNotIn("stale", log)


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


class FailClosedRoundBudgetTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "PID1 recovery process test requires POSIX shell")
    def test_recovery_rounds_are_capped_at_the_relaunch_limit(self):
        text = ENTRYPOINT.read_text(encoding="utf-8")
        function = extract_function(text, "fail_closed").replace(
            "/bin/busybox", "BUSYBOXBIN"
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            busybox = root / "busybox"
            busybox.write_text(BUSYBOX_STUB, encoding="utf-8")
            busybox.chmod(0o755)
            function = function.replace("BUSYBOXBIN", str(busybox))
            marker = root / "recovery-calls.log"
            recovery = root / "recovery-entrypoint"
            recovery.write_text(
                "#!/bin/sh\n"
                f"echo call >> '{marker}'\n"
                "exit 1\n",
                encoding="utf-8",
            )
            recovery.chmod(0o755)
            log_path = root / "guardian.log"
            log_path.write_text("", encoding="utf-8")
            harness = root / "fail-closed-harness.sh"
            harness.write_text(
                "\n".join(
                    [
                        "#!/bin/sh",
                        "set -eu",
                        f"RECOVERY_ENTRYPOINT='{recovery}'",
                        f"GUARDIAN_LOG='{log_path}'",
                        f"BASE_UPDATE_STATE_DIR='{root / 'state' / 'base-update'}'",
                        "RELAUNCH_LIMIT=3",
                        f"SUPERVISOR_PID_FILE='{root / 'supervisor.pid'}'",
                        f"GUARDIAN_PID_FILE='{root / 'guardian.pid'}'",
                        "HOST_POWER_REQUEST='unused'",
                        'log() { echo "$*" >> "$GUARDIAN_LOG"; }',
                        "terminate_supervisor() { :; }",
                        "stop_acpi_button_listener() { :; }",
                        "close_host_power_channel() { :; }",
                        function,
                        'fail_closed "test failure"',
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            process = subprocess.Popen(
                ["/bin/sh", str(harness)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            try:
                time.sleep(7.5)
                self.assertIsNone(process.poll(), "PID1 exited the fail-closed loop")
                calls = (
                    len(marker.read_text(encoding="utf-8").splitlines())
                    if marker.exists()
                    else 0
                )
                self.assertEqual(calls, 3)
                self.assertIn(
                    "fail-closed recovery round budget exhausted",
                    log_path.read_text(encoding="utf-8"),
                )
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)


class SupervisorRelaunchDepthTests(unittest.TestCase):
    def run_fail_closed(self, root: Path, depth: str | None):
        text = SUPERVISOR.read_text(encoding="utf-8")
        function = extract_function(text, "fail_closed")
        marker = root / "depth.txt"
        recovery = root / "recovery-entrypoint"
        recovery.write_text(
            "#!/bin/sh\n"
            "printf '%s' \"${ORDAX_GUARDIAN_RELAUNCH_DEPTH:-unset}\" > '"
            + str(marker)
            + "'\n",
            encoding="utf-8",
        )
        recovery.chmod(0o755)
        harness = root / "sup-fail-closed.sh"
        harness.write_text(
            "\n".join(
                [
                    "RECOVERY_ENTRYPOINT='" + str(recovery) + "'",
                    "log() { :; }",
                    "stop_surface() { :; }",
                    function,
                    'fail_closed "test reason"',
                    "",
                ]
            ),
            encoding="utf-8",
        )
        env = dict(os.environ)
        if depth is None:
            env.pop("ORDAX_GUARDIAN_RELAUNCH_DEPTH", None)
        else:
            env["ORDAX_GUARDIAN_RELAUNCH_DEPTH"] = depth
        completed = subprocess.run(
            ["/bin/sh", str(harness)],
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        return marker.read_text(encoding="utf-8")

    def test_recovery_exec_increments_relaunch_depth(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(self.run_fail_closed(Path(temporary), "2"), "3")

    def test_recovery_exec_depth_defaults_and_sanitizes(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(self.run_fail_closed(Path(temporary), None), "1")
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(self.run_fail_closed(Path(temporary), "abc"), "1")


class StaticContractPins(unittest.TestCase):
    def test_piece_a_pins(self):
        text = ENTRYPOINT.read_text(encoding="utf-8")
        body = extract_function(text, "write_base_update_heartbeat")
        self.assertIn('[ ! -e "$BASE_ACTIVE_RECORD_FILE" ]', body)
        self.assertIn("no active-slot record (pre-promotion boot)", body)
        self.assertEqual(
            text.count(
                'log "promoted base heartbeat rejected unverifiable active-slot record"'
            ),
            1,
        )

    def test_piece_b_pins(self):
        text = SUPERVISOR.read_text(encoding="utf-8")
        body = extract_function(text, "supervisor_heartbeat")
        self.assertIn('bb mkdir -p "$UPDATE_RUN_DIR"', body)
        self.assertIn("publish failed at step", body)
        self.assertEqual(
            text.count(
                'fail_closed "supervisor liveness checkpoint could not be published"'
            ),
            4,
        )

    def test_piece_c_pins(self):
        text = ENTRYPOINT.read_text(encoding="utf-8")
        self.assertIn(
            "SUPERVISOR_STARTUP_GRACE_SECONDS=${ORDAX_SUPERVISOR_STARTUP_GRACE_SECONDS:-120}",
            text,
        )
        self.assertIn("supervisor_beat_present()", text)
        self.assertIn(
            "$((started_at + SUPERVISOR_STARTUP_GRACE_SECONDS))", text
        )
        self.assertIn("supervisor heartbeat never published within", text)
        # The stale verdict still exists exactly once, behind the beat check.
        self.assertEqual(text.count("supervisor heartbeat stale for"), 1)
        self.assertLess(
            text.index("if ! supervisor_beat_present"),
            text.index("supervisor heartbeat stale for"),
        )

    def test_piece_d_pins(self):
        entrypoint = ENTRYPOINT.read_text(encoding="utf-8")
        body = extract_function(entrypoint, "fail_closed")
        self.assertIn("recovery_round_limit", body)
        self.assertIn("fail-closed recovery round budget exhausted", body)
        supervisor = SUPERVISOR.read_text(encoding="utf-8")
        sup_body = extract_function(supervisor, "fail_closed")
        self.assertIn(
            "ORDAX_GUARDIAN_RELAUNCH_DEPTH=$((relaunch_depth + 1))", sup_body
        )
        self.assertIn('exec "$RECOVERY_ENTRYPOINT"', sup_body)


class FirstCheckClockJumpTests(unittest.TestCase):
    """The network sets the clock before the Guardian looks for the first time."""

    def run_first_check(self, start: int, beat: int, now: int) -> str:
        text = ENTRYPOINT.read_text(encoding="utf-8")
        opening = text[text.index("    started_at=$(epoch_now)\n    stale_restart=0"):text.index("    while is_pid \"$SUPERVISOR_PID\"")]
        check = text[text.index("        # A wall-clock jump far beyond"):text.index("        heartbeat=$(state_epoch)")]
        script = "\n".join([
            "STALE_SECONDS=120 CHECK_INTERVAL=5 SUPERVISOR_STARTUP_GRACE_SECONDS=120 RESUME_GRACE_UNTIL=0 LAST_GUARDIAN_NOW=0 clock=" + str(start),
            "epoch_now() { echo $clock; }",
            "log() { echo \"$*\"; }",
            "terminate_supervisor() { :; }",
            "supervisor_beat_present() { return 0; }",
            "state_epoch() { echo " + str(beat) + "; }",
            opening, "now=" + str(now), "for round in 1; do", check, verdict_segment(text), "done"])
        return subprocess.run(["sh", "-eu", "-c", script], capture_output=True, text=True, check=True, timeout=30).stdout

    def test_a_late_clock_does_not_restart_the_screen(self):
        for start in (1451606463, 1798474021):
            self.assertNotIn("stale for", self.run_first_check(start, 1798474021, 1798474773))

    def test_a_silent_supervisor_is_still_restarted(self):
        self.assertIn("stale for 121s", self.run_first_check(1798474000, 1798474000, 1798474121))


if __name__ == "__main__":
    unittest.main()

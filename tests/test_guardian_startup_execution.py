#!/usr/bin/env python3
"""Executable proof of the Guardian startup segment.

F387 named the gap: no test EXECUTED the startup segment of
system/entrypoint (prepare_host_power_channel ->
ensure_acpi_button_listener -> write_pid -> log "guardian started" ->
ensure_base_boot_id -> write_base_update_heartbeat -> supervisor
loop), so the device failure of 15/12/2026 -- PID 1 exiting with
status 1 on its first boot, right after the ACPI listener line -- was
invisible to the whole Guardian test mesh.

This test extracts the real startup lines and the real helper
functions from system/entrypoint and runs them under `set -eu` with
an EXIT trap mirroring pid1_exit_guard, against a first-boot fixture
(empty state, cmdline without ordax.base_slot/ordax.base_candidate,
the owner-development day profile). Dependencies the segment calls
but that own subprocesses or hardware (the power-channel FIFO, the
ACPI listener process, the runtime source resolver) are doubled;
everything the segment itself decides -- the pid record, the started
line, the boot id, the heartbeat call -- runs the real code (busybox
prefix stripped, the same device as the post-promotion heartbeat
tests). The doubled ACPI listener emits the real success line of
system/entrypoint:892 so the log sequence matches the device.

Variants:
- healthy first boot: startup completes, the pid is recorded,
  "guardian started" is logged, a 32-hex boot id is created and no
  base heartbeat is published (the cmdline names no slot/candidate);
- forced guardian.pid write failure: the accounting write must not
  kill PID 1 -- startup completes and "guardian started" is logged.
  Against the pre-F385 entrypoint this variant reproduces the device
  signature: the ACPI line followed directly by "unexpected Guardian
  PID1 exit status=N" and no "guardian started" (N is the failing
  command's status; dash reports 2 for a failed redirection where
  the device BusyBox printf/mv report 1 -- same class, same trap);
- a guarded gate (ensure_base_boot_id) forced to fail still fails
  closed with its own message: the fail-soft guards did not loosen
  any real gate.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "system" / "entrypoint"

SOURCE_SHA = "b" * 40
ACPI_LINE = (
    "physical ACPI power button and lid close now route to "
    "Guardian power authority"
)


def extract_function(text: str, name: str) -> str:
    body = text.split(name + "() {", 1)[1].split("\n}", 1)[0]
    return name + "() {" + body + "\n}"


def extract_startup_segment(text: str) -> str:
    lines = text.splitlines()
    start = next(
        index
        for index, line in enumerate(lines)
        if line.startswith("prepare_host_power_channel || fail_closed")
    )
    end = next(
        index
        for index in range(start, len(lines))
        if lines[index].strip().startswith("write_base_update_heartbeat")
    )
    segment = "\n".join(lines[start : end + 1])
    # Sanity: the extraction must be the whole startup window, in
    # order -- never a paraphrase of it.
    for needle in (
        "ensure_acpi_button_listener",
        'write_pid "$GUARDIAN_PID_FILE"',
        'log "guardian started pid=$$"',
        "ensure_base_boot_id || fail_closed",
    ):
        assert needle in segment, needle
    return segment


class GuardianStartupExecutionTests(unittest.TestCase):
    def setUp(self):
        self.entrypoint_text = ENTRYPOINT.read_text(encoding="utf-8")

    def run_startup(
        self,
        root: Path,
        *,
        pid_in_missing_dir: bool = False,
        boot_id_in_missing_dir: bool = False,
    ):
        run_dir = root / "run" / "ordax-update"
        run_dir.mkdir(parents=True)
        state_dir = root / "state"
        cmdline = root / "cmdline"
        cmdline.write_text("console=tty0 ordax.mode=normal\n", encoding="utf-8")
        guardian_log = run_dir / "guardian.log"
        marker = root / "marker"
        pid_file = (
            run_dir / "missing" / "guardian.pid"
            if pid_in_missing_dir
            else run_dir / "guardian.pid"
        )
        boot_id_file = (
            run_dir / "missing" / "base-boot-id"
            if boot_id_in_missing_dir
            else run_dir / "base-boot-id"
        )
        functions = "\n".join(
            extract_function(self.entrypoint_text, name)
            for name in (
                "log",
                "write_pid",
                "is_sha",
                "cmdline_value",
                "promoted_base_release_sha",
                "ensure_base_boot_id",
                "write_base_update_heartbeat",
            )
        )
        # On device every helper below is a busybox applet; the used
        # applets (date, cat, sed, stat, tr, od, mkdir, chmod, mv)
        # behave identically in their coreutils form here.
        functions = functions.replace("/bin/busybox ", "")
        harness = "\n".join(
            [
                "set -eu",
                "UPDATE_RUN_DIR=" + str(run_dir),
                "GUARDIAN_LOG=" + str(guardian_log),
                "GUARDIAN_PID_FILE=" + str(pid_file),
                "BASE_BOOT_ID_FILE=" + str(boot_id_file),
                "BASE_UPDATE_STATE_DIR=" + str(state_dir / "base-update"),
                "BASE_HEARTBEAT_FILE=$BASE_UPDATE_STATE_DIR/base-heartbeat.json",
                "BASE_ACTIVE_RECORD_FILE="
                + str(state_dir / "base" / "active-slot.json"),
                "CMDLINE_FILE=" + str(cmdline),
                "MARKER=" + str(marker),
                # Mirror of pid1_exit_guard (system/entrypoint:1294):
                # any unexpected exit is converted into the fail-closed
                # signature line in the Guardian log, with the failing
                # command's status preserved as the process status.
                "pid1_exit_guard() {",
                "    status=$?",
                "    trap - EXIT",
                '    if [ "$status" -ne 0 ]; then',
                "        printf '%s ordax-guardian: %s\\n' "
                '"$(date -u \'+%Y-%m-%dT%H:%M:%SZ\' 2>/dev/null || printf unknown)" '
                '"unexpected Guardian PID1 exit status=$status" '
                '>>"$GUARDIAN_LOG" || true',
                "    fi",
                '    exit "$status"',
                "}",
                "trap pid1_exit_guard EXIT",
                functions,
                # Doubles for dependencies that own subprocesses or
                # hardware. fail_closed mirrors the real one: it
                # disarms the EXIT trap first, so a guarded gate never
                # produces the unexpected-exit signature.
                "prepare_host_power_channel() { return 0; }",
                'ensure_acpi_button_listener() { log "' + ACPI_LINE + '"; }',
                "ensure_thermal_guard() { :; }",
                "fail_closed() {",
                "    trap - EXIT",
                '    printf \'%s\\n\' "FAIL-CLOSED: $1" >>"$MARKER"',
                "    exit 99",
                "}",
                "runtime_source_sha() { printf '%s' '" + SOURCE_SHA + "'; }",
                extract_startup_segment(self.entrypoint_text),
                'printf \'%s\\n\' "STARTUP-SURVIVED" >>"$MARKER"',
                "",
            ]
        )
        script = root / "startup-harness.sh"
        script.write_text(harness, encoding="utf-8")
        completed = subprocess.run(
            ["sh", str(script)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        log_text = (
            guardian_log.read_text(encoding="utf-8")
            if guardian_log.exists()
            else ""
        )
        marker_text = marker.read_text(encoding="utf-8") if marker.exists() else ""
        return completed, log_text, marker_text, run_dir

    def test_healthy_first_boot_startup_completes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            completed, log_text, marker_text, run_dir = self.run_startup(root)

            self.assertEqual(completed.returncode, 0, completed.stderr + log_text)
            self.assertIn("STARTUP-SURVIVED", marker_text)
            self.assertNotIn("FAIL-CLOSED", marker_text)
            self.assertIn(ACPI_LINE, log_text)
            self.assertIn("guardian started pid=", log_text)
            self.assertNotIn("unexpected Guardian PID1 exit status", log_text)

            pid_file = run_dir / "guardian.pid"
            self.assertTrue(pid_file.exists())
            self.assertTrue(
                pid_file.read_text(encoding="utf-8").strip().isdecimal()
            )

            boot_id = (run_dir / "base-boot-id").read_text(encoding="utf-8").strip()
            self.assertIsNotNone(re.fullmatch(r"[0-9a-f]{32}", boot_id))

            # The cmdline names no slot/candidate: no base heartbeat
            # may be published on a first boot.
            self.assertFalse(
                (root / "state" / "base-update" / "base-heartbeat.json").exists()
            )

    def test_guardian_pid_write_failure_does_not_kill_startup(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            completed, log_text, marker_text, run_dir = self.run_startup(
                root, pid_in_missing_dir=True
            )

            self.assertEqual(completed.returncode, 0, completed.stderr + log_text)
            self.assertIn("STARTUP-SURVIVED", marker_text)
            self.assertNotIn("FAIL-CLOSED", marker_text)
            self.assertIn(ACPI_LINE, log_text)
            self.assertIn("guardian pid file could not be recorded", log_text)
            self.assertIn("guardian started pid=", log_text)
            self.assertNotIn("unexpected Guardian PID1 exit status", log_text)
            # Startup continued past the failed accounting write.
            boot_id = (run_dir / "base-boot-id").read_text(encoding="utf-8").strip()
            self.assertIsNotNone(re.fullmatch(r"[0-9a-f]{32}", boot_id))

    def test_guarded_boot_id_gate_still_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            completed, log_text, marker_text, _run_dir = self.run_startup(
                root, boot_id_in_missing_dir=True
            )

            self.assertEqual(completed.returncode, 99, completed.stderr + log_text)
            self.assertIn(
                "FAIL-CLOSED: boot session id could not be initialized",
                marker_text,
            )
            self.assertNotIn("STARTUP-SURVIVED", marker_text)
            # The gate is after the started line, and a guarded failure
            # never produces the unexpected-exit signature.
            self.assertIn("guardian started pid=", log_text)
            self.assertNotIn("unexpected Guardian PID1 exit status", log_text)


if __name__ == "__main__":
    unittest.main()

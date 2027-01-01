#!/usr/bin/env python3
"""Validate Owner USB power is gated by quiescence + durable sync, never mount guesses."""

from pathlib import Path
import os
import subprocess
import time
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUARDIAN = ROOT / "system/entrypoint"


def function_source(text, name):
    anchor = f"{name}() {{\n"
    assert text.count(anchor) == 1
    return anchor + text.split(anchor, 1)[1].split("\n}\n", 1)[0] + "\n}\n"


class OwnerUsbDurablePowerTransitionTests(unittest.TestCase):
    def test_all_persistent_agent_idle_children_close_rootfs_log_fds(self):
        # The real QEMU ACPI proof exposed busybox sleep descendants whose
        # stdout/stderr still held / (root ext4) writable after the parent
        # telemetry/rescue agents were terminated. Closing only the parent
        # does not close the child FDs. Keep agent status logging persistent,
        # but idle descendants must never inherit persistent launcher logs.
        for source_path, interval in (
            ("system/services/telemetry/base-agent.sh", "interval"),
            ("system/rescue/agent.sh", "INTERVAL"),
            ("system/services/base-update/agent.sh", "INTERVAL"),
        ):
            with self.subTest(agent=source_path):
                source = (ROOT / source_path).read_text(encoding="utf-8")
                subprocess.run(["/bin/sh", "-n", str(ROOT / source_path)], check=True)
                expected = (
                    f'/bin/busybox sleep "${interval}" '
                    '</dev/null >/dev/null 2>&1'
                )
                self.assertIn(expected, source)
                self.assertEqual(source.count(expected), 1)
                # Exercise the exact shell FD redirection on a harmless
                # disposable log, without a USB, ext4 remount or privileged
                # test. The only substitution is sleep's binary so this test
                # works on hosts without BusyBox installed.
                command = expected.replace("/bin/busybox sleep", "/bin/sleep")
                with tempfile.TemporaryDirectory(prefix="ordax-power-idle-fd-") as temp:
                    logfile = Path(temp) / "agent-persistent.log"
                    with logfile.open("wb") as log:
                        proc = subprocess.Popen(
                            ["/bin/sh", "-c", f"{interval}=30; {command}"],
                            stdin=subprocess.DEVNULL,
                            stdout=log, stderr=log,
                            start_new_session=True,
                        )
                        try:
                            deadline = time.monotonic() + 3
                            observed = False
                            while time.monotonic() < deadline:
                                if proc.poll() is not None:
                                    self.fail(f"idle child exited early: {proc.returncode}")
                                fd1 = Path(f"/proc/{proc.pid}/fd/1")
                                fd2 = Path(f"/proc/{proc.pid}/fd/2")
                                if fd1.exists() and fd2.exists():
                                    if os.readlink(fd1) == "/dev/null" and os.readlink(fd2) == "/dev/null":
                                        observed = True
                                        break
                                time.sleep(0.05)
                            self.assertTrue(observed, f"idle child inherits persistent log FDs: {source_path}")
                        finally:
                            proc.terminate()
                            proc.wait(timeout=5)


    @unittest.skipUnless(Path("/proc/self/stat").exists(), "Linux /proc required")
    def test_guardian_reaps_isolated_agent_orphan_with_rootfs_log_fd(self):
        # Reproduce the QEMU EBUSY: a persistent agent shell spawns a child
        # that survives TERM and inherits FD2 open for writing on ext4.
        # The Guardian must quiesce that exact setsid session, not merely the
        # PID from agent.pid, before it may attempt the read-only seal.
        import shutil
        import signal

        if not shutil.which("setsid"):
            self.skipTest("setsid unavailable")
        source = GUARDIAN.read_text(encoding="utf-8")
        functions = "\n".join(function_source(source, name) for name in (
            "is_pid", "supervisor_process_active", "pid_matches_path",
            "persistent_agent_isolated_session", "persistent_agent_session_active",
            "terminate_persistent_agent",
        ))
        # Use host coreutils instead of the embedded BusyBox binary, keeping
        # the exact production shell functions and signal/session decisions.
        functions = (functions.replace("/bin/busybox awk", "/usr/bin/awk")
                              .replace("/bin/busybox tr", "/usr/bin/tr")
                              .replace("/bin/busybox sleep", "/bin/sleep"))
        with tempfile.TemporaryDirectory(prefix="ordax-agent-session-fd-") as folder:
            root = Path(folder)
            agent = root / "agent.sh"
            pidfile = root / "agent.pid"
            childfile = root / "child.pid"
            logfile = root / "agent.log"
            agent.write_text(
                '#!/bin/sh\n'
                'printf "%s\\n" "$$" >"$PIDFILE"\n'
                '( trap "" TERM; while :; do /bin/sleep 1; done ) &\n'
                'printf "%s\\n" "$!" >"$CHILD"\n'
                'wait\n',
                encoding="utf-8",
            )
            agent.chmod(0o700)
            with logfile.open("ab") as log:
                process = subprocess.Popen(
                    ["setsid", "/bin/sh", str(agent)],
                    env={**os.environ, "PIDFILE": str(pidfile), "CHILD": str(childfile)},
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                )
                try:
                    deadline = time.monotonic() + 4
                    while time.monotonic() < deadline and not childfile.exists():
                        time.sleep(0.05)
                    self.assertTrue(childfile.exists(), "agent child not started")
                    child_pid = int(childfile.read_text(encoding="utf-8").strip())
                    self.assertEqual(int(pidfile.read_text(encoding="utf-8").strip()), process.pid)
                    self.assertEqual(os.getsid(child_pid), process.pid)
                    self.assertEqual(os.getpgid(child_pid), process.pid)
                    self.assertEqual(os.readlink(f"/proc/{child_pid}/fd/2"), str(logfile))
                    shell = "\n".join([
                        "set -eu",
                        'log() { printf "%s\\n" "$*" >&2; }',
                        functions,
                        f'terminate_persistent_agent "{pidfile}" "{agent}" "test agent"',
                    ])
                    result = subprocess.run(
                        ["/bin/sh", "-c", shell], capture_output=True, text=True, timeout=14,
                    )
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertFalse(pidfile.exists())
                    stat_path = Path(f"/proc/{child_pid}/stat")
                    if stat_path.exists():
                        state = stat_path.read_text(encoding="utf-8").rsplit(") ", 1)[1].split()[0]
                        self.assertIn(state, ("Z", "X"), "orphan still holds writable FD2")
                finally:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    process.wait(timeout=5)

    def test_base_update_aura_child_remains_owned_during_usb_shutdown(self):
        # The Owner USB safety patch must not replace or regress the single
        # canonical Base Update agent when Aura is updated on main. The agent
        # terminates its Aura child before closing its own rootfs-backed logs;
        # meanwhile its idle sleep children must keep independent null FDs.
        source = (ROOT / "system/services/base-update/agent.sh").read_text(encoding="utf-8")
        self.assertEqual(source.count("stop_aura_worker() {"), 1)
        self.assertEqual(source.count("launch_optional_aura_worker() {"), 1)
        self.assertEqual(source.splitlines().count("    launch_optional_aura_worker"), 1)
        self.assertEqual(source.count("reconcile_optional_aura_worker() {"), 1)
        self.assertEqual(source.splitlines().count("        reconcile_optional_aura_worker"), 1)
        self.assertLess(
            source.rindex(
                "prepare_dev_base_postboot_promotion\n"
                "            prepare_dev_base_postboot_confirmation\n"
                "            prune_dev_bases\n"
                "        fi"),
            source.rindex("reconcile_optional_aura_worker\n    else"),
        )
        self.assertIn('if base_update_priority_pending; then\n            stop_aura_worker', source)
        self.assertEqual(source.count("trap stop_aura_worker EXIT"), 1)
        for signal, code in (("TERM", 143), ("INT", 130), ("HUP", 129)):
            self.assertIn(f"trap 'stop_aura_worker; exit {code}' {signal}", source)
        self.assertIn('AURA_WORKER_PID=$!', source)
        self.assertIn('/bin/busybox sleep "$INTERVAL" </dev/null >/dev/null 2>&1', source)

    def test_owner_usb_contract_and_profile_isolation(self):
        source = GUARDIAN.read_text(encoding="utf-8")
        subprocess.run(["/bin/sh", "-n", str(GUARDIAN)], check=True)
        transition = function_source(source, "perform_host_power_transition")
        self.assertIn('[ "$DISTRIBUTION_PROFILE" = "owner-development" ] && [ "$PRODUCT_MODE" = "usb" ]', transition)
        self.assertIn("if ! quiesce_supervisor_for_power_transition; then", transition)
        self.assertIn("if ! terminate_persistent_host_agents; then", transition)
        self.assertIn("if ! /bin/busybox sync", transition)
        self.assertIn('record_host_power_stage root-readonly', transition)
        self.assertIn("owner_usb_seal_root_for_power", transition)
        self.assertIn("owner_usb_restore_root_after_abort", transition)
        self.assertIn('record_owner_usb_seal_failure_detail "$failed_seal_stage"', transition)
        self.assertLess(
            transition.index("owner_usb_restore_root_after_abort"),
            transition.index('record_owner_usb_seal_failure_detail "$failed_seal_stage"'),
        )
        self.assertIn("owner_usb_all_root_mounts_read_only", source)
        self.assertIn("owner_usb_auxiliary_partitions_quiesced", source)
        self.assertIn("if ! remount_root_read_only_for_power; then", transition)
        self.assertIn("if ! root_filesystem_is_read_only; then", transition)
        self.assertIn("if remount_root_read_write_after_power_abort; then", transition)
        self.assertIn("restore_runtime_after_power_failure", transition)
        self.assertLess(
            transition.index("quiesce_supervisor_for_power_transition"),
            transition.index("terminate_persistent_host_agents"),
        )
        self.assertLess(
            transition.index("terminate_persistent_host_agents"),
            transition.index('record_host_power_stage filesystem-sync'),
        )
        self.assertLess(
            transition.index('record_host_power_stage filesystem-sync'),
            transition.index('/bin/busybox poweroff -f'),
        )

    def _run_simulated_transition(self, profile, mode, *, sync_fails=False, agents_fail=False, seal_fails=False):
        """Execute the Guardian's actual function; replace only external effects."""
        with tempfile.TemporaryDirectory(prefix="ordax-owner-shutdown-gate-") as temp:
            source = GUARDIAN.read_text(encoding="utf-8")
            transition = function_source(source, "perform_host_power_transition")
            transition = transition.replace("/bin/busybox sync", "busybox_mock sync")
            transition = transition.replace("/bin/busybox poweroff -f", "busybox_mock poweroff -f")
            transition = transition.replace("/bin/busybox reboot -f", "busybox_mock reboot -f")
            transition = transition.replace("if [ -w /proc/sysrq-trigger ]; then", "if false; then")
            script = "\n".join([
                "set -u",
                'log() { printf "log\\n" >>"$TRACE"; }',
                'record_host_power_stage() { printf "stage:%s\\n" "$1" >>"$TRACE"; }',
                'quiesce_supervisor_for_power_transition() { echo quiesced >>"$TRACE"; }',
                'stop_acpi_button_listener() { echo acpi-stopped >>"$TRACE"; }',
                'terminate_persistent_host_agents() { echo agents-stopped >>"$TRACE"; [ "$AGENT_FAIL" != 1 ]; }',
                'remount_root_read_only_for_power() { echo readonly-remount >>"$TRACE"; return 1; }',
                'owner_usb_seal_root_for_power() { OWNER_USB_SEAL_FAILURE_STAGE=superblock-remount; echo owner-usb-seal >>"$TRACE"; [ "$SEAL_FAIL" != 1 ]; }',
                'record_owner_usb_seal_failure_detail() { printf "detail:%s\\n" "$1" >>"$TRACE"; }',
                'owner_usb_restore_root_after_abort() { echo owner-usb-restore >>"$TRACE"; return 0; }',
                'root_filesystem_is_read_only() { echo readonly-proof >>"$TRACE"; return 0; }',
                'remount_root_read_write_after_power_abort() { echo readonly-reversal >>"$TRACE"; return 0; }',
                'restore_runtime_after_power_failure() { printf "restored:%s\\n" "$3" >>"$TRACE"; return 1; }',
                'SYNC_CALLS=0',
                'busybox_mock() { printf "kernel-tool:%s\\n" "$1" >>"$TRACE"; if [ "$1" = sync ]; then SYNC_CALLS=$((SYNC_CALLS + 1)); [ "$SYNC_FAIL" = 1 ] && [ "$SYNC_CALLS" -eq 2 ] && return 1; fi; return 0; }',
                transition,
                "perform_host_power_transition shutdown || :",
            ])
            trace = Path(temp) / "trace"
            env = {
                **os.environ,
                "DISTRIBUTION_PROFILE": profile,
                "PRODUCT_MODE": mode,
                "GUARDIAN_LOG": str(Path(temp) / "guardian.log"),
                "POWER_LAST_FAILURE": str(Path(temp) / "last-failure"),
                "OWNER_USB_SEAL_DIAGNOSTIC": str(Path(temp) / "last-seal-diagnostic"),
                "TRACE": str(trace),
                "SYNC_FAIL": "1" if sync_fails else "0",
                "AGENT_FAIL": "1" if agents_fail else "0",
                "SEAL_FAIL": "1" if seal_fails else "0",
            }
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env=env, capture_output=True, text=True, timeout=8,
            )
            return result, trace.read_text(encoding="utf-8").splitlines()

    def test_owner_usb_kernel_handoff_requires_sealed_root_and_two_syncs(self):
        result, trace = self._run_simulated_transition("owner-development", "usb")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(trace.count("kernel-tool:sync"), 2)
        self.assertIn("kernel-tool:poweroff", trace)
        self.assertIn("restored:kernel-transition-returned", trace)
        self.assertIn("owner-usb-seal", trace)
        self.assertIn("owner-usb-restore", trace)
        self.assertFalse(any(item.startswith("detail:") for item in trace))
        self.assertLess(trace.index("owner-usb-seal"), trace.index("kernel-tool:poweroff"))
        self.assertNotIn("readonly-remount", trace)
        self.assertNotIn("readonly-proof", trace)
        self.assertNotIn("readonly-reversal", trace)
        self.assertLess(trace.index("quiesced"), trace.index("agents-stopped"))
        self.assertLess(trace.index("agents-stopped"), trace.index("kernel-tool:sync"))
        self.assertLess(trace.index("kernel-tool:sync"), trace.index("kernel-tool:poweroff"))

    def test_final_sync_failure_prevents_kernel_power_and_restores_surface(self):
        result, trace = self._run_simulated_transition(
            "owner-development", "usb", sync_fails=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("restored:sync-failed", trace)
        self.assertIn("owner-usb-restore", trace)
        self.assertNotIn("kernel-tool:poweroff", trace)

    def test_failed_usb_superblock_seal_prevents_forced_kernel_power(self):
        result, trace = self._run_simulated_transition(
            "owner-development", "usb", seal_fails=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("owner-usb-seal", trace)
        self.assertIn("owner-usb-restore", trace)
        self.assertIn("restored:remount-failed", trace)
        self.assertIn("detail:superblock-remount", trace)
        self.assertLess(trace.index("owner-usb-restore"), trace.index("detail:superblock-remount"))
        self.assertNotIn("kernel-tool:poweroff", trace)

    def test_unquiesced_agents_never_reach_final_sync_or_kernel_power(self):
        result, trace = self._run_simulated_transition(
            "owner-development", "usb", agents_fail=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("restored:host-agents-failed", trace)
        self.assertNotIn("kernel-tool:sync", trace)
        self.assertNotIn("kernel-tool:poweroff", trace)

    def test_stable_mvp_remains_readonly_gated(self):
        result, trace = self._run_simulated_transition("stable-mvp", "usb")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("readonly-remount", trace)
        self.assertIn("restored:remount-failed", trace)
        self.assertNotIn("kernel-tool:poweroff", trace)

    def test_non_usb_dev_is_not_authorized_for_usb_handoff(self):
        result, trace = self._run_simulated_transition("owner-development", "desktop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("readonly-remount", trace)
        self.assertNotIn("kernel-tool:poweroff", trace)

    def test_failed_seal_detail_records_only_bounded_numeric_errno_after_recovery(self):
        # Exercise the Guardian's real receipt writer without privileged mounts.
        source = GUARDIAN.read_text(encoding="utf-8")
        detail = function_source(source, "record_owner_usb_seal_failure_detail")
        detail = detail.replace("/bin/busybox awk", "awk")
        detail = detail.replace("/bin/busybox mv", "mv")
        detail = detail.replace("/bin/busybox sync", "true")
        with tempfile.TemporaryDirectory(prefix="ordax-power-seal-receipt-") as temp:
            root = Path(temp)
            info = root / "mountinfo"
            info.write_text("11 1 8:34 / / rw - ext4 /dev/sda2 rw\n", encoding="utf-8")
            detail = detail.replace("/proc/self/mountinfo", str(info))
            stderr = root / "helper.stderr"
            stderr.write_text(
                "ordax-usb-mountattr: superblock-ro target=/: Device or resource busy errno=16\n"
                "ordax-usb-mountattr: possible writer pid=123 fd=4 mount_id=11 comm=private\n",
                encoding="utf-8",
            )
            receipt = root / "last-seal-diagnostic"
            env = {
                **os.environ,
                "OWNER_USB_HELPER_ERROR": str(stderr),
                "OWNER_USB_SEAL_DIAGNOSTIC": str(receipt),
            }
            success = subprocess.run(
                ["sh", "-c", detail + "\nrecord_owner_usb_seal_failure_detail superblock-remount"],
                env=env, text=True, capture_output=True, check=False,
            )
            self.assertEqual(success.returncode, 0, success.stderr)
            data = receipt.read_text(encoding="utf-8")
            self.assertIn("schema=ordax.power-seal-diagnostic/1\n", data)
            self.assertIn("stage=superblock-remount\n", data)
            self.assertIn("errno=16\n", data)
            self.assertIn("mount_major_minor=8:34\n", data)
            self.assertIn("recovery=restored\n", data)
            self.assertNotIn("pid=", data)
            self.assertNotIn("Device or resource busy", data)
            self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)
            unknown = subprocess.run(
                ["sh", "-c", detail + "\nrecord_owner_usb_seal_failure_detail alias-discovery"],
                env=env, text=True, capture_output=True, check=False,
            )
            self.assertEqual(unknown.returncode, 0, unknown.stderr)
            self.assertIn("errno=unavailable\n", receipt.read_text(encoding="utf-8"))

    def test_mountattr_reports_stable_numeric_errno_for_power_diagnostics(self):
        source = (ROOT / "bootstrap/dev-base/ordax_usb_mountattr.c").read_text(encoding="utf-8")
        self.assertIn("strerror(failure_errno), failure_errno", source)
        self.assertIn("errno=%d", source)


if __name__ == "__main__":
    unittest.main()

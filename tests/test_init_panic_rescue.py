#!/usr/bin/env python3
"""Regression tests for the INIT-PANIC hardening (round 2).

PID 1 must fall into a rescue/maintenance shell instead of dying (kernel
panic) when an unguarded exec/mkdir fails, and boot diagnostics must be
mirrored to the physical display (/dev/tty0) without moving the serial
markers that tools/owner-usb-dev-image/prove_boot.py requires.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
INITRAMFS_INIT = ROOT / "bootstrap/initramfs/root/init"
DEV_INIT = ROOT / "bootstrap/dev-base/ordax-dev-init"
INITRAMFS_SOURCE = INITRAMFS_INIT.read_text(encoding="utf-8")
DEV_INIT_SOURCE = DEV_INIT.read_text(encoding="utf-8")


def _function_body(source: str, signature: str) -> str:
    token = signature + "() {\n"
    assert source.count(token) == 1, f"missing or duplicate function: {signature}"
    return token + source.split(token, 1)[1].split("\n}\n", 1)[0] + "\n}\n"


class InitPanicRescueTests(unittest.TestCase):
    def test_shell_sources_parse(self) -> None:
        for path in (INITRAMFS_INIT, DEV_INIT):
            subprocess.run(["/bin/sh", "-n", str(path)], check=True)
        if shutil.which("dash") is not None:
            for path in (INITRAMFS_INIT, DEV_INIT):
                subprocess.run(["dash", "-n", str(path)], check=True)

    def test_initramfs_initial_mkdir_is_guarded(self) -> None:
        self.assertIn(
            'mkdir -p /proc /sys /dev /run /ordax "$OWNER_ROOT_PROBE" "$OWNER_ESP_PROBE" ||\n'
            '    rescue "cannot create initramfs mountpoints"',
            INITRAMFS_SOURCE,
        )

    def test_initramfs_exit_trap_is_the_last_resort_net(self) -> None:
        self.assertIn(
            'trap \'rescue "initramfs init exited unexpectedly"\' EXIT',
            INITRAMFS_SOURCE,
        )
        self.assertLess(
            INITRAMFS_SOURCE.index("trap 'rescue"),
            INITRAMFS_SOURCE.index("mkdir -p /proc"),
        )
        body = _function_body(INITRAMFS_SOURCE, "rescue")
        self.assertIn("trap - EXIT", body)

    def test_initramfs_every_exec_has_a_fallback_line(self) -> None:
        lines = INITRAMFS_SOURCE.splitlines()
        for number, line in enumerate(lines):
            stripped = line.strip()
            if not stripped.startswith("exec "):
                continue
            following = ""
            for candidate in lines[number + 1:]:
                candidate = candidate.strip()
                if candidate == "" or candidate.startswith("#"):
                    continue
                following = candidate
                break
            self.assertIn(
                following.split(" ", 1)[0],
                ("rescue", "return", "exit"),
                f"exec without fallback at line {number + 1}: {line}",
            )

    def test_initramfs_rescue_mirrors_to_tty0(self) -> None:
        body = _function_body(INITRAMFS_SOURCE, "rescue")
        self.assertIn('say "ordax-initramfs: recuperacao local', body)
        say_body = _function_body(INITRAMFS_SOURCE, "say")
        self.assertIn("/dev/tty0", say_body)
        self.assertIn("|| true", say_body)

    def test_handoff_marker_is_byte_identical_on_stdout(self) -> None:
        self.assertIn('echo "ORDAX_OWNER_DEV_HANDOFF=READY"', INITRAMFS_SOURCE)
        self.assertLess(
            INITRAMFS_SOURCE.index('echo "ORDAX_OWNER_DEV_HANDOFF=READY"'),
            INITRAMFS_SOURCE.index("exec /sbin/ordax-dev-init"),
        )
        # stderr is redirected first (ci-fix): with >/dev/tty0 first, a
        # console this process cannot open reports the failed redirection
        # on the real stderr/serial log before 2>/dev/null applies.
        self.assertIn(
            'printf \'%s\\n\' "ORDAX_OWNER_DEV_HANDOFF=READY" 2>/dev/null >/dev/tty0 || true',
            INITRAMFS_SOURCE,
        )
        self.assertIn(
            'printf \'%s\\n\' "ORDAX_OWNER_DEV_HANDOFF=READY" 2>/dev/null >/dev/ttyS0 || true',
            INITRAMFS_SOURCE,
        )
        self.assertNotIn(
            '"ORDAX_OWNER_DEV_HANDOFF=READY" >/dev/tty0 2>/dev/null',
            INITRAMFS_SOURCE,
        )

    def test_dev_init_stage1_mkdir_is_guarded(self) -> None:
        # Fail-soft: stage-1 dirs are paperwork; a failed mkdir must never
        # drop PID 1 into maintenance (boot degrades and continues).
        self.assertIn(
            'mkdir -p "$WORKSPACE_DIR" "$STATE_DIR" "$NETWORK_STATE_DIR" /home /run /tmp /root 2>/dev/null || true',
            DEV_INIT_SOURCE,
        )
        self.assertNotIn(
            'maintenance_shell "cannot create stage-1 directories"',
            DEV_INIT_SOURCE,
        )

    def test_dev_init_exit_trap_is_the_last_resort_net(self) -> None:
        self.assertIn(
            'trap \'maintenance_shell "unexpected stage-1 exit"\' EXIT',
            DEV_INIT_SOURCE,
        )
        self.assertLess(
            DEV_INIT_SOURCE.index("trap 'maintenance_shell"),
            DEV_INIT_SOURCE.index('mkdir -p "$WORKSPACE_DIR"'),
        )
        body = _function_body(DEV_INIT_SOURCE, "maintenance_shell")
        self.assertIn("trap - EXIT", body)

    def test_dev_init_record_boot_handoff_never_kills_pid1(self) -> None:
        function = _function_body(DEV_INIT_SOURCE, "record_boot_handoff")
        helpers = _function_body(DEV_INIT_SOURCE, "say_err")
        function = function.replace("/bin/busybox date", "date")
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / "missing-state"
            script = helpers + function + "record_boot_handoff fast-graphical\n"
            env = os.environ.copy()
            env.update({
                "WORKTREE": temp,
                "BOOT_METRICS_FILE": str(state / "boot-last.tsv"),
            })
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("cannot stage boot metrics", result.stderr)

    def test_dev_init_record_boot_handoff_writes_three_column_metrics(self) -> None:
        function = _function_body(DEV_INIT_SOURCE, "record_boot_handoff")
        helpers = _function_body(DEV_INIT_SOURCE, "say_err")
        function = function.replace("/bin/busybox date", "date")
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / "state"
            state.mkdir()
            script = helpers + function + "record_boot_handoff fast-graphical\n"
            env = os.environ.copy()
            env.update({
                "WORKTREE": temp,
                "BOOT_METRICS_FILE": str(state / "boot-last.tsv"),
            })
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            content = (state / "boot-last.tsv").read_text(encoding="utf-8")
            fields = content.rstrip("\n").split("\t")
            self.assertEqual(len(fields), 3, content)
            self.assertEqual(fields[0], "fast-graphical")
            self.assertEqual(fields[1], "unknown")
            self.assertRegex(fields[2], r"^[0-9]+$")

    def test_dev_init_write_state_reports_failure_without_dying(self) -> None:
        function = _function_body(DEV_INIT_SOURCE, "write_state")
        with tempfile.TemporaryDirectory() as temp:
            missing = Path(temp) / "missing-dir" / "slot-a"
            script = function + 'write_state "$DEST" "abc"; echo "rc=$?"\n'
            env = os.environ.copy()
            env.update({"DEST": str(missing)})
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("rc=1", result.stdout)
            good = Path(temp) / "slot-a"
            env["DEST"] = str(good)
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("rc=0", result.stdout)
            self.assertEqual(good.read_text(encoding="utf-8"), "abc\n")

    def test_dev_init_no_literal_backslash_n_in_printf_formats(self) -> None:
        # A literal "\n" (backslash + n printed as text) comes from a
        # doubled backslash in the printf format string.
        self.assertNotIn("\\\\n", DEV_INIT_SOURCE)
        self.assertIn("Base activation stays blocked.\\n", DEV_INIT_SOURCE)
        self.assertIn("cannot mount UEFI efivarfs; Base activation stays blocked.\\n", DEV_INIT_SOURCE)

    def test_dev_init_dead_variables_removed(self) -> None:
        for dead in ("BOOT_STARTED_EPOCH", "BOOT_NETWORK_LOG"):
            self.assertNotIn(dead, DEV_INIT_SOURCE)
        # BOOT_REJECTED_FILE stays: it is only defined here, but the
        # definition is the shared state-file contract asserted by
        # test_dev_git_flow.py and used by ordax-pull, ordax-main-watch
        # and system/supervisor.
        self.assertIn("BOOT_REJECTED_FILE=$STATE_DIR/boot-rejected-commit", DEV_INIT_SOURCE)
        for live in ("BOOT_METRICS_FILE", "PINNED_FILE"):
            self.assertIn(live, DEV_INIT_SOURCE)

    def test_dev_init_rootfs_mkdirs_are_guarded(self) -> None:
        self.assertIn('mkdir -p "$ROOTFS_SELECTION_DIR" "$ROOTFS_VERSIONS_ROOT" ||', DEV_INIT_SOURCE)
        self.assertIn('mkdir -p "$ROOTFS_SELECTION_DIR" || return 1', DEV_INIT_SOURCE)
        self.assertIn('mkdir -p "$root/$shared" || return 1', DEV_INIT_SOURCE)

    def test_dev_init_switch_root_failure_returns_to_caller(self) -> None:
        body = _function_body(DEV_INIT_SOURCE, "activate_versioned_rootfs")
        tail = body.split('exec /bin/busybox switch_root "$root" /sbin/ordax-dev-init', 1)[1]
        self.assertIn("return 1", tail)

    def test_boot_timing_stages_written_in_order_and_fail_soft(self) -> None:
        # Initramfs buffers early stamps, flushes on root mount, then
        # appends; dev-init appends its stages and closes the record.
        for stage in ("initramfs_start", "usb_discovered", "root_mounted",
                      "surface_runtime_ready", "initramfs_handoff"):
            self.assertIn(stage, INITRAMFS_SOURCE)
        self.assertIn("ordax.boot-timing/1", INITRAMFS_SOURCE)
        self.assertLess(INITRAMFS_SOURCE.index("root_mounted"),
                        INITRAMFS_SOURCE.index("surface_runtime_ready"))
        for stage in ("dev_init_start", "rootfs_selected",
                      "checkout_verified", "network_hardware_init",
                      "surface_handoff"):
            self.assertIn(stage, DEV_INIT_SOURCE)
        # record_boot_handoff closes the timing record without ever
        # killing PID 1, even when the timing file is absent.
        function = _function_body(DEV_INIT_SOURCE, "record_boot_handoff")
        helpers = _function_body(DEV_INIT_SOURCE, "say_err")
        function = function.replace("/bin/busybox date", "date")
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / "state"
            state.mkdir()
            timing = state / "boot-timing.tsv"
            timing.write_text(
                "ordax.boot-timing/1\ninitramfs_start\t1.00\n",
                encoding="utf-8")
            script = helpers + function + "record_boot_handoff fast-graphical\n"
            env = os.environ.copy()
            env.update({
                "WORKTREE": temp,
                "BOOT_METRICS_FILE": str(state / "boot-last.tsv"),
                "BOOT_TIMING_FILE": str(timing),
            })
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            lines = timing.read_text(encoding="utf-8").splitlines()
            self.assertTrue(lines[-2].startswith("surface_handoff\t"), lines)
            self.assertRegex(
                lines[-1],
                r"^complete\tfast-graphical\tunknown\t[0-9]+$")
            # Missing timing file: still succeeds, creates nothing.
            env["BOOT_TIMING_FILE"] = str(state / "absent.tsv")
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env=env, capture_output=True, text=True, timeout=10,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((state / "absent.tsv").exists())

    def test_prove_boot_markers_intact_and_ordered(self) -> None:
        self.assertIn("ORDAX_OWNER_DEV_HANDOFF=READY", INITRAMFS_SOURCE)
        self.assertIn("OrdaX Development Base", DEV_INIT_SOURCE)
        self.assertIn("Base versionada conhecida como boa:", DEV_INIT_SOURCE)
        self.assertIn("Checkout local verificado:", DEV_INIT_SOURCE)
        self.assertLess(
            DEV_INIT_SOURCE.index("Base versionada conhecida como boa:"),
            DEV_INIT_SOURCE.index("OrdaX Development Base"),
        )
        self.assertLess(
            DEV_INIT_SOURCE.index("OrdaX Development Base"),
            DEV_INIT_SOURCE.index("Checkout local verificado:"),
        )

    def test_failed_exec_triggers_exit_trap_in_posix_shell(self) -> None:
        # Mechanism check for the EXIT-trap design: in dash, a failed exec
        # (even in a conditional) exits the shell instead of continuing,
        # so the post-exec fallback lines are belt-and-braces only.
        script = (
            'trap "echo RESCUED" EXIT\n'
            'exec /nonexistent-ordax-probe\n'
            'echo AFTER\n'
        )
        result = subprocess.run(
            ["/bin/sh", "-c", script],
            capture_output=True, text=True, timeout=10,
        )
        self.assertIn("RESCUED", result.stdout)
        self.assertNotIn("AFTER", result.stdout)
        self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()

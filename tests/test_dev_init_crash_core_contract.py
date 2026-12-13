#!/usr/bin/env python3
"""Crash core dumps in dev-init: both kernel knobs, PID 1 only.

Regression (issue #2613): a crashed WebKitWebProcess left no core
to symbolicate -- the inherited RLIMIT_CORE is 0 (no core is even
attempted) and the default core_pattern ("core", relative to the
process cwd) points into the read-only EROFS rootfs. dev-init now
sets both before any Surface starts. core_pattern is kernel-global,
so only the real boot PID 1 may write it, and the whole step is
fail-soft: a diagnostic nicety must never block a boot.
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
DEV_INIT = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(
    encoding="utf-8")


def _crash_block() -> str:
    match = re.search(
        r"CRASH_DIR=.*?enable_crash_core_dumps\(\) \{\n.*?\n\}\n",
        DEV_INIT, re.S)
    assert match, "crash core dump block missing"
    return match.group(0)


class DevInitCrashCoreContractTest(unittest.TestCase):
    def test_both_knobs_set_bounded_and_fail_soft(self) -> None:
        block = _crash_block()
        # Destination on the writable state partition, core-<pid>.
        self.assertIn("CRASH_DIR=$STATE_DIR/crash", block)
        self.assertIn('"$CRASH_DIR/core-%p"', block)
        self.assertIn(
            "CORE_PATTERN_FILE="
            "${ORDAX_CORE_PATTERN_FILE:-/proc/sys/kernel/core_pattern}",
            block)
        # 512 MiB cap in the 512-byte blocks ulimit -c counts.
        self.assertIn("CORE_LIMIT_BLOCKS=1048576", block)
        self.assertIn('ulimit -c "$CORE_LIMIT_BLOCKS"', block)
        self.assertIn('mkdir -p "$CRASH_DIR"', block)
        # Every step fail-soft: this step must never fail the boot.
        self.assertEqual(block.count("|| return 0"), 3)

    def test_call_site_is_pid1_only_before_surface(self) -> None:
        gate = ('if [ "$boot_pid" -eq 1 ]; then\n'
                "    enable_crash_core_dumps || true\n"
                "fi")
        self.assertIn(gate, DEV_INIT)
        call_at = DEV_INIT.index("enable_crash_core_dumps || true")
        # After the boot PID is known and swap provisioning ran...
        self.assertLess(
            DEV_INIT.index("provision_swap_resume || true"), call_at)
        # ...and before any Surface launch path.
        self.assertLess(
            call_at, DEV_INIT.index("start_local_surface pinned-graphical"))

    def test_function_writes_pattern_and_creates_dir(self) -> None:
        block = _crash_block()
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            pattern = Path(tmp) / "core_pattern"
            script = (
                f"STATE_DIR={state}\n"
                f"ORDAX_CORE_PATTERN_FILE={pattern}\n"
                f"{block}"
                "enable_crash_core_dumps\n")
            result = subprocess.run(
                ["/bin/sh", "-c", script],
                env={"PATH": "/usr/bin:/bin"},
                capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(pattern.read_text(encoding="utf-8"),
                             f"{state}/crash/core-%p\n")
            self.assertTrue((state / "crash").is_dir())


if __name__ == "__main__":
    unittest.main()

"""Behavioral contract for the deferred hardware init (F2343/P2).

The audit (f2333 §3-P2) measured the hardware legs -- network
coldplug (ordax-network --init-hardware) plus the optional module
sweep -- at up to ~4.86s of the graphical boot's critical path,
although the local graphical path declares no network need. P2
moves them off that path: on the graphical paths dev-init now
launches initialize_hardware in background (launch_hardware_init)
concurrent with the Surface start and records an aggregate
verdict ("ready" / "degraded") in HARDWARE_READY_FILE;
await_hardware_ready is the bounded, fail-soft wait for that
verdict, used by the one shell point that needs the hardware
settled (the maintenance shell after a graphical session). The
recovery tail keeps the blocking initialize_hardware ahead of
the pull.

These tests extract the REAL functions from ordax-dev-init and
run them under /bin/sh with only the environment stubbed: a fake
ordax-network that logs its start/end to a sequence file and
sleeps/exits as told, a fake modprobe that logs, and stamp /
say_err sinks. They pin: the graphical launch does not wait (the
handoff marker lands between network-start and network-end), the
verdict is awaitable and resolves when the hardware finishes, a
network failure yields "degraded" with the failure still named
on stderr exactly as today, an await timeout degrades fail-soft
with a named warning while the background job still publishes
its verdict afterwards, a second launch is a no-op, and a stale
verdict is removed synchronously at launch.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV_INIT = ROOT / "bootstrap/dev-base/ordax-dev-init"

EXTRACTED = (
    "initialize_network_hardware",
    "initialize_optional_hardware",
    "initialize_hardware",
    "load_optional_module",
    "pci_display_gpu_present",
    "launch_hardware_init",
    "await_hardware_ready",
)


def shell_function(path: Path, name: str) -> str:
    text = path.read_text()
    start = text.index(f"{name}() {{")
    end = text.index("\n}\n", start)
    return text[start:end + 3]


def wait_for(predicate, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.1)
    return predicate()


class DeferredHardwareInitTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.state = base / "state"
        self.bin_dir = base / "bin"
        self.state.mkdir()
        self.bin_dir.mkdir()
        # F2353/P3: the optional leg's GPU gate probes this
        # sysroot; the fabricated one is empty, so the gate stays
        # closed here and the three GPU modules are skipped. This
        # suite's pins never covered GPU attempts (the P3 suite
        # covers the gate both ways); every other optional entry
        # still loads through the modprobe stub below.
        self.sys_root = base / "sys"
        (self.sys_root / "bus/pci/devices").mkdir(parents=True)
        self.seq = base / "sequence.log"
        self.stamps = base / "stamps.log"
        self.sayerr = base / "sayerr.log"
        self.stderr_file = base / "stderr.log"
        self.verdict = self.state / "boot-hardware-ready"
        network_stub = self.bin_dir / "ordax-network"
        network_stub.write_text(
            "#!/bin/sh\n"
            'if [ "${1:-}" = --saved-only ]; then printf \'saved-network\\n\' >>"$SEQ"; exit 1; fi\n'
            'printf \'network-start\\n\' >>"$SEQ"\n'
            'sleep "${NET_STUB_SLEEP:-0}"\n'
            'printf \'network-end\\n\' >>"$SEQ"\n'
            'exit "${NET_STUB_RC:-0}"\n'
        )
        network_stub.chmod(0o755)
        self.modprobe_stub = base / "modprobe-stub"
        self.modprobe_stub.write_text(
            "#!/bin/sh\n"
            'printf \'modprobe:%s\\n\' "$1" >>"$SEQ"\n'
            "exit 0\n"
        )
        self.modprobe_stub.chmod(0o755)
        bodies = "\n".join(shell_function(DEV_INIT, name) for name in EXTRACTED)
        self.prelude = (
            f'STATE_DIR="{self.state}"\n'
            f'BIN_DIR="{self.bin_dir}"\n'
            f'HARDWARE_READY_FILE="{self.verdict}"\n'
            "HARDWARE_INIT_LAUNCHED=0\n"
            "NETWORK_HARDWARE_FAILED=0\n"
            f'MODPROBE_BIN="{self.modprobe_stub}"\n'
            f'PCI_SYS_ROOT="{self.sys_root}"\n'
            "boot_timing_mark() {\n"
            '    printf \'%s\\n\' "$1" >>"$STAMPS"\n'
            "}\n"
            "say_err() {\n"
            '    printf \'%s\\n\' "$*" >>"$SAYERR"\n'
            "}\n"
            # In-process bb stand-in (same idiom as the boot
            # performance contract): drop the `timeout -k 1 3`
            # prefix load_optional_module asks for, run the rest.
            "bb() {\n"
            "    shift; shift; shift; shift\n"
            '    "$@"\n'
            "}\n"
            f"{bodies}\n"
        )

    def run_sh(self, body: str, extra_env: dict | None = None) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env.update({
            "SEQ": str(self.seq),
            "STAMPS": str(self.stamps),
            "SAYERR": str(self.sayerr),
        })
        if extra_env:
            env.update(extra_env)
        with open(self.stderr_file, "wb") as err:
            return subprocess.run(
                ["/bin/sh", "-c", self.prelude + body],
                env=env, stdout=subprocess.PIPE, stderr=err,
                text=True, timeout=60,
            )

    def sequence(self) -> list[str]:
        if not self.seq.exists():
            return []
        return self.seq.read_text().splitlines()

    def verdict_text(self) -> str:
        return self.verdict.read_text().strip()

    def test_graphical_launch_does_not_wait_for_hardware(self):
        result = self.run_sh(
            "launch_hardware_init\n"
            'printf \'handoff-called\\n\' >>"$SEQ"\n'
            "await_hardware_ready\n"
            'printf \'await-rc=%s\\n\' "$?"\n',
            {"NET_STUB_SLEEP": "3", "NET_STUB_RC": "0"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("await-rc=0", result.stdout)
        # The handoff marker lands while the network leg is still
        # sleeping: the Surface start does not wait for hardware.
        self.assertTrue(
            wait_for(lambda: "network-end" in self.sequence()),
            self.sequence(),
        )
        seq = self.sequence()
        self.assertIn("network-start", seq)
        # The discriminating order: had the launch been
        # synchronous, network-end would precede the handoff
        # marker. (network-start vs handoff-called is a scheduling
        # race by construction -- the forked child may not have
        # run yet when the parent continues -- so it is not
        # asserted.)
        self.assertLess(seq.index("handoff-called"), seq.index("network-end"))
        # The optional leg ran too, and both legs stamped in order.
        self.assertTrue(any(line.startswith("modprobe:") for line in seq), seq)
        self.assertEqual(self.verdict_text(), "ready")
        stamps = self.stamps.read_text().splitlines()
        self.assertLess(
            stamps.index("network_hardware_init"),
            stamps.index("optional_hardware_init"),
        )

    def test_network_failure_verdict_is_degraded_and_named(self):
        result = self.run_sh(
            "launch_hardware_init\n"
            "await_hardware_ready\n"
            'printf \'await-rc=%s\\n\' "$?"\n',
            {"NET_STUB_SLEEP": "0", "NET_STUB_RC": "1"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        # A degraded verdict still resolves the wait: completion
        # is the waitable fact; the failure itself stays named.
        self.assertIn("await-rc=0", result.stdout)
        self.assertEqual(self.verdict_text(), "degraded")
        self.assertIn(
            "OrdaX: Wi-Fi hardware init failed; "
            "local Surface can still start.",
            self.stderr_file.read_text(),
        )

    def test_await_timeout_degrades_fail_soft_and_verdict_still_lands(self):
        result = self.run_sh(
            "launch_hardware_init\n"
            "await_hardware_ready\n"
            'printf \'await-rc=%s\\n\' "$?"\n',
            {
                "NET_STUB_SLEEP": "8",
                "NET_STUB_RC": "0",
                "ORDAX_HARDWARE_READY_TIMEOUT_SECONDS": "5",
            },
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("await-rc=1", result.stdout)
        self.assertIn(
            "inicializacao de hardware nao concluiu em 5s",
            self.sayerr.read_text(),
        )
        # The waiter gave up; the job did not. Its verdict still
        # lands when the hardware finishes.
        self.assertTrue(
            wait_for(lambda: self.verdict.exists()
                     and self.verdict_text() == "ready", timeout=12),
        )

    def test_await_without_launch_returns_immediately(self):
        started = time.monotonic()
        result = self.run_sh(
            "await_hardware_ready\n"
            'printf \'await-rc=%s\\n\' "$?"\n',
        )
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("await-rc=0", result.stdout)
        self.assertLess(elapsed, 4)

    def test_second_launch_is_a_noop(self):
        result = self.run_sh(
            "launch_hardware_init\n"
            "launch_hardware_init\n"
            "await_hardware_ready\n"
            'printf \'await-rc=%s\\n\' "$?"\n',
            {"NET_STUB_SLEEP": "1", "NET_STUB_RC": "0"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("await-rc=0", result.stdout)
        self.assertEqual(self.sequence().count("network-start"), 1)
        # The unattended early join runs once and its failure is harmless.
        self.assertTrue(wait_for(lambda: self.sequence().count("saved-network") == 1))
        self.assertEqual(self.verdict_text(), "ready")

    def test_stale_verdict_is_removed_synchronously_at_launch(self):
        self.verdict.write_text("ready\n")
        result = self.run_sh(
            "launch_hardware_init\n",
            {"NET_STUB_SLEEP": "3", "NET_STUB_RC": "0"},
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        # The launch already returned and the job is still
        # sleeping: the stale verdict must be gone, not readable.
        self.assertFalse(self.verdict.exists())
        self.assertTrue(
            wait_for(lambda: self.verdict.exists()
                     and self.verdict_text() == "ready"),
        )


class DeferredHardwareInitSourceTest(unittest.TestCase):
    def test_graphical_sites_launch_recovery_stays_blocking(self):
        dev_init = DEV_INIT.read_text()
        for mode in ("pinned-graphical", "fast-graphical"):
            site = dev_init.index(f"start_local_surface {mode}")
            window = dev_init[max(0, site - 200):site]
            self.assertIn("launch_hardware_init", window)
            self.assertNotIn("initialize_hardware", window)
        recovery = dev_init[
            dev_init.index("record_boot_handoff recovery-no-checkout"):]
        self.assertLess(
            recovery.index("\ninitialize_hardware\n"),
            recovery.index('"$BIN_DIR/ordax-pull"'),
        )
        self.assertNotIn("launch_hardware_init", recovery)

    def test_surface_settles_hardware_before_maintenance_shell(self):
        surface = shell_function(DEV_INIT, "start_local_surface")
        self.assertIn("await_hardware_ready || true", surface)
        self.assertLess(
            surface.index("await_hardware_ready || true"),
            surface.rindex("maintenance_shell"),
        )
        nonempty = [
            line for line in surface.splitlines()
            if line.strip() and line.strip() != "}"
        ]
        self.assertEqual(nonempty[-1].strip(), "maintenance_shell")

    def test_launch_delegates_and_network_leg_records_failure(self):
        launch = shell_function(DEV_INIT, "launch_hardware_init")
        self.assertIn("initialize_hardware", launch)
        self.assertIn('"$HARDWARE_READY_FILE.tmp.$$"', launch)
        network = shell_function(DEV_INIT, "initialize_network_hardware")
        self.assertIn("NETWORK_HARDWARE_FAILED=1", network)
        self.assertIn(
            "Wi-Fi hardware init failed; local Surface can still start.",
            network,
        )


if __name__ == "__main__":
    unittest.main()

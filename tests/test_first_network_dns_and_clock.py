"""First real notebook boot: IP but no DNS, and a clock stuck in 2015.

The resolver adapter used util-linux's `flock -w`; the Base ships BusyBox
flock, which rejects it, so no DHCP lease ever published its nameservers.
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / "bootstrap/dev-base/ordax-resolvconf"
SURFACE = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")

# Same option set as BusyBox 1.38: flock [-sxun] FD
BUSYBOX_FLOCK = """#!/bin/sh
case "$1" in -n|-u|-s|-x) ;; *) echo "flock: unrecognized option: $1" >&2; exit 1 ;; esac
[ "$1" = -n ] && [ -f "$BUSY" ] && { rm "$BUSY"; exit 1; }
exit 0
"""


class ResolverLockTests(unittest.TestCase):
    def test_dhcp_dns_is_published_with_busybox_flock_even_after_contention(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "run").mkdir()
            (root / "bin").mkdir()
            flock = root / "bin/flock"
            flock.write_text(BUSYBOX_FLOCK, encoding="utf-8")
            flock.chmod(0o755)
            busy = root / "busy"
            busy.touch()
            result = subprocess.run(
                ["/bin/sh", str(ADAPTER), "--dhcp-update"], input="nameserver 192.168.100.1\n",
                text=True, capture_output=True, env={
                    **os.environ, "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
                    "ORDAX_RESOLVCONF_ROOT": str(root), "BUSY": str(busy)})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(busy.exists())
            self.assertEqual((root / "run/resolv.conf").read_text(), "nameserver 192.168.100.1\n")


class ClockFloorTests(unittest.TestCase):
    def floor(self, now, profile="owner-development"):
        body = SOURCE_FUNCTION.replace("/bin/busybox date", "fake_date")
        script = ('fake_date() { case "$1" in +%s) echo "$NOW" ;; -s) echo "set $2" ;; esac; }\n'
                  'git() { echo 1798300000; }\n' + body + "\napply_clock_floor\n")
        with tempfile.NamedTemporaryFile("r") as log:
            subprocess.run(["/bin/sh", "-eu", "-c", script], check=True, env={
                **os.environ, "NOW": str(now), "DISTRIBUTION_PROFILE": profile,
                "TIME_SYNC_LOG": log.name})
            return log.read()

    def test_dead_rtc_jumps_to_the_installed_version_and_a_good_clock_is_kept(self):
        self.assertIn("set @1798300000", self.floor(1451599200))
        self.assertEqual(self.floor(1798400000), "")
        self.assertEqual(self.floor(1451599200, "stable-mvp"), "")


SOURCE_FUNCTION = "apply_clock_floor() {" + SURFACE.split("\napply_clock_floor() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"

if __name__ == "__main__":
    unittest.main()

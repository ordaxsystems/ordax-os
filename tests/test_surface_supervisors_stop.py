"""Restarting the Surface must not leave the previous supervisors alive."""
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SURFACE = Path(__file__).resolve().parents[1] / "system/surface/bin/ordax-surface"
BUSYBOX = shutil.which("busybox")


class SurfaceSupervisorsStopTests(unittest.TestCase):
    def test_background_loops_do_not_fork_a_second_shell(self):
        source = SURFACE.read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^supervise_\w+\(\) \(", source, re.M), [])
        self.assertIn("supervise_network_broker() {", source)

    @unittest.skipUnless(BUSYBOX, "requires BusyBox")
    def test_term_on_the_recorded_pid_stops_the_broker(self):
        source = SURFACE.read_text(encoding="utf-8")
        function = re.search(r"^supervise_network_broker\(\) \{.*?^\}$", source, re.M | re.S).group(0)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "broker.sh").write_text(
                f"trap 'echo stopped >{root}/stopped; exit 0' TERM\n"
                f"echo up >{root}/up\nwhile :; do sleep 0.1; done\n")
            script = (f"SESSION_DIR={root} SYSTEM_ROOT={root} RUNTIME_ROOT={root}\n"
                      f"NETWORK_LOG={root}/log NETWORK_BROKER_SOURCE={root}/broker.sh\n"
                      + function +
                      "\nsupervise_network_broker &\npid=$!\nn=0\n"
                      f"until [ -e {root}/up ] || [ $n -gt 50 ]; do sleep 0.1; n=$((n+1)); done\n"
                      "kill -TERM $pid; wait $pid\n")
            subprocess.run([BUSYBOX, "ash", "-c", script], timeout=20, check=False)
            time.sleep(0.3)
            self.assertTrue((root / "stopped").exists())


if __name__ == "__main__":
    unittest.main()

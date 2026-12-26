"""Power-off must stop the Git watcher and the pull it is running.

An update (re)starts ordax-main-watch. The Guardian did not know it, so its
ordax-pull kept writing the checkout and the ext4 seal failed with EBUSY on
every shutdown after the first update.
"""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import time
import unittest

SOURCE = (Path(__file__).resolve().parents[1] / "system/entrypoint").read_text(encoding="utf-8")


def function(name):
    marker = f"\n{name}() {{\n"
    assert SOURCE.count(marker) == 1, name
    return marker + SOURCE.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"


@unittest.skipUnless(shutil.which("setsid") and os.path.isdir("/proc/self"), "Linux only")
class PowerStopsGitWatcherTests(unittest.TestCase):
    def test_watcher_session_is_gone_before_the_seal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            watcher = root / "ordax-main-watch"
            # The child stands for a git process that outlives its parent.
            watcher.write_text(f"#!/bin/sh\nsleep 300 &\necho $! >{root}/child\nwait\n")
            watcher.chmod(0o755)
            process = subprocess.Popen(["setsid", str(watcher)])
            self.addCleanup(process.wait)
            while not (root / "child").is_file() or not (root / "child").read_text().strip():
                time.sleep(0.02)
            child = int((root / "child").read_text())
            lock = root / "pid"
            lock.write_text(f"{process.pid} 12345 boot-id 99999\n")
            body = "log() { :; }\n" + "".join(function(name) for name in (
                "is_pid", "pid_matches_path", "supervisor_process_active",
                "persistent_agent_isolated_session", "persistent_agent_session_active",
                "terminate_persistent_agent", "terminate_persistent_host_agents"))
            subprocess.run(["/bin/sh", "-eu", "-c", body.replace("/bin/busybox ", "") +
                            "terminate_persistent_host_agents\n"], check=True, timeout=30, env={
                **os.environ, "MAIN_WATCH_BIN": str(watcher), "MAIN_WATCH_PID_FILE": str(lock),
                **{f"{name}_{kind}": "/nonexistent" for name in
                   ("BASE_TELEMETRY", "RESCUE", "BASE_UPDATE") for kind in ("PID_FILE", "AGENT")}})
            state = Path(f"/proc/{child}/stat")
            self.assertTrue(not state.exists() or state.read_text().rsplit(") ", 1)[1][0] == "Z")
            self.assertFalse(lock.exists())


if __name__ == "__main__":
    unittest.main()

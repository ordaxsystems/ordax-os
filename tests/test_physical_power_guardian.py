"""Regression contract: laptop power key routes into the existing OrdaX Guardian."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUARDIAN = ROOT / "system/entrypoint"
ACTION = ROOT / "system/services/power/acpi-button-action.sh"
KERNEL = ROOT / "bootstrap/kernel/config/ordax.fragment"


class PhysicalPowerGuardianTests(unittest.TestCase):
    def test_acpi_button_driver_is_built_in(self):
        kernel = KERNEL.read_text(encoding="utf-8")
        self.assertIn("CONFIG_ACPI_BUTTON=y", kernel)

    def test_acpi_watcher_belongs_to_canonical_guardian(self):
        guardian = GUARDIAN.read_text(encoding="utf-8")
        self.assertIn("start_acpi_button_listener()", guardian)
        self.assertIn("stop_acpi_button_listener()", guardian)
        self.assertIn("EV_KEY 0x01 KEY_POWER 116 1", guardian)
        self.assertIn("PWRF shutdown", guardian)
        self.assertIn("ORDAX_HOST_POWER_REQUEST=\"$HOST_POWER_REQUEST\"", guardian)
        power_transition = guardian.split("perform_host_power_transition() {", 1)[1]
        self.assertLess(
            power_transition.index("    stop_acpi_button_listener"),
            power_transition.index("    if ! terminate_persistent_host_agents"),
        )
        self.assertIn("record_host_power_stage host-agents", power_transition)
        self.assertNotIn("busybox poweroff -f", ACTION.read_text(encoding="utf-8"))
        self.assertNotIn("busybox reboot -f", ACTION.read_text(encoding="utf-8"))

    def test_owner_acpid_logs_to_guardian_without_var_log_dependency(self):
        # Real offline QEMU showed BusyBox acpid aborting because its default
        # /var/log/acpid.log does not exist on the minimal Buildroot USB base.
        # Keep the single Guardian power authority and its existing FIFO.
        guardian = GUARDIAN.read_text(encoding="utf-8")
        listener = guardian.split("start_acpi_button_listener() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('/bin/busybox acpid -d -f -c "$ACPI_DIR"', listener)
        self.assertIn('>>"$GUARDIAN_LOG" 2>&1 &', listener)
        self.assertIn('ORDAX_HOST_POWER_REQUEST="$HOST_POWER_REQUEST"', listener)
        self.assertNotIn('acpid -f -c "$ACPI_DIR"', listener)
        self.assertNotIn(' -l /var/log/', listener)


    def test_dead_acpi_listener_is_restarted_with_backoff(self):
        # One acpid exit (or /dev/input not ready at boot) must not
        # leave the physical power button dead until reboot: the
        # Guardian loop supervises the listener with bounded backoff.
        guardian = GUARDIAN.read_text(encoding="utf-8")
        self.assertIn("ensure_acpi_button_listener() {", guardian)
        self.assertIn("acpi-listener-unavailable", guardian)
        self.assertIn("ACPI_LISTENER_RETRY_AT", guardian)
        loop = guardian.split("while is_pid \"$SUPERVISOR_PID\"", 1)[1]
        self.assertIn("ensure_acpi_button_listener", loop.split("state_epoch", 1)[0])
        ensure = guardian.split("ensure_acpi_button_listener() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('[ "$STOPPING" -eq 0 ] || return 0', ensure)
        self.assertIn("retry_delay=120", ensure)

    def test_listener_liveness_rejects_zombie_and_recycled_pid(self):
        guardian = GUARDIAN.read_text(encoding="utf-8")
        alive = guardian.split("acpi_listener_alive() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("/proc/$ACPI_BUTTON_PID/stat", alive)
        self.assertIn("''|Z|X|x) return 1", alive)
        self.assertIn("*acpid*) return 0", alive)
        stop = guardian.split("stop_acpi_button_listener() {", 1)[1].split("\n}\n", 1)[0]
        # A dead/recycled PID is reaped, never signalled.
        self.assertLess(stop.index("if acpi_listener_alive"), stop.index('kill "$ACPI_BUTTON_PID"'))

    def test_replaced_guardian_leaves_one_listener(self):
        # Real functions, two Guardians in a row, as after an update: the
        # first one is replaced without stopping its listener.
        guardian = GUARDIAN.read_text(encoding="utf-8")
        names = ("acpi_listener_alive", "start_acpi_button_listener", "stop_acpi_button_listener")
        functions = "\n".join(
            f"{name}() {{" + guardian.split(f"\n{name}() {{", 1)[1].split("\n}\n", 1)[0] + "\n}" for name in names)
        with tempfile.TemporaryDirectory() as temporary:
            box = Path(temporary, "busybox")
            box.write_text(
                "#!/bin/sh\ncase $1 in\n"
                "acpid) [ \"$2\" = --help ] && exit 0\n"
                "  trap 'kill $nap; exit 0' TERM; sleep 60 & nap=$!; wait ;;\n"
                "sleep) exec sleep 0.2 ;;\n*) exec \"$@\" ;;\nesac\n", encoding="utf-8")
            box.chmod(0o755)
            script = (
                "set -eu\nis_pid() { case $1 in ''|*[!0-9]*) return 1;; esac; }\nlog() { :; }\n"
                f"DISTRIBUTION_PROFILE=owner-development ACPI_BUTTON_PID='' ACPI_DIR={temporary}/acpi\n"
                f"ACPI_ACTION_SOURCE={ACTION} HOST_POWER_REQUEST={temporary}/request GUARDIAN_LOG={temporary}/log\n"
                + functions.replace("/bin/busybox", str(box))
                + "\nstart_acpi_button_listener\necho $ACPI_BUTTON_PID\n")
            pids = [int(subprocess.run(["sh", "-c", script], text=True, check=True, timeout=20,
                                       stdout=subprocess.PIPE).stdout) for _ in range(2)]
            alive = [pid for pid in pids if Path(f"/proc/{pid}/cmdline").exists()
                     and b"acpid" in Path(f"/proc/{pid}/cmdline").read_bytes()]
            for pid in alive:
                os.kill(pid, 15)
            self.assertEqual(alive, pids[1:], "one key press must reach the Guardian once")

    def test_guardian_suspend_locks_session_before_power_state_write(self):
        guardian = GUARDIAN.read_text(encoding="utf-8")
        self.assertIn("lock_session_before_guardian_suspend()", guardian)
        self.assertIn(
            "SESSION_LOCK_URL=${ORDAX_SESSION_LOCK_URL:-http://127.0.0.1:8765/__ordax/native/local-session}",
            guardian,
        )
        self.assertIn("--post-data '{\"action\":\"lock\"}'", guardian)
        self.assertIn("session-lock-not-confirmed before guardian suspend", guardian)
        suspend = guardian.split("perform_guardian_suspend() {", 1)[1]
        # The lock attempt must precede the write that freezes the machine.
        self.assertLess(
            suspend.index("lock_session_before_guardian_suspend"),
            suspend.index('>"$POWER_STATE_FILE"'),
        )

    def test_lock_helper_posts_lock_action_and_is_fail_soft(self):
        import http.server
        import json as json_module

        received = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                received["path"] = self.path
                received["content_type"] = self.headers.get("Content-Type")
                length = int(self.headers.get("Content-Length") or 0)
                received["body"] = self.rfile.read(length).decode("utf-8")
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        port = server.server_address[1]

        guardian = GUARDIAN.read_text(encoding="utf-8")
        function = guardian.split("lock_session_before_guardian_suspend() {", 1)[1]
        function = "lock_session_before_guardian_suspend() {" + function.split("\n}\n", 1)[0] + "\n}\n"
        function = function.replace("/bin/busybox", "busybox")

        with tempfile.TemporaryDirectory() as directory:
            shim_dir = Path(directory)
            fake_wget = shim_dir / "fake_wget.py"
            fake_wget.write_text(
                "import sys, urllib.request\n"
                "args = sys.argv[1:]\n"
                "headers, data, url = {}, None, args[-1]\n"
                "i = 0\n"
                "while i < len(args):\n"
                "    if args[i] == '--header': headers[args[i+1].split(':', 1)[0].strip()] = args[i+1].split(':', 1)[1].strip(); i += 2\n"
                "    elif args[i] == '--post-data': data = args[i+1].encode(); i += 2\n"
                "    else: i += 1\n"
                "req = urllib.request.Request(url, data=data, headers=headers, method='POST')\n"
                "try:\n"
                "    urllib.request.urlopen(req, timeout=3)\n"
                "except Exception:\n"
                "    sys.exit(1)\n",
                encoding="utf-8",
            )
            shim = shim_dir / "busybox"
            shim.write_text(
                "#!/bin/sh\n"
                "case \"$1\" in\n"
                "  timeout) shift; [ \"$1\" = \"-k\" ] && shift 2; shift; exec \"$@\" ;;\n"
                f"  wget) shift; exec python3 \"{fake_wget}\" \"$@\" ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            shim.chmod(0o755)
            script = shim_dir / "run.sh"
            script.write_text(
                "log() { printf 'LOG:%s\\n' \"$1\"; }\n"
                + function
                + "lock_session_before_guardian_suspend\n",
                encoding="utf-8",
            )
            env = {
                **os.environ,
                "PATH": f"{shim_dir}:{os.environ['PATH']}",
                "SESSION_LOCK_URL": f"http://127.0.0.1:{port}/__ordax/native/local-session",
            }
            result = subprocess.run(
                ["sh", str(script)], env=env, capture_output=True, text=True, timeout=15
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("LOG:session locked before guardian suspend", result.stdout)
            self.assertEqual(received["path"], "/__ordax/native/local-session")
            self.assertEqual(received["content_type"], "application/json")
            self.assertEqual(json_module.loads(received["body"]), {"action": "lock"})

            # Host down (closed port): still returns 0, named log, so a
            # critical-battery suspend is never blocked by the lock step.
            env["SESSION_LOCK_URL"] = "http://127.0.0.1:1/__ordax/native/local-session"
            result = subprocess.run(
                ["sh", str(script)], env=env, capture_output=True, text=True, timeout=15
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("LOG:session-lock-not-confirmed before guardian suspend", result.stdout)

    def test_lid_close_routes_to_guardian_suspend(self):
        guardian = GUARDIAN.read_text(encoding="utf-8")
        # Lid close (SW_LID value 1) is mapped; lid open is not, so
        # opening the lid can never re-trigger or undo a suspend.
        self.assertIn('EV_SW 0x05 SW_LID 0 1 "button/lid LID', guardian)
        self.assertNotIn("SW_LID 0 0", guardian)
        self.assertIn("'LID suspend'", guardian)
        self.assertIn('cp "$ACPI_ACTION_SOURCE" "$ACPI_DIR/suspend"', guardian)
        # The Guardian FIFO accepts suspend beside restart/shutdown and
        # the loop performs it without a host power transition.
        self.assertIn("restart|shutdown|suspend) return 0", guardian)
        self.assertIn("perform_guardian_suspend()", guardian)
        self.assertIn('if [ "$HOST_POWER_ACTION" = "suspend" ]', guardian)

    def test_resume_grace_protects_supervisor_heartbeat(self):
        guardian = GUARDIAN.read_text(encoding="utf-8")
        # Suspend freezes the supervisor too: its heartbeat is stale by
        # the whole sleep. Both Guardian suspend and a wall-clock jump
        # (Surface-UI suspend) grant grace before the stale kill.
        self.assertIn("RESUME_GRACE_UNTIL=$((now + STALE_SECONDS))", guardian)
        self.assertIn("wall clock jumped", guardian)
        # Post-defect-14 loop form (F2330): every liveness gate runs
        # BEFORE any age is computed, so no verdict can be reached ahead
        # of the graces. Pin the relative order of the loop's named
        # milestones, not loose text:
        #   beat read -> resume grace -> no-beat branch (startup grace
        #   ahead of the never-published verdict) -> age -> stale.
        # (a) The resume grace is checked before the age exists: a
        # heartbeat stale only by the sleep can never reach the stale
        # verdict inside the grace, and the grace branch skips the rest
        # of the iteration (continue), it does not merely get evaluated.
        # (b) With no beat of its own, the child is judged by the
        # startup grace measured from its own start; the inherited
        # state.json mtime that state_epoch() falls back to is never
        # aged against it, and the only no-beat verdict is the distinct
        # "never published" one, reachable only past the grace.
        # (c) With a real beat, the classic stale verdict still applies.
        milestones = [
            "heartbeat=$(state_epoch)",
            'if [ "$now" -lt "$RESUME_GRACE_UNTIL" ]',
            "if ! supervisor_beat_present; then",
            "started_at + SUPERVISOR_STARTUP_GRACE_SECONDS",
            "supervisor heartbeat never published within",
            "age=$((now - heartbeat))",
            'if [ "$age" -gt "$STALE_SECONDS" ]',
            "supervisor heartbeat stale for",
        ]
        positions = []
        for milestone in milestones:
            self.assertIn(milestone, guardian)
            positions.append(guardian.index(milestone))
        for earlier, later in zip(positions, positions[1:]):
            self.assertLess(earlier, later)
        grace_branch = guardian.split('if [ "$now" -lt "$RESUME_GRACE_UNTIL" ]', 1)[1]
        self.assertIn("continue", grace_branch.split("if ! supervisor_beat_present", 1)[0])
        startup_branch = guardian.split("started_at + SUPERVISOR_STARTUP_GRACE_SECONDS", 1)[1]
        self.assertIn(
            "continue",
            startup_branch.split("supervisor heartbeat never published within", 1)[0],
        )

    def test_critical_battery_suspends_once_per_episode(self):
        guardian = GUARDIAN.read_text(encoding="utf-8")
        self.assertIn("check_critical_battery()", guardian)
        self.assertIn("CRITICAL_BATTERY_LATCHED=1", guardian)
        self.assertIn("critical battery", guardian)
        # Mains online re-arms and never suspends.
        self.assertIn('if [ "$online" = "1" ]', guardian)

    def test_lid_action_sends_suspend_to_existing_fifo(self):
        with tempfile.TemporaryDirectory() as directory:
            fifo = Path(directory) / "host-power-request"
            os.mkfifo(fifo, mode=0o600)
            installed = Path(directory) / "suspend"
            installed.write_bytes(ACTION.read_bytes())
            received = []
            def collect_event():
                with fifo.open() as handle:
                    received.append(handle.readline())
            reader = threading.Thread(target=collect_event, daemon=True)
            reader.start()
            env = {**os.environ, "ORDAX_HOST_POWER_REQUEST": str(fifo)}
            result = subprocess.run(["sh", str(installed)], env=env, capture_output=True, timeout=5)
            reader.join(timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(received, ["suspend\n"])

    def test_shell_syntax(self):
        for script in (GUARDIAN, ACTION):
            subprocess.run(["sh", "-n", str(script)], check=True)

    def test_button_action_rejects_missing_guardian_fifo(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {**os.environ, "ORDAX_HOST_POWER_REQUEST": str(Path(directory) / "absent")}
            result = subprocess.run(["sh", str(ACTION)], env=env, capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)

    def test_button_action_sends_shutdown_to_existing_fifo(self):
        with tempfile.TemporaryDirectory() as directory:
            fifo = Path(directory) / "host-power-request"
            os.mkfifo(fifo, mode=0o600)
            received = []
            def collect_event():
                with fifo.open() as handle:
                    received.append(handle.readline())
            reader = threading.Thread(target=collect_event, daemon=True)
            reader.start()
            env = {**os.environ, "ORDAX_HOST_POWER_REQUEST": str(fifo)}
            result = subprocess.run(["sh", str(ACTION)], env=env, capture_output=True, timeout=5)
            reader.join(timeout=5)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(received, ["shutdown\n"])

if __name__ == "__main__":
    unittest.main()

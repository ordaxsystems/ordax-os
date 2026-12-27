from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "system" / "services" / "telemetry" / "base-agent.sh"
CONFIG = ROOT / "system" / "services" / "telemetry" / "relay.json"
LAUNCHER = ROOT / "system" / "surface" / "bin" / "ordax-surface"


class BaseTelemetryAgentContractTests(unittest.TestCase):
    def test_agent_is_shell_valid_and_observation_only(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        text = AGENT.read_text(encoding="utf-8")
        # The host BusyBox wget has no TLS: every https post failed.
        self.assertNotIn("busybox wget", text)
        self.assertIn("/usr/bin/curl", text)
        self.assertIn("device_id=$device_root:base", text)
        self.assertIn('source_sha=$candidate', text)
        self.assertIn('UPDATE_STATE=/run/ordax-update/state.json', text)
        self.assertIn('RESCUE_ACTION_FILE=$STATE_DIR/rescue/last-action', text)
        self.assertIn("targetSha", text)
        self.assertIn("runtimeSurfaceSha", text)
        self.assertIn('runtime_surface_sha=$(json_field runtimeSurfaceSha "$UPDATE_STATE")', text)
        self.assertIn('"runtimeSurfaceSha":"%s"', text)
        self.assertIn('delivery_number=$(json_number_field deliveryNumber "$UPDATE_STATE")', text)
        self.assertIn('boot_refresh_required=$(json_boolean_field bootRefreshRequired "$UPDATE_STATE")', text)
        self.assertIn('"deliveryNumber":%s', text)
        self.assertIn('"bootRefreshRequired":%s', text)
        self.assertIn("json_boolean_field()", text)
        self.assertIn("phase", text)
        self.assertIn("supervisorCheckedAt", text)
        self.assertIn('supervisor_checked_at=$(json_field checkedAt "$UPDATE_STATE")', text)
        self.assertIn('supervisor_state_epoch=$(/bin/busybox stat -c %Y "$UPDATE_STATE"', text)
        self.assertIn('"supervisorStateEpoch":%s', text)
        self.assertIn("SURFACE_HEARTBEAT_FILE=/run/ordax-update/surface-heartbeat.json", text)
        self.assertIn('"surfaceSourceSha":"%s"', text)
        self.assertIn('"surfaceHeartbeatEpoch":%s', text)
        self.assertIn("CLIENT_DIAGNOSTIC_FILE=$STATE_DIR/native-state/client-diagnostic.json", text)
        self.assertIn('"clientDiagnosticSha":"%s"', text)
        self.assertIn('"clientDiagnosticStage":"%s"', text)
        self.assertIn('"clientDiagnosticName":"%s"', text)
        self.assertIn('"clientDiagnosticSource":"%s"', text)
        self.assertIn('"clientDiagnosticEpoch":%s', text)
        self.assertIn('"powerSupplyClassAvailable":%s', text)
        self.assertIn('"batteryDetected":%s', text)
        self.assertIn('"kernelSysrqRestartAvailable":%s', text)
        self.assertIn('"lastPowerAction":"%s"', text)
        self.assertIn('"lastPowerRequestBootId":"%s"', text)
        self.assertIn('"lastPowerRequestEpoch":%s', text)
        self.assertIn('"lastPowerRequestStatus":"%s"', text)
        self.assertIn('"lastPowerRequestCrossedBoot":%s', text)
        self.assertIn("POWER_LAST_REQUEST_FILE=$STATE_DIR/power/last-request", text)
        self.assertIn('IFS="|" read -r last_power_action', text)
        self.assertIn("last_power_request_crossed_boot=false", text)
        self.assertIn("power_supply_class_available=false", text)
        self.assertIn("battery_detected=false", text)
        self.assertIn("kernel_sysrq_restart_available=false", text)
        self.assertIn("[ -w /proc/sysrq-trigger ] && kernel_sysrq_restart_available=true", text)
        self.assertIn("[ -d /sys/class/power_supply ]", text)
        self.assertIn('[ "$supply_type" = "Battery" ]', text)
        self.assertIn('[ "$present" = "0" ] && continue', text)
        self.assertIn('client_diagnostic_stage=$(json_field stage "$CLIENT_DIAGNOSTIC_FILE")', text)
        self.assertIn('client_diagnostic_name=$(json_field errorName "$CLIENT_DIAGNOSTIC_FILE")', text)
        self.assertIn('client_diagnostic_source=$(json_field source "$CLIENT_DIAGNOSTIC_FILE")', text)
        self.assertIn("surface_state=running", text)
        self.assertIn("surface_state=stopped", text)
        self.assertIn("attemptId", text)
        self.assertIn("stagedReleaseSha", text)
        self.assertIn("lastApplyDurationSeconds", text)
        self.assertIn("lastStageDurationSeconds", text)
        self.assertIn("json_number_field()", text)
        self.assertIn('"relayVersion":4', text)
        self.assertIn("lastError", text)
        for forbidden in (
            "kill ",
            "pkill ",
            "killall ",
            "reboot -f",
            "busybox reboot",
            "poweroff -f",
            "busybox poweroff",
            "reset --hard",
            "checkout ",
            "rm -f \"$REJECTED_FILE\"",
            "ssh ",
            "eval ",
            "sh -c",
        ):
            self.assertNotIn(forbidden, text)

    def run_post(self, curl_exit=0, with_curl=True):
        """Execute the shipped transport functions with a fake chroot."""
        text = AGENT.read_text(encoding="utf-8")
        functions = "tls_client_available() {" + text.split(
            "tls_client_available() {", 1
        )[1].split("existing_pid=", 1)[0]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime = root / "rootfs"
            (runtime / "usr/bin").mkdir(parents=True)
            if with_curl:
                (runtime / "usr/bin/curl").write_text("#!/bin/sh\n")
                (runtime / "usr/bin/curl").chmod(0o755)
            chroot = root / "busybox"
            chroot.write_text(
                "#!/bin/sh\n"
                f"printf '%s\\n' \"$@\" >'{root}/argv'\n"
                f"cat >'{root}/stdin'\n"
                f"exit {curl_exit}\n"
            )
            chroot.chmod(0o755)
            env = dict(
                os.environ,
                SURFACE_RUNTIME_ROOT=str(runtime),
                CHROOT_BIN=str(chroot),
                payload='{"deviceId":"ordax-x:base"}',
                publishable_key="sb_publishable_test",
                endpoint="https://relay.example/ingest",
                timeout="4",
            )
            result = subprocess.run(
                ["sh", "-euc", functions + "\ntls_client_available && post_payload"],
                env=env, capture_output=True, text=True,
            )
            argv = stdin = None
            if (root / "argv").exists():
                argv = (root / "argv").read_text().splitlines()
                stdin = (root / "stdin").read_text()
            return result.returncode, argv, stdin, str(runtime)

    def test_heartbeat_is_posted_over_validated_tls_from_the_runtime(self):
        code, argv, stdin, runtime = self.run_post()
        self.assertEqual(code, 0)
        self.assertEqual(argv[:3], ["chroot", runtime, "/usr/bin/curl"])
        self.assertEqual(argv[argv.index("--proto") + 1], "=https")
        self.assertIn("--fail", argv)
        self.assertEqual(argv[argv.index("--max-time") + 1], "4")
        self.assertEqual(argv[-1], "https://relay.example/ingest")
        for insecure in ("-k", "--insecure", "--location", "-L"):
            self.assertNotIn(insecure, argv)
        # Device state travels on stdin, never in the process list.
        self.assertEqual(stdin, '{"deviceId":"ordax-x:base"}')
        self.assertNotIn("ordax-x", "\n".join(argv))

    def test_failed_or_missing_tls_client_is_never_reported_as_sent(self):
        self.assertNotEqual(self.run_post(curl_exit=60)[0], 0)
        code, argv, _, _ = self.run_post(with_curl=False)
        self.assertNotEqual(code, 0)
        self.assertIsNone(argv)
        self.assertIn('write_result "no-tls-client"', AGENT.read_text(encoding="utf-8"))

    def test_agent_pid_guard_uses_real_shell_pid(self):
        text = AGENT.read_text(encoding="utf-8")
        self.assertIn('[ "$existing_pid" != "$$" ]', text)
        self.assertNotIn('[ "$existing_pid" != "$" ]', text)

    def test_agent_reuses_native_device_identity_and_separates_base_row(self):
        text = AGENT.read_text(encoding="utf-8")
        self.assertIn(
            "DEVICE_ID_FILE=$STATE_DIR/native-state/telemetry-device-id",
            text,
        )
        self.assertIn("device_id=$device_root:base", text)
        self.assertIn("/proc/sys/kernel/random/uuid", text)

    def test_relay_config_is_copied_into_persistent_state(self):
        launcher = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn(
            "BASE_TELEMETRY_SOURCE=$SYSTEM_ROOT/services/telemetry/base-agent.sh",
            launcher,
        )
        self.assertIn(
            "BASE_TELEMETRY_CONFIG_SOURCE=$SYSTEM_ROOT/services/telemetry/relay.json",
            launcher,
        )
        self.assertIn("BASE_TELEMETRY_DIR=$STATE_ROOT/telemetry", launcher)
        self.assertIn('chmod 600 "$temporary"', launcher)
        self.assertIn('"$SETSID_BIN" "$BASE_TELEMETRY_AGENT"', launcher)

    def test_changed_base_agent_restarts_persistent_process_safely(self):
        launcher = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn('/bin/busybox cmp "$BASE_TELEMETRY_SOURCE" "$BASE_TELEMETRY_AGENT"', launcher)
        self.assertIn("base_agent_changed=1", launcher)
        self.assertIn('terminate_child "$pid" "base telemetry agent"', launcher)
        self.assertIn("refreshed persistent base telemetry agent", launcher)
        self.assertIn('persistent_agent_pid_matches "$pid" "$BASE_TELEMETRY_AGENT"', launcher)
        self.assertIn('temporary=$BASE_TELEMETRY_AGENT.tmp.$', launcher)

    def test_base_telemetry_starts_before_graphical_runtime(self):
        launcher = LAUNCHER.read_text(encoding="utf-8")
        self.assertLess(
            launcher.index("ensure_base_telemetry_agent ||"),
            launcher.index('ensure_runtime || fallback_with_reason'),
        )
        self.assertIn(
            "base telemetry bootstrap failed; continuing Surface startup",
            launcher,
        )

    def test_agent_reads_public_relay_configuration_instead_of_secret_material(self):
        text = AGENT.read_text(encoding="utf-8")
        config = CONFIG.read_text(encoding="utf-8")
        self.assertIn("publishableKey", config)
        self.assertIn("sb_publishable_", config)
        self.assertNotIn("service_role", config)
        self.assertNotIn("sb_secret_", config)
        self.assertNotIn("service_role", text)
        self.assertNotIn("sb_secret_", text)


if __name__ == "__main__":
    unittest.main()

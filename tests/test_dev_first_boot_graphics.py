"""Behavioral regression for verified offline Surface first-boot health."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUARDIAN = (ROOT / "system" / "entrypoint").read_text(encoding="utf-8")
SUPERVISOR = (ROOT / "system" / "supervisor").read_text(encoding="utf-8")
SURFACE = (ROOT / "system" / "surface" / "bin" / "ordax-surface").read_text(encoding="utf-8")
DIAGNOSE = (ROOT / "bootstrap" / "dev-base" / "ordax-diagnose").read_text(encoding="utf-8")
SHA = "a" * 40


def extract_function(source, name):
    header = name + "() {\n"
    assert source.count(header) == 1, name
    return header + source.split(header, 1)[1].split("\n}\n", 1)[0] + "\n}\n"


class FirstBootGraphicsTests(unittest.TestCase):
    def test_scripts_parse(self):
        for name in ("system/entrypoint", "system/supervisor",
                     "system/surface/bin/ordax-surface", "bootstrap/dev-base/ordax-diagnose"):
            subprocess.run(["sh", "-n", str(ROOT / name)], check=True)

    def test_verified_runtime_and_liveness_have_one_source_of_truth(self):
        for source in (SUPERVISOR, SURFACE, DIAGNOSE):
            self.assertNotIn("runtime-provisioning-source-sha", source)
            self.assertNotIn("SURFACE_RUNTIME_PROVISION_MARKER", source)
        self.assertNotIn("OWNER_PROVISION_TIMEOUT", SUPERVISOR)
        self.assertNotIn("OWNER_INITIAL_PROVISION", SUPERVISOR)
        self.assertNotIn("RUNTIME_PROVISIONING_FILE", SURFACE)
        self.assertNotIn("surface.apk_failed", DIAGNOSE)
        self.assertIn("surface.runtime_unavailable", DIAGNOSE)
        self.assertIn("SUPERVISOR_HEARTBEAT_FILE=$UPDATE_RUN_DIR/supervisor-heartbeat", GUARDIAN)
        self.assertIn("SUPERVISOR_HEARTBEAT_FILE=$UPDATE_RUN_DIR/supervisor-heartbeat", SUPERVISOR)
        self.assertIn('[ "$beat_owner" = "$SUPERVISOR_PID" ]', GUARDIAN)
        self.assertIn('supervisor_heartbeat || return 1', SUPERVISOR)
        self.assertIn("begin_owner_initial_surface_health", SUPERVISOR)
        self.assertIn("RUNTIME_ROOT=$VERIFIED_RUNTIME_ROOT", SURFACE)
        self.assertIn("OWNER_INITIAL_HEALTH_SINCE=$owner_now", SUPERVISOR)
        self.assertIn('ensure_runtime || fallback_with_reason', SURFACE)
        self.assertIn("verified offline EROFS graphical runtime is unavailable", SURFACE)
        self.assertIn("resolve_source_identity() {", SURFACE)
        self.assertIn('is_source_sha "$SOURCE_SHA_HINT"', SURFACE)
        self.assertIn('[ "$candidate_sha" = "$SOURCE_SHA_HINT" ]', SURFACE)
        identity = SURFACE.index(
            'resolve_source_identity || fallback_with_reason "failed to resolve exact Surface source identity"'
        )
        runtime_check = SURFACE.index(
            'ensure_runtime || fallback_with_reason "verified offline graphical runtime unavailable"'
        )
        self.assertLess(identity, runtime_check)
        self.assertIn('[ "$VERIFIED_RUNTIME_MODE" = "verified-erofs-overlay" ]', SURFACE)

    def probe(self, healthy_after):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            now = root / "monotonic"
            calls = root / "health-calls"
            activated = root / "activation"
            now.write_text("1\n", encoding="ascii")
            calls.write_text("0\n", encoding="ascii")
            functions = "".join(
                extract_function(SUPERVISOR, name)
                for name in (
                    "begin_owner_initial_surface_health",
                    "owner_initial_surface_health_failed",
                    "check_owner_initial_surface_health",
                )
            )
            script = (
                "set -eu\n"
                'DISTRIBUTION_PROFILE=owner-development\n'
                "initial_sha=" + SHA + "\n"
                "boot_runtime_sha=" + SHA + "\n"
                "SURFACE_PID=$$\n"
                "OWNER_INITIAL_HEALTH_PENDING=0\n"
                "OWNER_INITIAL_HEALTH_RETRIES=0\n"
                "OWNER_INITIAL_HEALTH_STATE=''\n"
                "INITIAL_SURFACE_HEALTH_TIMEOUT=1\n"
                'CLOCK="$1"\n'
                'CALLS="$2"\n'
                'ACTIVATED="$3"\n'
                'HEALTHY_AFTER="$4"\n'
                'owner_monotonic_seconds() { cat "$CLOCK"; }\n'
                'supervisor_heartbeat() { :; }\n'
                'log() { :; }\n'
                'refresh_release_history() { :; }\n'
                'nvidia_display_works() { :; }\n'
                # This synthetic health simulation has no QEMU serial or guest tmpfs.
                # The failure-diagnostics hook has no authority over health or rollback.
                'owner_qemu_surface_failure_diagnostics() { :; }\n'
                'write_surface_health_state() { :; }\n'
                'set_update_context() { :; }\n'
                'clear_update_context() { :; }\n'
                'write_update_state() { :; }\n'
                'record_runtime_surface_sha() { printf "%s\n" "$1" > "$ACTIVATED"; }\n'
                'clear_surface_health() { :; }\n'
                'stop_surface() { :; }\n'
                'start_surface() { :; }\n'
                'rollback_boot_candidate() { return 1; }\n'
                'fail_closed() { exit 86; }\n'
                'surface_heartbeat_sha() { printf unavailable; }\n'
                'read_state_value() { printf unavailable; }\n'
                'surface_health_matches() {\n'
                '  count=$(cat "$CALLS")\n'
                '  count=$((count + 1))\n'
                '  printf "%s\n" "$count" > "$CALLS"\n'
                '  [ "$1" = "$initial_sha" ] || return 1\n'
                '  [ "$count" -gt "$HEALTHY_AFTER" ]\n'
                '}\n'
                + functions
                + "begin_owner_initial_surface_health\n"
                + 'for tick in 2 3 4 5 6 7 8 9 10 11 12; do\n'
                + '  printf "%s\n" "$tick" > "$CLOCK"\n'
                + "  check_owner_initial_surface_health\n"
                + '  [ "$OWNER_INITIAL_HEALTH_PENDING" -eq 1 ] || break\n'
                + "done\n"
                + 'printf "pending=%s retries=%s\n" "$OWNER_INITIAL_HEALTH_PENDING" "$OWNER_INITIAL_HEALTH_RETRIES"\n'
            )
            result = subprocess.run(
                ["sh", "-c", script, "test", str(now), str(calls),
                 str(activated), str(healthy_after)],
                capture_output=True, text=True, timeout=5,
            )
            return result.returncode, result.stdout, activated.exists()

    def test_exact_health_ack_unblocks_first_boot(self):
        rc, output, activated = self.probe(healthy_after=3)
        self.assertEqual(rc, 0, output)
        self.assertIn("pending=0", output)
        self.assertTrue(activated)

    def test_missing_health_uses_single_deadline_and_existing_recovery(self):
        health = extract_function(SUPERVISOR, "check_owner_initial_surface_health")
        failure = extract_function(SUPERVISOR, "owner_initial_surface_health_failed")
        self.assertIn("OWNER_INITIAL_HEALTH_SINCE", health)
        self.assertIn("INITIAL_SURFACE_HEALTH_TIMEOUT", health)
        self.assertIn("owner_initial_surface_health_failed", health)
        self.assertNotIn("provisioning", health)
        self.assertIn("OWNER_INITIAL_HEALTH_RETRIES", failure)
        self.assertIn("start_surface", failure)
        self.assertIn('fail_closed "cold-boot Surface failed health after one retry"', failure)

    def test_stable_preserves_its_regular_health_check(self):
        self.assertIn(
            'if [ "$DISTRIBUTION_PROFILE" = "stable-mvp" ]',
            SUPERVISOR,
        )
        self.assertIn(
            'wait_for_surface_health "$initial_sha" "$INITIAL_SURFACE_HEALTH_TIMEOUT"',
            SUPERVISOR,
        )


if __name__ == "__main__":
    unittest.main()

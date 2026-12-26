import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "system" / "entrypoint"
RUN = ROOT / "bootstrap" / "dev-base" / "ordax-run"
SUPERVISOR = ROOT / "system" / "supervisor"
SURFACE = ROOT / "system" / "surface" / "bin" / "ordax-surface"
SHELL = shutil.which("sh") or "/bin/sh"


class OwnerSurfaceHealthBudgetTests(unittest.TestCase):
    def test_entrypoint_remains_valid_shell(self):
        subprocess.run([SHELL, "-n", str(ENTRYPOINT)], check=True)

    def test_owner_guardian_owns_surface_health_defaults(self):
        entrypoint = ENTRYPOINT.read_text(encoding="utf-8")
        owner_block = entrypoint.split('if [ "$DISTRIBUTION_PROFILE" = "owner-development" ]; then', 1)[1].split("\nfi", 1)[0]

        self.assertIn(
            'if [ -z "${ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS+x}" ]; then',
            owner_block,
        )
        self.assertIn("ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS=240", owner_block)
        self.assertIn("export ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS", owner_block)
        self.assertIn(
            'if [ -z "${ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS+x}" ]; then',
            owner_block,
        )
        self.assertIn("ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS=240", owner_block)
        self.assertIn("export ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS", owner_block)

    def test_ordax_run_does_not_duplicate_health_policy(self):
        run = RUN.read_text(encoding="utf-8")
        self.assertNotIn("ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS", run)
        self.assertNotIn("ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS", run)

    def test_owner_initial_surface_health_uses_one_bounded_deadline(self):
        supervisor = SUPERVISOR.read_text(encoding="utf-8")
        surface = SURFACE.read_text(encoding="utf-8")
        self.assertIn("OWNER_INITIAL_HEALTH_SINCE=$owner_now", supervisor)
        self.assertIn('[ $((owner_now - OWNER_INITIAL_HEALTH_SINCE)) -gt "$INITIAL_SURFACE_HEALTH_TIMEOUT" ]', supervisor)
        self.assertNotIn("OWNER_PROVISION_TIMEOUT", supervisor)
        self.assertNotIn("OWNER_INITIAL_PROVISION", supervisor)
        self.assertNotIn("runtime-provisioning-source-sha", supervisor + surface)
        self.assertIn('ensure_runtime || fallback_with_reason', surface)
        self.assertIn('verified offline EROFS graphical runtime is unavailable', surface)
        for state in ("starting", "waiting-health", "healthy", "failed"):
            self.assertIn(f"write_surface_health_state {state}", supervisor)

    def test_owner_cold_boot_failure_reports_only_canonical_witness_classes(self):
        supervisor = SUPERVISOR.read_text(encoding="utf-8")
        failure = supervisor.split("owner_initial_surface_health_failed() {", 1)[1]
        failure = failure.split("\n}\n", 1)[0]
        self.assertIn('read_state_value "$HEALTH_FILE"', failure)
        self.assertIn('surface_heartbeat_sha', failure)
        self.assertIn('[ "$(read_state_value "$HEALTH_FILE")" = "$initial_sha" ]', failure)
        self.assertIn('[ "$(surface_heartbeat_sha)" = "$initial_sha" ]', failure)
        marker = "cold-boot Surface evidence: native_health="
        self.assertIn(marker, failure)
        self.assertLess(failure.index(marker), failure.index("clear_surface_health"))
        self.assertNotIn("echo $HEALTH_FILE", failure)
        self.assertNotIn("echo $SURFACE_HEARTBEAT_FILE", failure)
        # The debug witness is read-only. The original fail-closed recovery
        # and all real Surface health requirements remain unchanged.
        self.assertIn('owner_initial_surface_health_failed', supervisor)
        self.assertIn('[ "$healthy_sha" = "$expected_sha" ]', supervisor)
        self.assertIn('[ "$rendered_sha" = "$expected_sha" ]', supervisor)

    def test_stable_budget_remains_separate(self):
        entrypoint = ENTRYPOINT.read_text(encoding="utf-8")
        stable_block = entrypoint.split('if [ "$DISTRIBUTION_PROFILE" = "stable-mvp" ]; then', 1)[1].split("\nfi", 1)[0]
        self.assertIn("ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS=60", stable_block)
        self.assertNotIn("ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS=240", stable_block)


if __name__ == "__main__":
    unittest.main()

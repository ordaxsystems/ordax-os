import fcntl
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SYSTEM_ENTRYPOINT = ROOT / "system" / "entrypoint"
SYSTEM_SUPERVISOR = ROOT / "system" / "supervisor"
SURFACE_RUNTIME = ROOT / "system" / "surface" / "bin" / "ordax-surface"
NATIVE_HOST_SERVER = ROOT / "system" / "surface" / "runtime" / "native_host_server.py"
NATIVE_UPDATE_ADAPTER = ROOT / "system" / "adapters" / "native" / "update-runtime.mjs"
NATIVE_COMPOSITION = ROOT / "system" / "composition" / "native" / "main.mjs"
UPDATE_CONTROLS = ROOT / "system" / "surface" / "ui" / "update-controls.mjs"
SYSTEM_OVERVIEW = ROOT / "system" / "surface" / "ui" / "system-overview-controls.mjs"
UPDATE_PRESENTATION = ROOT / "system" / "services" / "update" / "presentation.mjs"
BASE_UPDATE_AGENT = ROOT / "system" / "services" / "base-update" / "agent.sh"
DEV_PULL = ROOT / "bootstrap" / "dev-base" / "ordax-pull"


class HotUpdateSupervisorContractTests(unittest.TestCase):
    def test_supervisor_shell_is_syntactically_valid(self):
        subprocess.run(["sh", "-n", str(SYSTEM_ENTRYPOINT)], check=True)
        subprocess.run(["sh", "-n", str(SYSTEM_SUPERVISOR)], check=True)
        subprocess.run(["sh", "-n", str(SURFACE_RUNTIME)], check=True)
        subprocess.run(["python3", "-m", "py_compile", str(NATIVE_HOST_SERVER)], check=True)

    def test_owner_first_poll_witness_is_bounded_diagnostic_not_update_authority(self):
        import json
        import re
        import shlex
        import stat

        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn(
            "OWNER_POLL_BOOT_FILE=$STATE_DIR/native-state/supervisor-boot-witness.json",
            text,
        )
        body = text.split("record_owner_poll_boot_stage() {", 1)[1].split("\n}\n", 1)[0]
        witness = "record_owner_poll_boot_stage() {" + body + "\n}\n"
        self.assertIn('[ "$DISTRIBUTION_PROFILE" = owner-development ] || return 0', witness)
        self.assertIn('[ "$OWNER_POLL_BOOT_FINISHED" -eq 0 ] || return 0', witness)
        self.assertIn('[ ! -L "$OWNER_POLL_BOOT_FILE" ]', witness)
        self.assertIn('witness_tmp=$OWNER_POLL_BOOT_FILE.tmp.$$', witness)
        self.assertIn('"ordax.owner-supervisor-first-poll/1"', witness)
        for forbidden in ("git ", "pull ", "reboot ", "mount ", "efi-updatevar", "activation_authorized"):
            self.assertNotIn(forbidden, witness)

        self.assertIn("record_owner_poll_boot_stage initialized", text)
        self.assertIn("record_owner_poll_boot_stage poll-loop-entered", text)
        self.assertIn("record_owner_poll_boot_stage first-run-pending", text)
        self.assertIn("record_owner_poll_boot_stage first-run-verified", text)
        self.assertIn("record_owner_poll_boot_stage git-remote-started", text)
        self.assertIn("record_owner_poll_boot_stage git-remote-failed", text)
        self.assertIn("record_owner_poll_boot_stage git-remote-completed", text)
        # bb() dispatch runs this on BusyBox and non-BusyBox hosts alike.
        bb = "bb() {" + text.split("bb() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        with tempfile.TemporaryDirectory() as temporary:
            native = Path(temporary) / "native-state"
            native.mkdir()
            destination = native / "supervisor-boot-witness.json"
            script = (
                "set -eu\n"
                "utc_now() { printf '2026-10-20T00:00:00Z\\n'; }\n"
                "DISTRIBUTION_PROFILE=owner-development\n"
                f"OWNER_POLL_BOOT_FILE={shlex.quote(str(destination))}\n"
                'OWNER_POLL_BOOT_STAGE=""\n'
                "OWNER_POLL_BOOT_FINISHED=0\n"
                + bb + witness
            )
            completed = script + "\n".join(
                f"record_owner_poll_boot_stage {stage}"
                for stage in (
                    "initialized", "poll-loop-entered", "first-run-pending",
                    "first-run-verified", "git-remote-started", "git-remote-completed",
                    "first-run-pending",
                )
            )
            execution = subprocess.run(
                ["/bin/sh", "-c", completed + '\nprintf "WITNESS_TMP=%s\\n" "$witness_tmp"\n'],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertRegex(
                execution.stdout,
                r"WITNESS_TMP=" + re.escape(str(destination)) + r"\.tmp\.[0-9]+",
            )
            self.assertEqual(stat.S_IMODE(destination.stat().st_mode), 0o600)
            self.assertFalse(list(native.glob("supervisor-boot-witness.json.tmp.*")))
            result = json.loads(destination.read_text(encoding="utf-8"))
            self.assertEqual(result["schema"], "ordax.owner-supervisor-first-poll/1")
            self.assertEqual(result["stage"], "git-remote-completed")
            self.assertEqual(result["observedAt"], "2026-10-20T00:00:00Z")
            outside = Path(temporary) / "sentinel"
            outside.write_text("untouched", encoding="utf-8")
            destination.unlink()
            destination.symlink_to(outside)
            subprocess.run(["/bin/sh", "-c", script + "record_owner_poll_boot_stage initialized\n"], check=True)
            self.assertTrue(destination.is_symlink())
            self.assertEqual(outside.read_text(encoding="utf-8"), "untouched")

    def test_supervisor_polls_git_without_rebooting_for_normal_updates(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('UPDATE_INTERVAL=${ORDAX_UPDATE_INTERVAL_SECONDS:-5}', text)
        self.assertIn('REMOTE_TIMEOUT=${ORDAX_REMOTE_TIMEOUT_SECONDS:-20}', text)
        self.assertIn('FETCH_TIMEOUT=${ORDAX_FETCH_TIMEOUT_SECONDS:-45}', text)
        self.assertIn('STAGE_TIMEOUT=${ORDAX_STAGE_TIMEOUT_SECONDS:-8}', text)
        self.assertIn('GIT_LOW_SPEED_TIME=${ORDAX_GIT_LOW_SPEED_SECONDS:-15}', text)
        self.assertIn('SURFACE_HEALTH_TIMEOUT=${ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS:-30}', text)
        self.assertIn('INITIAL_SURFACE_HEALTH_TIMEOUT=${ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS:-30}', text)
        self.assertIn('RELOAD_HEALTH_TIMEOUT=${ORDAX_RELOAD_HEALTH_TIMEOUT_SECONDS:-8}', text)
        self.assertIn('RELOAD_FALLBACK_HEALTH_TIMEOUT=${ORDAX_RELOAD_FALLBACK_HEALTH_TIMEOUT_SECONDS:-$SURFACE_HEALTH_TIMEOUT}', text)
        self.assertIn('GIT_TERMINAL_PROMPT=0', text)
        self.assertIn('run_bounded_git "$REMOTE_TIMEOUT" -C "$WORKTREE" ls-remote', text)
        self.assertIn('apply_remote_checkout "$old_sha" "$remote_sha"', text)
        self.assertIn('PULL_BIN=${ORDAX_PULL_BIN:-/usr/local/bin/ordax-pull}', text)
        self.assertIn("classify_changes", text)
        self.assertIn("APPLY_MODE=reload", text)
        self.assertIn("APPLY_MODE=surface-restart", text)
        self.assertIn("APPLY_MODE=supervisor-restart", text)
        self.assertNotIn("poweroff -f", text)

        # Owner/Development live updates remain rebootless. The single reboot
        # primitive belongs only to immutable Portable Stable activation.
        self.assertEqual(text.count("reboot -f"), 1)
        portable_reboot = text.split("portable_reboot_now() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("bb reboot -f", portable_reboot)
        for owner_function in (
            "apply_remote_checkout",
            "stage_candidate_release",
            "classify_changes",
            "apply_update",
        ):
            marker = f"{owner_function}() {{"
            if marker not in text:
                continue
            body = text.split(marker, 1)[1].split("\n}", 1)[0]
            self.assertNotIn("reboot -f", body, owner_function)

    def test_surface_health_recovery_is_bounded_to_seconds_not_minutes(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn(
            'SURFACE_HEALTH_TIMEOUT=${ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS:-30}',
            text,
        )
        self.assertIn(
            'INITIAL_SURFACE_HEALTH_TIMEOUT=${ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS:-30}',
            text,
        )
        self.assertIn(
            '[ "$SURFACE_HEALTH_TIMEOUT" -ge 15 ] 2>/dev/null || SURFACE_HEALTH_TIMEOUT=30',
            text,
        )
        self.assertIn(
            '[ "$INITIAL_SURFACE_HEALTH_TIMEOUT" -ge 15 ] 2>/dev/null || INITIAL_SURFACE_HEALTH_TIMEOUT=30',
            text,
        )
        self.assertNotIn(
            'SURFACE_HEALTH_TIMEOUT=${ORDAX_SURFACE_HEALTH_TIMEOUT_SECONDS:-180}',
            text,
        )
        self.assertNotIn(
            'INITIAL_SURFACE_HEALTH_TIMEOUT=${ORDAX_INITIAL_SURFACE_HEALTH_TIMEOUT_SECONDS:-180}',
            text,
        )
    def test_git_update_operations_are_bounded(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('${BUSYBOX_BIN:+$BUSYBOX_BIN} setsid /bin/sh -c', text)
        self.assertIn('wait "$watchdog_pid" 2>/dev/null || true', text)
        self.assertIn('kill -TERM "-$$"', text)
        self.assertIn('-c http.lowSpeedLimit=1', text)
        self.assertIn('-c "http.lowSpeedTime=$GIT_LOW_SPEED_TIME"', text)
        self.assertIn('remote check failed (category=$remote_check_reason', text)
        self.assertIn('Git fetch failed or timed out after ${FETCH_TIMEOUT}s', text)
        self.assertIn('write_update_state "$current" network-error none', text)
        self.assertIn('write_update_state "$old_sha" pull-error none', text)

    def test_hot_update_checkout_transaction_has_one_atomic_owner(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        pull = DEV_PULL.read_text(encoding="utf-8")
        self.assertIn("apply_remote_checkout()", text)
        self.assertIn('fetch --no-tags origin', text)
        self.assertIn('merge-base --is-ancestor "$checkout_previous_sha" "$checkout_target_sha"', text)
        self.assertIn('PULL_BIN=${ORDAX_PULL_BIN:-/usr/local/bin/ordax-pull}', text)
        self.assertIn('ORDAX_EXPECTED_SHA="$checkout_target_sha"', text)
        self.assertIn('"$PULL_BIN" >>"$UPDATE_LOG" 2>&1', text)
        apply = text.split("apply_remote_checkout() {", 1)[1].split("\n}\n\nbb mkdir -p", 1)[0]
        self.assertNotIn('reset --hard "$expected_sha"', apply)
        self.assertNotIn('sparse-checkout set --no-cone', apply)
        self.assertNotIn("repair_dirty_checkout", apply)
        self.assertIn("replace_runtime_checkout()", pull)
        # The live directory must never vanish between two independent mv calls.
        # Only a single kernel exchange may replace an existing checkout.
        self.assertIn('atomic_checkout_exchange "$WORKTREE" "$stage"', pull)
        self.assertIn('atomic_checkout_exchange "$WORKTREE" "$retired"', pull)
        self.assertIn('"$EXCHANGE_BIN" --exchange "$atomic_left" "$atomic_right" "$TRANSACTION_FILE"', pull)
        self.assertIn('"$EXCHANGE_BIN" --seal-state "$STATE_DIR"', pull)
        self.assertIn('EXCHANGE_BIN=${ORDAX_CHECKOUT_EXCHANGE_BIN:-/usr/local/bin/ordax-checkout-exchange}', pull)
        self.assertNotIn('mv "$WORKTREE" "$retired"', pull)
        self.assertIn('mv "$stage" "$WORKTREE"', pull)  # first installation only
        self.assertIn('EXPECTED_SHA=${ORDAX_EXPECTED_SHA:-}', pull)
        self.assertIn('checkout_target_sha=$2', apply)
        self.assertIn('checkout_fetched_sha', apply)
        self.assertIn('CHECKOUT_ERROR=handoff-target-mutation', apply)
        base_progress = text.split("derive_base_update_progress() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("base_progress_target_sha=$1", base_progress)
        self.assertNotIn("expected_sha=$1", base_progress)
        self.assertIn('PULL_PHASE=handoff-validation', pull)
        self.assertIn('[ "$cached_main" != "$EXPECTED_SHA" ]', pull)
        self.assertIn('cat-file -e "$EXPECTED_SHA^{commit}"', pull)
        # Supervisor-owned delivery uses local fetched Git objects only.
        # Remote discovery remains available solely to standalone Pull.
        self.assertIn('if remote_sha=$(remote_main_sha "$REMOTE_STDERR_FILE"); then', pull)
        self.assertIn('PULL_PHASE=$(remote_failure_phase "$REMOTE_STDERR_FILE")', pull)
        self.assertIn('PULL_PHASE=handoff-ref-mismatch', pull)
        self.assertNotIn('remote_sha=$(remote_main_sha || true)', pull)
        self.assertIn('checkout local sera preservado', pull)

    def test_owner_base_receipt_preserves_distinct_source_and_artifact_identities(self):
        import os
        source = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        def function(name):
            return name + "() {" + source.split(name + "() {", 1)[1].split("\n}\n", 1)[0] + "\n}"
        script = "\n".join(function(name) for name in (
            "bb", "read_state_value", "is_sha", "dev_base_candidate_ready_for",
            "derive_base_update_progress",
        ))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact, requested, current = "a" * 40, "b" * 40, "c" * 40
            ready = root / "ready"
            ready.write_text(artifact + "\n" + requested + "\n")
            pending = root / "pending"
            pending.write_text(requested + "\n")
            env = {**os.environ, "DEV_BASE_READY_FILE": str(ready),
                   "BOOT_REFRESH_FILE": str(pending),
                   "DEV_BASE_ACTIVATION_READINESS_SHA_FILE": str(root / "activation"),
                   "DEV_BASE_ACTIVATION_READINESS_FILE": str(root / "activation.json"),
                   "DEV_BASE_STAGED_FILE": str(root / "staged"),
                   "DEV_BASE_STAGE_RESULT_FILE": str(root / "staged.json"),
                   "DEV_BASE_FETCHING_FILE": str(root / "fetching"),
                   "DEV_BASE_REQUEST_FILE": str(root / "request")}
            result = subprocess.run(
                ["sh", "-ec", script + '\n'
                 'dev_base_candidate_ready_for "$1"\n'
                 '! dev_base_candidate_ready_for "$2"\n'
                 'derive_base_update_progress "$2"\n'
                 'printf "%s:%s" "$BASE_UPDATE_PHASE" "$BASE_UPDATE_SHA"',
                 "receipt", requested, current],
                env=env, check=True, text=True, capture_output=True,
            )
            self.assertEqual(result.stdout, "candidate-ready:" + artifact)
            # Truncated/extra-line receipts have no identity binding and
            # must never count as ready (including the old single-line form).
            for payload in (
                artifact + "\n",
                artifact + "\n" + requested + "\n" + current + "\n",
                artifact + "\n" + "not-a-sha" + "\n",
            ):
                with self.subTest(payload=payload):
                    ready.write_text(payload)
                    check = subprocess.run(
                        ["sh", "-ec", script + '\n'
                         'if dev_base_candidate_ready_for "$1"; then printf READY; else printf WAIT; fi\n'
                         'derive_base_update_progress "$1"\n'
                         'printf ":%s" "$BASE_UPDATE_PHASE"',
                         "receipt", requested],
                        env=env, check=True, text=True, capture_output=True,
                    )
                    self.assertEqual(check.stdout, "WAIT:waiting-candidate")

    def test_supervisor_consumes_only_matching_postflight_receipt(self):
        import os
        import json
        source = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        def function(name):
            return name + "() {" + source.split(name + "() {", 1)[1].split("\n}\n", 1)[0] + "\n}"
        script = "\n".join(function(name) for name in (
            "bb", "read_state_value", "is_sha", "reconcile_dev_base_promotion",
        ))
        script += "\nlog() { :; }\nreconcile_dev_base_promotion\n"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact, request, newer = "a" * 40, "b" * 40, "c" * 40
            (root / "promoted").write_text(artifact + "\n" + request + "\n")
            (root / "result").write_text(json.dumps({
                "source_commit": artifact, "requested_source_commit": request,
                "status": "promoted", "postflight_verified": True, "health_verified": True,
            }))
            pending = root / "pending"
            requested = root / "request"
            env = {**os.environ, "DISTRIBUTION_PROFILE": "owner-development",
                   "BOOT_REFRESH_FILE": str(pending), "DEV_BASE_REQUEST_FILE": str(requested),
                   "DEV_BASE_PROMOTED_FILE": str(root / "promoted"),
                   "DEV_BASE_PROMOTION_RESULT_FILE": str(root / "result")}
            for revision in (newer, request):
                pending.write_text(revision + "\n")
                requested.write_text(revision + "\n")
                subprocess.run(["sh", "-ec", script], env=env, check=True)
                self.assertEqual(pending.exists(), revision == newer)
                self.assertEqual(requested.exists(), revision == newer)

    def test_native_base_request_is_not_blocked_by_pending_helper_installation(self):
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        manifest = (ROOT / "system/services/base-update/dev-helper-manifest.tsv").read_text(encoding="utf-8")
        installer = (ROOT / "system/services/base-update/dev-helpers.sh").read_text(encoding="utf-8")
        native_requirements = [
            tuple(line.split(chr(9))) for line in manifest.splitlines()
            if line and not line.startswith("#")
        ]
        self.assertIn(
            (
                "bootstrap/dev-base/ordax-pull",
                "usr/local/bin/ordax-pull",
                "usr/local/bin/ordax-checkout-exchange@prototype-ordax.checkout-exchange/1",
            ),
            native_requirements,
        )
        self.assertIn('native_actual_abi=$("$native_target" --abi 2>/dev/null)', installer)
        self.assertLess(
            installer.index('require_native_prerequisite "$native_prerequisite"'),
            installer.index('stage_helper "$source_relative" "$target_relative"'),
        )
        poll = supervisor.rsplit('    if [ "$remote_sha" = "$current" ]; then', 1)[1]
        poll = poll.split('    if [ -n "$rejected_sha" ]', 1)[0]
        self.assertLess(
            poll.index('request_dev_base_candidate "$current"'),
            poll.index('refresh_dev_helpers "$current"'),
        )
        failed = supervisor.split('if ! apply_remote_checkout "$old_sha" "$remote_sha"; then', 1)[1]
        failed = failed.split('    new_sha=$(current_sha)', 1)[0]
        self.assertIn('if [ "$LOW_LEVEL_CHANGED" -eq 1 ]', failed)
        self.assertIn('validate_updated_tree "$APPLY_MODE"', failed)
        self.assertIn('mark_boot_refresh_required "$active_after_failure"', failed)
        self.assertIn('request_dev_base_candidate "$active_after_failure"', failed)
        self.assertIn('write_update_state "$active_after_failure" pull-error none', failed)

    def test_existing_checkout_backoff_also_bounds_current_sha_helper_refresh(self):
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        same_sha = supervisor.rsplit('    if [ "$remote_sha" = "$current" ]; then', 1)[1]
        same_sha = same_sha.split('    if [ -n "$rejected_sha" ]', 1)[0]
        # A pending Base request is still issued before throttling the helper.
        self.assertLess(
            same_sha.index('request_dev_base_candidate "$current"'),
            same_sha.index('checkout_retry_pending "$current" "$current"'),
        )
        self.assertLess(
            same_sha.index('checkout_retry_pending "$current" "$current"'),
            same_sha.index('refresh_dev_helpers "$current"'),
        )
        self.assertIn('if [ "$OWNER_MANUAL_CHECK" -ne 1 ] &&', same_sha)
        self.assertIn('record_checkout_failure "$current" "$current" "helper-refresh-failed"', same_sha)
        self.assertIn('set_update_context error "$current" "" "checkout-retry-wait"', same_sha)
        self.assertLess(
            same_sha.index('record_checkout_failure "$current" "$current" "helper-refresh-failed"'),
            same_sha.index('rm -f "$CHECKOUT_RETRY_FILE"'),
        )
        self.assertEqual(
            supervisor.count('CHECKOUT_RETRY_FILE=$STATE_DIR/native-state/git-checkout-retry'), 1,
        )

    def test_pull_error_stage_and_committed_helper_receipt_are_consistent(self):
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        pull = DEV_PULL.read_text(encoding="utf-8")
        # A stale volatile stage cannot be associated with another attempt.
        self.assertIn('PULL_RESULT_FILE=$UPDATE_RUN_DIR/pull-result', supervisor)
        self.assertIn('rm -f "$PULL_RESULT_FILE"', supervisor)
        self.assertIn('PULL_RESULT_FILE=$RUN_DIR/pull-result', pull)
        self.assertIn('trap \'record_pull_exit "$?"\' EXIT', pull)
        self.assertIn('PULL_PHASE=helper-refresh', pull)
        self.assertIn('refresh_dev_helpers "$current" || exit 1', pull)
        self.assertIn('CHECKOUT_ERROR="pull-$checkout_pull_phase-failed"', supervisor)
        # Atomic source checkout is durable before helper activation, so the
        # displayed sourceSha must reflect the actual checkout on error.
        self.assertIn('active_after_failure=$(current_sha)', supervisor)
        self.assertIn('[ "$active_after_failure" = "$remote_sha" ]', supervisor)
        self.assertIn('write_update_state "$active_after_failure" pull-error none', supervisor)
        # Never mark this SHA healthy until canonical installed helpers agree.
        self.assertIn('helper_sha=$(read_state_value "$DEV_HELPERS_SHA_FILE")', supervisor)
        self.assertIn('[ "$helper_sha" != "$current" ]', supervisor)
        self.assertIn('set_update_context error "$current" "" "helper-refresh-failed"', supervisor)

    def test_dirty_runtime_checkout_is_diagnosed_and_preserved_by_pull_owner(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        pull = DEV_PULL.read_text(encoding="utf-8")
        self.assertNotIn("record_dirty_checkout()", text)
        self.assertNotIn("repair_dirty_checkout()", text)
        self.assertIn("DIRTY_CHECKOUT_DIR=$STATE_DIR/dirty-checkout", pull)
        self.assertIn("record_dirty_checkout()", pull)
        self.assertIn('diff --binary --no-ext-diff HEAD', pull)
        self.assertNotIn('replace_runtime_checkout "$remote_sha" dirty', pull)
        self.assertIn("quarantine_dirty_checkout()", pull)
        self.assertIn("edicoes locais preservadas em quarentena", pull)
        self.assertIn("checkout mudou durante staging; edicoes preservadas", pull)

    def test_candidate_is_preflighted_before_live_checkout_switch(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("validate_candidate_tree()", text)
        self.assertIn('show "$candidate_sha:$candidate_path"', text)
        self.assertIn('cat-file -e "$candidate_sha:$candidate_path"', text)
        self.assertIn('ls-tree "$candidate_sha" -- "$candidate_path"', text)
        self.assertIn('candidate_shell_is_valid "$candidate_sha" system/supervisor', text)
        self.assertIn("candidate-preflight-failed", text)
        self.assertIn('reason=${CHECKOUT_ERROR:-checkout-failed}', text)
        self.assertIn('temporary=$UPDATE_RUN_DIR/candidate-shell.tmp', text)
        self.assertLess(
            text.index('validate_candidate_tree "$checkout_target_sha"'),
            text.index('ORDAX_EXPECTED_SHA="$checkout_target_sha"'),
        )

    def test_common_reload_path_uses_fast_staged_preflight(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('classify_changes "$checkout_previous_sha" "$checkout_target_sha"', text)
        self.assertIn('validate_candidate_tree "$checkout_target_sha" "$APPLY_MODE"', text)
        self.assertLess(
            text.index('classify_changes "$checkout_previous_sha" "$checkout_target_sha"'),
            text.index('ORDAX_EXPECTED_SHA="$checkout_target_sha"'),
        )
        candidate = text.split("validate_candidate_tree() {", 1)[1].split(
            "surface-restart|supervisor-restart)", 1
        )[0]
        self.assertIn("reload)", candidate)
        self.assertIn(
            'candidate_path_exists "$candidate_sha" system/composition/native/main.mjs',
            candidate,
        )
        self.assertNotIn("candidate_shell_is_valid", candidate)
        self.assertIn(
            'wait_for_surface_health "$new_sha" "$RELOAD_HEALTH_TIMEOUT"',
            text,
        )
        self.assertIn('validate_updated_tree "$APPLY_MODE"', text)

    def test_candidate_release_is_staged_before_live_checkout_switch(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('RELEASES_DIR=${ORDAX_RELEASES_DIR:-$STATE_DIR/releases}', text)
        self.assertIn('STAGED_RELEASE_FILE=$STATE_DIR/staged-release-sha', text)
        self.assertIn('STAGE_TIMEOUT=${ORDAX_STAGE_TIMEOUT_SECONDS:-8}', text)
        self.assertIn("stage_candidate_release()", text)
        self.assertIn("staged_release_tree_is_valid()", text)
        self.assertIn(
            'archive --format=tar "$candidate_sha" system >"$stage_archive"',
            text,
        )
        self.assertIn(
            'run_bounded_update_job yes "$STAGE_TIMEOUT" /bin/busybox tar -xf',
            text,
        )
        self.assertIn('write_state_value "$STAGED_RELEASE_FILE" "$candidate_sha"', text)
        self.assertIn('CHECKOUT_ERROR=candidate-stage-failed', text)
        self.assertLess(
            text.index('stage_candidate_release "$checkout_target_sha" "$APPLY_MODE"'),
            text.index('ORDAX_EXPECTED_SHA="$checkout_target_sha"'),
        )

    def test_staging_normalizes_entrypoint_exec_bits(self):
        # Regression: a content-only push dropped +x from ordax-surface in
        # Git (100755 -> 100644) and first-boot staging validation bricked
        # the Surface. The staged slot must normalize entrypoint modes.
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        staging = text.split("stage_candidate_release() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('"$stage_dir/system/surface/bin/ordax-surface"', staging)
        self.assertIn('bb chmod +x "$staged_entry"', staging)
        self.assertLess(
            staging.index("chmod +x"),
            staging.index("staged_release_tree_is_valid"),
        )
        surface = SYSTEM_SUPERVISOR.parent / "surface" / "bin" / "ordax-surface"
        self.assertTrue(surface.stat().st_mode & 0o111)

    def test_runtime_neutral_update_does_not_materialize_a_release_slot(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        staging = text.split("stage_candidate_release() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('if [ "$candidate_mode" = none ]; then', staging)
        self.assertIn('write_state_value "$LAST_STAGE_DURATION_FILE" "0"', staging)
        self.assertIn("return 0", staging)
        self.assertNotIn("fetch --no-tags", staging)
        self.assertNotIn("ls-remote", staging)

    def test_runtime_neutral_main_change_is_not_recorded_as_notebook_application(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        apply_case = text.split('    case "$APPLY_MODE" in', 1)[1]
        none_block = apply_case.split('        none)\n', 1)[1].split('            ;;', 1)[0]
        self.assertNotIn('record_applied "$new_sha"', none_block)
        self.assertIn('rm -f "$ATTEMPT_STARTED_EPOCH_FILE"', none_block)
        self.assertIn('refresh_release_history', none_block)
        self.assertIn("repository update has no device delivery effect", none_block)
        self.assertIn("low-level delivery observed; application remains pending boot refresh", none_block)

    def test_live_reload_uses_lightweight_git_object_staging(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        staging = text.split("stage_candidate_release() {", 1)[1].split("\n}\n", 1)[0]
        reload_fast_path = staging.split('if [ "$candidate_mode" = reload ]; then', 1)[1].split("fi", 1)[0]
        self.assertIn('write_state_value "$STAGED_RELEASE_FILE" "$candidate_sha"', reload_fast_path)
        self.assertIn('write_state_value "$LAST_STAGE_DURATION_FILE" "0"', reload_fast_path)
        self.assertIn("live-safe candidate staged in fetched Git objects", reload_fast_path)
        self.assertIn("return 0", reload_fast_path)
        self.assertNotIn("archive --format=tar", reload_fast_path)
        self.assertNotIn("tar -xf", reload_fast_path)


    def test_update_latency_is_recorded_without_external_timing(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("LAST_APPLY_DURATION_FILE=$STATE_DIR/last-apply-duration-seconds", text)
        self.assertIn("LAST_STAGE_DURATION_FILE=$STATE_DIR/last-stage-duration-seconds", text)
        self.assertIn("ATTEMPT_STARTED_EPOCH_FILE=$UPDATE_RUN_DIR/attempt-started-epoch", text)
        self.assertIn("record_elapsed_seconds()", text)
        self.assertIn('write_state_value "$ATTEMPT_STARTED_EPOCH_FILE" "$(epoch_now)"', text)
        self.assertIn('record_elapsed_seconds "$attempt_started" "$LAST_APPLY_DURATION_FILE"', text)
        self.assertIn('record_elapsed_seconds "$stage_started" "$LAST_STAGE_DURATION_FILE"', text)
        self.assertIn('"lastApplyDurationSeconds":%s', text)
        self.assertIn('"lastStageDurationSeconds":%s', text)
        self.assertIn('"stagedReleaseSha":"%s"', text)

    def test_delivery_numbers_are_pr_independent_and_history_is_bounded(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        host = NATIVE_HOST_SERVER.read_text(encoding="utf-8")
        presentation = UPDATE_PRESENTATION.read_text(encoding="utf-8")
        overview = SYSTEM_OVERVIEW.read_text(encoding="utf-8")
        self.assertIn("delivery_number_for_sha()", text)
        self.assertIn('rev-list --first-parent --count "$DELIVERY_EPOCH_SHA..$source_sha"', text)
        self.assertIn("DELIVERY_EPOCH_NUMBER=220", text)
        self.assertIn("system boot bootstrap", text)
        self.assertIn(":(exclude,glob)system/**/*.md", text)
        self.assertIn(":(exclude,glob)boot/**/*.md", text)
        self.assertIn(":(exclude,glob)bootstrap/**/*.md", text)
        self.assertIn(":(exclude,glob)bootstrap/**/prove_*", text)
        self.assertNotIn("Merge pull request #", text)
        self.assertNotIn("version_number_for_sha()", text)
        self.assertIn("UPDATE_HISTORY_FILE=$STATE_DIR/native-state/update-history.tsv", text)
        self.assertIn("RELEASE_HISTORY_FILE=$STATE_DIR/native-state/release-history.tsv", text)
        self.assertIn("UPDATE_HISTORY_MAX_ENTRIES=200", text)
        self.assertIn("RELEASE_HISTORY_MAX_ENTRIES=80", text)
        self.assertIn("refresh_release_history()", text)
        self.assertIn("append_application_history()", text)
        self.assertIn('bb tail -n "$UPDATE_HISTORY_MAX_ENTRIES"', text)
        self.assertIn('"deliveryNumber":%s', text)
        self.assertIn('"versionNumber":%s', text)
        self.assertIn('record_applied "$guard_current" supervisor-restart', text)
        self.assertIn("rolled-back", text)
        self.assertIn('UPDATE_HISTORY_PATH = "/__ordax/native/update-history"', host)
        self.assertIn('"deliveryNumber": version', host)
        self.assertIn("export function deliveryLabel", presentation)
        self.assertIn('t("system.overview.delivery.number"', overview)

    def test_surface_runs_continuous_fail_soft_ntp_sync(self):
        text = SURFACE_RUNTIME.read_text(encoding="utf-8")
        self.assertIn("start_time_sync_agent()", text)
        self.assertIn("/bin/busybox ntpd -n", text)
        self.assertIn("ntpd -q -n", text)
        self.assertIn("-p time.cloudflare.com", text)
        self.assertIn("-p time.google.com", text)
        self.assertIn("-p pool.ntp.org", text)
        self.assertIn("TIME_SYNC_PID=$!", text)
        self.assertIn('"$POWER_BROKER_PID" "$KEYBOARD_SESSION_RESTART_BROKER_PID"', text)
        self.assertIn('"$NETWORK_BROKER_PID" "$TIME_SYNC_PID"', text)
        self.assertIn("quiesce_surface_children()", text)
        self.assertIn("quiesce_surface_children\n", text.split("cleanup() {", 1)[1])
        self.assertIn("automatic time synchronization unavailable; continuing Surface startup", text)

    def test_system_markdown_is_runtime_neutral_before_system_fallback(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        markdown = text.index("system/*.md|boot/*.md|bootstrap/*.md|boot/*/prove_*|bootstrap/*/prove_*)\n")
        next_case = text.index("system/entrypoint|system/supervisor|", markdown + 1)
        broad_system = text.index("system/*)", next_case + 1)
        self.assertLess(markdown, next_case)
        self.assertLess(next_case, broad_system)
        markdown_block = text[markdown:next_case]
        self.assertIn(";;", markdown_block)
        self.assertNotIn("surface_host_changed=1", markdown_block)
        self.assertNotIn("live_surface_changed=1", markdown_block)

    def test_live_safe_and_host_changes_have_distinct_apply_modes(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn(
            "system/apps/*|system/adapters/*|system/contracts/*|system/services/*|system/composition/*|system/surface/ui/*",
            text,
        )
        self.assertIn(
            "system/surface/bin/*|system/surface/runtime/*|system/surface/entrypoint",
            text,
        )
        self.assertIn("system/services/base-update/agent.sh", text)
        host_case = text.split(
            "system/surface/bin/*|system/surface/runtime/*|system/surface/entrypoint",
            1,
        )[1].split(";;", 1)[0]
        self.assertIn("system/services/base-update/agent.sh", host_case)
        self.assertIn("surface_host_changed=1", host_case)
        self.assertIn('log "live-safe system update applied; waiting for Surface health acknowledgement"', text)
        self.assertIn('log "native host update applied; restarting Surface only"', text)
        self.assertIn("exit 75", text)

    def test_base_update_agent_change_requires_surface_launcher_restart(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        classification = text.split("classify_changes() {", 1)[1].split(
            "check_for_update() {",
            1,
        )[0]
        host_case = classification.split(
            "system/services/base-update/agent.sh)",
            1,
        )[0]
        self.assertIn("surface_host_changed=1", classification)
        self.assertNotIn(
            "system/services/base-update/agent.sh",
            classification.split(
                "system/apps/*|system/adapters/*|system/contracts/*|system/services/*",
                1,
            )[1],
        )

    def test_neutral_git_diff_does_not_stage_or_restart_surface(self):
        import os
        source = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        fn = "classify_changes() {" + source.split(
            "classify_changes() {", 1
        )[1].split("\n}\n", 1)[0] + "\n}"
        # Exercise the actual classifier with disposable Git commits.
        fn = ("bb() {" + source.split("bb() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n" + fn)
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            def git(*args):
                return subprocess.run(["git", "-C", directory, *args],
                                      check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            manifest = repo / "system/services/base-update/dev-helper-manifest.tsv"
            manifest.parent.mkdir(parents=True)
            manifest.write_bytes((ROOT / "system/services/base-update/dev-helper-manifest.tsv").read_bytes())
            git("add", ".")
            git("commit", "-m", "base")
            base = git("rev-parse", "HEAD")
            helper = repo / "stage-helper"
            helper.write_text("#!/bin/sh\nprintf canonical\n")
            for paths, expected in [
                (["URGENTE-LEIA.md", "docs/DEV-USB-GIT.md", "tests/test_demo.py"], "none:0"),
                (["bootstrap/dev-base/ordax-pull"], "none:0"),
                (["bootstrap/dev-base/ordax-run", "bootstrap/dev-base/ordax-main-watch"], "none:0"),
                (["bootstrap/dev-base/ordax-rollback"], "none:0"),
                (["system/services/base-update/dev-helpers.sh"], "none:0"),
                (["system/services/README.md"], "none:0"),
                (["docs/contracts/surface-source.json"], "surface-restart:0"),
                (["docs/README.md", "system/supervisor"], "supervisor-restart:0"),
                (["bootstrap/kernel/build.py"], "surface-restart:1"),
                (["bootstrap/kernel/update_engine.py"], "surface-restart:0"),
                (["bootstrap/base-update/promote.py"], "surface-restart:0"),
                (["boot/esp/EFI/BOOT/BOOTX64.EFI"], "surface-restart:0"),
                (["docs/contracts/hardware-support-matrix.json"], "surface-restart:1"),
                (["bootstrap/base/firmware_policy.py"], "surface-restart:1"),
                # Hot reload: UI/CSS/i18n-only deliveries reload in place,
                # even with canonical slot status (helper prints canonical).
                (["system/surface/ui/system-overview-controls.mjs"], "reload:0"),
                (["system/surface/ui/system.css", "system/surface/ui/i18n/system.mjs"], "reload:0"),
                # Long-running launcher-owned processes are not page code:
                # a reload cannot apply them, so they restart the Surface.
                (["system/services/mcp-agent/agent.py"], "surface-restart:0"),
                (["system/services/local-ai/owner-dev-runtime.sh"], "surface-restart:0"),
                # Guardian-copied ACPI action needs guardian refresh.
                (["system/services/power/acpi-button-action.sh"], "supervisor-restart:0"),
                # Freshly invoked per run: next invocation reads new bytes.
                (["system/services/routines/scheduler.py"], "reload:0"),
                (["system/services/base-update/orchestrator.py"], "reload:0"),
                # UI + host change still restarts; unknown system path too.
                (["system/surface/ui/system.css", "system/surface/runtime/native_host_server.py"], "surface-restart:0"),
                (["system/unknown-thing.bin"], "surface-restart:0"),
            ]:
                with self.subTest(paths=paths):
                    git("reset", "--hard", base)
                    for name in paths:
                        path = repo / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(name)
                        git("add", name)
                    git("commit", "-m", "candidate")
                    head = git("rev-parse", "HEAD")
                    env = dict(os.environ, GIT_BIN=shutil.which("git"),
                               WORKTREE=directory, UPDATE_RUN_DIR=directory,
                               SYSTEM_ROOT=str(ROOT / "system"),
                               UPDATE_LOG=str(repo / "log"),
                               OWNER_SURFACE_STAGE_HELPER=str(helper),
                               OWNER_INTELLIGENCE_STAGE_HELPER="")
                    result = subprocess.run(
                        ["sh", "-ec", fn + '\nclassify_changes "$1" "$2"\nprintf "%s:%s" "$APPLY_MODE" "$LOW_LEVEL_CHANGED"',
                         "classify", base, head],
                        env=env, check=True, text=True, capture_output=True,
                    )
                    self.assertEqual(result.stdout, expected)
                    if expected == "reload:0":
                        # A Surface served from a release slot cannot be reloaded into new files.
                        slot = subprocess.run(
                            ["sh", "-ec", fn + '\nclassify_changes "$1" "$2"\nprintf "%s" "$APPLY_MODE"', "classify", base, head],
                            env=dict(env, SURFACE_SYSTEM_ROOT="/state/ordax/releases/x/system"),
                            check=True, text=True, capture_output=True)
                        self.assertEqual(slot.stdout, "surface-restart")

    def test_supervisor_local_commit_gate_and_dirty_quarantine(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        body = text.split("check_for_update() {", 1)[1].split("\n}\n", 1)[0]
        gate = body.split('    registered_sha=$(read_state_value "$CURRENT_FILE")', 1)[1].split(
            "    record_owner_poll_boot_stage git-remote-started", 1
        )[0]
        gate = '    registered_sha=$(read_state_value "$CURRENT_FILE")' + gate
        for error in ("local-commit-unregistered", "local-checkout-unreadable"):
            self.assertIn(error, gate)
        # Dirty edits no longer block: pull quarantines them with receipt.
        self.assertNotIn("local-edits-pending", gate)
        self.assertIn("quarantined with receipt", gate)
        self.assertIn('status --porcelain', gate)
        self.assertIn('OWNER_MANUAL_CHECK:-0', gate)
        self.assertIn('local_head_for_adoption=$current', gate)
        self.assertIn('local-commit-not-published', body)
        self.assertLess(body.index("local-commit-not-published"), body.index('if ! apply_remote_checkout "$old_sha" "$remote_sha"'))

    def test_git_owned_development_helpers_refresh_without_base_candidate(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        classification = text.split("classify_changes() {", 1)[1].split(
            "check_for_update() {",
            1,
        )[0]
        self.assertIn("dev-helper-manifest.tsv", classification)
        self.assertIn('show "$new_sha:system/services/base-update/dev-helper-manifest.tsv"', classification)
        self.assertIn("DEV_HELPERS_CHANGED=1", classification)
        self.assertLess(
            classification.index("dev-helper-manifest.tsv"),
            classification.index('awk -f "$SYSTEM_ROOT/services/base-update/dev-impact.awk"'),
        )
        self.assertNotIn("configure_runtime_sparse_checkout()", text)
        refresh = text.split("refresh_dev_helpers() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('ORDAX_EXPECTED_SHA="$source_sha"', refresh)
        self.assertIn('"$PULL_BIN" >>"$UPDATE_LOG" 2>&1', refresh)
        self.assertIn("refresh_dev_helpers()", text)
        # Canonical ordax-pull owns initial helper installation, not the Supervisor.
        apply = text.split("apply_remote_checkout() {", 1)[1].split("\n}\n", 1)[0]
        self.assertNotIn('refresh_dev_helpers "$expected_sha"', apply)
        self.assertIn('refresh_dev_helpers "$current"', text)
        self.assertIn("DEV_HELPERS_SHA_FILE=$STATE_DIR/dev-helpers-sha", text)
        self.assertIn(
            "system/services/base-update/dev-helpers.sh",
            text,
        )

    def test_low_level_git_update_requests_exact_commit_base_without_host_python_dependency(self):
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        owner = BASE_UPDATE_AGENT.read_text(encoding="utf-8")

        self.assertIn("DEV_BASE_READY_FILE=$STATE_DIR/dev-base-ready-sha", supervisor)
        self.assertIn("DEV_BASE_REQUEST_FILE=$STATE_DIR/dev-base-request-sha", supervisor)
        self.assertIn("request_dev_base_candidate()", supervisor)
        self.assertIn('request_dev_base_candidate "$new_sha"', supervisor)
        self.assertIn('request_dev_base_candidate "$pending_boot_sha"', supervisor)
        self.assertIn(
            'write_state_value "$DEV_BASE_REQUEST_FILE" "$source_sha"',
            supervisor,
        )
        self.assertNotIn('/usr/bin/python3 "$DEV_BASE_CHANNEL"', supervisor)
        self.assertNotIn("DEV_BASE_CANDIDATE_ROOT=", supervisor)
        self.assertNotIn("DEV_BASE_CHANNEL=", supervisor)

        self.assertIn("prepare_dev_base_candidate()", owner)
        self.assertIn('DEV_BASE_REQUEST_FILE=$HOST_STATE_ROOT/dev-base-request-sha', owner)
        self.assertIn('/usr/bin/python3 "$channel"', owner)
        self.assertIn('--source-commit "$request_sha"', owner)
        self.assertIn('--destination-root "$destination"', owner)
        self.assertIn('--version-root "$version_root"', owner)
        self.assertIn("candidate not published yet", owner)
        self.assertIn("current runtime remains active", owner)

        request = supervisor.split("request_dev_base_candidate() {", 1)[1].split(
            "\n}",
            1,
        )[0]
        self.assertNotIn("python3", request)
        self.assertNotIn("reboot", request)
        self.assertNotIn("poweroff", request)

    def test_low_level_changes_are_marked_not_auto_rebooted(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('awk -f "$SYSTEM_ROOT/services/base-update/dev-impact.awk"', text)
        self.assertIn("0|1) LOW_LEVEL_CHANGED=$base_impact", text)
        self.assertIn("boot/*/prove_*|bootstrap/*/prove_*", text)
        self.assertIn("BOOT_REFRESH_FILE=$STATE_DIR/boot-refresh-required", text)
        self.assertIn("mark_boot_refresh_required", text)
        self.assertIn(
            "Base candidate acquisition is delegated to the replaceable base-update owner",
            text,
        )

    def test_rollback_pin_disables_automatic_pull(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("PINNED_FILE=$STATE_DIR/pinned-commit", text)
        self.assertIn("BOOT_REJECTED_FILE=$STATE_DIR/boot-rejected-commit", text)
        self.assertIn('if [ -s "$PINNED_FILE" ]', text)
        self.assertIn('write_update_state "$current" pinned none', text)

    def test_boot_rollback_pin_retries_only_after_remote_main_advances(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('boot_rejected_sha=$(read_state_value "$BOOT_REJECTED_FILE")', text)
        self.assertIn('if [ "$remote_sha" = "$boot_rejected_sha" ]; then', text)
        self.assertIn('"boot-rollback-pinned"', text)
        self.assertIn('rm -f "$PINNED_FILE" "$BOOT_REJECTED_FILE"', text)
        self.assertIn("remote main advanced beyond boot-rejected", text)

    def test_failed_update_is_rolled_back_and_rejected(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("REJECTED_FILE=$STATE_DIR/rejected-commit", text)
        self.assertIn("rollback_update()", text)
        self.assertIn('reset --keep "$rollback_target"', text)
        self.assertIn('reset_owner_rollback_checkout "$failed_sha" "$previous_sha"', text)
        self.assertNotIn('reset --hard "$previous_sha"', text)
        self.assertIn('write_update_state "$previous_sha" rolled-back "$failed_mode"', text)
        # Rollback success is health-proven, not process-liveness only:
        # publish restored SHA (host only acks snapshot sourceSha), start,
        # wait for health, and only then record rolled-back history/state.
        rollback = text.split("rollback_update() {", 1)[1].split("\n}\n", 1)[0]
        self.assertLess(
            rollback.index('write_update_state "$previous_sha" applied "$failed_mode"'),
            rollback.index("start_surface"),
        )
        self.assertLess(
            rollback.index('wait_for_surface_health "$previous_sha" "$SURFACE_HEALTH_TIMEOUT"'),
            rollback.index('append_application_history "$failed_sha" "$failed_mode" rolled-back'),
        )
        self.assertIn('"rollback-health-timeout"', rollback)
        self.assertIn('write_update_state "$previous_sha" rollback-error "$failed_mode"', rollback)
        self.assertIn('if [ -n "$rejected_sha" ] && [ "$remote_sha" = "$rejected_sha" ]', text)
        self.assertIn('write_update_state "$current" rejected none', text)
        self.assertIn("validate_updated_tree", text)

    def test_automatic_rollback_preserves_dirty_and_unregistered_worktree(self):
        import os
        source = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        fn = "reset_owner_rollback_checkout() {" + source.split(
            "reset_owner_rollback_checkout() {", 1
        )[1].split("\n}\n", 1)[0] + "\n}"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.run(["git", "-C", str(repo), *args],
                    check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-b", "main")
            git("config", "user.email", "fixture@example.invalid")
            git("config", "user.name", "Fixture")
            tracked = repo / "source.txt"
            tracked.write_text("known good\n")
            git("add", ".")
            git("commit", "-m", "good")
            previous = git("rev-parse", "HEAD")
            tracked.write_text("failed update\n")
            git("commit", "-am", "candidate")
            candidate = git("rev-parse", "HEAD")
            receipt = root / "current"
            receipt.write_text(candidate + "\n")
            env = dict(os.environ, GIT_BIN=shutil.which("git"), WORKTREE=str(repo),
                       CURRENT_FILE=str(receipt), UPDATE_LOG=str(root / "log"))
            def reset():
                return subprocess.run(["sh", "-ec",
                    'read_state_value() { cat "$1"; }; ' + fn +
                    '\nreset_owner_rollback_checkout "$1" "$2"', "rollback",
                    candidate, previous], env=env, capture_output=True, text=True)
            tracked.write_text("unpublished tracked edit\n")
            self.assertNotEqual(reset().returncode, 0)
            self.assertEqual(tracked.read_text(), "unpublished tracked edit\n")
            self.assertEqual(git("rev-parse", "HEAD"), candidate)
            git("restore", "source.txt")
            local = repo / "new-file"
            local.write_text("untracked edit\n")
            # Untracked files never block rollback and are preserved.
            self.assertEqual(reset().returncode, 0)
            self.assertEqual(local.read_text(), "untracked edit\n")
            self.assertEqual(git("rev-parse", "HEAD"), previous)
            git("reset", "--keep", candidate)
            local.unlink()
            git("commit", "--allow-empty", "-m", "local unpublished commit")
            unpublished = git("rev-parse", "HEAD")
            self.assertNotEqual(reset().returncode, 0)
            self.assertEqual(git("rev-parse", "HEAD"), unpublished)
            git("reset", "--keep", candidate)
            self.assertEqual(reset().returncode, 0)
            self.assertEqual(git("rev-parse", "HEAD"), previous)
            self.assertEqual(tracked.read_text(), "known good\n")
            self.assertEqual(git("status", "--porcelain"), "")

    def test_distinct_new_main_is_eligible_after_a_rejected_delivery(self):
        # A previously rejected SHA must be retained while main still points
        # at that exact failed delivery. A DIFFERENT main commit is a new
        # candidate, not an invitation to wipe rollback state indiscriminately
        # or ignore cold Surface health validation.
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        check = supervisor.split("check_for_update() {", 1)[1].split("\n}\n", 1)[0]
        same_rejected = 'if [ -n "$rejected_sha" ] && [ "$remote_sha" = "$rejected_sha" ]; then'
        new_candidate = (
            'if [ -n "$rejected_sha" ] && [ "$remote_sha" != "$rejected_sha" ]; then\n'
            '        rm -f "$REJECTED_FILE" "$REJECTED_RETRY_FILE"\n'
            '    fi'
        )
        activate = 'if ! apply_remote_checkout "$old_sha" "$remote_sha"; then'
        self.assertIn(same_rejected, check)
        self.assertIn('set_update_context blocked "$remote_sha" "" "rejected-commit-retry-wait"', check)
        self.assertIn("rejected_retry_pending", check)
        self.assertIn(new_candidate, check)
        self.assertIn(activate, check)
        self.assertLess(check.index(same_rejected), check.index(new_candidate))
        self.assertLess(check.index(new_candidate), check.index(activate))
        self.assertIn('if [ "$OWNER_INITIAL_HEALTH_PENDING" -eq 1 ]; then', check)
        self.assertIn('if [ -s "$PINNED_FILE" ]; then', check)
        self.assertIn('if non_ff_target_blocked "$current" "$remote_sha" &&', check)

    def test_owner_rollback_restores_exact_helper_receipt_before_surface(self):
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        helper = supervisor.split("restore_dev_helpers_after_rollback() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('refresh_dev_helpers "$source_sha"', helper)
        self.assertIn('read_state_value "$DEV_HELPERS_SHA_FILE"', helper)
        self.assertIn('return 1', helper)
        for method in ("rollback_boot_candidate()", "rollback_update()"):
            body = supervisor.split(method + " {", 1)[1].split("\n}\n", 1)[0]
            self.assertIn('restore_dev_helpers_after_rollback "$previous_sha"', body)
            self.assertLess(
                body.index('write_state_value "$CURRENT_FILE" "$previous_sha"'),
                body.index('restore_dev_helpers_after_rollback "$previous_sha"'),
            )
            self.assertIn('could not restore Base helpers"', body)
        hot = supervisor.split("rollback_update() {", 1)[1].split("\n}\n", 1)[0]
        self.assertLess(hot.index('restore_dev_helpers_after_rollback "$previous_sha"'),
                        hot.index('start_surface || fail_closed'))

    def test_native_boot_exception_uses_existing_redacted_diagnostic_owner(self):
        composition = (ROOT / "system/composition/native/main.mjs").read_text(encoding="utf-8")
        failure = composition.split("start().catch((error) => {", 1)[1]
        self.assertIn('bootScreen.fail(bootText("surface.boot.failed"));', failure)
        self.assertIn('void createNativeClientDiagnostics(window)', failure)
        self.assertIn('diagnostics.report(renderedSourceSha(window), "composition-bootstrap", error)', failure)
        self.assertIn('.catch(() => {});', failure)
        self.assertNotIn('markHealthy()', failure)

    def test_healthy_current_checkout_clears_stale_rejection(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('healthy_sha=$(read_state_value "$HEALTH_FILE")', text)
        self.assertIn('[ "$rejected_sha" = "$current" ] && [ "$healthy_sha" = "$current" ]', text)
        self.assertIn('rm -f "$REJECTED_FILE"', text)
        self.assertIn('cleared stale rejected state for healthy current checkout', text)

    def test_host_base_telemetry_changes_restart_surface(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("system/services/telemetry/base-agent.sh", text)
        self.assertIn("system/services/telemetry/relay.json", text)
        self.assertIn("surface_host_changed=1", text)

    def test_surface_health_is_bound_to_rendered_ui_sha(self):
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        host = NATIVE_HOST_SERVER.read_text(encoding="utf-8")
        adapter = NATIVE_UPDATE_ADAPTER.read_text(encoding="utf-8")
        self.assertIn("SURFACE_HEARTBEAT_FILE=$UPDATE_RUN_DIR/surface-heartbeat.json", supervisor)
        self.assertIn("surface_heartbeat_sha()", supervisor)
        self.assertIn('rendered_sha=$(surface_heartbeat_sha)', supervisor)
        self.assertIn('[ "$healthy_sha" = "$expected_sha" ] && [ "$rendered_sha" = "$expected_sha" ]', supervisor)
        self.assertIn("clear_surface_health()", supervisor)
        self.assertIn('snapshot.sourceSha !== renderedSourceSha', adapter)
        self.assertIn('JSON.stringify({ sourceSha: renderedSourceSha })', adapter)
        self.assertIn('update_state.get("sourceSha") != source_sha', host)
        self.assertIn("self._empty(409)", host)

    def test_live_reload_requires_surface_health_acknowledgement(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("HEALTH_FILE=$UPDATE_RUN_DIR/healthy-sha", text)
        self.assertIn("surface_health_matches()", text)
        self.assertIn("wait_for_surface_health", text)
        self.assertIn('wait_for_surface_health "$new_sha" "$SURFACE_HEALTH_TIMEOUT"', text)
        self.assertIn('wait_for_surface_health "$guard_current" "$SURFACE_HEALTH_TIMEOUT"', text)
        self.assertIn('rollback_update "$old_sha" "$new_sha" reload', text)
        self.assertIn('wait_for_surface_health "$new_sha" "$SURFACE_HEALTH_TIMEOUT"', text)
        self.assertIn('wait_for_surface_health "$new_sha" "$RELOAD_HEALTH_TIMEOUT"', text)
        self.assertIn("recover_reload_with_surface_restart()", text)
        self.assertIn('wait_for_surface_health "$expected_sha" "$RELOAD_FALLBACK_HEALTH_TIMEOUT"', text)
        self.assertIn("live reload health acknowledgement timed out; restarting Surface once", text)
        self.assertIn("Surface restart fallback acknowledged healthy state", text)
        self.assertIn("late Surface health acknowledgement arrived before rollback commit", text)
        self.assertIn('surface_health_matches "$new_sha"', text)
        self.assertIn('rollback_update "$old_sha" "$new_sha" reload "reload-health-timeout"', text)
        recovery = text.split("recover_reload_with_surface_restart() {", 1)[1].split("\n}\n", 1)[0]
        self.assertEqual(recovery.count("stop_surface"), 1)
        self.assertEqual(recovery.count("start_surface"), 1)
        self.assertLess(
            text.index('recover_reload_with_surface_restart "$new_sha"'),
            text.index('rollback_update "$old_sha" "$new_sha" reload'),
        )
        self.assertIn("updated native Surface host did not render and acknowledge healthy state", text)
        self.assertIn("SUPERVISOR_GUARD_FILE=$STATE_DIR/pending-supervisor-update", text)

    def test_native_server_exposes_loopback_update_state_and_health_endpoint(self):
        text = NATIVE_HOST_SERVER.read_text(encoding="utf-8")
        self.assertIn('UPDATE_PATH = "/__ordax/native/update"', text)
        self.assertIn('HEALTH_PATH = "/__ordax/native/health"', text)
        self.assertIn('UPDATE_STATE_FILE = "/run/ordax-update/state.json"', text)
        self.assertIn('HEALTH_STATE_FILE = "/run/ordax-update/healthy-sha"', text)
        self.assertIn('HEALTH_TOKEN_HEADER = "X-OrdaX-Health-Token"', text)
        self.assertIn("record_surface_health", text)
        self.assertIn("bootRefreshRequired", text)
        self.assertIn(
            'if opaque_signed_module_read_is_trusted(self.headers, self.path, self.command):',
            text,
        )
        self.assertIn('self.send_header("Access-Control-Allow-Origin", "null")', text)
        self.assertNotIn('self.send_header("Access-Control-Allow-Origin", "*")', text)

    def test_native_server_revalidates_static_surface_cache(self):
        # Static files: no-cache + strong ETag, so an unchanged checkout
        # revalidates to a bodyless 304 while any edit (hot reload)
        # serves fresh bytes. Non-static responses stay no-store.
        text = NATIVE_HOST_SERVER.read_text(encoding="utf-8")
        self.assertIn('self.send_header("Cache-Control", "no-cache")', text)
        self.assertIn('self.send_header("ETag", static_etag)', text)
        self.assertIn('self.headers.get("If-None-Match", "")', text)
        self.assertIn("info.st_mtime_ns", text)
        self.assertIn('self.send_header("Cache-Control", "no-store, max-age=0")', text)
        self.assertIn('self.send_header("Pragma", "no-cache")', text)
        self.assertIn('if not parsed_path.startswith("/__ordax/native/"):', text)

    def test_native_composition_owns_reload_watcher_and_update_center(self):
        adapter = NATIVE_UPDATE_ADAPTER.read_text(encoding="utf-8")
        composition = NATIVE_COMPOSITION.read_text(encoding="utf-8")
        controls = UPDATE_CONTROLS.read_text(encoding="utf-8")
        overview = SYSTEM_OVERVIEW.read_text(encoding="utf-8")
        presentation = UPDATE_PRESENTATION.read_text(encoding="utf-8")
        self.assertIn('UPDATE_STATE_PATH = "/__ordax/native/update"', adapter)
        self.assertIn('UPDATE_HEALTH_PATH = "/__ordax/native/health"', adapter)
        self.assertIn("const DEFAULT_INTERVAL_MS = 750;", adapter)
        self.assertIn('state.applyMode === "reload"', adapter)
        self.assertIn("windowRef.location.reload()", adapter)
        self.assertIn("markHealthy()", adapter)
        self.assertIn("subscribe(listener)", adapter)
        self.assertIn("Network/update polling must never take the running Surface down", adapter)
        self.assertIn("createNativeUpdateWatcher", composition)
        self.assertIn("mountUpdateControls", composition)
        self.assertIn("updateWatcher.markHealthy()", composition)
        self.assertIn("updateControls.destroy()", composition)
        self.assertIn('target: "updates"', controls)
        self.assertIn("updateIsAlerting", controls)
        self.assertIn('"rolled-back": "Atualização revertida"', presentation)
        self.assertIn('"Atualização de base pendente"', presentation)
        self.assertIn('"Baixando atualização de Base"', presentation)
        self.assertIn('"Base gravada no slot inativo"', presentation)
        self.assertIn('"Base pronta para ativação"', presentation)
        self.assertIn("overviewUpdateSummaryMessageId", overview)
        self.assertIn('t("system.updates.attention.generic")', overview)
        self.assertNotIn('"Reinício necessário"', overview)
        self.assertIn("lastAppliedAt", overview)
        self.assertIn("rejectedSha", overview)

    def test_stale_rendered_surface_heartbeat_recovers_once_without_restart_storm(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('SURFACE_STALE_SECONDS=${ORDAX_SURFACE_STALE_SECONDS:-90}', text)
        self.assertIn('[ "$SURFACE_STALE_SECONDS" -ge 45 ]', text)
        self.assertIn("surface_heartbeat_epoch()", text)
        self.assertIn("surface_heartbeat_is_fresh()", text)
        self.assertIn("surface_start_grace_active()", text)
        self.assertIn("recover_stale_surface_if_needed()", text)
        self.assertIn('expected_sha=$(read_state_value "$RUNTIME_SURFACE_SHA_FILE")', text)
        self.assertIn('[ "$rendered_sha" = "$expected_sha" ] || return 1', text)
        self.assertIn('SURFACE_STARTED_AT=$(epoch_now)', text)
        self.assertIn('SURFACE_STALE_RECOVERY_ARMED=0', text)
        self.assertIn('SURFACE_STALE_RECOVERY_ARMED=1', text)
        self.assertIn("Surface heartbeat stale or mismatched", text)
        self.assertIn('clear_surface_health', text)
        self.assertIn('stop_surface', text)
        self.assertIn('start_surface || fail_closed "Surface heartbeat recovery restart failed"', text)
        self.assertIn('wait_for_surface_health "$expected_sha" "$SURFACE_HEALTH_TIMEOUT"', text)
        self.assertIn('fail_closed "Surface heartbeat recovery restart did not acknowledge healthy state"', text)
        self.assertIn("Surface heartbeat recovery restart acknowledged healthy state", text)
        self.assertIn("check_owner_initial_surface_health", text)
        self.assertIn("recover_stale_surface_if_needed", text)
        self.assertIn("    first_screen_owns_the_disk || check_for_update", text)

        recovery = text.split("recover_stale_surface_if_needed() {", 1)[1].split("\n}\n", 1)[0]
        self.assertEqual(recovery.count('stop_surface'), 1)
        self.assertEqual(recovery.count('start_surface ||'), 1)
        self.assertLess(recovery.index('start_surface ||'),
                        recovery.index('expected_sha=$(current_sha)', recovery.index('start_surface ||')))
        self.assertLess(recovery.index('wait_for_surface_health "$expected_sha"'),
                        recovery.index('record_runtime_surface_sha "$expected_sha"'))
        self.assertIn('[ "$SURFACE_STALE_RECOVERY_ARMED" -eq 1 ] || return 0', recovery)
        self.assertIn('SURFACE_STALE_RECOVERY_ARMED=1', recovery)

    def test_cold_boot_requires_health_and_can_restore_last_rendered_runtime(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('boot_runtime_sha=$(read_state_value "$RUNTIME_SURFACE_SHA_FILE")', text)
        self.assertIn('clear_surface_health\nif [ "$DISTRIBUTION_PROFILE" = "stable-mvp" ]; then', text)
        self.assertIn("starting shared OrdaX Surface with Stable/MVP signed-release profile", text)
        self.assertIn("starting shared OrdaX Surface with Owner/Development Git hot-update supervisor", text)
        self.assertIn("begin_owner_initial_surface_health", text)
        self.assertIn("check_owner_initial_surface_health", text)
        self.assertIn('wait_for_surface_health "$initial_sha" "$INITIAL_SURFACE_HEALTH_TIMEOUT"', text)
        self.assertIn("owner_monotonic_seconds()", text)
        self.assertIn("OWNER_INITIAL_HEALTH_SINCE", text)
        self.assertIn('rollback_boot_candidate()', text)
        self.assertIn('validate_candidate_tree "$previous_sha" supervisor-restart', text)
        self.assertIn('reset --keep "$rollback_target"', text)
        self.assertIn('reset_owner_rollback_checkout "$failed_sha" "$previous_sha"', text)
        self.assertNotIn('reset --hard "$previous_sha"', text)
        self.assertIn('cold-boot Surface candidate $failed_sha failed health', text)
        self.assertIn('exit 75', text)
        self.assertIn('cold-boot Surface did not become healthy; retrying current checkout once', text)
        self.assertIn('fail_closed "cold-boot Surface failed health after one retry"', text)
        self.assertIn('record_runtime_surface_sha "$initial_sha"', text)

    def test_runtime_surface_sha_tracks_only_runtime_effective_updates(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("RUNTIME_SURFACE_SHA_FILE=$STATE_DIR/runtime-surface-sha", text)
        self.assertIn("record_runtime_surface_sha()", text)
        self.assertIn('"runtimeSurfaceSha":"%s"', text)
        self.assertIn('record_runtime_surface_sha "$previous_sha"', text)
        self.assertGreaterEqual(text.count('record_runtime_surface_sha "$new_sha"'), 2)
        self.assertIn('record_runtime_surface_sha "$guard_current"', text)
        self.assertIn('record_runtime_surface_sha "$(current_sha)"', text)
        none_block = text.split('        none)\n', 1)[1].split('            ;;', 1)[0]
        self.assertNotIn("record_runtime_surface_sha", none_block)

    def test_update_state_carries_operator_visible_metadata(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('"targetSha":"%s"', text)
        self.assertIn('"phase":"%s"', text)
        self.assertIn('"attemptId":"%s"', text)
        self.assertIn('"baseUpdatePhase":"%s"', text)
        self.assertIn('"baseUpdateSha":"%s"', text)
        self.assertIn("derive_base_update_progress()", text)
        self.assertIn("DEV_BASE_STAGED_FILE=$STATE_DIR/base-update/dev-base-staged-sha", text)
        self.assertIn(
            "DEV_BASE_ACTIVATION_READINESS_SHA_FILE=$STATE_DIR/base-update/dev-base-activation-readiness-sha",
            text,
        )
        self.assertIn('"checkedAt":"%s"', text)
        self.assertIn('"lastAppliedSha":"%s"', text)
        self.assertIn('"lastAppliedAt":"%s"', text)
        self.assertIn('"rejectedSha":"%s"', text)
        self.assertIn('"lastError":"%s"', text)
        self.assertIn("set_update_context()", text)
        self.assertIn("clear_update_context()", text)
        self.assertIn("record_applied", text)

    def test_update_transaction_phases_are_explicit_and_bounded(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn('set_update_context fetching "$remote_sha" "$attempt_id" ""', text)
        self.assertIn('set_update_context validating "$new_sha" "$attempt_id" ""', text)
        self.assertIn('set_update_context health-wait "$new_sha" "$attempt_id" ""', text)
        self.assertIn('set_update_context activating "$new_sha" "$attempt_id" ""', text)
        self.assertIn('set_update_context rollback "$failed_sha" "$UPDATE_ATTEMPT_ID" "$reason"', text)
        self.assertIn('printf \'%s %s %s\\n\' "$old_sha" "$new_sha" "$attempt_id"', text)
        self.assertIn('guard_attempt=${3:-}', text)

    def test_update_center_surfaces_transaction_diagnostics(self):
        overview = SYSTEM_OVERVIEW.read_text(encoding="utf-8")
        self.assertIn("UPDATE_PHASE_MESSAGE_IDS", overview)
        self.assertIn("BASE_PHASE_MESSAGE_IDS", overview)
        self.assertIn("baseUpdatePhase", overview)
        self.assertIn("baseUpdateSha", overview)
        self.assertIn('add("baseProgress", t(BASE_PHASE_MESSAGE_IDS[updateSnapshot.baseUpdatePhase]', overview)
        self.assertIn("targetSha", overview)
        self.assertIn('add("attempt", updateSnapshot.attemptId)', overview)
        self.assertIn('updateDiagnosticText(updateSnapshot, t)', overview)
        self.assertIn("lastError", overview)

    def test_guardian_owns_supervisor_lifetime_without_git_or_network(self):
        guardian = SYSTEM_ENTRYPOINT.read_text(encoding="utf-8")
        supervisor = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn("SUPERVISOR=$SYSTEM_ROOT/supervisor", guardian)
        self.assertIn("ORDAX_SUPERVISOR_STALE_SECONDS:-120", guardian)
        self.assertIn('/bin/busybox stat -c %Y "$UPDATE_STATE"', guardian)
        self.assertIn("supervisor heartbeat stale", guardian)
        self.assertIn('exec "$SYSTEM_ENTRYPOINT"', guardian)
        self.assertIn("supervisor requested guardian refresh", guardian)
        self.assertNotIn("ls-remote", guardian)
        self.assertNotIn("fetch --no-tags", guardian)
        self.assertNotIn("reset --hard", guardian)
        self.assertNotIn("surface/entrypoint", guardian)
        self.assertIn("SURFACE_ENTRYPOINT=$SYSTEM_ROOT/surface/entrypoint", supervisor)

    def test_supervisor_updates_refresh_guardian_through_exit_75(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        # The Native Product lifecycle library is sourced by the Supervisor,
        # so updating it must use the same guardian-mediated restart path.
        self.assertIn(
            "system/entrypoint|system/supervisor|system/services/device-agent/native-product-lifecycle.sh|system/services/device-agent/owner-dev-native-product.sh|system/services/device-agent/owner-dev-native-product.txt|system/services/power/acpi-button-action.sh)",
            text,
        )
        self.assertIn("SUPERVISOR_SCRIPT=$SYSTEM_ROOT/supervisor", text)
        self.assertIn('/bin/sh -n "$SUPERVISOR_SCRIPT"', text)
        self.assertIn("asking guardian to restart supervisor without reboot", text)
        self.assertIn("exit 75", text)
        self.assertNotIn('exec "$SYSTEM_ENTRYPOINT"', text)

    def test_supervisor_does_not_confuse_launcher_exit_with_native_host_shutdown(self):
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        helper = text.split("native_host_quiesced() {", 1)[1].split("\n}", 1)[0]
        stopped = text.split("stop_surface() {", 1)[1].split("\n}", 1)[0]
        self.assertIn('native_lock=/run/ordax-surface/native-host-instance.lock', helper)
        self.assertIn('bb flock -n "$native_lock" /bin/true', helper)
        self.assertIn('[ ! -L "$native_lock" ] || return 1', helper)
        starter = text.split("start_surface_from_system() {", 1)[1].split("\n}", 1)[0]
        self.assertIn('if ! native_host_quiesced; then', starter)
        self.assertIn('if ! native_host_quiesced; then', stopped)
        self.assertIn('trap - EXIT HUP INT TERM', stopped)
        self.assertIn('exit 1', stopped)
        self.assertNotIn('[ -n "$SURFACE_PID" ] || return 0', stopped)

    def test_native_host_lock_quiescence_with_real_processes(self):
        # GitHub's generic Ubuntu runner has a minimal BusyBox build with
        # no flock applet. Use the host's util-linux flock to test the kernel
        # contention semantics; the independent Base build separately proves
        # the ACTUAL target BusyBox supports this applet in both directions.
        host_flock = shutil.which("flock")
        if host_flock is None:
            self.skipTest("no host flock; target applet proof runs in Base build")
        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        helper = "native_host_quiesced() {" + text.split(
            "native_host_quiesced() {", 1
        )[1].split("\n}", 1)[0] + "\n}"
        with tempfile.TemporaryDirectory() as temporary:
            lock_path = Path(temporary) / "native-host-instance.lock"
            # Use precisely the production helper, replacing only the test's
            # isolated lock path. No environment-controlled production override.
            helper = helper.replace(
                "/run/ordax-surface/native-host-instance.lock", str(lock_path)
            ).replace("bb flock -n", host_flock + " -n")
            def probe():
                return subprocess.run(["sh", "-c", helper + "\nnative_host_quiesced"],
                                      capture_output=True, timeout=10)
            self.assertEqual(probe().returncode, 0)  # Host never started.
            lock_path.write_bytes(b"")
            lock_path.chmod(0o600)
            self.assertEqual(probe().returncode, 0)  # Stopped host.
            with lock_path.open("rb") as locked:
                fcntl.flock(locked, fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.assertNotEqual(probe().returncode, 0)  # Orphan host alive.
            self.assertEqual(probe().returncode, 0)  # Kernel released lock.
            lock_path.unlink()
            lock_path.symlink_to(Path(temporary) / "another-inode")
            self.assertNotEqual(probe().returncode, 0)  # Unsafe symlink.

    def test_base_resolution_snapshot_is_bounded(self):
        import json

        text = SYSTEM_SUPERVISOR.read_text(encoding="utf-8")
        self.assertIn(
            "DEV_BASE_RESOLUTION_FILE=$STATE_DIR/base-update/dev-base-resolution.json",
            text,
        )
        self.assertIn('"baseResolution":%s', text)
        body = text.split("base_resolution_json() {", 1)[1].split("\n}\n", 1)[0]
        requested = "a" * 40
        chosen = "b" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            resolution = root / "dev-base-resolution.json"
            bb = "bb() {" + text.split("bb() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"

            def run(now=1_700_003_600):
                script = (
                    f'DEV_BASE_RESOLUTION_FILE={resolution}\n'
                    'is_sha() { [ "${#1}" -eq 40 ] || return 1; '
                    'case "$1" in ""|*[!0-9a-f]*) return 1 ;; esac; }\n'
                    f"epoch_now() {{ printf '%s\\n' {now}; }}\n"
                    + bb + "base_resolution_json() {" + body + "\n}\n"
                    + "base_resolution_json\n"
                )
                result = subprocess.run(
                    ["sh", "-c", script], check=True, capture_output=True, text=True,
                )
                return json.loads(result.stdout)

            # Missing file: older/no-request snapshots publish null.
            self.assertIsNone(run())
            resolution.write_text(json.dumps({
                "$schema": "prototype-ordax.dev-base-resolution/1",
                "requested_source_commit": requested,
                "source_commit": chosen,
                "relation": "newer-published",
                "reason": "exact-unpublished-newer-published",
                "first_seen_epoch": 1_700_000_000,
                "updated_epoch": 1_700_000_100,
                "age_seconds": 100,
                "waiting": False,
            }, indent=2, sort_keys=True), encoding="utf-8")
            snapshot = run()
            self.assertEqual(snapshot["requestedSourceCommit"], requested)
            self.assertEqual(snapshot["sourceCommit"], chosen)
            self.assertEqual(snapshot["relation"], "newer-published")
            # Age recomputed from first_seen, not the stale recorded value.
            self.assertEqual(snapshot["ageSeconds"], 3600)
            self.assertFalse(snapshot["waiting"])
            # Waiting: no chosen candidate yet.
            resolution.write_text(json.dumps({
                "requested_source_commit": requested,
                "source_commit": None,
                "relation": "waiting",
                "reason": "no-published-candidate-known",
                "first_seen_epoch": 1_700_000_000,
                "age_seconds": 5,
                "waiting": True,
            }, indent=2, sort_keys=True), encoding="utf-8")
            snapshot = run()
            self.assertIsNone(snapshot["sourceCommit"])
            self.assertTrue(snapshot["waiting"])
            # Malformed/unknown values never reach the snapshot.
            resolution.write_text(
                '{"requested_source_commit": "x", "relation": "waiting",'
                ' "reason": "no-published-candidate-known"}',
                encoding="utf-8",
            )
            self.assertIsNone(run())

    def test_surface_launcher_is_gracefully_restartable(self):
        text = SURFACE_RUNTIME.read_text(encoding="utf-8")
        self.assertIn('GRAPHICS_PID=""', text)
        self.assertIn('terminate_child "$GRAPHICS_PID" "graphics host"', text)
        self.assertIn('kill -KILL "$pid"', text)
        self.assertIn('wait "$pid"', text)
        self.assertIn("trap terminate HUP INT TERM", text)
        self.assertIn("GRAPHICS_PID=$!", text)


if __name__ == "__main__":
    unittest.main()

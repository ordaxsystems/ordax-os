#!/usr/bin/env python3
"""End-to-end regressions for the owner development Git-first workflow."""

from __future__ import annotations

import json
import os
import shutil
import shlex
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
PULL = ROOT / "bootstrap/dev-base/ordax-pull"
ROLLBACK = ROOT / "bootstrap/dev-base/ordax-rollback"
RUN = ROOT / "bootstrap/dev-base/ordax-run"
DEV_INIT = ROOT / "bootstrap/dev-base/ordax-dev-init"
NETWORK = ROOT / "bootstrap/dev-base/ordax-network"
# A receipt the host's valid_first_run_state() accepts as completed:
# exact key set, canonical schema, known locale/time zone and a local
# account mode. The watcher's gate consumes the host's strict verdict,
# so the weak {"completed":true} pattern no longer releases it.
VALID_FIRST_RUN_RECEIPT = (
    '{"accountMode":"local-only","completed":true,"locale":"pt-BR",'
    '"schema":"ordax.first-run-state/1","timeZone":"America/Sao_Paulo"}'
)


class DevelopmentGitFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Compile the actual native syscall primitive, not a fake success shim.
        # Production builds the same source statically under the Dev Base owner.
        compiler = shutil.which("cc")
        if not compiler:
            raise unittest.SkipTest("Linux C compiler required for native swap E2E")
        cls.exchange_build = tempfile.TemporaryDirectory()
        cls.exchange_bin = Path(cls.exchange_build.name) / "ordax-checkout-exchange"
        subprocess.run([
            compiler, "-O2", "-Wall", "-Wextra", "-Werror",
            "-o", str(cls.exchange_bin),
            str(ROOT / "bootstrap/dev-base/ordax_checkout_exchange.c"),
        ], check=True, capture_output=True, text=True, timeout=30)

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "exchange_build"):
            cls.exchange_build.cleanup()
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.remote = self.root / "origin.git"
        self.source = self.root / "source"
        self.worktree = self.root / "workspace/ordax"
        self.state = self.root / "state/ordax"
        # The disposable installed Base must supply the *real* native ABI,
        # independently of the Git-owned shell checkout.
        installed = self.root / "installed-rootfs/usr/local/bin/ordax-checkout-exchange"
        installed.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.exchange_bin, installed)

        self._run(["git", "init", "--bare", "--initial-branch=main", str(self.remote)])
        self._run(["git", "-C", str(self.remote), "config", "uploadpack.allowFilter", "true"])
        self._run(["git", "init", "--initial-branch=main", str(self.source)])
        self._run(["git", "-C", str(self.source), "config", "user.name", "OrdaX Test"])
        self._run(["git", "-C", str(self.source), "config", "user.email", "ordax-test@example.invalid"])
        self._run(["git", "-C", str(self.source), "remote", "add", "origin", self.remote.as_uri()])

        self.commit_v1 = self._commit_runtime("runtime-v1")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _run(
        self,
        argv: list[str],
        *,
        env: dict[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            argv,
            check=check,
            capture_output=True,
            text=True,
            env=env,
        )

    def _commit_runtime(self, marker: str) -> str:
        system = self.source / "system"
        docs = self.source / "docs"
        system.mkdir(parents=True, exist_ok=True)
        docs.mkdir(parents=True, exist_ok=True)
        entrypoint = system / "entrypoint"
        entrypoint.write_text(f"#!/bin/sh\nprintf '%s\\n' '{marker}'\n", encoding="utf-8")
        entrypoint.chmod(entrypoint.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        (docs / "not-runtime.txt").write_text(marker + "\n", encoding="utf-8")

        trust = self.source / "bootstrap/trust/release-ed25519.json"
        trust.parent.mkdir(parents=True, exist_ok=True)
        trust.write_text('{"public":"fixture"}\n', encoding="utf-8")
        channel = self.source / "bootstrap/config/release-envelope-url"
        channel.parent.mkdir(parents=True, exist_ok=True)
        channel.write_text(
            "https://example.invalid/release-envelope.json\n",
            encoding="ascii",
        )
        contracts = docs / "contracts"
        contracts.mkdir(parents=True, exist_ok=True)
        (contracts / "release-trust-policy.json").write_text(
            '{"policy":"fixture"}\n',
            encoding="utf-8",
        )
        (contracts / "minimal-bootstrap.json").write_text(
            '{"bootstrap":"fixture"}\n',
            encoding="utf-8",
        )
        (contracts / "base-update.json").write_text(
            '{"base_update":"fixture"}\n',
            encoding="utf-8",
        )
        base_update = self.source / "bootstrap/base-update"
        base_update.mkdir(parents=True, exist_ok=True)
        for name in ("plan.py", "stage.py", "activate.py", "promote.py"):
            script = base_update / name
            script.write_text(
                f"# fixture {name} for {marker}\n",
                encoding="utf-8",
            )
        dev_base = self.source / "bootstrap/dev-base"
        dev_base.mkdir(parents=True, exist_ok=True)
        for name in (
            "ordax-dev-init",
            "ordax-diagnose",
            "ordax-network",
            "ordax-main-watch",
            "ordax-pull",
            "ordax-rollback",
            "ordax-commit",
            "ordax-run",
        ):
            script = dev_base / name
            script.write_text(
                f"#!/bin/sh\nprintf '%s\\n' 'fixture {name} {marker}'\n",
                encoding="utf-8",
            )
            script.chmod(0o755)
        # The production helper and manifest are used, not a fake success stub.
        # All targets are redirected into the disposable fixture root.
        helper_dir = self.source / "system/services/base-update"
        helper_dir.mkdir(parents=True, exist_ok=True)
        for filename in ("dev-helpers.sh", "dev-helper-manifest.tsv"):
            shutil.copy2(ROOT / "system/services/base-update" / filename,
                         helper_dir / filename)
        remote = self.source / "bootstrap/base-update/owner-development/ordax-remote"
        remote.parent.mkdir(parents=True, exist_ok=True)
        remote.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        remote.chmod(0o755)
        recovery = self.source / "bootstrap/recovery/entrypoint"
        recovery.parent.mkdir(parents=True, exist_ok=True)
        recovery.write_text(
            f"#!/bin/sh\nprintf '%s\\n' 'fixture recovery {marker}'\n",
            encoding="utf-8",
        )
        recovery.chmod(0o755)
        evidence = docs / "evidence"
        evidence.mkdir(parents=True, exist_ok=True)
        for name in (
            "release-trust-ceremony.json",
            "release-trust-proof-manifest.json",
            "release-trust-recovery-envelope.json",
        ):
            (evidence / name).write_text(
                '{"evidence":"fixture"}\n',
                encoding="utf-8",
            )

        self._run(["git", "-C", str(self.source), "add", "system", "docs", "bootstrap"])
        self._run(["git", "-C", str(self.source), "commit", "-m", marker])
        self._run(["git", "-C", str(self.source), "push", "origin", "main"])
        return self._run(
            ["git", "-C", str(self.source), "rev-parse", "HEAD"]
        ).stdout.strip()

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        env.update(
            {
                "ORDAX_REPO_URL": self.remote.as_uri(),
                "ORDAX_REPO_BRANCH": "main",
                "ORDAX_WORKTREE": str(self.worktree),
                "ORDAX_STATE_DIR": str(self.state),
                "ORDAX_DEV_HELPER_TARGET_ROOT": str(self.root / "installed-rootfs"),
                "ORDAX_UPDATE_RUN_DIR": str(self.root / "run/ordax-update"),
                "ORDAX_CHECKOUT_EXCHANGE_BIN": str(self.exchange_bin),
                # Maintenance respawns on /dev/console forever on hardware
                # (PID 1 must never exit); the harness runs it once so the
                # shell exits on stdin EOF instead of hanging the suite.
                "ORDAX_MAINTENANCE_ONCE": "1",
            }
        )
        return env

    def test_local_seed_creates_exact_clean_sparse_main_without_network(self) -> None:
        env = self._env()
        expected_origin = "https://example.invalid/ordax-os.git"
        env["ORDAX_REPO_URL"] = expected_origin
        result = self._run(
            [
                "/bin/sh",
                str(PULL),
                "--seed-from-local",
                str(self.source),
                self.commit_v1,
            ],
            env=env,
        )
        self.assertIn(f"ORDAX_SOURCE_SHA={self.commit_v1}", result.stdout)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v1,
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "symbolic-ref", "--short", "HEAD"]).stdout.strip(),
            "main",
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "remote", "get-url", "origin"]).stdout.strip(),
            expected_origin,
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "status", "--porcelain"]).stdout,
            "",
        )
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        self.assertTrue((self.worktree / "system/entrypoint").is_file())
        self.assertFalse((self.worktree / "docs/not-runtime.txt").exists())
        self.assertEqual((self.state / "dev-helpers-sha").read_text().strip(), self.commit_v1)
        # The cold seed installs the same complete manifest as normal Pull.
        # Verify source bytes, not just presence or a synthetic success token.
        manifest = self.worktree / "system/services/base-update/dev-helper-manifest.tsv"
        for row in manifest.read_text(encoding="utf-8").splitlines():
            if not row or row.startswith("#"):
                continue
            source, target, *_ = row.split("\t")
            installed = self.root / "installed-rootfs" / target
            self.assertTrue(installed.is_file(), target)
            self.assertFalse(installed.is_symlink(), target)
            self.assertEqual(installed.read_bytes(), (self.worktree / source).read_bytes(), target)
            self.assertTrue(installed.stat().st_mode & stat.S_IXUSR, target)

    def _script(
        self,
        script: Path,
        *,
        env: dict[str, str] | None = None,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        completed = subprocess.run(
            ["/bin/sh", str(script)],
            check=False,
            capture_output=True,
            text=True,
            env=env or self._env(),
            stdin=subprocess.DEVNULL,
            timeout=180,
        )
        if check and completed.returncode != 0:
            # A failed fixture must preserve the actual subprocess reason.
            # This suite uses only temporary local Git repositories and no
            # production tokens, network credentials or user files.
            self.fail(
                f"{script.name} exit {completed.returncode}: "
                f"stdout={completed.stdout[-3000:]!r} "
                f"stderr={completed.stderr[-3000:]!r}"
            )
        return completed

    def test_preseeded_checkout_runs_with_remote_git_forbidden(self) -> None:
        env = self._env()
        env["ORDAX_REPO_URL"] = "https://github.invalid/ordaxsystems/ordax-os.git"
        seeded = self._run(
            [
                "/bin/sh",
                str(PULL),
                "--seed-from-local",
                str(self.source),
                self.commit_v1,
            ],
            env=env,
        )
        self.assertIn(f"ORDAX_SOURCE_SHA={self.commit_v1}", seeded.stdout)

        remote_marker = self.root / "unexpected-remote-git"
        guarded_git = self.root / "git-local-only"
        guarded_git.write_text(
            "#!/bin/sh\n"
            "for arg in \"$@\"; do\n"
            "  case \"$arg\" in\n"
            f"    ls-remote|fetch|clone) touch '{remote_marker}'; exit 97 ;;\n"
            "  esac\n"
            "done\n"
            "exec git \"$@\"\n",
            encoding="utf-8",
        )
        guarded_git.chmod(0o755)
        env["ORDAX_GIT_BIN"] = str(guarded_git)

        result = self._script(RUN, env=env)

        self.assertEqual(result.returncode, 0)
        self.assertIn("runtime-v1", result.stdout)
        self.assertIn(f"starting Owner/Development runtime at {self.commit_v1}", result.stdout)
        self.assertFalse(remote_marker.exists())
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "status", "--porcelain"]).stdout,
            "",
        )

    def test_local_run_executes_dirty_source_without_official_promotion(self) -> None:
        self._script(PULL)
        source = self.worktree / "system/entrypoint"
        source.write_text(
            '#!/bin/sh\nprintf "%s|%s|%s|%s\\n" "$PWD" "$ORDAX_LOCAL_DEVELOPMENT" "${ORDAX_SOURCE_SHA-unset}" "$1"\nexit 17\n'
        )
        env = self._env()
        env.update(ORDAX_SOURCE_SHA=self.commit_v1, ORDAX_DISTRIBUTION_PROFILE="owner-development")
        before = {f.relative_to(self.state): f.read_bytes()
                  for f in self.state.rglob("*") if f.is_file()}
        result = self._run(
            ["/bin/sh", str(RUN), "--local", "/bin/sh", "system/entrypoint", "test value"],
            env=env, check=False,
        )
        self.assertEqual(result.returncode, 17)
        self.assertEqual(result.stdout.strip(), f"{self.worktree}|1|unset|test value")
        self.assertIn("execucao local nao promovida", result.stderr)
        self.assertNotIn("ORDAX_SOURCE_SHA=", result.stdout)
        after = {f.relative_to(self.state): f.read_bytes()
                 for f in self.state.rglob("*") if f.is_file()}
        self.assertEqual(after, before)
        self.assertIn("exit 17", source.read_text())
        self.assertFalse((self.root / "run/ordax-update/guardian.log").exists())

    def test_ordax_run_boots_dirty_checkout_and_heals_divergent_record(self) -> None:
        # No-barriers contract: local edits and paperwork divergence warn
        # and heal; neither blocks the owner's runtime from starting.
        self._script(PULL)
        dirty = self.worktree / "system/local-dirty.txt"
        dirty.write_text("dirty\n", encoding="utf-8")
        result = self._script(RUN, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("checkout com edicoes locais; iniciando como esta", result.stderr)
        self.assertIn("runtime-v1", result.stdout)
        self.assertEqual(dirty.read_text(encoding="utf-8"), "dirty\n")

        dirty.unlink()
        (self.state / "current-commit").write_text("0" * 40 + "\n", encoding="ascii")
        result = self._script(RUN, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("current-commit divergente; curando a partir do HEAD", result.stderr)
        self.assertIn("runtime-v1", result.stdout)
        self.assertEqual(
            (self.state / "current-commit").read_text().strip(), self.commit_v1
        )

    def test_helper_refresh_reuses_identical_installed_files_and_repairs_mode(self) -> None:
        self._script(PULL)
        installed = self.root / "installed-rootfs/usr/local/bin"
        run = installed / "ordax-run"
        pull = installed / "ordax-pull"
        before = (run.stat().st_ino, run.stat().st_mtime_ns, run.read_bytes())
        pull.chmod(0o644)
        self._run(["git", "-C", str(self.source), "commit", "--allow-empty", "-m", "metadata update"])
        self._run(["git", "-C", str(self.source), "push", "origin", "main"])
        new_head = self._run(["git", "-C", str(self.source), "rev-parse", "HEAD"]).stdout.strip()
        self._script(PULL)
        self.assertEqual((run.stat().st_ino, run.stat().st_mtime_ns, run.read_bytes()), before)
        self.assertEqual(stat.S_IMODE(pull.stat().st_mode), 0o755)
        self.assertEqual((self.state / "dev-helpers-sha").read_text().strip(), new_head)

    def test_committed_checkout_failure_reports_helper_activation_stage(self) -> None:
        # Helper activation is required even if the atomic Git swap succeeded.
        # Preserve the actual active SHA and a machine-readable error stage.
        self._script(PULL)
        self.commit_v2 = self._commit_runtime("runtime-v2")
        helper = self.source / "system/services/base-update/dev-helpers.sh"
        helper.parent.mkdir(parents=True, exist_ok=True)
        helper.write_text(
            chr(10).join((
                "#!/bin/sh",
                '[ "${ORDAX_TEST_HELPER_APPROVED:-0}" = 1 ] || exit 23',
                'printf "%s\\n" "$ORDAX_SOURCE_SHA" > "$ORDAX_STATE_DIR/dev-helpers-sha"',
                "",
            )),
            encoding="utf-8",
        )
        self._run(["git", "-C", str(self.source), "add", "system"])
        self._run(["git", "-C", str(self.source), "commit", "-m", "failing helper fixture"])
        self._run(["git", "-C", str(self.source), "push", "origin", "main"])
        candidate = self._run(
            ["git", "-C", str(self.source), "rev-parse", "HEAD"]
        ).stdout.strip()
        result = self._script(PULL, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(f"ORDAX_SOURCE_SHA={candidate}", result.stdout)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            candidate,
        )
        self.assertEqual((self.state / "current-commit").read_text().strip(), candidate)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)
        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text().strip(),
            "helper-refresh",
        )

        # The exact same Git candidate can finish its helper activation on
        # the next owner retry without another atomic clone or history rewrite.
        retry_env = self._env()
        retry_env["ORDAX_TEST_HELPER_APPROVED"] = "1"
        recovered = self._script(PULL, env=retry_env)
        self.assertIn(f"ORDAX_SOURCE_SHA={candidate}", recovered.stdout)
        self.assertEqual((self.state / "dev-helpers-sha").read_text().strip(), candidate)
        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text().strip(),
            "completed",
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            candidate,
        )

    def test_supervisor_update_state_cannot_replace_verified_pull_sha(self) -> None:
        """Reproduce actual Supervisor -> state writer -> real Pull handoff.

        This failed on the physical notebook: both the previous and target
        commit exist, but a nested progress formatter changed expected_sha.
        Exercise the production function bodies with real Git and real Pull,
        not a string-only or mocked success assertion.
        """
        self._script(PULL)
        candidate = self._commit_runtime("runtime-v2")
        supervisor = (ROOT / "system/supervisor").read_text(encoding="utf-8")

        def function_body(name: str) -> str:
            marker = name + "() {\n"
            self.assertEqual(supervisor.count(marker), 1, name)
            return marker + supervisor.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"

        script = "\n".join([
            "set -eu",
            # Canonical bb() dispatch: BusyBox on the owner host, the same
            # applet names from PATH on a dev VM without it.
            "BUSYBOX_BIN=\n" + supervisor.split("BUSYBOX_BIN=\n", 1)[1].split(
                "bb() {", 1
            )[0],
            function_body("bb"),
            function_body("apply_remote_checkout"),
            function_body("write_update_state"),
            function_body("base_resolution_json"),
            function_body("derive_base_update_progress"),
            function_body("set_update_context"),
            function_body("run_bounded_update_job"),
            "REPO_URL=$ORDAX_REPO_URL",
            "BRANCH=main",
            "WORKTREE=$ORDAX_WORKTREE",
            "STATE_DIR=$ORDAX_STATE_DIR",
            "UPDATE_RUN_DIR=$ORDAX_UPDATE_RUN_DIR",
            "UPDATE_LOG=$UPDATE_RUN_DIR/update.log",
            "UPDATE_STATE=$UPDATE_RUN_DIR/state.json",
            "PULL_RESULT_FILE=$UPDATE_RUN_DIR/pull-result",
            "FETCH_ERROR_FILE=$UPDATE_RUN_DIR/fetch-stderr",
            "FETCH_RETRY_FILE=$STATE_DIR/native-state/git-fetch-retry",
            "PULL_BIN=" + shlex.quote(str(PULL)),
            "GIT_BIN=git",
            "FETCH_TIMEOUT=25",
            "PULL_TIMEOUT=180",
            "UPDATE_JOB_PID=",
            "supervisor_heartbeat() { :; }",
            "BOOT_REFRESH_FILE=$STATE_DIR/boot-refresh-required",
            "LAST_APPLIED_SHA_FILE=$STATE_DIR/last-applied-sha",
            "LAST_APPLIED_AT_FILE=$STATE_DIR/last-applied-at",
            "RUNTIME_SURFACE_SHA_FILE=$STATE_DIR/runtime-surface-sha",
            "REJECTED_FILE=$STATE_DIR/rejected-commit",
            "STAGED_RELEASE_FILE=$STATE_DIR/staged-release-sha",
            "LAST_APPLY_DURATION_FILE=$STATE_DIR/last-apply-duration-seconds",
            "LAST_STAGE_DURATION_FILE=$STATE_DIR/last-stage-duration-seconds",
            "DEV_BASE_ACTIVATION_READINESS_SHA_FILE=$STATE_DIR/base-update/readiness-sha",
            "DEV_BASE_ACTIVATION_READINESS_FILE=$STATE_DIR/base-update/readiness.json",
            "DEV_BASE_STAGED_FILE=$STATE_DIR/base-update/staged-sha",
            "DEV_BASE_STAGE_RESULT_FILE=$STATE_DIR/base-update/staged-result.json",
            "DEV_BASE_READY_FILE=$STATE_DIR/dev-base-ready-sha",
            "DEV_BASE_FETCHING_FILE=$STATE_DIR/dev-base-fetching-sha",
            "DEV_BASE_REQUEST_FILE=$STATE_DIR/dev-base-request-sha",
            "DEV_BASE_RESOLUTION_FILE=$STATE_DIR/dev-base-resolution.json",
            "is_sha() { case \"$1\" in *[!0-9a-f]*|'') return 1;; esac; [ \"${#1}\" -eq 40 ]; }",
            "UPDATE_PHASE=idle",
            # The extracted Supervisor writer uses the already-validated Dev profile.
            "UPDATE_TRANSPORT=git-main",
            "UPDATE_TARGET_SHA=",
            "UPDATE_ATTEMPT_ID=",
            "UPDATE_ERROR=",
            "BASE_UPDATE_PHASE=none",
            "BASE_UPDATE_SHA=",
            "read_state_value() { [ -s \"$1\" ] && cat \"$1\" || true; }",
            "utc_now() { printf '2026-10-20T22:00:00Z\\n'; }",
            "epoch_now() { date +%s; }",
            "delivery_number_for_sha() { printf '1\\n'; }",
            "log() { printf '%s\\n' \"$*\" >>\"$UPDATE_LOG\"; }",
            "run_bounded_git() { limit=$1; shift; timeout \"$limit\" git \"$@\"; }",
            # The smoke fixture deliberately has no graphical Surface; the
            # checkout, staged candidate and helper activation remain real.
            "classify_changes() { APPLY_MODE=none; }",
            "validate_candidate_tree() { [ \"$1\" = \"$target_sha\" ]; }",
            "stage_candidate_release() { [ \"$1\" = \"$target_sha\" ]; }",
            "previous_sha=" + shlex.quote(self.commit_v1),
            "target_sha=" + shlex.quote(candidate),
            "expected_sha=$target_sha",
            "set_update_context fetching \"$target_sha\" smoke ''",
            "write_update_state \"$previous_sha\" updating none",
            "[ \"$expected_sha\" = \"$target_sha\" ] || exit 61",
            "apply_remote_checkout \"$previous_sha\" \"$target_sha\"",
            "test \"$(git -C \"$WORKTREE\" rev-parse HEAD)\" = \"$target_sha\"",
        ])
        result = self._run(["/bin/sh", "-c", script], env=self._env(), check=False)
        # In this integration the real Supervisor redirects Pull errors to a
        # private update log. Include bounded disposable fixture diagnostics on
        # failure; a blank subprocess stderr hides the actual failing phase.
        update_log = self.root / "run/ordax-update/update.log"
        pull_phase = self.root / "run/ordax-update/pull-result"
        detail = (
            f"Supervisor handoff rc={result.returncode}; "
            f"pull_phase={pull_phase.read_text().strip() if pull_phase.is_file() else 'missing'}; "
            f"update_log={update_log.read_text(errors='replace')[-5000:] if update_log.is_file() else 'missing'}; "
            f"stderr={result.stderr[-1000:]}; stdout={result.stdout[-1000:]}"
        )
        self.assertEqual(result.returncode, 0, detail)
        snapshot = json.loads(
            (self.root / "run/ordax-update/state.json").read_text(encoding="utf-8")
        )
        self.assertEqual(snapshot["sourceSha"], self.commit_v1)
        self.assertEqual(snapshot["updateTransport"], "git-main")
        self.assertEqual(snapshot["targetSha"], candidate)
        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text().strip(),
            "completed",
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            candidate,
        )
        self.assertEqual((self.state / "current-commit").read_text().strip(), candidate)
        self.assertEqual((self.state / "dev-helpers-sha").read_text().strip(), candidate)

    def test_supervisor_fetched_commit_applies_without_second_remote_clone(self) -> None:
        # Reproduce a notebook where Supervisor successfully fetched main,
        # but GitHub becomes unreachable before ordax-pull starts staging.
        self._script(PULL)
        self.commit_v2 = self._commit_runtime("runtime-v2")
        self._run(
            ["git", "-C", str(self.worktree), "fetch", "--no-tags", "origin",
             "refs/heads/main:refs/remotes/origin/main"]
        )
        self.assertEqual(
            self._run(
                ["git", "-C", str(self.worktree), "rev-parse", "refs/remotes/origin/main"]
            ).stdout.strip(),
            self.commit_v2,
        )

        # The Supervisor's candidate acquisition also materializes the
        # required blobs before GitHub disappears, through the real Pull
        # owner mode; a partial Git fetch may contain only trees.
        acquired = self._run(
            ["/bin/sh", str(PULL), "--acquire-candidate", self.commit_v2],
            env=self._env(),
        )
        self.assertIn(f"ORDAX_CANDIDATE_ACQUIRED={self.commit_v2}", acquired.stdout)
        # No alternate delivery system or network proxy: just remove the
        # disposable fixture remote after its exact target has been fetched.
        self.remote.rename(self.root / "temporarily-unreachable-origin.git")
        env = self._env()
        env["ORDAX_EXPECTED_SHA"] = self.commit_v2
        result = self._script(PULL, env=env)

        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text().strip(),
            "completed",
        )
        self.assertIn("candidato ja adquirido e fixado pelo Supervisor", result.stdout)
        self.assertIn("preparando checkout isolado do commit ja validado em cache", result.stdout)
        self.assertIn(f"ORDAX_SOURCE_SHA={self.commit_v2}", result.stdout)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v2,
        )
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v2)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "status", "--porcelain"]).stdout,
            "",
        )

    def test_explicit_pull_delegates_to_active_supervisor_without_mutation(self) -> None:
        self._script(PULL)
        self._commit_runtime("runtime-v2")
        supervisor_path = self.worktree / "system/supervisor"
        # Model the local process identity without starting a real Supervisor.
        process = subprocess.Popen(["sh", "-c", "while :; do sleep 1; done", str(supervisor_path)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            run_dir = self.root / "run/ordax-update"
            (run_dir / "supervisor-heartbeat").write_text(str(process.pid) + "\n")
            first = self.state / "native-state/first-run.json"
            first.parent.mkdir(parents=True, exist_ok=True)
            first.write_text('{"completed":true}\n')
            before = (run_dir / "pull-result").read_bytes()
            first_result = self._script(PULL)
            self.assertIn("ORDAX_PULL_REQUEST=QUEUED", first_result.stdout)
            self.assertNotIn("ORDAX_SOURCE_SHA=", first_result.stdout)
            self.assertEqual((run_dir / "manual-check-request").read_text(), "check-main\n")
            self.assertIn("ORDAX_PULL_REQUEST=QUEUED", self._script(PULL).stdout)
            self.assertEqual((run_dir / "pull-result").read_bytes(), before)
            self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_pull_registers_published_local_commit_and_preserves_previous(self) -> None:
        self._script(PULL)
        self._run(["git", "-C", str(self.worktree), "config", "user.name", "Local Test"])
        self._run(["git", "-C", str(self.worktree), "config", "user.email", "local@example.invalid"])
        entrypoint = self.worktree / "system/entrypoint"
        entrypoint.write_text("#!/bin/sh\nprintf '%s\\n' local-edit\n")
        self._run(["git", "-C", str(self.worktree), "add", "system/entrypoint"])
        self._run(["git", "-C", str(self.worktree), "commit", "-m", "local edit"])
        head = self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip()
        self.assertNotEqual(self._script(PULL, check=False).returncode, 0)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        self._run(["git", "-C", str(self.worktree), "push", "origin", "main"])
        self._script(PULL)
        self.assertEqual((self.state / "current-commit").read_text().strip(), head)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)

    def test_watcher_distinguishes_neutral_update_from_external_pull(self) -> None:
        self._script(PULL)
        new_sha = self._commit_runtime("runtime-v2")
        self._script(PULL)
        watcher = ROOT / "bootstrap/dev-base/ordax-main-watch"
        source = watcher.read_text(encoding="utf-8")
        def function(name):
            body = source.split(name + "() {", 1)[1].split("\n}\n", 1)[0]
            return name + "() {" + body + "\n}\n"
        run_dir = self.root / "run/ordax-update"
        state_json = run_dir / "state.json"
        env = self._env()
        code = (
            'WORKTREE=$ORDAX_WORKTREE; RUN_DIR=$ORDAX_UPDATE_RUN_DIR\n'
            'CURRENT_FILE=$ORDAX_STATE_DIR/current-commit; UPDATE_STATE=$RUN_DIR/state.json\n'
            'log() { :; }\nkill() { printf "RESTART:%s\\n" "$*" >>"$RUN_DIR/test-restart"; }\n'
            + function("read_state_value") + function("is_sha")
            + function("handoff_runtime_drift_if_needed")
            + "handoff_runtime_drift_if_needed 1234\n"
        )
        def observe(source_sha, phase="idle"):
            state_json.write_text(json.dumps({
                "sourceSha": source_sha, "runtimeSurfaceSha": self.commit_v1,
                "status": "running", "phase": phase,
            }, separators=(",", ":")) + "\n")
            marker = run_dir / "test-restart"
            marker.unlink(missing_ok=True)
            self._run(["sh", "-ec", code], env=env)
            return marker.read_text() if marker.exists() else ""
        self.assertEqual(observe(new_sha), "")
        self.assertEqual(observe(self.commit_v1, "health-wait"), "")
        self.assertIn("RESTART:-TERM 1234", observe(self.commit_v1))
        # No-barriers: an untracked owner file does not block the drift
        # refresh; a tracked edit still does, so work is never interrupted
        # mid-change.
        marker = self.worktree / "system/local-edit.txt"
        marker.write_text("edited\n")
        self.assertIn("RESTART:-TERM 1234", observe(self.commit_v1))
        marker.unlink()
        entrypoint = self.worktree / "system/entrypoint"
        original = entrypoint.read_bytes()
        entrypoint.write_bytes(original + b"# tracked local edit\n")
        self.assertEqual(observe(self.commit_v1), "")
        entrypoint.write_bytes(original)
        (self.state / "current-commit").write_text(self.commit_v1 + "\n")
        self.assertEqual(observe(self.commit_v1), "")

    def test_watcher_fallback_pulls_main_only_after_first_run(self) -> None:
        """Run the real polling watcher against a disposable Git remote.

        The running Supervisor is intentionally absent: watcher must defer
        updates until First Run is durably completed, then invoke ordax-pull
        rather than simulating success or replacing runtime files directly.
        """
        self._script(PULL)
        candidate = self._commit_runtime("runtime-v2")

        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        # Model the installed 0755 helper, not the source file's archive mode.
        installed_pull = bin_dir / "ordax-pull"
        shutil.copy2(PULL, installed_pull)
        installed_pull.chmod(0o755)
        env = self._env()
        env["ORDAX_BIN_DIR"] = str(bin_dir)
        env["ORDAX_UPDATE_INTERVAL_SECONDS"] = "5"
        # Fake Surface runtime for the watcher's first-run gate: the
        # real host validator module, copied from this checkout, behind
        # a fake chroot that prefixes an argv path with the runtime
        # root when the path exists there (the pattern of the
        # Supervisor's test_owner_supervisor_real_git_discovery
        # harness). The watcher runs the module's
        # --verify-first-run-receipt mode through it.
        runtime_root = self.root / "runtime-rootfs"
        runtime_dir = runtime_root / "srv/ordax-system/surface/runtime"
        runtime_dir.mkdir(parents=True)
        for module in (ROOT / "system/surface/runtime").glob("*.py"):
            shutil.copyfile(module, runtime_dir / module.name)
        python_link = runtime_root / "usr/bin/python3"
        python_link.parent.mkdir(parents=True, exist_ok=True)
        python_link.symlink_to(sys.executable)
        fake_chroot = self.root / "fake-chroot"
        fake_chroot.write_text(
            "#!/bin/sh\n"
            # The watcher calls "$CHROOT_BIN" chroot <root> <cmd>
            # (BusyBox applet form); drop the applet name first.
            "if [ \"$1\" = chroot ]; then shift; fi\n"
            "root=$1\n"
            "shift\n"
            "count=$#\n"
            "index=0\n"
            "while [ \"$index\" -lt \"$count\" ]; do\n"
            "    arg=$1\n"
            "    shift\n"
            "    if [ -e \"$root$arg\" ]; then arg=$root$arg; fi\n"
            "    set -- \"$@\" \"$arg\"\n"
            "    index=$((index + 1))\n"
            "done\n"
            "exec \"$@\"\n",
            encoding="utf-8",
        )
        fake_chroot.chmod(0o755)
        env["ORDAX_SURFACE_RUNTIME_ROOT"] = str(runtime_root)
        env["ORDAX_CHROOT_BIN"] = str(fake_chroot)
        receipt = self.state / "native-state/first-run.json"
        watch_log = self.state / "main-watch.log"
        result_file = self.root / "run/ordax-update/pull-result"
        initial_result_mtime = result_file.stat().st_mtime_ns
        watcher = ROOT / "bootstrap/dev-base/ordax-main-watch"
        if not Path("/bin/busybox").exists():
            # Owner host/CI guarantee /bin/busybox; on a dev VM without
            # it, point the copied watcher at an applet shim dispatching
            # to the same tools on PATH (grep), nothing else changes.
            shim = bin_dir / "busybox"
            shim.write_text(
                '#!/bin/sh\napplet=$1; shift; exec "$applet" "$@"\n',
                encoding="utf-8",
            )
            shim.chmod(0o755)
            copied = self.root / "ordax-main-watch"
            copied.write_text(
                watcher.read_text(encoding="utf-8").replace(
                    "/bin/busybox", str(shim)
                ),
                encoding="utf-8",
            )
            copied.chmod(0o755)
            watcher = copied

        process = subprocess.Popen(
            ["/bin/sh", str(watcher)],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            startup_deadline = time.monotonic() + 5
            while time.monotonic() < startup_deadline:
                if watch_log.exists() and "watch da main iniciado" in watch_log.read_text(
                    encoding="utf-8"
                ):
                    break
                if process.poll() is not None:
                    self.fail(f"watcher exited before First Run: {process.returncode}")
                time.sleep(0.05)
            else:
                self.fail("watcher did not start")

            # Observe a complete configured 5s polling cycle with no First Run receipt.
            # A premature Pull must not slip through a startup-only assertion.
            time.sleep(5.2)
            self.assertIsNone(process.poll(), "watcher exited while First Run was incomplete")
            self.assertFalse(receipt.exists())
            self.assertEqual(
                self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
                self.commit_v1,
            )
            # Seeding already wrote "completed"; First Run must prevent
            # any further Pull transaction from overwriting that receipt.
            self.assertEqual(result_file.stat().st_mtime_ns, initial_result_mtime)

            receipt.parent.mkdir(parents=True)
            receipt.write_text(VALID_FIRST_RUN_RECEIPT + "\n", encoding="utf-8")
            # The gate only trusts a receipt visible through the
            # runtime root, at the path the chroot mapping produces
            # (a non-/state state dir passes through unchanged).
            planted = Path(str(runtime_root) + str(receipt))
            planted.parent.mkdir(parents=True, exist_ok=True)
            planted.write_text(VALID_FIRST_RUN_RECEIPT + "\n", encoding="utf-8")
            self.assertTrue(json.loads(receipt.read_text(encoding="utf-8"))["completed"])

            deadline = time.monotonic() + 35
            while time.monotonic() < deadline:
                current = self._run(
                    ["git", "-C", str(self.worktree), "rev-parse", "HEAD"],
                ).stdout.strip()
                result_file = self.root / "run/ordax-update/pull-result"
                if current == candidate and result_file.exists() and (
                    result_file.read_text(encoding="utf-8").strip() == "completed"
                ):
                    break
                if process.poll() is not None:
                    self.fail(f"watcher exited during Pull: {process.returncode}")
                time.sleep(0.2)
            else:
                self.fail(
                    "watcher did not automatically apply the verified main commit; "
                    f"log={watch_log.read_text(encoding='utf-8')[-2000:]!r}"
                )

            log_deadline = time.monotonic() + 5
            while time.monotonic() < log_deadline:
                if "main aplicada:" in watch_log.read_text(encoding="utf-8"):
                    break
                if process.poll() is not None:
                    self.fail(f"watcher exited before recording Pull: {process.returncode}")
                time.sleep(0.05)
            else:
                self.fail("watcher did not log the completed main activation")
            self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)
            self.assertEqual((self.state / "current-commit").read_text().strip(), candidate)
            self.assertEqual(
                self._run(["git", "-C", str(self.worktree), "status", "--porcelain"]).stdout,
                "",
            )
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_fetched_candidate_applies_offline_from_local_cache(self) -> None:
        # The Supervisor fetch plus its candidate acquisition already
        # materialized the candidate into the local object cache; losing
        # the remote afterwards must not block applying that exact
        # verified commit (no second clone/fetch). A plain fetch into
        # the blob:none partial clone brings only commits and trees, so
        # acquisition goes through the real Pull owner mode the
        # Supervisor invokes right after fetching.
        self._script(PULL)
        new_sha = self._commit_runtime("runtime-v2")
        self._run([
            "git", "-C", str(self.worktree), "fetch", "--no-tags", "origin",
            "refs/heads/main:refs/remotes/origin/main",
        ])
        acquired = self._run(
            ["/bin/sh", str(PULL), "--acquire-candidate", new_sha],
            env=self._env(),
        )
        self.assertIn(f"ORDAX_CANDIDATE_ACQUIRED={new_sha}", acquired.stdout)
        self.remote.rename(self.root / "temporarily-unreachable-origin.git")
        env = self._env()
        env["ORDAX_EXPECTED_SHA"] = new_sha
        result = self._script(PULL, env=env, check=False)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"ORDAX_SOURCE_SHA={new_sha}", result.stdout)
        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text().strip(),
            "completed",
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            new_sha,
        )
        self.assertEqual((self.state / "current-commit").read_text().strip(), new_sha)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)
        self.assertIn(
            "runtime-v2",
            (self.worktree / "system/entrypoint").read_text(encoding="utf-8"),
        )

    def test_supervisor_expected_sha_must_match_fetched_tracking_ref(self) -> None:
        self._script(PULL)
        self.commit_v2 = self._commit_runtime("runtime-v2")
        self._run(
            ["git", "-C", str(self.worktree), "fetch", "--no-tags", "origin",
             "refs/heads/main:refs/remotes/origin/main"]
        )
        self.remote.rename(self.root / "temporarily-unreachable-origin.git")
        env = self._env()
        env["ORDAX_EXPECTED_SHA"] = self.commit_v1  # stale against fetched main
        result = self._script(PULL, env=env, check=False)

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text().strip(),
            "handoff-ref-mismatch",
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v1,
        )
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)

    def test_clone_pull_rollback_pin_and_explicit_unpin(self) -> None:
        first = self._script(PULL)
        self.assertIn(self.commit_v1, first.stdout)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v1,
        )
        sparse_paths = set(
            self._run(
                ["git", "-C", str(self.worktree), "sparse-checkout", "list"]
            ).stdout.splitlines()
        )
        self.assertEqual(
            sparse_paths,
            {
                "/system/",
                "/bootstrap/base-update/",
                "/bootstrap/dev-base/",
                "/bootstrap/recovery/entrypoint",
                "/bootstrap/trust/",
                "/bootstrap/config/release-envelope-url",
                "/docs/contracts/base-update.json",
                "/docs/contracts/release-trust-policy.json",
                "/docs/contracts/minimal-bootstrap.json",
                "/docs/evidence/release-trust-ceremony.json",
                "/docs/evidence/release-trust-proof-manifest.json",
                "/docs/evidence/release-trust-recovery-envelope.json",
            },
        )
        self.assertTrue((self.worktree / "system/entrypoint").is_file())
        self.assertTrue(
            (self.worktree / "bootstrap/trust/release-ed25519.json").is_file()
        )
        self.assertTrue(
            (self.worktree / "bootstrap/config/release-envelope-url").is_file()
        )
        self.assertTrue(
            (self.worktree / "bootstrap/base-update/stage.py").is_file()
        )
        self.assertTrue(
            (self.worktree / "bootstrap/base-update/activate.py").is_file()
        )
        for helper in (
            "bootstrap/dev-base/ordax-dev-init",
            "bootstrap/dev-base/ordax-diagnose",
            "bootstrap/dev-base/ordax-network",
            "bootstrap/dev-base/ordax-pull",
            "bootstrap/dev-base/ordax-rollback",
            "bootstrap/dev-base/ordax-run",
            "bootstrap/recovery/entrypoint",
        ):
            self.assertTrue((self.worktree / helper).is_file(), helper)
        self.assertTrue(
            (self.worktree / "docs/contracts/base-update.json").is_file()
        )
        self.assertTrue(
            (self.worktree / "docs/contracts/release-trust-policy.json").is_file()
        )
        self.assertTrue(
            (self.worktree / "docs/contracts/minimal-bootstrap.json").is_file()
        )
        self.assertTrue(
            (self.worktree / "docs/evidence/release-trust-ceremony.json").is_file()
        )
        self.assertFalse((self.worktree / "docs/not-runtime.txt").exists())
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        self.assertFalse((self.state / "previous-commit").exists())
        self.assertFalse((self.state / "pinned-commit").exists())

        self.commit_v2 = self._commit_runtime("runtime-v2")
        self._script(PULL)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v2)

        # No-barriers rollback: local work never blocks it and is never
        # discarded. Tracked edits are quarantined as a patch with a
        # receipt; non-colliding untracked files stay exactly in place;
        # a malformed lock record is quarantined and reclaimed.
        entry = self.worktree / "system/entrypoint"
        original = entry.read_bytes()
        entry.write_bytes(original + b"# local edit\n")
        rollback = self._script(ROLLBACK, check=False)
        self.assertEqual(rollback.returncode, 0, rollback.stderr)
        self.assertIn("edicoes locais preservadas em quarentena", rollback.stderr)
        self.assertIn(f"ORDAX_ROLLBACK_SHA={self.commit_v1}", rollback.stdout)
        self.assertIn("runtime-v1", entry.read_text(encoding="utf-8"))
        self.assertEqual((self.state / "pinned-commit").read_text().strip(), self.commit_v1)
        # Receipts swap: previous-commit names the commit rolled back
        # from, so undoing the rollback works fully offline.
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v2)
        quarantine_patches = sorted(
            (self.state / "dirty-checkout").glob("quarantine-*/tracked-changes.patch")
        )
        self.assertTrue(quarantine_patches)
        self.assertIn(
            "# local edit",
            quarantine_patches[-1].read_text(encoding="utf-8", errors="replace"),
        )
        self.assertTrue(
            (self.state / "dirty-checkout/last-quarantine-receipt.txt").is_file()
        )
        # Explicit pull releases the pin and returns to main.
        self._script(PULL)
        self.assertFalse((self.state / "pinned-commit").exists())
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v2)
        self.assertEqual(entry.read_bytes(), original)

        untracked = self.worktree / "system/local-note"
        untracked.write_text("keep me", encoding="utf-8")
        rollback = self._script(ROLLBACK, check=False)
        self.assertEqual(rollback.returncode, 0, rollback.stderr)
        self.assertEqual(untracked.read_text(encoding="utf-8"), "keep me")
        self.assertEqual((self.state / "pinned-commit").read_text().strip(), self.commit_v1)
        self._script(PULL)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v2)

        lock = self.root / "run/ordax-update/pull.lock"
        lock.mkdir()
        (lock / "pid").write_text(str(os.getpid()) + "\n", encoding="ascii")
        rollback = self._script(ROLLBACK, check=False)
        self.assertEqual(rollback.returncode, 0, rollback.stderr)
        self.assertIn("stale/invalid update lock quarantined", rollback.stderr)
        self.assertTrue(
            list((self.root / "run/ordax-update").glob("pull.lock.quarantine.*"))
        )
        self.assertIn(f"ORDAX_ROLLBACK_SHA={self.commit_v1}", rollback.stdout)
        self.assertIn(f"ORDAX_PINNED_SHA={self.commit_v1}", rollback.stdout)
        self.assertEqual((self.state / "pinned-commit").read_text().strip(), self.commit_v1)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v1,
        )
        self.assertIn("runtime-v1", self._script(RUN).stdout)

        # A pinned boot must launch the known-good local Surface without a network pull.
        # The real dev-base builder installs these scripts as executable files. Mirror that
        # installation boundary here instead of relying on the source-tree executable bit.
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        (bin_dir / "ordax-run").write_text(
            f"#!/bin/sh\nexec /bin/sh '{RUN}'\n", encoding="utf-8"
        )
        network_marker = self.root / "network-called"
        pull_marker = self.root / "pull-called"
        (bin_dir / "ordax-network").write_text(
            f"#!/bin/sh\ntouch '{network_marker}'\nexit 99\n", encoding="utf-8"
        )
        (bin_dir / "ordax-pull").write_text(
            f"#!/bin/sh\ntouch '{pull_marker}'\nexit 99\n", encoding="utf-8"
        )
        for path in (bin_dir / "ordax-run", bin_dir / "ordax-network", bin_dir / "ordax-pull"):
            path.chmod(0o755)

        boot_env = self._env()
        boot_env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_WORKSPACE_DIR": str(self.worktree.parent),
                "ORDAX_NETWORK_STATE_DIR": str(self.root / "state/network"),
            }
        )
        boot = self._script(DEV_INIT, env=boot_env)
        self.assertIn("OrdaX: iniciando a Surface local", boot.stdout)
        self.assertIn("OrdaX: iniciando a Surface local", boot.stdout)
        self.assertIn("runtime-v1", boot.stdout)
        self.assertFalse(pull_marker.exists())

        # The explicit pull is the only normal action that releases the sticky rollback.
        self._script(PULL)
        self.assertFalse((self.state / "pinned-commit").exists())
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v2)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v2,
        )

    def test_rollback_toggles_offline_and_completes_interrupted_reset(self) -> None:
        self._script(PULL)
        self.commit_v2 = self._commit_runtime("runtime-v2")
        self._script(PULL)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)

        # Rollback, then rollback again: the second explicit rollback
        # undoes the first without any remote pull.
        self._script(ROLLBACK)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v2)
        undo = self._script(ROLLBACK, check=False)
        self.assertEqual(undo.returncode, 0, undo.stderr)
        self.assertIn(f"ORDAX_ROLLBACK_SHA={self.commit_v2}", undo.stdout)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v2)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v1)
        self.assertEqual((self.state / "pinned-commit").read_text().strip(), self.commit_v2)

        # Interrupted after reset --keep, before the receipts landed:
        # HEAD and pin on the target, current-commit still on v2.
        self._run(["git", "-C", str(self.worktree), "reset", "--hard", self.commit_v1])
        (self.state / "pinned-commit").write_text(self.commit_v1 + "\n", encoding="ascii")
        completed = self._script(ROLLBACK, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(f"ORDAX_ROLLBACK_SHA={self.commit_v1}", completed.stdout)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v2)

        # Interrupted after the previous receipt swapped but before
        # current-commit landed: previous already names v2.
        (self.state / "current-commit").write_text(self.commit_v2 + "\n", encoding="ascii")
        completed = self._script(ROLLBACK, check=False)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual((self.state / "current-commit").read_text().strip(), self.commit_v1)
        self.assertEqual((self.state / "previous-commit").read_text().strip(), self.commit_v2)

    def test_graphical_boot_runs_local_runtime_without_remote_pull_or_runtime_rollback(self) -> None:
        self._script(PULL)
        self.commit_v2 = self._commit_runtime("runtime-v2")
        self._script(PULL)

        bin_dir = self.root / "console-boot-bin"
        bin_dir.mkdir()
        pull_marker = self.root / "console-pull-called"
        runtime_marker = self.root / "console-runtime-called"
        (bin_dir / "ordax-network").write_text(
            "#!/bin/sh\nexit 0\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-pull").write_text(
            f"#!/bin/sh\ntouch '{pull_marker}'\nexit 99\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-rollback").write_text(
            f"#!/bin/sh\nexec /bin/sh '{ROLLBACK}'\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-run").write_text(
            f"#!/bin/sh\ntouch '{runtime_marker}'\nexit 42\n",
            encoding="utf-8",
        )
        for helper in bin_dir.iterdir():
            helper.chmod(0o755)

        boot_env = self._env()
        boot_env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_WORKSPACE_DIR": str(self.worktree.parent),
                "ORDAX_NETWORK_STATE_DIR": str(self.root / "state/network"),
            }
        )

        result = self._script(DEV_INIT, env=boot_env)
        self.assertIn("Checkout local verificado", result.stdout)
        self.assertIn("OrdaX: iniciando a Surface local", result.stdout)
        self.assertTrue(runtime_marker.exists())
        self.assertFalse(pull_marker.exists())
        self.assertFalse((self.state / "boot-rejected-commit").exists())
        self.assertFalse((self.state / "pinned-commit").exists())
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v2,
        )
    def test_healthy_local_checkout_starts_before_network_or_git_update(self) -> None:
        self._script(PULL)

        bin_dir = self.root / "fast-boot-bin"
        bin_dir.mkdir()
        pull_marker = self.root / "fast-pull-called"
        (bin_dir / "ordax-network").write_text(
            "#!/bin/sh\nsleep 1\nexit 0\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-pull").write_text(
            f"#!/bin/sh\ntouch '{pull_marker}'\nexit 99\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-run").write_text(
            f"#!/bin/sh\nexec /bin/sh '{RUN}'\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-rollback").write_text(
            f"#!/bin/sh\nexec /bin/sh '{ROLLBACK}'\n",
            encoding="utf-8",
        )
        for helper in bin_dir.iterdir():
            helper.chmod(0o755)

        env = self._env()
        env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_WORKSPACE_DIR": str(self.worktree.parent),
                "ORDAX_NETWORK_STATE_DIR": str(self.root / "state/network"),
            }
        )
        result = self._script(DEV_INIT, env=env)

        self.assertIn("Checkout local verificado", result.stdout)
        self.assertIn("OrdaX: iniciando a Surface local", result.stdout)
        self.assertIn("runtime-v1", result.stdout)
        self.assertFalse(pull_marker.exists())
        boot_metrics = (self.state / "boot-last.tsv").read_text(encoding="utf-8")
        self.assertTrue(boot_metrics.startswith("fast-graphical\t"))

    def test_dirty_checkout_boots_as_is_with_warning(self) -> None:
        self._script(PULL)
        # No-barriers: a present checkout with uncommitted edits boots
        # as-is with a warning; it is neither absent nor a recovery case.
        dirty = self.worktree / "system/local-change.txt"
        dirty.write_text("local\n", encoding="utf-8")

        bin_dir = self.root / "dirty-boot-bin"
        bin_dir.mkdir()
        pull_marker = self.root / "dirty-pull-called"
        runtime_marker = self.root / "dirty-runtime-called"
        (bin_dir / "ordax-network").write_text(
            "#!/bin/sh\nexit 0\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-pull").write_text(
            f"#!/bin/sh\ntouch '{pull_marker}'\nexit 99\n",
            encoding="utf-8",
        )
        # F2338/P1: the dirty warning is no longer dev-init's --
        # the gate is identity-only and the deferred probe (or
        # ordax-run's own fallback scan) produces it downstream,
        # so the stub must exec the real ordax-run for the warning
        # to be observable here, as in the pinned-boot test above.
        (bin_dir / "ordax-run").write_text(
            f"#!/bin/sh\ntouch '{runtime_marker}'\nexec /bin/sh '{RUN}'\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-rollback").write_text(
            f"#!/bin/sh\nexec /bin/sh '{ROLLBACK}'\n",
            encoding="utf-8",
        )
        for helper in bin_dir.iterdir():
            helper.chmod(0o755)

        env = self._env()
        env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_WORKSPACE_DIR": str(self.worktree.parent),
                "ORDAX_NETWORK_STATE_DIR": str(self.root / "state/network"),
            }
        )
        result = self._script(DEV_INIT, env=env)

        self.assertIn("checkout com edicoes locais; iniciando como esta", result.stderr)
        self.assertNotIn("ausente ou inconsistente", result.stderr)
        self.assertFalse(pull_marker.exists())
        self.assertTrue(runtime_marker.exists())
        self.assertEqual(dirty.read_text(encoding="utf-8"), "local\n")
        boot_metrics = (self.state / "boot-last.tsv").read_text(encoding="utf-8")
        self.assertTrue(boot_metrics.startswith("fast-graphical\t"))

    def test_dev_init_has_no_dead_dirty_checkout_block(self) -> None:
        # F294 A1/A2: behind the fast path sat a block claiming the
        # verified boot refuses a dirty checkout and arming a
        # variable nothing read. It was unreachable in every state
        # (local_checkout_bootable accepts a dirty checkout with a
        # warning and runs first; start_local_surface never returns)
        # and its comment contradicted the code a diagnostician reads
        # during a boot incident. The real behavior is pinned by
        # test_dirty_checkout_boots_as_is_with_warning above; this
        # pins the dead block and the stale current-commit comment
        # (which claimed a divergent record goes through ordax-pull
        # while the code heals it from HEAD, like ordax-run) stay
        # out of the source.
        text = DEV_INIT.read_text(encoding="utf-8")
        self.assertNotIn("dirty_checkout_recovery", text)
        self.assertNotIn("edicoes nao confirmadas", text)
        self.assertNotIn("still refuses a dirty checkout", text)
        self.assertNotIn("a divergent record still goes through ordax-pull", text)

    def test_absent_checkout_boot_keeps_missing_mode(self) -> None:
        # No Pull has ever seeded the worktree: the checkout is absent,
        # not dirty. The recovery handoff must keep the missing mode.
        self.state.mkdir(parents=True, exist_ok=True)

        bin_dir = self.root / "absent-boot-bin"
        bin_dir.mkdir()
        (bin_dir / "ordax-network").write_text(
            "#!/bin/sh\nexit 0\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-pull").write_text(
            "#!/bin/sh\nexit 99\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-run").write_text(
            "#!/bin/sh\nexit 42\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-rollback").write_text(
            f"#!/bin/sh\nexec /bin/sh '{ROLLBACK}'\n",
            encoding="utf-8",
        )
        for helper in bin_dir.iterdir():
            helper.chmod(0o755)

        env = self._env()
        env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_WORKSPACE_DIR": str(self.worktree.parent),
                "ORDAX_NETWORK_STATE_DIR": str(self.root / "state/network"),
            }
        )
        result = self._script(DEV_INIT, env=env)

        self.assertIn("ausente ou inconsistente", result.stderr)
        self.assertNotIn("edicoes nao confirmadas", result.stderr)
        boot_metrics = (self.state / "boot-last.tsv").read_text(encoding="utf-8")
        self.assertTrue(boot_metrics.startswith("recovery-no-checkout\t"))

    def test_seed_boot_does_not_require_or_create_version_store(self) -> None:
        self._script(PULL)

        bin_dir = self.root / "seed-boot-bin"
        bin_dir.mkdir()
        (bin_dir / "ordax-network").write_text(
            "#!/bin/sh\nexit 0\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-run").write_text(
            f"#!/bin/sh\nexec /bin/sh '{RUN}'\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-rollback").write_text(
            f"#!/bin/sh\nexec /bin/sh '{ROLLBACK}'\n",
            encoding="utf-8",
        )
        for helper in bin_dir.iterdir():
            helper.chmod(0o755)

        versions = self.root / "versions"
        cmdline = self.root / "cmdline"
        cmdline.write_text("quiet splash\n", encoding="utf-8")
        env = self._env()
        env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_WORKSPACE_DIR": str(self.worktree.parent),
                "ORDAX_NETWORK_STATE_DIR": str(self.root / "state/network"),
                "ORDAX_DEV_VERSION_ROOT": str(versions),
                "ORDAX_CMDLINE_FILE": str(cmdline),
            }
        )

        result = self._script(DEV_INIT, env=env)

        self.assertIn("OrdaX Dev pronto.", result.stdout)
        self.assertIn("runtime-v1", result.stdout)
        self.assertFalse(versions.exists())

    def test_unmapped_ab_slot_falls_back_to_seed_rootfs(self) -> None:
        self._script(PULL)

        bin_dir = self.root / "slot-fallback-bin"
        bin_dir.mkdir()
        (bin_dir / "ordax-network").write_text(
            "#!/bin/sh\nexit 0\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-run").write_text(
            f"#!/bin/sh\nexec /bin/sh '{RUN}'\n",
            encoding="utf-8",
        )
        (bin_dir / "ordax-rollback").write_text(
            f"#!/bin/sh\nexec /bin/sh '{ROLLBACK}'\n",
            encoding="utf-8",
        )
        for helper in bin_dir.iterdir():
            helper.chmod(0o755)

        versions = self.root / "versions"
        cmdline = self.root / "cmdline"
        cmdline.write_text("quiet ordax.base_slot=a\n", encoding="utf-8")
        env = self._env()
        env.update(
            {
                "ORDAX_BIN_DIR": str(bin_dir),
                "ORDAX_WORKSPACE_DIR": str(self.worktree.parent),
                "ORDAX_NETWORK_STATE_DIR": str(self.root / "state/network"),
                "ORDAX_DEV_VERSION_ROOT": str(versions),
                "ORDAX_CMDLINE_FILE": str(cmdline),
            }
        )

        result = self._script(DEV_INIT, env=env)

        self.assertIn("OrdaX Dev pronto.", result.stdout)
        self.assertIn("runtime-v1", result.stdout)
        self.assertTrue(versions.is_dir())
        self.assertFalse((self.state / "base-update/rootfs/slot-a").exists())

    def test_bootstrap_network_and_git_fail_soft_but_bounded(self) -> None:
        network = NETWORK.read_text(encoding="utf-8")
        pull = PULL.read_text(encoding="utf-8")
        dev_init = DEV_INIT.read_text(encoding="utf-8")

        self.assertIn("if ! sync_clock; then", network)
        self.assertIn("IP disponivel, mas relogio nao sincronizou dentro do limite", network)
        self.assertIn('CLOCK_SYNC_TIMEOUT=${ORDAX_CLOCK_SYNC_TIMEOUT_SECONDS:-5}', network)
        self.assertIn('DHCP_TIMEOUT=${ORDAX_DHCP_TIMEOUT_SECONDS:-6}', network)
        self.assertIn('WIFI_LINK_TIMEOUT=${ORDAX_WIFI_LINK_TIMEOUT_SECONDS:-8}', network)
        self.assertIn('/bin/busybox timeout -k 1 "$CLOCK_SYNC_TIMEOUT"', network)
        self.assertIn('/bin/busybox timeout -k 1 "$DHCP_TIMEOUT"', network)
        self.assertIn('wait_for_carrier', network)
        self.assertIn('while [ "$attempts" -lt "$WIFI_LINK_TIMEOUT" ]', network)
        finish_network = network.split("finish_network() {", 1)[1].split("\\n}", 1)[0]
        self.assertIn("return 0", finish_network)

        self.assertIn('GIT_TIMEOUT_SECONDS=${ORDAX_BOOT_GIT_TIMEOUT_SECONDS:-45}', pull)
        self.assertIn('GIT_LOW_SPEED_TIME=${ORDAX_BOOT_GIT_LOW_SPEED_SECONDS:-15}', pull)
        self.assertIn("GIT_TERMINAL_PROMPT=0", pull)
        self.assertIn('timeout -k 5 "$GIT_TIMEOUT_SECONDS"', pull)
        self.assertIn("run_bounded_git clone", pull)
        self.assertIn("remote_main_sha()", pull)
        self.assertIn("replace_runtime_checkout()", pull)
        self.assertIn('STAGING_PREFIX=$WORKSPACE_ROOT/.ordax-staging', pull)
        self.assertIn('RETIRED_PREFIX=$WORKSPACE_ROOT/.ordax-retired', pull)
        self.assertIn('PULL_LOCK_DIR=$RUN_DIR/pull.lock', pull)
        self.assertIn('acquire_pull_lock()', pull)
        self.assertIn('recover_interrupted_swap()', pull)
        self.assertIn('reject_unowned_retired_checkout()', pull)
        self.assertNotIn('recover_legacy_retired_checkout()', pull)
        self.assertNotIn('mv "$old_location" "$WORKTREE"', pull)
        self.assertIn('cleanup_transaction_artifacts()', pull)
        self.assertIn('/bootstrap/dev-base/', pull)
        self.assertIn('atomic_checkout_exchange "$WORKTREE" "$stage"', pull)
        self.assertNotIn('mv "$WORKTREE" "$retired"', pull)
        self.assertIn('mv "$stage" "$WORKTREE"', pull)  # empty initial install only
        self.assertNotIn('pull --ff-only', pull)

        self.assertIn("BOOT_REJECTED_FILE=$STATE_DIR/boot-rejected-commit", dev_init)
        self.assertIn("BOOT_METRICS_FILE=$STATE_DIR/boot-last.tsv", dev_init)
        self.assertIn("local_checkout_bootable()", dev_init)
        self.assertIn("initialize_network_hardware()", dev_init)
        self.assertIn("start_local_surface()", dev_init)
        self.assertIn('"$BIN_DIR/ordax-network" --init-hardware', dev_init)
        self.assertIn('start_local_surface fast-graphical', dev_init)
        self.assertIn('record_boot_handoff recovery-no-checkout', dev_init)
        # No-barriers recovery: an absent/inconsistent checkout tries
        # network + pull + run automatically before any shell; the
        # healthy fast-graphical path above still never pulls (proven
        # behaviorally by the boot tests with pull markers).
        self.assertIn('"$BIN_DIR/ordax-pull"', dev_init)
        self.assertIn('start_local_surface recovered-graphical', dev_init)
        self.assertNotIn('start_main_watch_background()', dev_init)

    def test_standalone_pull_runtime_bind_contract(self) -> None:
        pull = PULL.read_text(encoding="utf-8")

        self.assertIn("ensure_runtime_workspace_bind()", pull)
        self.assertIn("release_runtime_workspace_bind()", pull)
        self.assertIn(
            'runtime_mount -o bind "$RUNTIME_ORDAX_DIR" "$SURFACE_RUNTIME_ROOT/ordax"',
            pull,
        )
        # The release runs in the existing EXIT-trap cleanup, so every
        # exit path after lock acquisition drops a Pull-created bind.
        exit_cleanup = pull.split("record_pull_exit() {", 1)[1].split("\n}", 1)[0]
        self.assertIn("release_runtime_workspace_bind", exit_cleanup)
        # The bind is established inside the standalone branch, before
        # the discovery it exists to serve -- never on the Supervisor
        # handoff path, where the session bind is guaranteed.
        standalone = pull.split("# Standalone maintenance Pull", 1)[1]
        self.assertLess(
            standalone.index("ensure_runtime_workspace_bind"),
            standalone.index("if remote_sha=$(remote_main_sha"),
        )
        handoff = pull.split('if [ -n "$EXPECTED_SHA" ]; then', 1)[1].split("else", 1)[0]
        self.assertNotIn("ensure_runtime_workspace_bind", handoff)

    def _runtime_bind_harness(self, *, host_workspace: bool) -> tuple[dict[str, str], Path, Path]:
        """Fake runtime rootfs + mount tool + host git without transport.

        Models the recovery-no-checkout boot: the initramfs handoff has
        composed the runtime rootfs (its git exists), but no graphical
        session ever ran, so /ordax is not bound into it. The host git
        on PATH has no HTTPS remote helper, exactly like the static
        Base git; only the runtime chroot git can discover the remote.
        """
        real_git = shutil.which("git")
        self.assertIsNotNone(real_git)

        runtime_root = self.root / "runtime-rootfs"
        runtime_git = runtime_root / "usr/bin/git"
        runtime_git.parent.mkdir(parents=True)
        runtime_git.symlink_to(real_git)

        host_ordax = self.root / "host-ordax"
        host_ordax.mkdir(parents=True)
        if host_workspace:
            # /ordax/workspace on the host holds the checkout parent.
            os.symlink(self.worktree.parent, host_ordax / "workspace")

        mount_log = self.root / "runtime-mount.log"
        mount_tool = self.root / "fake-mount-tool"
        mount_tool.write_text(
            "#!/bin/sh\n"
            f"printf '%s\\n' \"$*\" >>'{mount_log}'\n"
            "applet=$1; shift\n"
            "case \"$applet\" in\n"
            "    mount) rm -rf \"$4\"; ln -s \"$3\" \"$4\" ;;\n"
            "    umount) rm -f \"$1\" ;;\n"
            "esac\n"
            "exit 0\n",
            encoding="utf-8",
        )
        mount_tool.chmod(0o755)

        fake_chroot = self.root / "fake-chroot-bind"
        fake_chroot.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = chroot ]; then shift; fi\n"
            "root=$1\n"
            "shift\n"
            "count=$#\n"
            "index=0\n"
            "while [ \"$index\" -lt \"$count\" ]; do\n"
            "    arg=$1\n"
            "    shift\n"
            "    if [ -e \"$root$arg\" ]; then arg=$root$arg; fi\n"
            "    set -- \"$@\" \"$arg\"\n"
            "    index=$((index + 1))\n"
            "done\n"
            "exec \"$@\"\n",
            encoding="utf-8",
        )
        fake_chroot.chmod(0o755)

        shim_dir = self.root / "host-git-shim"
        shim_dir.mkdir()
        host_git = shim_dir / "git"
        host_git.write_text(
            "#!/bin/sh\n"
            "for arg in \"$@\"; do\n"
            "    case \"$arg\" in\n"
            "        ls-remote|clone|fetch)\n"
            "            echo \"fatal: unable to find remote helper for 'https'\" >&2\n"
            "            exit 128\n"
            "            ;;\n"
            "    esac\n"
            "done\n"
            f"exec '{real_git}' \"$@\"\n",
            encoding="utf-8",
        )
        host_git.chmod(0o755)

        env = self._env()
        env.update(
            {
                "ORDAX_SURFACE_RUNTIME_ROOT": str(runtime_root),
                "ORDAX_CHROOT_BIN": str(fake_chroot),
                "ORDAX_RUNTIME_ORDAX_DIR": str(host_ordax),
                "ORDAX_RUNTIME_MOUNT_BIN": str(mount_tool),
                "PATH": str(shim_dir) + os.pathsep + env["PATH"],
            }
        )
        env.pop("ORDAX_GIT_BIN", None)
        return env, runtime_root, mount_log

    def test_standalone_pull_binds_runtime_workspace_for_discovery(self) -> None:
        # Seed a valid local checkout with the plain host git first.
        self._script(PULL)

        env, runtime_root, mount_log = self._runtime_bind_harness(host_workspace=True)
        result = self._script(PULL, env=env)

        self.assertEqual(result.returncode, 0, result.stderr)
        log = mount_log.read_text(encoding="utf-8")
        self.assertIn(
            f"mount -o bind {self.root / 'host-ordax'} {runtime_root}/ordax", log
        )
        self.assertIn(f"umount {runtime_root}/ordax", log)
        # The Pull-created bind is released on exit; nothing leaks.
        self.assertFalse(os.path.lexists(runtime_root / "ordax"))
        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text(encoding="utf-8").strip(),
            "completed",
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v1,
        )

    def test_standalone_pull_without_host_workspace_keeps_classified_failure(self) -> None:
        # No /ordax/workspace on the host: the bind cannot be
        # established, so discovery keeps the exact classified failure
        # and the local checkout is preserved untouched.
        self._script(PULL)

        env, runtime_root, mount_log = self._runtime_bind_harness(host_workspace=False)
        result = self._script(PULL, env=env, check=False)

        self.assertEqual(result.returncode, 1)
        self.assertFalse(mount_log.exists())
        self.assertEqual(
            (self.root / "run/ordax-update/pull-result").read_text(encoding="utf-8").strip(),
            "remote-discovery-runtime-unavailable",
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v1,
        )

    def test_pull_quarantines_local_edits_applies_update_and_repairs_origin(self) -> None:
        self._script(PULL)

        entrypoint = self.worktree / "system/entrypoint"
        entrypoint.write_text("#!/bin/sh\nprintf '%s\\n' 'locally-corrupted'\n", encoding="utf-8")
        dirty = self.worktree / "system/local-change.txt"
        dirty.write_text("local\n", encoding="utf-8")

        self.commit_v2 = self._commit_runtime("runtime-v2")
        result = self._script(PULL, check=False)

        # No-barriers: edits are quarantined (patch + untracked copy +
        # receipt, never discarded) and the update still applies.
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("edicoes locais preservadas em quarentena", result.stderr)
        self.assertIn("checkout atomico ativado", result.stdout)
        self.assertFalse(dirty.exists())
        self.assertIn("runtime-v2", entrypoint.read_text(encoding="utf-8"))
        self.assertEqual(
            (self.state / "current-commit").read_text().strip(),
            self.commit_v2,
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v2,
        )
        diagnostic = self.state / "dirty-checkout/last-status.txt"
        patch = self.state / "dirty-checkout/last-tracked-changes.patch"
        self.assertTrue(diagnostic.is_file())
        self.assertIn("system/entrypoint", diagnostic.read_text(encoding="utf-8"))
        self.assertIn("system/local-change.txt", diagnostic.read_text(encoding="utf-8"))
        self.assertTrue(patch.is_file())
        self.assertIn("locally-corrupted", patch.read_text(encoding="utf-8"))
        quarantined = sorted(
            (self.state / "dirty-checkout").glob(
                "quarantine-*/untracked/system/local-change.txt"
            )
        )
        self.assertTrue(quarantined)
        self.assertEqual(quarantined[-1].read_text(encoding="utf-8"), "local\n")
        self.assertTrue(
            (self.state / "dirty-checkout/last-quarantine-receipt.txt").is_file()
        )

        # Broken metadata in a clean checkout still uses canonical recovery.
        # A valid remote is cloned and swapped only after validation.
        self._run(
            [
                "git",
                "-C",
                str(self.worktree),
                "remote",
                "set-url",
                "origin",
                (self.root / "unexpected.git").as_uri(),
            ]
        )
        result = self._script(PULL)
        self.assertIn("checkout ausente ou inconsistente", result.stderr)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "remote", "get-url", "origin"]).stdout.strip(),
            self.remote.as_uri(),
        )
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v2,
        )

    def test_dirty_checkout_with_wrong_origin_is_quarantined_and_repaired(self) -> None:
        # No-barriers: wrong origin + local work heals by quarantining
        # the work and rebuilding from the configured remote, instead of
        # refusing forever.
        self._script(PULL)
        dirty = self.worktree / "system/local-change.txt"
        dirty.write_text("local work\n", encoding="utf-8")
        wrong_origin = (self.root / "unexpected.git").as_uri()
        self._run(["git", "-C", str(self.worktree), "remote", "set-url",
                   "origin", wrong_origin])
        result = self._script(PULL, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("edicoes locais preservadas em quarentena", result.stderr)
        self.assertIn("checkout ausente ou inconsistente", result.stderr)
        self.assertFalse(dirty.exists())
        quarantined = sorted(
            (self.state / "dirty-checkout").glob(
                "quarantine-*/untracked/system/local-change.txt"
            )
        )
        self.assertTrue(quarantined)
        self.assertEqual(quarantined[-1].read_text(encoding="utf-8"), "local work\n")
        self.assertEqual(self._run(["git", "-C", str(self.worktree),
                                    "remote", "get-url", "origin"]).stdout.strip(),
                         self.remote.as_uri())
        self.assertEqual((self.state / "current-commit").read_text().strip(),
                         self.commit_v1)

    def test_update_keeps_worktree_visible_to_continuous_readers(self) -> None:
        self._script(PULL)
        new_sha = self._commit_runtime("runtime-v2")
        errors: list[str] = []
        observed = [0]
        stopping = threading.Event()
        started = threading.Event()
        def reader() -> None:
            started.set()
            while not stopping.is_set():
                # Reproduce the original 128 exit, not only a stat() witness.
                result = self._run([
                    "git", "-C", str(self.worktree), "rev-parse", "HEAD",
                ], check=False)
                observed[0] += 1
                if result.returncode != 0 or result.stdout.strip() not in (self.commit_v1, new_sha):
                    errors.append("invalid-git-read:" + str(result.returncode))
        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        self.assertTrue(started.wait(timeout=5))
        try:
            updated = self._script(PULL)
        finally:
            stopping.set()
            thread.join(timeout=10)
        self.assertIn("checkout atomico ativado", updated.stdout)
        self.assertGreater(observed[0], 0)
        self.assertFalse(errors, errors[:10])
        self.assertTrue(self.worktree.is_dir())

    def test_missing_native_exchange_preserves_verified_live_checkout(self) -> None:
        self._script(PULL)
        previous = self.commit_v1
        self._commit_runtime("runtime-v2")
        env = self._env()
        env["ORDAX_CHECKOUT_EXCHANGE_BIN"] = str(self.root / "missing-helper")
        denied = self._script(PULL, env=env, check=False)
        self.assertNotEqual(denied.returncode, 0)
        self.assertIn("native atomic exchange unavailable", denied.stderr)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            previous,
        )
        self.assertFalse((self.state / "pull-transaction.tsv").exists())

    def test_interrupted_post_exchange_state_commits_exact_head_offline(self) -> None:
        self._script(PULL)
        previous = self.commit_v1
        next_sha = self._commit_runtime("runtime-v2")
        # Prepare a second validated checkout using the canonical local seed
        # path, then emulate a crash immediately following the kernel swap.
        candidate = self.worktree.parent / ".ordax-staging.4242"
        self._run(["git", "clone", "--quiet", "--branch", "main", self.remote.as_uri(), str(candidate)])
        # Simulate a crash after the durable journal and one kernel exchange,
        # before the Pull has published its final state receipt.
        self.state.mkdir(parents=True, exist_ok=True)
        journal = self.state / "pull-transaction.tsv"
        journal.write_text(
            f"4242|prepared|{next_sha}|{previous}|update\n", encoding="utf-8",
        )
        self._run([
            str(self.exchange_bin), "--exchange",
            str(self.worktree), str(candidate), str(journal),
        ])
        unavailable = self.root / "offline.git"
        self.remote.rename(unavailable)
        try:
            probe = self._script(PULL, check=False)
        finally:
            unavailable.rename(self.remote)
        self.assertNotEqual(probe.returncode, 0)
        self.assertIn("interrupted exchange already activated", probe.stderr)
        self.assertFalse(candidate.exists())
        self.assertFalse((self.state / "pull-transaction.tsv").exists())
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            next_sha,
        )
        self.assertEqual((self.state / "previous-commit").read_text().strip(), previous)

    def test_committed_exchange_recovers_partial_retired_cleanup_offline(self) -> None:
        self._script(PULL)
        old_sha = self.commit_v1
        new_sha = self._commit_runtime("runtime-v2")
        self._script(PULL)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            new_sha,
        )
        # Emulate a crash during garbage-collection after both current and
        # previous state were made durable and the committed marker was sealed.
        retired = self.worktree.parent / ".ordax-retired.4242"
        retired.mkdir()
        (retired / "partial-old-git").write_text("interrupted deletion", encoding="utf-8")
        txn = self.state / "pull-transaction.tsv"
        txn.write_text(
            f"4242|committed|{new_sha}|{old_sha}|update\n", encoding="utf-8",
        )
        offline = self.root / "disconnected-origin.git"
        self.remote.rename(offline)
        try:
            result = self._script(PULL, check=False)
        finally:
            offline.rename(self.remote)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("committed exchange cleanup reconciled", result.stderr)
        self.assertFalse(retired.exists())
        self.assertFalse(txn.exists())
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            new_sha,
        )
        self.assertEqual((self.state / "previous-commit").read_text().strip(), old_sha)

    def test_legacy_interrupted_swap_preserves_checkout_without_reactivation(self) -> None:
        self._script(PULL)
        old_sha = self.commit_v1
        new_sha = self._commit_runtime("runtime-v2")

        transaction_id = "4242"
        retired = self.worktree.parent / f".ordax-retired.{transaction_id}"
        self.worktree.rename(retired)
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "pull-transaction.tsv").write_text(
            f"{transaction_id}|retired|{new_sha}|{old_sha}|update\n",
            encoding="utf-8",
        )

        offline_remote = self.root / "origin-temporarily-offline.git"
        self.remote.rename(offline_remote)
        try:
            result = self._script(PULL, check=False)
        finally:
            offline_remote.rename(self.remote)

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checkout ativo ausente; dados antigos preservados sem reativacao", result.stderr)
        self.assertFalse(self.worktree.exists())
        self.assertTrue(retired.is_dir())
        self.assertTrue((self.state / "pull-transaction.tsv").exists())
        self.assertEqual(
            self._run(["git", "-C", str(retired), "rev-parse", "HEAD"]).stdout.strip(),
            old_sha,
        )
        self.assertEqual((self.state / "current-commit").read_text().strip(), old_sha)

    def test_pull_lock_blocks_concurrent_owner_and_reclaims_stale_owner(self) -> None:
        # Lock owner record is pid + /proc starttime + boot id + expiry,
        # and the owner cmdline must be ordax-pull. A live valid owner
        # blocks (75); once it dies the record is quarantined and the
        # lock reclaimed instead of refusing forever.
        self._script(PULL)
        run_dir = self.root / "run/ordax-update"
        lock_dir = run_dir / "pull.lock"
        lock_dir.mkdir(parents=True)
        owner = subprocess.Popen(
            ["sh", "-c", "while :; do sleep 1; done", str(PULL)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            stat_text = Path(f"/proc/{owner.pid}/stat").read_text(encoding="utf-8")
            starttime = stat_text.rsplit(") ", 1)[1].split()[19]
            boot_id = Path("/proc/sys/kernel/random/boot_id").read_text(
                encoding="ascii"
            ).strip()
            uptime = int(float(Path("/proc/uptime").read_text().split()[0]))
            (lock_dir / "pid").write_text(
                f"{owner.pid} {starttime} {boot_id} {uptime + 1800}\n",
                encoding="ascii",
            )
            blocked = self._script(PULL, check=False)
            self.assertEqual(blocked.returncode, 75)
            self.assertIn("another update transaction is active", blocked.stderr)
        finally:
            owner.terminate()
            owner.wait(timeout=5)

        recovered = self._script(PULL)
        self.assertIn("stale/invalid update lock quarantined", recovered.stderr)
        self.assertFalse(lock_dir.exists())
        self.assertTrue(list(run_dir.glob("pull.lock.quarantine.*")))

    def test_abandoned_legacy_retired_tree_blocks_clone_without_data_loss(self) -> None:
        self._script(PULL)
        retired = self.worktree.parent / ".ordax-retired.4242"
        staging = self.worktree.parent / ".ordax-staging.4242"
        self.worktree.rename(retired)
        staging.mkdir(parents=True)
        (staging / "partial").write_text("incomplete\n", encoding="utf-8")

        blocked = self._script(PULL, check=False)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("retired checkout without current transaction; preserved and blocked", blocked.stderr)
        self.assertFalse(self.worktree.exists())
        self.assertTrue(retired.is_dir())
        self.assertTrue(staging.is_dir())
        self.assertEqual(
            self._run(["git", "-C", str(retired), "rev-parse", "HEAD"]).stdout.strip(),
            self.commit_v1,
        )

    def test_future_dev_helper_is_included_without_updater_sparse_list_change(self) -> None:
        self._script(PULL)
        future = self.source / "bootstrap/dev-base/ordax-future-helper"
        future.write_text("#!/bin/sh\nprintf '%s\n' future-helper\n", encoding="utf-8")
        future.chmod(0o755)
        self._run(["git", "-C", str(self.source), "add", str(future)])
        self._run(["git", "-C", str(self.source), "commit", "-m", "future-helper"])
        self._run(["git", "-C", str(self.source), "push", "origin", "main"])

        self._script(PULL)
        self.assertTrue((self.worktree / "bootstrap/dev-base/ordax-future-helper").is_file())

    def test_remote_failure_preserves_last_local_checkout(self) -> None:
        self._script(PULL)
        before = self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip()
        marker = self.worktree / "system/local-only.txt"
        marker.write_text("keep-me\n", encoding="utf-8")

        env = self._env()
        env["ORDAX_REPO_URL"] = (self.root / "offline.git").as_uri()
        result = self._script(PULL, env=env, check=False)

        # No-barriers: discovery failure is named the same with or
        # without local edits; the local checkout (and the edit, still
        # in place because no update was applied) is preserved.
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("main remota indisponivel", result.stderr)
        self.assertIn(f"atualizacao falhou; usando versao local {before}", result.stderr)
        self.assertIn("checkout local possui alteracoes", result.stderr)
        self.assertEqual(marker.read_text(encoding="utf-8"), "keep-me\n")
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            before,
        )
        # With no edits, the same offline request retains the
        # remote-failure diagnostic and last known local revision.
        marker.unlink()
        result = self._script(PULL, env=env, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("main remota indisponivel", result.stderr)
        self.assertIn(f"atualizacao falhou; usando versao local {before}", result.stderr)
        self.assertEqual(
            self._run(["git", "-C", str(self.worktree), "rev-parse", "HEAD"]).stdout.strip(),
            before,
        )


if __name__ == "__main__":
    unittest.main()

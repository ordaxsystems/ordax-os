#!/usr/bin/env python3
"""Safe diagnostics: never reveal arbitrary persistent power/Pull data."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bootstrap/dev-base/ordax-diagnose"


class OwnerDiagnosticReceiptTests(unittest.TestCase):
    def test_shell_syntax(self):
        subprocess.run(["/bin/sh", "-n", str(SCRIPT)], check=True)

    def test_only_safe_fields_are_printed(self):
        source = SCRIPT.read_text(encoding="utf-8")
        marker = "show_update_power_receipts() {"
        self.assertEqual(source.count(marker), 1)
        func = marker + source.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        cases = [
            ("shutdown|private-boot-id|1792515039|failed\n", "handoff-validation\n",
             "power.last_action=shutdown", "power.last_status=failed", "pull.last_phase=handoff-validation"),
            ("not-an-action|SECRET|123|not-status\n", "token SECRET\n",
             "power.last_action=unknown", "power.last_status=unknown", "pull.last_phase=unknown"),
        ]
        cases += [
            ("restart|redacted|1792515039|syncing\n", "completed\n",
             "power.last_action=restart", "power.last_status=syncing", "pull.last_phase=completed"),
            ("shutdown|redacted|1792515039|pending\n", "helpers-pending\n",
             "power.last_action=shutdown", "power.last_status=pending", "pull.last_phase=helpers-pending"),
        ]
        for record, phase, action, status, pull in cases:
            with self.subTest(record=record):
                with tempfile.TemporaryDirectory() as folder:
                    root = Path(folder)
                    power, result = root / "power", root / "pull"
                    power.write_text(record, encoding="utf-8")
                    result.write_text(phase, encoding="utf-8")
                    stage, failure = root / "stage", root / "failure"
                    stage.write_text("supervisor-quiesce\n", encoding="utf-8")
                    failure.write_text("supervisor-quiesce-failed\n", encoding="utf-8")
                    env = {**os.environ, "POWER_LAST_REQUEST": str(power), "PULL_RESULT": str(result),
                           "POWER_LAST_STAGE": str(stage), "POWER_LAST_FAILURE": str(failure)}
                    proc = subprocess.run(["/bin/sh", "-c", func + "\nshow_update_power_receipts\n"],
                                          env=env, text=True, capture_output=True, check=True)
                    self.assertIn(action, proc.stdout)
                    self.assertIn(status, proc.stdout)
                    self.assertIn(pull, proc.stdout)
                    self.assertIn("power.last_stage=supervisor-quiesce", proc.stdout)
                    self.assertIn("power.last_failure=supervisor-quiesce-failed", proc.stdout)
                    self.assertNotIn("SECRET", proc.stdout)
                    self.assertNotIn("private-boot-id", proc.stdout)
                    self.assertNotIn("1792515039", proc.stdout)


    def test_cached_main_is_local_read_only_and_reports_exact_comparison(self):
        source = SCRIPT.read_text(encoding="utf-8")
        marker = "show_cached_main() {"
        self.assertEqual(source.count(marker), 1)
        func = marker + source.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        self.assertNotIn("fetch", func.split("\n    cached_main=", 1)[1])
        self.assertNotIn("ls-remote", func)
        with tempfile.TemporaryDirectory(prefix="ordax-diagnose-cached-") as temp:
            repo = Path(temp) / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.run(["git", "-C", str(repo), *args],
                                      check=True, text=True, capture_output=True).stdout.strip()
            git("init", "-b", "main")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "--allow-empty", "-m", "first")
            first = git("rev-parse", "HEAD")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "--allow-empty", "-m", "second")
            second = git("rev-parse", "HEAD")
            git("update-ref", "refs/remotes/origin/main", second)
            env = {**os.environ, "WORKTREE": str(repo), "sha": first}
            command = func + "\nshow_cached_main\n"
            result = subprocess.run(["/bin/sh", "-c", command], env=env,
                                    check=True, text=True, capture_output=True)
            self.assertIn(f"pull.cached_main_sha={second}", result.stdout)
            self.assertIn("pull.cached_main_relation=differs-from-head", result.stdout)
            env["sha"] = second
            result = subprocess.run(["/bin/sh", "-c", command], env=env,
                                    check=True, text=True, capture_output=True)
            self.assertIn("pull.cached_main_relation=matches-head", result.stdout)
            git("update-ref", "-d", "refs/remotes/origin/main")
            result = subprocess.run(["/bin/sh", "-c", command], env=env,
                                    check=True, text=True, capture_output=True)
            self.assertIn("pull.cached_main_sha=unavailable", result.stdout)
            self.assertIn("pull.cached_main_relation=unavailable", result.stdout)

    def test_receipt_consistency_is_exact_sha_only_and_read_only(self):
        source = SCRIPT.read_text(encoding="utf-8")
        def function(name):
            marker = name + "() {"
            return marker + source.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"

        helper = function("read_exact_sha_receipt") + function("show_checkout_receipt_consistency")
        self.assertNotIn("fetch ", helper)
        self.assertNotIn(" ls-remote ", helper)
        with tempfile.TemporaryDirectory(prefix="ordax-receipts-") as temp:
            root = Path(temp)
            current, helpers = root / "current", root / "helpers"
            old_sha, new_sha = "a" * 40, "b" * 40
            current.write_text(new_sha + "\n", encoding="ascii")
            helpers.write_text(old_sha + "\n", encoding="ascii")
            env = {**os.environ, "CURRENT_COMMIT_RECEIPT": str(current),
                   "DEV_HELPERS_RECEIPT": str(helpers), "sha": new_sha}
            def run():
                return subprocess.run(["/bin/sh", "-c", helper + "\nshow_checkout_receipt_consistency\n"],
                                      env=env, capture_output=True, text=True, check=True).stdout
            report = run()
            self.assertIn("pull.current_receipt_relation=matches-head", report)
            self.assertIn("pull.helpers_receipt_relation=differs-from-head", report)
            helpers.write_text(new_sha + "\n", encoding="ascii")
            self.assertIn("pull.helpers_receipt_relation=matches-head", run())
            helpers.write_text("SECRET\n", encoding="ascii")
            report = run()
            self.assertIn("pull.helpers_receipt_relation=unavailable", report)
            self.assertNotIn("SECRET", report)
            helpers.unlink()
            helpers.symlink_to(current)
            self.assertIn("pull.helpers_receipt_relation=unavailable", run())
            env["sha"] = "unavailable"
            self.assertIn("pull.current_receipt_relation=unavailable", run())

    def test_remote_check_receipt_splits_on_real_tabs(self):
        source = SCRIPT.read_text(encoding="utf-8")
        start = 'if [ -f "$REMOTE_CHECK_RECEIPT" ]'
        self.assertEqual(source.count(start), 1)
        block = start + source.split(start, 1)[1].split("\nfi\n", 1)[0] + "\nfi\n"
        # The exact writer format of system/supervisor's ls-remote receipt.
        cases = [
            ("ordax.remote-check-failure/1\ttimeout\t124\t20\t2026-12-25T00:00:00Z\n",
             ["remote_check.last_category=timeout", "remote_check.last_exit_code=124"]),
            ("ordax.remote-check-failure/1\trate-limited\t128\t1\t2026-12-25T00:00:00Z\n",
             ["remote_check.last_category=rate-limited", "remote_check.last_exit_code=128"]),
            ("ordax.remote-check-failure/1\tSECRET\t1\t1\tx\n",
             ["remote_check.last_category=unknown"]),
        ]
        for record, expected in cases:
            with self.subTest(record=record), tempfile.TemporaryDirectory() as folder:
                receipt = Path(folder) / "remote-check-last.tsv"
                receipt.write_text(record, encoding="utf-8")
                proc = subprocess.run(
                    ["/bin/sh", "-c", block],
                    env={**os.environ, "REMOTE_CHECK_RECEIPT": str(receipt)},
                    text=True, capture_output=True, check=True)
                self.assertEqual(proc.stdout.splitlines(), expected)

    def test_handoff_reason_tokens_are_reported_without_sensitive_values(self):
        text = SCRIPT.read_text(encoding="utf-8")
        for reason in ("handoff-metadata-gitdir", "handoff-metadata-head",
                       "handoff-metadata-origin", "handoff-metadata-branch",
                       "handoff-metadata-entrypoint", "handoff-ref-mismatch",
                       "handoff-commit-unavailable"):
            self.assertIn(reason, text)



if __name__ == "__main__":
    unittest.main()

    def test_boot_timing_exposed_validated_and_secret_free(self):
        source = SCRIPT.read_text(encoding="utf-8")
        marker = "show_boot_timing() {"
        self.assertEqual(source.count(marker), 1)
        func = marker + source.split(marker, 1)[1].split("\n}\n", 1)[0] + "\n}\n"
        # Guest runs busybox awk; the test host uses awk with same program.
        func = func.replace("/bin/busybox awk", "awk")
        sha = "a" * 40
        cases = [
            ("ordax.boot-timing/1\ninitramfs_start\t1.20\n"
             "root_mounted\t4.00\nsurface_handoff\t12.34\n"
             f"complete\tfast-graphical\t{sha}\t1792515039\n",
             f"fast-graphical\t{sha}\t1792515039\n",
             ["boot.timing.state=complete",
              "boot.timing.initramfs_start_ms=1200",
              "boot.timing.surface_handoff_ms=12340",
              "boot.timing.elapsed_to_last_stage_ms=12340",
              "boot.last.state=recorded", "boot.last.mode=fast-graphical"]),
            ("ordax.boot-timing/1\ninitramfs_start\t1.00\nroot_mounted\t2.00\n",
             "evil\tSECRET\t1\n",
             ["boot.timing.state=incomplete",
              "boot.timing.root_mounted_ms=2000",
              "boot.last.state=invalid"]),
            ("ordax.boot-timing/1\nsecret_stage\t1.00\n",
             f"fast-graphical\t{sha}\t1792515039\n",
             ["boot.timing.state=invalid"]),
            ("ordax.boot-timing/1\nroot_mounted\t2.00\nusb_discovered\t1.00\n",
             f"fast-graphical\t{sha}\t1792515039\n",
             ["boot.timing.state=invalid"]),
        ]
        for timing, last, expected in cases:
            with self.subTest(expected=expected):
                with tempfile.TemporaryDirectory() as folder:
                    root = Path(folder)
                    timing_file, last_file = root / "timing", root / "last"
                    timing_file.write_text(timing, encoding="utf-8")
                    last_file.write_text(last, encoding="utf-8")
                    env = {**os.environ,
                           "BOOT_TIMING_FILE": str(timing_file),
                           "BOOT_LAST_FILE": str(last_file)}
                    proc = subprocess.run(
                        ["/bin/sh", "-c", func + "\nshow_boot_timing\n"],
                        env=env, text=True, capture_output=True, check=True)
                    for line in expected:
                        self.assertIn(line, proc.stdout)
                    self.assertNotIn("SECRET", proc.stdout)
                    self.assertNotIn("secret_stage", proc.stdout)
        with tempfile.TemporaryDirectory() as folder:
            env = {**os.environ,
                   "BOOT_TIMING_FILE": str(Path(folder) / "missing"),
                   "BOOT_LAST_FILE": str(Path(folder) / "missing2")}
            proc = subprocess.run(
                ["/bin/sh", "-c", func + "\nshow_boot_timing\n"],
                env=env, text=True, capture_output=True, check=True)
            self.assertIn("boot.timing.state=unavailable", proc.stdout)
            self.assertIn("boot.last.state=unavailable", proc.stdout)

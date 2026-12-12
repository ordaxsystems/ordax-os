"""Update must never wedge forever or die by its own mechanism.

Behavioral coverage for: heartbeat during git jobs, dirty quarantine,
rejected-commit retry with monotonic backoff, lock identity/expiry,
invalid journal quarantine and named remote-check causes.
"""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SUPERVISOR = ROOT / "system" / "supervisor"
PULL = ROOT / "bootstrap" / "dev-base" / "ordax-pull"


def extract(text, name):
    return name + "() {" + text.split(name + "() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


def run_sh(script, env=None):
    return subprocess.run(["sh", "-ec", script], capture_output=True,
                          text=True, env={**os.environ, **(env or {})})


class SupervisorRetryTests(unittest.TestCase):
    def setUp(self):
        self.text = SUPERVISOR.read_text(encoding="utf-8")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "uptime").write_text("1000.00 900.00\n")
        (self.root / "bootid").write_text("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee\n")
        self.env = {
            "ORDAX_PROC_UPTIME": str(self.root / "uptime"),
            "ORDAX_BOOT_ID_FILE": str(self.root / "bootid"),
        }

    def tearDown(self):
        self.tmp.cleanup()

    def prelude(self):
        fns = "".join(extract(self.text, n) for n in (
            "monotonic_seconds", "current_boot_id", "retry_deadline_pending",
            "retry_deadline", "retry_backoff_seconds", "record_rejected_commit",
            "rejected_retry_pending"))
        return (
            "log() { :; }\n"
            "write_state_value() { printf '%s\\n' \"$2\" >\"$1\"; }\n"
            f"REJECTED_FILE={self.root}/rejected\n"
            f"REJECTED_RETRY_FILE={self.root}/rejected-retry\n" + fns)

    def test_rejected_retry_uses_monotonic_deadline_and_expires(self):
        sha = "a" * 40
        result = run_sh(self.prelude() + f"""
record_rejected_commit {sha} health-failed
rejected_retry_pending {sha} && echo pending
cat "$REJECTED_RETRY_FILE"
""", self.env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("pending", result.stdout)
        fields = result.stdout.splitlines()[-1].split()
        self.assertEqual(fields[0], sha)
        self.assertEqual(fields[2], "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
        self.assertEqual(int(fields[3]), 1015)  # uptime 1000 + 15s, not epoch
        # Deadline passes on the monotonic clock.
        (self.root / "uptime").write_text("2000.00 1.00\n")
        result = run_sh(self.prelude() +
                        f"rejected_retry_pending {sha} && echo pending || echo expired",
                        self.env)
        self.assertIn("expired", result.stdout)
        # A reboot (new boot id) expires the cooldown immediately.
        (self.root / "uptime").write_text("1000.00 1.00\n")
        (self.root / "bootid").write_text("11111111-2222-3333-4444-555555555555\n")
        result = run_sh(self.prelude() +
                        f"rejected_retry_pending {sha} && echo pending || echo expired",
                        self.env)
        self.assertIn("expired", result.stdout)

    def test_git_jobs_heartbeat_and_manual_bypasses(self):
        self.assertNotIn('run_bounded_update_job no', self.text)
        self.assertIn('run_bounded_update_job yes "$PULL_TIMEOUT" "$PULL_BIN"', self.text)
        self.assertIn('run_bounded_update_job yes "$STAGE_HELPER_TIMEOUT"', self.text)
        check = self.text.split("check_for_update() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn("manual update check released rollback pin", check)
        self.assertIn("rejected-commit-retry-wait", check)
        self.assertIn('OWNER_MANUAL_CHECK:-0}" -ne 1 ] && fetch_retry_pending', check)
        self.assertIn("manual_main_reconcile_allowed", check)
        self.assertNotIn('"local-edits-pending"', check)

    def test_remote_check_cause_is_named_and_persisted(self):
        self.assertIn("REMOTE_CHECK_RECEIPT=", self.text)
        self.assertIn('set_update_context error "" "" "remote-check-$remote_check_reason"',
                      self.text)
        for category in ("runtime-unavailable", "repository-not-found",
                         "rate-limited", "http-error", "disk-full"):
            self.assertIn(f"printf '{category}'", self.text)


class PullQuarantineTests(unittest.TestCase):
    def setUp(self):
        self.text = PULL.read_text(encoding="utf-8")
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "user.name", "Fixture")
        (self.repo / "tracked.txt").write_text("known good\n")
        (self.repo / "system").mkdir()
        (self.repo / "system" / "entrypoint").write_text("#!/bin/sh\n")
        self.git("add", ".")
        self.git("commit", "-m", "good")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def prelude(self):
        fns = "".join(extract(self.text, n) for n in (
            "record_dirty_checkout", "quarantine_dirty_checkout",
            "checkout_is_clean"))
        return (
            "run_bounded_git() { git \"$@\"; }\n"
            f"WORKTREE={shlex.quote(str(self.repo))}\n"
            f"DIRTY_CHECKOUT_DIR={shlex.quote(str(self.root / 'dirty'))}\n" + fns)

    def test_dirty_edits_quarantined_with_receipt_and_tree_cleaned(self):
        (self.repo / "tracked.txt").write_text("owner edit\n")
        (self.repo / "notes").mkdir()
        (self.repo / "notes" / "new.txt").write_text("untracked work\n")
        result = run_sh(self.prelude() + "quarantine_dirty_checkout")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual((self.repo / "tracked.txt").read_text(), "known good\n")
        receipts = list((self.root / "dirty").glob("quarantine-*/receipt.txt"))
        self.assertEqual(len(receipts), 1)
        quarantine = receipts[0].parent
        self.assertIn("owner edit",
                      (quarantine / "tracked-changes.patch").read_text())
        self.assertEqual(
            (quarantine / "untracked" / "notes" / "new.txt").read_text(),
            "untracked work\n")

    def test_untracked_only_also_preserved(self):
        (self.repo / "scratch.txt").write_text("keep me\n")
        result = run_sh(self.prelude() + "quarantine_dirty_checkout")
        self.assertEqual(result.returncode, 0, result.stderr)
        copies = list((self.root / "dirty").glob("quarantine-*/untracked/scratch.txt"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_text(), "keep me\n")

    def test_invalid_journal_quarantined_and_lock_identity(self):
        self.assertIn("invalid update journal quarantined", self.text)
        for token in ("proc_starttime", "lock_boot_id", "ORDAX_PULL_LOCK_TTL_SECONDS",
                      "stale/invalid update lock quarantined"):
            self.assertIn(token, self.text)
        # Malformed lock owner is reclaimed, not refused forever.
        run_dir = self.root / "run"
        (run_dir / "pull.lock").mkdir(parents=True)
        (run_dir / "pull.lock" / "pid").write_text("garbage\n")
        fns = "".join(extract(self.text, n) for n in (
            "is_pid", "lock_monotonic", "lock_boot_id", "proc_starttime",
            "write_lock_owner", "lock_owner_alive", "acquire_pull_lock",
            "release_pull_lock"))
        script = (f"RUN_DIR={shlex.quote(str(run_dir))}\n"
                  f"PULL_LOCK_DIR={shlex.quote(str(run_dir / 'pull.lock'))}\n"
                  f"PULL_LOCK_PID_FILE={shlex.quote(str(run_dir / 'pull.lock' / 'pid'))}\n"
                  "LOCK_HELD=0\n" + fns +
                  "acquire_pull_lock && echo acquired && cat \"$PULL_LOCK_PID_FILE\"\n")
        result = run_sh(script)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("acquired", result.stdout)
        self.assertTrue(list(run_dir.glob("pull.lock.quarantine.*")))


if __name__ == "__main__":
    unittest.main()

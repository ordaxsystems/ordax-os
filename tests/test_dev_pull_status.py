"""ordax-pull --status reports Pull and checkout state without side effects."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PULL = ROOT / "bootstrap" / "dev-base" / "ordax-pull"


def run_git(*args, cwd: Path) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return completed.stdout.strip()


@unittest.skipUnless(
    shutil.which("git") and shutil.which("sh"),
    "requires POSIX shell and git",
)
class DevPullStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.seed = self.root / "seed"
        self.remote = self.root / "remote.git"
        self.worktree = self.root / "workspace" / "ordax"
        self.state = self.root / "state"
        self.run_dir = self.root / "run" / "ordax-update"
        self.seed.mkdir(parents=True)
        self.state.mkdir(parents=True)
        self.run_dir.mkdir(parents=True)

        run_git("init", "-b", "main", cwd=self.seed)
        run_git("config", "user.name", "OrdaX Test", cwd=self.seed)
        run_git("config", "user.email", "test@ordax.invalid", cwd=self.seed)
        self._write_release("one")
        run_git("add", ".", cwd=self.seed)
        run_git("update-index", "--chmod=+x", "system/entrypoint", cwd=self.seed)
        run_git("commit", "-m", "release one", cwd=self.seed)
        self.first = run_git("rev-parse", "HEAD", cwd=self.seed)

        subprocess.run(
            ["git", "clone", "--bare", str(self.seed), str(self.remote)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        run_git("remote", "add", "origin", str(self.remote), cwd=self.seed)
        subprocess.run(
            ["git", "clone", self.remote.as_uri(), str(self.worktree)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        # The device already activated this commit once.
        (self.state / "current-commit").write_text(self.first + "\n", encoding="ascii")

    def tearDown(self):
        self.temp.cleanup()

    def _write_release(self, marker: str) -> None:
        entrypoint = self.seed / "system" / "entrypoint"
        entrypoint.parent.mkdir(parents=True, exist_ok=True)
        entrypoint.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        entrypoint.chmod(entrypoint.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        (self.seed / "system" / "marker.txt").write_text(marker + "\n", encoding="utf-8")

    def _publish(self, marker: str) -> str:
        self._write_release(marker)
        run_git("add", ".", cwd=self.seed)
        run_git("update-index", "--chmod=+x", "system/entrypoint", cwd=self.seed)
        run_git("commit", "-m", f"release {marker}", cwd=self.seed)
        sha = run_git("rev-parse", "HEAD", cwd=self.seed)
        run_git("push", "origin", "main", cwd=self.seed)
        return sha

    def _supervisor_fetch(self) -> None:
        run_git(
            "fetch", "--no-tags", "origin",
            "refs/heads/main:refs/remotes/origin/main",
            cwd=self.worktree,
        )

    def _env(self, expected_sha: str = "") -> dict:
        env = os.environ.copy()
        env.update(
            {
                "ORDAX_REPO_URL": self.remote.as_uri(),
                "ORDAX_REPO_BRANCH": "main",
                "ORDAX_WORKTREE": str(self.worktree),
                "ORDAX_STATE_DIR": str(self.state),
                "ORDAX_UPDATE_RUN_DIR": str(self.run_dir),
                "ORDAX_EXPECTED_SHA": expected_sha,
                "ORDAX_BOOT_GIT_TIMEOUT_SECONDS": "30",
            }
        )
        return env

    def _status(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sh", str(PULL), "--status"],
            cwd=ROOT,
            env=self._env(),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def _pull(self, expected_sha: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sh", str(PULL)],
            cwd=ROOT,
            env=self._env(expected_sha),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def test_clean_checkout_reports_head_and_relations(self):
        completed = self._status()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("schema=ordax.pull-status/1", completed.stdout)
        self.assertIn(f"pull.head={self.first}", completed.stdout)
        self.assertIn("pull.branch=main", completed.stdout)
        self.assertIn(f"pull.cached_main={self.first}", completed.stdout)
        self.assertIn("pull.cached_main_relation=matches-head", completed.stdout)
        self.assertIn("checkout.metadata=valid", completed.stdout)
        self.assertIn("checkout.dirty=no", completed.stdout)
        self.assertIn("checkout.dirty_files=0", completed.stdout)
        self.assertIn("pull.current_receipt_relation=matches-head", completed.stdout)
        self.assertIn("pull.local_commit_ahead=no", completed.stdout)
        self.assertIn("pull.last_phase=unavailable", completed.stdout)
        self.assertIn("pull.lock=free", completed.stdout)
        self.assertIn("pull.transaction=none", completed.stdout)
        # Status is read-only: no pull receipt, lock or transaction appears.
        self.assertFalse((self.run_dir / "pull-result").exists())
        self.assertFalse((self.run_dir / "pull.lock").exists())
        self.assertFalse((self.state / "pull-transaction.tsv").exists())
        self.assertEqual(run_git("rev-parse", "HEAD", cwd=self.worktree), self.first)

    def test_dirty_checkout_reports_counts_and_preserved_patch(self):
        # Dirty no longer refuses the update: edits are quarantined with
        # a receipt and the pull proceeds (this fixture then stops at
        # candidate staging, which is unrelated to the dirty gate).
        second = self._publish("two")
        self._supervisor_fetch()
        (self.worktree / "system" / "marker.txt").write_text("uncommitted\n", encoding="utf-8")
        (self.worktree / "untracked.txt").write_text("new\n", encoding="utf-8")
        before = self._status()
        self.assertIn("checkout.dirty=yes", before.stdout)
        self.assertIn("checkout.dirty_files=1", before.stdout)
        self.assertIn("checkout.dirty_untracked=1", before.stdout)
        self._pull(second)
        self.assertNotEqual((self.run_dir / "pull-result").read_text().strip(), "preflight")
        receipts = list((self.state / "dirty-checkout").glob("quarantine-*/receipt.txt"))
        self.assertEqual(len(receipts), 1)
        quarantine = receipts[0].parent
        self.assertIn("uncommitted", (quarantine / "tracked-changes.patch").read_text())
        self.assertEqual((quarantine / "untracked" / "untracked.txt").read_text(), "new\n")
        completed = self._status()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("checkout.dirty=no", completed.stdout)
        self.assertIn("checkout.dirty_patch=present", completed.stdout)

    def test_status_reports_held_lock_and_pending_transaction(self):
        lock = self.run_dir / "pull.lock"
        lock.mkdir(parents=True)
        (lock / "pid").write_text(f"{os.getpid()}\n", encoding="ascii")
        journal = self.state / "pull-transaction.tsv"
        journal.write_text(f"4242|prepared|{self.first}|{self.first}|update\n", encoding="ascii")

        completed = self._status()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("pull.lock=held", completed.stdout)
        self.assertIn("pull.transaction=prepared", completed.stdout)
        self.assertTrue(lock.exists())
        self.assertTrue(journal.exists())

    def test_local_commit_ahead_of_receipt_is_reported(self):
        run_git("config", "user.name", "OrdaX Test", cwd=self.worktree)
        run_git("config", "user.email", "test@ordax.invalid", cwd=self.worktree)
        (self.worktree / "system" / "marker.txt").write_text("local fix\n", encoding="utf-8")
        run_git("add", "system/marker.txt", cwd=self.worktree)
        run_git("commit", "-m", "local fix", cwd=self.worktree)
        local = run_git("rev-parse", "HEAD", cwd=self.worktree)
        self.assertNotEqual(local, self.first)

        completed = self._status()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn(f"pull.head={local}", completed.stdout)
        self.assertIn("pull.current_receipt_relation=differs-from-head", completed.stdout)
        self.assertIn("pull.local_commit_ahead=yes", completed.stdout)
        self.assertIn("checkout.dirty=no", completed.stdout)


if __name__ == "__main__":
    unittest.main()

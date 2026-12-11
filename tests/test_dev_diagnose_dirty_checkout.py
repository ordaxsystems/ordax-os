"""ordax-diagnose must name a dirty checkout instead of only showing a clean SHA."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DIAGNOSE = ROOT / "bootstrap" / "dev-base" / "ordax-diagnose"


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
    shutil.which("git") and shutil.which("sh") and Path("/bin/busybox").exists(),
    "requires POSIX shell, git and /bin/busybox",
)
class DevDiagnoseDirtyCheckoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.worktree = self.root / "workspace" / "ordax"
        self.state = self.root / "state" / "ordax"
        self.run_dir = self.root / "run" / "ordax-update"
        self.worktree.mkdir(parents=True)
        self.state.mkdir(parents=True)
        self.run_dir.mkdir(parents=True)
        run_git("init", "-b", "main", cwd=self.worktree)
        run_git("config", "user.name", "OrdaX Test", cwd=self.worktree)
        run_git("config", "user.email", "test@ordax.invalid", cwd=self.worktree)
        entrypoint = self.worktree / "system" / "entrypoint"
        entrypoint.parent.mkdir(parents=True, exist_ok=True)
        entrypoint.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        entrypoint.chmod(entrypoint.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        marker = self.worktree / "system" / "marker.txt"
        marker.write_text("one\n", encoding="utf-8")
        run_git("add", ".", cwd=self.worktree)
        run_git("commit", "-m", "release one", cwd=self.worktree)
        self.head = run_git("rev-parse", "HEAD", cwd=self.worktree)
        (self.state / "current-commit").write_text(self.head + "\n", encoding="ascii")

    def tearDown(self):
        self.temp.cleanup()

    def _diagnose(self) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env.update(
            {
                "ORDAX_WORKTREE": str(self.worktree),
                "ORDAX_DIRTY_CHECKOUT_DIR": str(self.state / "dirty-checkout"),
                "ORDAX_PULL_RESULT": str(self.run_dir / "pull-result"),
                "ORDAX_CURRENT_COMMIT_RECEIPT": str(self.state / "current-commit"),
                "ORDAX_DEV_HELPERS_RECEIPT": str(self.state / "dev-helpers-sha"),
                "ORDAX_GIT_FETCH_RECEIPT": str(self.state / "native-state" / "git-fetch-last.tsv"),
            }
        )
        return subprocess.run(
            ["sh", str(DIAGNOSE)],
            cwd=ROOT,
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def test_clean_checkout_reports_not_dirty(self):
        completed = self._diagnose()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("checkout.dirty=no", completed.stdout)
        self.assertIn("checkout.dirty_files=0", completed.stdout)
        self.assertIn("checkout.dirty_patch=absent", completed.stdout)

    def test_dirty_checkout_reports_counts_and_preserved_patch(self):
        (self.worktree / "system" / "marker.txt").write_text("edited\n", encoding="utf-8")
        (self.worktree / "untracked.txt").write_text("new\n", encoding="utf-8")
        snapshot = self.state / "dirty-checkout"
        snapshot.mkdir(parents=True)
        (snapshot / "last-tracked-changes.patch").write_text("fixture patch\n", encoding="utf-8")
        completed = self._diagnose()
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("checkout.dirty=yes", completed.stdout)
        self.assertIn("checkout.dirty_files=1", completed.stdout)
        self.assertIn("checkout.dirty_untracked=1", completed.stdout)
        self.assertIn("checkout.dirty_patch=present", completed.stdout)
        self.assertIn(f"checkout.sha={self.head}", completed.stdout)


if __name__ == "__main__":
    unittest.main()

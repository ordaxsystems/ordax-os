"""ordax-commit must resolve a dirty checkout by commit or stash, never by discard."""
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMMIT = ROOT / "bootstrap" / "dev-base" / "ordax-commit"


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
class DevCommitHelperTests(unittest.TestCase):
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
        self.empty_gitconfig = self.root / "gitconfig-empty"
        self.empty_gitconfig.write_text("", encoding="utf-8")

        run_git("init", "-b", "main", cwd=self.seed)
        run_git("config", "user.name", "OrdaX Test", cwd=self.seed)
        run_git("config", "user.email", "test@ordax.invalid", cwd=self.seed)
        entrypoint = self.seed / "system" / "entrypoint"
        entrypoint.parent.mkdir(parents=True, exist_ok=True)
        entrypoint.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        entrypoint.chmod(entrypoint.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        (self.seed / "system" / "marker.txt").write_text("one\n", encoding="utf-8")
        run_git("add", ".", cwd=self.seed)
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
        run_git("config", "user.name", "OrdaX Test", cwd=self.worktree)
        run_git("config", "user.email", "test@ordax.invalid", cwd=self.worktree)

    def tearDown(self):
        self.temp.cleanup()

    def _env(self) -> dict:
        env = os.environ.copy()
        env.update(
            {
                "ORDAX_REPO_URL": self.remote.as_uri(),
                "ORDAX_REPO_BRANCH": "main",
                "ORDAX_WORKTREE": str(self.worktree),
                "ORDAX_STATE_DIR": str(self.state),
                "ORDAX_UPDATE_RUN_DIR": str(self.run_dir),
                # Hermetic Git identity: no global/system config leaks in.
                "GIT_CONFIG_GLOBAL": str(self.empty_gitconfig),
                "GIT_CONFIG_SYSTEM": str(self.empty_gitconfig),
            }
        )
        return env

    def _commit(self, *args) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["sh", str(COMMIT), *args],
            cwd=ROOT,
            env=self._env(),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def _dirty(self, tracked: bool = True, untracked: bool = False) -> None:
        if tracked:
            (self.worktree / "system" / "marker.txt").write_text("edited\n", encoding="utf-8")
        if untracked:
            (self.worktree / "untracked.txt").write_text("new\n", encoding="utf-8")

    def _status(self) -> str:
        return run_git("status", "--porcelain=v1", cwd=self.worktree)

    def test_commit_tracks_edits_and_leaves_untracked_alone(self):
        self._dirty(tracked=True, untracked=True)
        completed = self._commit("commit", "-m", "local fix")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("ORDAX_COMMIT_SHA=", completed.stdout)
        new_head = run_git("rev-parse", "HEAD", cwd=self.worktree)
        self.assertNotEqual(new_head, self.first)
        self.assertIn(f"ORDAX_COMMIT_SHA={new_head}", completed.stdout)
        self.assertEqual(
            run_git("show", "--format=%s", "--no-patch", "HEAD", cwd=self.worktree),
            "local fix",
        )
        self.assertEqual(self._status(), "?? untracked.txt")
        self.assertIn("nao rastreado", completed.stdout)

    def test_commit_all_includes_untracked_files(self):
        self._dirty(tracked=True, untracked=True)
        completed = self._commit("commit", "-m", "local fix", "--all")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self._status(), "")
        self.assertIn("untracked.txt", run_git("show", "--name-only", "--format=", "HEAD", cwd=self.worktree))

    def test_commit_refuses_clean_checkout(self):
        completed = self._commit("commit", "-m", "nothing here")
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("nada para confirmar", completed.stderr)
        self.assertEqual(run_git("rev-parse", "HEAD", cwd=self.worktree), self.first)

    def test_commit_requires_a_message(self):
        self._dirty()
        completed = self._commit("commit")
        self.assertEqual(completed.returncode, 2)
        self.assertIn("usage:", completed.stderr)
        self.assertEqual(run_git("rev-parse", "HEAD", cwd=self.worktree), self.first)

    def test_commit_requires_git_identity(self):
        self._dirty()
        run_git("config", "--unset", "user.name", cwd=self.worktree)
        run_git("config", "--unset", "user.email", cwd=self.worktree)
        completed = self._commit("commit", "-m", "local fix")
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("identidade Git ausente", completed.stderr)
        self.assertEqual(run_git("rev-parse", "HEAD", cwd=self.worktree), self.first)

    def test_commit_refuses_pinned_checkout_and_live_pull_lock(self):
        self._dirty()
        (self.state / "pinned-commit").write_text(self.first + "\n", encoding="ascii")
        pinned = self._commit("commit", "-m", "local fix")
        self.assertNotEqual(pinned.returncode, 0)
        self.assertIn("rollback fixado", pinned.stderr)
        (self.state / "pinned-commit").unlink()
        lock = self.run_dir / "pull.lock"
        lock.mkdir(parents=True)
        (lock / "pid").write_text(f"{os.getpid()}\n", encoding="ascii")
        locked = self._commit("commit", "-m", "local fix")
        self.assertNotEqual(locked.returncode, 0)
        self.assertIn("Pull em andamento", locked.stderr)
        (lock / "pid").unlink()
        lock.rmdir()
        completed = self._commit("commit", "-m", "local fix")
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_commit_refuses_wrong_origin(self):
        self._dirty()
        run_git("remote", "set-url", "origin", "https://example.invalid/other.git", cwd=self.worktree)
        completed = self._commit("commit", "-m", "local fix")
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("origin divergente", completed.stderr)
        self.assertEqual(run_git("rev-parse", "HEAD", cwd=self.worktree), self.first)

    def test_stash_guards_edits_and_reports_reapply(self):
        self._dirty()
        completed = self._commit("stash", "-m", "wip edits")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self._status(), "")
        self.assertEqual((self.worktree / "system" / "marker.txt").read_text(), "one\n")
        self.assertIn("wip edits", run_git("stash", "list", cwd=self.worktree))
        self.assertIn("stash pop", completed.stdout)
        self.assertEqual(run_git("rev-parse", "HEAD", cwd=self.worktree), self.first)

    def test_stash_only_untracked_needs_all(self):
        self._dirty(tracked=False, untracked=True)
        refused = self._commit("stash")
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("somente arquivos nao rastreados", refused.stderr)
        completed = self._commit("stash", "--all")
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(self._status(), "")
        self.assertFalse((self.worktree / "untracked.txt").exists())
        self.assertIn("ordax-commit stash", run_git("stash", "list", cwd=self.worktree))


if __name__ == "__main__":
    unittest.main()

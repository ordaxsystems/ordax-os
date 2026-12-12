#!/usr/bin/env python3
"""clean_tmp_worktrees: only clean, old, unused tmp worktrees are removable."""

import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "clean_tmp_worktrees", ROOT / "tools" / "dev" / "clean_tmp_worktrees.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True,
                   capture_output=True, text=True)


class CleanTmpWorktreesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.repo = base / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        (self.repo / "f.txt").write_text("x\n", encoding="utf-8")
        git(self.repo, "add", "f.txt")
        git(self.repo, "commit", "-qm", "init")
        self.tmp_root = base / "tmp"
        self.tmp_root.mkdir()

    def add_worktree(self, name, *, dirty=False, age_minutes=120):
        path = self.tmp_root / name
        git(self.repo, "worktree", "add", "-q", "--detach", str(path))
        if dirty:
            (path / "f.txt").write_text("dirty\n", encoding="utf-8")
        old = time.time() - age_minutes * 60
        os.utime(path, (old, old))
        return path

    def test_only_clean_old_unused_is_removable(self):
        clean = self.add_worktree("clean")
        dirty = self.add_worktree("dirty", dirty=True)
        young = self.add_worktree("young", age_minutes=1)
        report = {Path(i["path"]).name: i
                  for i in tool.inspect(self.repo, self.tmp_root, 60)}
        self.assertTrue(report["clean"]["removable"])
        self.assertEqual(report["dirty"]["blocked_by"], ["dirty"])
        self.assertEqual(report["young"]["blocked_by"], ["too-young"])
        self.assertTrue(clean.is_dir() and dirty.is_dir() and young.is_dir())

    def test_main_and_workspace_worktrees_are_ignored(self):
        outside = Path(self.tmp.name) / "wt-outside"
        git(self.repo, "worktree", "add", "-q", "--detach", str(outside))
        report = tool.inspect(self.repo, self.tmp_root, 0)
        self.assertEqual(report, [])


if __name__ == "__main__":
    unittest.main()

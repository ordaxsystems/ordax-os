#!/usr/bin/env python3
"""clean_pc_clones: only proven-disposable duplicates are removable."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "clean_pc_clones", ROOT / "tools" / "dev" / "clean_pc_clones.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

REMOTE = "https://github.com/ordaxsystems/ordax-os.git"


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True,
                   capture_output=True, text=True)


class CleanPcClonesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.github = base / "Documents" / "GitHub"
        self.home = base
        self.canonical = self.github / "ordax-os"
        self.canonical.mkdir(parents=True)
        git(self.canonical, "init", "-q", "-b", "main")
        git(self.canonical, "config", "user.email", "t@example.invalid")
        git(self.canonical, "config", "user.name", "t")
        (self.canonical / "f.txt").write_text("x\n", encoding="utf-8")
        git(self.canonical, "add", "f.txt")
        git(self.canonical, "commit", "-qm", "init")
        git(self.canonical, "remote", "add", "origin", REMOTE)
        git(self.canonical, "update-ref", "refs/remotes/origin/main", "HEAD")

    def clone(self, name, *, age_hours=72, parent=None):
        path = (parent or self.home) / name
        shutil.copytree(self.canonical, path)
        old = time.time() - age_hours * 3600
        os.utime(path, (old, old))
        return path

    def report(self, min_age_hours=24):
        result = tool.inspect([self.github, self.home], self.github,
                              min_age_hours)
        return {Path(c["path"]).name: c for c in result["clones"]}, result

    def test_clean_old_duplicate_is_removable_canonical_kept(self):
        self.clone("integ10-clone")
        clones, result = self.report()
        self.assertEqual(clones["ordax-os"]["classification"], "canonical-keep")
        self.assertEqual(clones["integ10-clone"]["classification"],
                         "disposable-removable")
        self.assertGreater(result["reclaimable_bytes"], 0)

    def test_dirty_stash_unique_young_and_secret_block(self):
        dirty = self.clone("integ1214-clone")
        (dirty / "f.txt").write_text("dirty\n", encoding="utf-8")

        stashed = self.clone("ordax-useful-clone")
        (stashed / "f.txt").write_text("wip\n", encoding="utf-8")
        git(stashed, "stash", "-q")

        unique = self.clone("ordax-integracao-clone")
        (unique / "g.txt").write_text("new\n", encoding="utf-8")
        git(unique, "add", "g.txt")
        git(unique, "commit", "-qm", "unique work")

        self.clone("integ1516-clone", age_hours=1)

        secret = self.clone("tonecos-frente-a.del-tmp")
        (secret / ".env").write_text("X=1\n", encoding="utf-8")
        git(secret, "add", "-f", ".env")  # staged: also dirty, both named

        for path in (dirty, stashed, unique, secret):
            old = time.time() - 72 * 3600
            os.utime(path, (old, old))
        clones, _ = self.report()
        self.assertIn("dirty", clones["integ1214-clone"]["blocked_by"])
        self.assertIn("stash", clones["ordax-useful-clone"]["blocked_by"])
        self.assertIn("unique-commits",
                      clones["ordax-integracao-clone"]["blocked_by"])
        self.assertIn("too-young", clones["integ1516-clone"]["blocked_by"])
        self.assertIn("top-level-secret-file",
                      clones["tonecos-frente-a.del-tmp"]["blocked_by"])
        for name in ("integ1214-clone", "ordax-useful-clone",
                     "ordax-integracao-clone", "integ1516-clone",
                     "tonecos-frente-a.del-tmp"):
            self.assertEqual(clones[name]["classification"],
                             "disposable-blocked", name)

    def test_only_copy_and_non_git_del_tmp_never_removable(self):
        self.clone("integ10-clone")
        shutil.rmtree(self.canonical)
        orphan = self.home / "tonecosstudio.del-tmp"
        orphan.mkdir()
        (orphan / "node_modules.bin").write_bytes(b"x" * 10)
        clones, result = self.report()
        self.assertIn("only-copy-of-remote",
                      clones["integ10-clone"]["blocked_by"])
        self.assertEqual(clones["tonecosstudio.del-tmp"]["blocked_by"],
                         ["non-git-unknown-contents"])
        self.assertEqual(result["removable"], [])

    def test_non_disposable_duplicate_is_kept_and_counts_as_survivor(self):
        self.clone("ordax-os-copy")
        self.clone("integ10-clone")
        shutil.rmtree(self.canonical)
        clones, _ = self.report()
        self.assertEqual(clones["ordax-os-copy"]["classification"],
                         "duplicate-keep")
        self.assertEqual(clones["integ10-clone"]["classification"],
                         "disposable-removable")

    def test_apply_removes_only_removable(self):
        removable = self.clone("integ10-clone")
        dirty = self.clone("integ1214-clone")
        (dirty / "f.txt").write_text("dirty\n", encoding="utf-8")
        old = time.time() - 72 * 3600
        os.utime(dirty, (old, old))
        fresh = tool.inspect([self.github, self.home], self.github, 24)
        for target in fresh["removable"]:
            tool.remove_tree(Path(target))
        self.assertFalse(removable.exists())
        self.assertTrue(dirty.is_dir())
        self.assertTrue(self.canonical.is_dir())

    def test_slug_parsing(self):
        self.assertEqual(tool.repo_slug(REMOTE), "ordaxsystems/ordax-os")
        self.assertEqual(
            tool.repo_slug("git@github.com:ordaxsystems/ordax-os.git"),
            "ordaxsystems/ordax-os")
        self.assertIsNone(tool.repo_slug(None))


if __name__ == "__main__":
    unittest.main()

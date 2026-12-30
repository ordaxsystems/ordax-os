"""actions/cache quota budget: ccache saves must not evict sibling caches.

The repository actions/cache quota is 10 GiB with LRU eviction. The
Surface and kernel ccaches are saved under per-run keys (restore-keys
prefix fallback), so an uncapped ccache (5 GiB default, previously up
to 8 GiB disk-derived for Surface) evicts the download caches, kernel
seed and exact component entries on every save, and the next run pays
a cold Buildroot/kernel. Budgets: Surface 3 GiB, kernel seed 1 GiB,
identical in every workflow that shares the cache key.
"""
import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

SURFACE_BUDGET_MIB = 3072
KERNEL_BUDGET_MIB = 1024


def workflow_text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def ccache_budgets_mib(text: str) -> list[int]:
    return [int(m) for m in re.findall(r'CCACHE_MAXSIZE="?(\d+)M"?', text)]


class CiCacheBudgetTest(unittest.TestCase):
    def test_surface_ccache_budget_shared_and_capped(self) -> None:
        # Both workflows restore/save the same surface ccache key; a
        # budget in only one lets the other re-inflate the shared cache.
        for name in ("independent-surface-runtime.yml", "surface-compile-attempt.yml"):
            text = workflow_text(name)
            self.assertIn("ordax-independent-surface-ccache-v3-", text, name)
            self.assertEqual(
                ccache_budgets_mib(text), [SURFACE_BUDGET_MIB], name
            )
            self.assertIn("ccache --cleanup", text, name)

    def test_no_workflow_ccache_budget_exceeds_quota_share(self) -> None:
        for path in sorted(WORKFLOWS.glob("*.yml")):
            text = path.read_text(encoding="utf-8")
            for budget in ccache_budgets_mib(text):
                self.assertLessEqual(
                    budget, SURFACE_BUDGET_MIB, f"{path.name}: {budget}M"
                )
            # A workflow that saves a ccache tree to actions/cache must
            # either cap it inline or build through the kernel builder,
            # which caps the seed ccache itself (see below).
            if "ccache" in text and "actions/cache/save" in text:
                capped = "CCACHE_MAXSIZE" in text or (
                    "bootstrap/kernel/build.py build" in text
                    and "--seed-dir" in text
                )
                self.assertTrue(capped, f"{path.name}: uncapped ccache save")

    def test_kernel_seed_ccache_capped_during_build(self) -> None:
        spec = importlib.util.spec_from_file_location(
            "ordax_kernel_build_budget", ROOT / "bootstrap/kernel/build.py"
        )
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CCACHE_MAXSIZE", None)
                env = build.build_environment(
                    "gcc", root / "temp", root / "seed/ccache"
                )
            self.assertEqual(env["CCACHE_MAXSIZE"], f"{KERNEL_BUDGET_MIB}M")
            # An explicit caller budget wins over the default.
            with mock.patch.dict(os.environ, {"CCACHE_MAXSIZE": "512M"}):
                env = build.build_environment(
                    "gcc", root / "temp", root / "seed/ccache"
                )
            self.assertEqual(env["CCACHE_MAXSIZE"], "512M")
            # No seed: no ccache, and the pinned environment is untouched.
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("CCACHE_MAXSIZE", None)
                env = build.build_environment("gcc", root / "temp")
            self.assertNotIn("CCACHE_MAXSIZE", env)


if __name__ == "__main__":
    unittest.main()

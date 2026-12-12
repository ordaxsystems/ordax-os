"""Kernel seed cache: outside the deleted work tree, digest or discard."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "ordax_kernel_build_seed", ROOT / "bootstrap/kernel/build.py"
)
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)

CONTRACT = {"version": "6.6.158", "archive_sha256": "a" * 64}


def make_seed(root: Path) -> Path:
    seed = root / "seed"
    (seed / "dl").mkdir(parents=True)
    (seed / "ccache" / "a").mkdir(parents=True)
    (seed / "dl" / "linux-6.6.158.tar.xz").write_bytes(b"tarball")
    (seed / "ccache" / "a" / "entry").write_bytes(b"object")
    BUILD.write_seed_manifest(seed, CONTRACT)
    return seed


class KernelSeedCacheTests(unittest.TestCase):
    def test_verified_seed_is_reused(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            seed = make_seed(Path(tmp))
            info = BUILD.prepare_seed(seed, CONTRACT)
            self.assertTrue(info["manifest_verified"])
            self.assertTrue(info["dl_reused"])
            self.assertTrue(info["ccache_reused"])
            self.assertEqual(info["discarded"], [])
            self.assertTrue((seed / "dl/linux-6.6.158.tar.xz").is_file())

    def test_seed_without_manifest_is_discarded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            seed = make_seed(Path(tmp))
            (seed / BUILD.SEED_MANIFEST_NAME).unlink()
            info = BUILD.prepare_seed(seed, CONTRACT)
            self.assertFalse(info["manifest_verified"])
            self.assertFalse(info["dl_reused"])
            self.assertEqual(list((seed / "dl").iterdir()), [])
            self.assertEqual(list((seed / "ccache").iterdir()), [])

    def test_tampered_download_is_discarded_ccache_kept(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            seed = make_seed(Path(tmp))
            (seed / "dl/linux-6.6.158.tar.xz").write_bytes(b"evil")
            info = BUILD.prepare_seed(seed, CONTRACT)
            self.assertIn("dl-digest-mismatch", info["discarded"])
            self.assertEqual(list((seed / "dl").iterdir()), [])
            self.assertTrue((seed / "ccache/a/entry").is_file())

    def test_unlisted_download_and_tampered_ccache_are_discarded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            seed = make_seed(Path(tmp))
            (seed / "dl/extra.bin").write_bytes(b"x")
            (seed / "ccache/a/entry").write_bytes(b"evil")
            info = BUILD.prepare_seed(seed, CONTRACT)
            self.assertIn("dl-digest-mismatch", info["discarded"])
            self.assertIn("ccache-digest-mismatch", info["discarded"])
            self.assertEqual(list((seed / "ccache").iterdir()), [])

    def test_seed_bound_to_another_pin_is_discarded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            seed = make_seed(Path(tmp))
            other = {"version": "6.6.159", "archive_sha256": "b" * 64}
            info = BUILD.prepare_seed(seed, other)
            self.assertFalse(info["dl_reused"])
            self.assertEqual(list((seed / "dl").iterdir()), [])

    def test_seed_must_live_outside_deleted_trees(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(BUILD.BuildError):
                BUILD.validate_seed_location(root / "work/seed", root / "work", root / "out")
            with self.assertRaises(BUILD.BuildError):
                BUILD.validate_seed_location(root / "seed", root / "seed/work", root / "out")
            self.assertEqual(
                BUILD.validate_seed_location(root / "seed", root / "work", root / "out"),
                (root / "seed").resolve(),
            )

    def test_manifest_records_digests_and_pin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            seed = make_seed(Path(tmp))
            manifest = json.loads((seed / BUILD.SEED_MANIFEST_NAME).read_text())
            self.assertEqual(manifest["$schema"], BUILD.SEED_SCHEMA)
            self.assertEqual(manifest["kernel_version"], "6.6.158")
            self.assertEqual(
                manifest["dl"]["linux-6.6.158.tar.xz"],
                BUILD.sha256_file(seed / "dl/linux-6.6.158.tar.xz"),
            )
            self.assertRegex(manifest["ccache_tree_sha256"], r"^[0-9a-f]{64}$")

    def test_workflows_restore_and_save_kernel_seed(self) -> None:
        for name in ("dev-base-channel.yml", "kernel-candidate.yml"):
            text = (ROOT / ".github/workflows" / name).read_text()
            self.assertIn("ordax-kernel-seed-v1-", text, name)
            self.assertIn('--seed-dir "$RUNNER_TEMP/ordax-kernel-seed"', text, name)
            self.assertIn("actions/cache/save@", text, name)
            self.assertIn("ccache", text, name)


if __name__ == "__main__":
    unittest.main()

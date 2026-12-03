from __future__ import annotations
import hashlib
import importlib.util
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "ordax_base_update_package", ROOT / "bootstrap/base-update/package.py"
)
PACKAGE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(PACKAGE)

COMMIT = "a" * 40

def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")

class BaseUpdatePackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.base = self.root / "independent-base.erofs"
        image = bytearray(b"\0" * 8192)
        image[1024:1028] = bytes((0xe2, 0xe1, 0xf5, 0xe0))
        self.base.write_bytes(image)
        self.kernel = self.root / "vmlinuz"
        self.kernel.write_bytes(b"kernel-artifact")
        self.initramfs = self.root / "initramfs.cpio.gz"
        self.initramfs.write_bytes(b"initramfs-artifact")
        self.stable_prov = self.root / "stable-provenance.json"
        self.kernel_prov = self.root / "kernel-provenance.json"
        self.initramfs_prov = self.root / "initramfs-provenance.json"
        write_json(self.stable_prov, {
            "$schema": "prototype-ordax.independent-base-provenance/1",
            "status": "candidate-build-only", "profile": "stable-mvp",
            "source_commit": COMMIT,
            "artifacts": {"independent-base.erofs": sha(self.base)},
        })
        write_json(self.kernel_prov, {
            "$schema": "prototype-ordax.kernel-provenance/1",
            "source_commit": COMMIT, "artifacts": {"vmlinuz": sha(self.kernel)},
        })
        write_json(self.initramfs_prov, {
            "$schema": "prototype-ordax.initramfs-provenance/1",
            "source_commit": COMMIT, "artifacts": {"initramfs.cpio.gz": sha(self.initramfs)},
        })
        self.stable_receipt = self.root / "independent-base-stable-reuse.json"
        self.kernel_receipt = self.root / "kernel-reuse.json"
        def receipt(component, provenance_commit, artifact_path, artifact_name):
            write_json(self.root / f"{component}-reuse.json", {
                "$schema": "prototype-ordax.portable-component-reuse/1",
                "status": "verified", "component": component,
                "input_fingerprint": "c" * 64,
                "execution_environment": "Linux/X64/ubuntu24/test",
                "build_source_commit": provenance_commit,
                "integration_source_commit": COMMIT,
                "reused": True, "provenance_rewritten": False,
                "artifacts": {artifact_name: {
                    "sha256": sha(artifact_path), "size": artifact_path.stat().st_size,
                }},
            })
        receipt("independent-base-stable", COMMIT, self.base, "independent-base.erofs")
        receipt("kernel", COMMIT, self.kernel, "vmlinuz-test")
        self.out = self.root / "system.tar"

    def tearDown(self):
        self.temp.cleanup()

    def build(self):
        return PACKAGE.build_package(
            self.base, self.kernel, self.initramfs,
            self.stable_prov, self.kernel_prov, self.initramfs_prov,
            self.out, COMMIT, self.stable_receipt, self.kernel_receipt,
        )

    def test_builds_exact_v2_descriptor_and_deterministic_member_set(self):
        result = self.build()
        self.assertEqual(result["status"], "candidate-package-built-only")
        self.assertFalse(result["signed"])
        self.assertFalse(result["physical_write_authorized"])
        with tarfile.open(self.out, "r:") as archive:
            self.assertEqual([m.name for m in archive.getmembers()], [
                "system/base-update/candidate.json",
                "system/base-update/stable-base.erofs",
            ])
            descriptor = json.load(archive.extractfile("system/base-update/candidate.json"))
            self.assertEqual(descriptor["$schema"], "prototype-ordax.base-update-candidate/2")
            self.assertEqual(descriptor["kernel_sha256"], sha(self.kernel))
            self.assertEqual(descriptor["initramfs_sha256"], sha(self.initramfs))
            self.assertEqual(descriptor["stable_base_sha256"], sha(self.base))
            self.assertEqual(archive.extractfile("system/base-update/stable-base.erofs").read(), self.base.read_bytes())

    def test_rejects_mixed_source_commits(self):
        value = json.loads(self.initramfs_prov.read_text())
        value["source_commit"] = "b" * 40
        write_json(self.initramfs_prov, value)
        with self.assertRaisesRegex(PACKAGE.PackageError, "source commit mismatch"):
            self.build()

    def test_rejects_stable_profile_other_than_stable_mvp(self):
        value = json.loads(self.stable_prov.read_text())
        value["profile"] = "owner-development"
        write_json(self.stable_prov, value)
        with self.assertRaisesRegex(PACKAGE.PackageError, "stable-mvp"):
            self.build()

    def test_rejects_stable_base_hash_drift(self):
        value = json.loads(self.stable_prov.read_text())
        value["artifacts"]["independent-base.erofs"] = "0" * 64
        write_json(self.stable_prov, value)
        with self.assertRaisesRegex(PACKAGE.PackageError, "provenance"):
            self.build()

    def test_accepts_cached_components_with_verified_current_integration_receipts(self):
        old_commit = "b" * 40
        for path in (self.stable_prov, self.kernel_prov):
            value = json.loads(path.read_text())
            value["source_commit"] = old_commit
            write_json(path, value)
        for path in (self.stable_receipt, self.kernel_receipt):
            value = json.loads(path.read_text())
            value["build_source_commit"] = old_commit
            write_json(path, value)
        result = self.build()
        self.assertEqual(result["source_commit"], COMMIT)
        self.assertEqual(result["status"], "candidate-package-built-only")

    def test_rejects_reuse_receipt_for_another_integration_commit(self):
        value = json.loads(self.stable_receipt.read_text())
        value["integration_source_commit"] = "d" * 40
        write_json(self.stable_receipt, value)
        with self.assertRaisesRegex(PACKAGE.PackageError, "reuse receipt"):
            self.build()

    def test_stager_accepts_assembled_signed_archive_shape(self):
        self.build()
        stage_path = ROOT / "bootstrap/base-update/stage.py"
        stage_spec = importlib.util.spec_from_file_location("ordax_base_update_stage", stage_path)
        stage = importlib.util.module_from_spec(stage_spec)
        assert stage_spec.loader is not None
        stage_spec.loader.exec_module(stage)
        candidate = stage._candidate_descriptor_from_signed_archive(
            self.out, sha(self.out), self.out.stat().st_size
        )
        self.assertEqual(candidate["$schema"], "prototype-ordax.base-update-candidate/2")
        self.assertEqual(candidate["stable_base_sha256"], sha(self.base))
        self.assertEqual(candidate["kernel_sha256"], sha(self.kernel))
        self.assertEqual(candidate["initramfs_sha256"], sha(self.initramfs))

    def test_candidate_package_is_not_a_full_portable_system_release_bundle(self):
        self.build()
        image_spec = importlib.util.spec_from_file_location(
            "ordax_portable_release_image_for_base_update_test",
            ROOT / "tools/portable-release-image/build.py",
        )
        image_builder = importlib.util.module_from_spec(image_spec)
        assert image_spec.loader is not None
        image_spec.loader.exec_module(image_builder)
        with self.assertRaisesRegex(
            image_builder.ImageError, "missing executable system/entrypoint"
        ):
            image_builder.validate_tar(self.out)

    def test_package_bytes_are_reproducible(self):
        self.build()
        second = self.root / "second-system.tar"
        PACKAGE.build_package(
            self.base, self.kernel, self.initramfs,
            self.stable_prov, self.kernel_prov, self.initramfs_prov,
            second, COMMIT, self.stable_receipt, self.kernel_receipt,
        )
        self.assertEqual(self.out.read_bytes(), second.read_bytes())

    def test_refuses_to_overwrite_existing_system_tar(self):
        self.out.write_bytes(b"protected")
        with self.assertRaisesRegex(PACKAGE.PackageError, "overwrite"):
            self.build()
        self.assertEqual(self.out.read_bytes(), b"protected")

if __name__ == "__main__":
    unittest.main()

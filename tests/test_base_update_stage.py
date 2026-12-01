#!/usr/bin/env python3
"""Disposable-directory regressions for OrdaX base candidate staging."""

import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "bootstrap" / "base-update" / "stage.py"
spec = importlib.util.spec_from_file_location("ordax_base_update_stage_test", MODULE_PATH)
stage = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(stage)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_signed_release_fixture(root: Path, stable_base: bool = False):
    commit = "a" * 40
    kernel_sha = digest(b"candidate-kernel-bytes")
    initramfs_sha = digest(b"candidate-initramfs-bytes")
    releases_root = root / "releases"
    release_root = releases_root / commit
    artifact_root = release_root / "artifacts"
    artifact_root.mkdir(parents=True)

    stable_bytes = None
    descriptor_document = {
        "$schema": "prototype-ordax.base-update-candidate/2" if stable_base else "prototype-ordax.base-update-candidate/1",
        "kernel_sha256": kernel_sha,
        "initramfs_sha256": initramfs_sha,
    }
    if stable_base:
        stable_bytes = bytearray(8192)
        stable_bytes[1024:1028] = bytes((0xe2, 0xe1, 0xf5, 0xe0))
        descriptor_document["stable_base_sha256"] = digest(bytes(stable_bytes))
    descriptor = json.dumps(descriptor_document, separators=(",", ":")).encode("utf-8")
    archive_path = artifact_root / "system.tar"
    with tarfile.open(archive_path, mode="w") as archive:
        info = tarfile.TarInfo("system/base-update/candidate.json")
        info.size = len(descriptor)
        info.mode = 0o644
        archive.addfile(info, io.BytesIO(descriptor))
        if stable_bytes is not None:
            image_info = tarfile.TarInfo("system/base-update/stable-base.erofs")
            image_info.size = len(stable_bytes)
            image_info.mode = 0o644
            archive.addfile(image_info, io.BytesIO(bytes(stable_bytes)))

    manifest = {
        "$schema": "prototype-ordax.release-manifest/1",
        "source_repository": "ordaxsystems/ordax-os",
        "source_commit": commit,
        "release_id": commit,
        "created_from_ci_recipe": "release/native/1",
        "artifacts": [
            {
                "name": "system.tar",
                "role": "system",
                "url": "https://example.invalid/system.tar",
                "sha256": digest(archive_path.read_bytes()),
                "size": archive_path.stat().st_size,
            }
        ],
    }
    manifest_bytes = json.dumps(manifest, separators=(",", ":")).encode("utf-8")
    (release_root / "release-manifest.json").write_bytes(manifest_bytes)

    envelope = root / "release-envelope.json"
    envelope.write_text(
        json.dumps(
            {
                "$schema": "prototype-ordax.release-envelope/1",
                "payload": base64.b64encode(manifest_bytes).decode("ascii"),
                "signature": base64.b64encode(b"0" * 64).decode("ascii"),
                "key_id": "ordax-prototype-release-v1",
            },
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    trust = root / "release-ed25519.json"
    trust.write_text("{}\n", encoding="utf-8")
    agent = root / "ordax-release-agent"
    agent.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' "
        + json.dumps(
            json.dumps(
                {
                    "status": "verified",
                    "source_commit": commit,
                    "artifact_count": 1,
                },
                separators=(",", ":"),
            )
        )
        + "\n",
        encoding="utf-8",
    )
    agent.chmod(0o755)
    return agent, envelope, trust, releases_root, archive_path, commit, kernel_sha, initramfs_sha


class BaseUpdateStageTests(unittest.TestCase):
    def fixture(self, root: Path):
        esp = root / "esp"
        (esp / "loader" / "entries").mkdir(parents=True)
        (esp / "ordax" / "base" / "a").mkdir(parents=True)
        current = esp / "loader" / "entries" / "ordax.conf"
        recovery = esp / "loader" / "entries" / "ordax-recovery.conf"
        active_kernel = esp / "ordax" / "base" / "a" / "vmlinuz"
        active_initrd = esp / "ordax" / "base" / "a" / "initrd.gz"
        current.write_text("current-a\n", encoding="utf-8")
        recovery.write_text("recovery-a\n", encoding="utf-8")
        active_kernel.write_bytes(b"known-good-kernel")
        active_initrd.write_bytes(b"known-good-initramfs")

        kernel = root / "candidate-kernel"
        initrd = root / "candidate-initrd"
        kernel_bytes = b"candidate-kernel-bytes"
        initrd_bytes = b"candidate-initramfs-bytes"
        kernel.write_bytes(kernel_bytes)
        initrd.write_bytes(initrd_bytes)
        candidate = {
            "release_sha": "a" * 40,
            "kernel_sha256": digest(kernel_bytes),
            "initramfs_sha256": digest(initrd_bytes),
        }
        return esp, kernel, initrd, candidate

    def test_stage_writes_only_inactive_slot_and_candidate_marker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            protected = {
                "current": (esp / "loader/entries/ordax.conf").read_bytes(),
                "recovery": (esp / "loader/entries/ordax-recovery.conf").read_bytes(),
                "kernel": (esp / "ordax/base/a/vmlinuz").read_bytes(),
                "initrd": (esp / "ordax/base/a/initrd.gz").read_bytes(),
            }

            result = stage.stage(esp, "a", candidate, kernel, initrd)

            self.assertTrue(result["activation_ready"])
            self.assertFalse(result["efi_variable_written"])
            self.assertFalse(result["reboot_requested"])
            self.assertEqual((esp / "ordax/base/b/vmlinuz").read_bytes(), kernel.read_bytes())
            self.assertEqual((esp / "ordax/base/b/initrd.gz").read_bytes(), initrd.read_bytes())
            self.assertEqual((esp / "loader/entries/ordax.conf").read_bytes(), protected["current"])
            self.assertEqual(
                (esp / "loader/entries/ordax-recovery.conf").read_bytes(),
                protected["recovery"],
            )
            self.assertEqual((esp / "ordax/base/a/vmlinuz").read_bytes(), protected["kernel"])
            self.assertEqual((esp / "ordax/base/a/initrd.gz").read_bytes(), protected["initrd"])

            entry = (esp / "loader/entries/ordax-candidate+01-00.conf").read_text(
                encoding="utf-8"
            )
            self.assertIn("linux /ordax/base/b/vmlinuz", entry)
            self.assertIn("initrd /ordax/base/b/initrd.gz", entry)
            self.assertIn("ordax.base_slot=b", entry)
            self.assertIn("ordax.base_candidate=" + "a" * 40, entry)

    def test_existing_candidate_marker_blocks_before_inactive_slot_is_touched(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            inactive = esp / "ordax/base/b"
            inactive.mkdir(parents=True)
            stale_kernel = inactive / "vmlinuz"
            stale_kernel.write_bytes(b"stale")
            marker = esp / "loader/entries/ordax-candidate+01-00.conf"
            marker.write_text("stale marker\n", encoding="utf-8")

            with self.assertRaises(stage.StageError):
                stage.stage(esp, "a", candidate, kernel, initrd)

            self.assertEqual(stale_kernel.read_bytes(), b"stale")
            self.assertEqual(marker.read_text(encoding="utf-8"), "stale marker\n")

    def test_bad_digest_fails_without_candidate_marker(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            candidate["kernel_sha256"] = "f" * 64

            with self.assertRaises(stage.StageError):
                stage.stage(esp, "a", candidate, kernel, initrd)

            self.assertFalse((esp / "loader/entries/ordax-candidate+01-00.conf").exists())
            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())

    def test_symlink_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            link = root / "kernel-link"
            link.symlink_to(kernel)

            with self.assertRaises(stage.StageError):
                stage.stage(esp, "a", candidate, link, initrd)

            self.assertFalse((esp / "loader/entries/ordax-candidate+01-00.conf").exists())

    def test_missing_known_good_entries_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            (esp / "loader/entries/ordax-recovery.conf").unlink()

            with self.assertRaises(stage.StageError):
                stage.stage(esp, "a", candidate, kernel, initrd)

            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())


    def legacy_fixture(self, root: Path):
        esp = root / "legacy-esp"
        (esp / "loader" / "entries").mkdir(parents=True)
        (esp / "ordax").mkdir(parents=True)
        current = esp / "loader/entries/ordax.conf"
        recovery = esp / "loader/entries/ordax-recovery.conf"
        legacy_kernel = esp / "ordax/vmlinuz"
        legacy_initrd = esp / "ordax/initrd.gz"
        current.write_text(
            "title OrdaX\n"
            "linux /ordax/vmlinuz\n"
            "initrd /ordax/initrd.gz\n"
            "options console=tty0 ordax.mode=normal\n",
            encoding="utf-8",
        )
        recovery.write_text(
            "title OrdaX Recovery\n"
            "linux /ordax/vmlinuz\n"
            "initrd /ordax/initrd.gz\n"
            "options console=tty0 ordax.mode=recovery\n",
            encoding="utf-8",
        )
        legacy_kernel.write_bytes(b"legacy-known-good-kernel")
        legacy_initrd.write_bytes(b"legacy-known-good-initramfs")

        kernel = root / "legacy-candidate-kernel"
        initrd = root / "legacy-candidate-initrd"
        kernel.write_bytes(b"new-acpi-kernel")
        initrd.write_bytes(b"new-acpi-initramfs")
        candidate = {
            "release_sha": "d" * 40,
            "kernel_sha256": digest(kernel.read_bytes()),
            "initramfs_sha256": digest(initrd.read_bytes()),
        }
        return (
            esp,
            kernel,
            initrd,
            candidate,
            current,
            recovery,
            legacy_kernel,
            legacy_initrd,
        )

    def test_legacy_stage_preserves_default_and_enrolls_known_good_as_slot_a(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (
                esp,
                kernel,
                initrd,
                candidate,
                current,
                recovery,
                legacy_kernel,
                legacy_initrd,
            ) = self.legacy_fixture(root)
            protected_before = {
                "current": current.read_bytes(),
                "recovery": recovery.read_bytes(),
                "kernel": legacy_kernel.read_bytes(),
                "initrd": legacy_initrd.read_bytes(),
            }

            result = stage.stage(
                esp,
                "legacy",
                candidate,
                kernel,
                initrd,
            )

            self.assertEqual(result["active_slot"], "legacy")
            self.assertEqual(result["previous_slot"], "a")
            self.assertEqual(result["candidate_slot"], "b")
            self.assertTrue(result["legacy_enrollment"])
            self.assertTrue(result["legacy_current_entry_unchanged"])
            self.assertFalse(result["legacy_baseline_reused"])
            self.assertTrue(result["activation_ready"])
            self.assertFalse(result["reboot_requested"])

            self.assertEqual(current.read_bytes(), protected_before["current"])
            self.assertEqual(recovery.read_bytes(), protected_before["recovery"])
            self.assertEqual(legacy_kernel.read_bytes(), protected_before["kernel"])
            self.assertEqual(legacy_initrd.read_bytes(), protected_before["initrd"])
            self.assertEqual(
                (esp / "ordax/base/a/vmlinuz").read_bytes(),
                protected_before["kernel"],
            )
            self.assertEqual(
                (esp / "ordax/base/a/initrd.gz").read_bytes(),
                protected_before["initrd"],
            )
            self.assertEqual(
                (esp / "ordax/base/b/vmlinuz").read_bytes(),
                kernel.read_bytes(),
            )
            self.assertEqual(
                (esp / "ordax/base/b/initrd.gz").read_bytes(),
                initrd.read_bytes(),
            )
            candidate_entry = (
                esp / "loader/entries/ordax-candidate+01-00.conf"
            ).read_text(encoding="utf-8")
            self.assertIn("linux /ordax/base/b/vmlinuz", candidate_entry)
            self.assertIn("ordax.base_slot=b", candidate_entry)
            self.assertIn(
                "ordax.base_candidate=" + candidate["release_sha"],
                candidate_entry,
            )

    def test_legacy_matching_slot_a_is_idempotently_reused(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (
                esp,
                kernel,
                initrd,
                candidate,
                _current,
                _recovery,
                legacy_kernel,
                legacy_initrd,
            ) = self.legacy_fixture(root)
            baseline = esp / "ordax/base/a"
            baseline.mkdir(parents=True)
            (baseline / "vmlinuz").write_bytes(legacy_kernel.read_bytes())
            (baseline / "initrd.gz").write_bytes(legacy_initrd.read_bytes())

            result = stage.stage(
                esp,
                "legacy",
                candidate,
                kernel,
                initrd,
            )

            self.assertTrue(result["legacy_baseline_reused"])
            self.assertEqual(
                (baseline / "vmlinuz").read_bytes(),
                legacy_kernel.read_bytes(),
            )
            self.assertEqual(
                (baseline / "initrd.gz").read_bytes(),
                legacy_initrd.read_bytes(),
            )

    def test_legacy_conflicting_baseline_fails_before_any_baseline_or_candidate_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (
                esp,
                kernel,
                initrd,
                candidate,
                _current,
                _recovery,
                _legacy_kernel,
                _legacy_initrd,
            ) = self.legacy_fixture(root)
            baseline = esp / "ordax/base/a"
            baseline.mkdir(parents=True)
            (baseline / "initrd.gz").write_bytes(b"conflicting-old-bytes")

            with self.assertRaisesRegex(
                stage.StageError,
                "baseline conflicts",
            ):
                stage.stage(
                    esp,
                    "legacy",
                    candidate,
                    kernel,
                    initrd,
                )

            self.assertFalse((baseline / "vmlinuz").exists())
            self.assertEqual(
                (baseline / "initrd.gz").read_bytes(),
                b"conflicting-old-bytes",
            )
            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())
            self.assertFalse(
                (esp / "loader/entries/ordax-candidate+01-00.conf").exists()
            )

    def test_legacy_candidate_marker_blocks_before_slot_a_enrollment(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (
                esp,
                kernel,
                initrd,
                candidate,
                _current,
                _recovery,
                _legacy_kernel,
                _legacy_initrd,
            ) = self.legacy_fixture(root)
            marker = esp / "loader/entries/ordax-candidate+01-00.conf"
            marker.write_text("stale\n", encoding="utf-8")

            with self.assertRaises(stage.StageError):
                stage.stage(
                    esp,
                    "legacy",
                    candidate,
                    kernel,
                    initrd,
                )

            self.assertFalse((esp / "ordax/base/a/vmlinuz").exists())
            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())
            self.assertEqual(marker.read_text(encoding="utf-8"), "stale\n")

    def test_legacy_symlink_source_and_ab_managed_current_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (
                esp,
                kernel,
                initrd,
                candidate,
                current,
                _recovery,
                legacy_kernel,
                _legacy_initrd,
            ) = self.legacy_fixture(root)
            target = root / "outside-kernel"
            target.write_bytes(legacy_kernel.read_bytes())
            legacy_kernel.unlink()
            legacy_kernel.symlink_to(target)

            with self.assertRaises(stage.StageError):
                stage.stage(esp, "legacy", candidate, kernel, initrd)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (
                esp,
                kernel,
                initrd,
                candidate,
                current,
                _recovery,
                _legacy_kernel,
                _legacy_initrd,
            ) = self.legacy_fixture(root)
            current.write_text(
                current.read_text(encoding="utf-8").replace(
                    "ordax.mode=normal",
                    "ordax.mode=normal ordax.base_slot=a",
                ),
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                stage.StageError,
                "already A/B-managed",
            ):
                stage.stage(esp, "legacy", candidate, kernel, initrd)

            self.assertFalse((esp / "ordax/base/a/vmlinuz").exists())

    def test_signed_release_descriptor_is_required_before_staging(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases, _archive, commit, kernel_sha, initramfs_sha = (
                make_signed_release_fixture(root)
            )

            candidate = stage.verified_candidate_from_release(
                envelope,
                trust,
                agent,
                releases,
            )

            self.assertEqual(
                candidate,
                {
                    "release_sha": commit,
                    "kernel_sha256": kernel_sha,
                    "initramfs_sha256": initramfs_sha,
                },
            )


    def test_signed_v2_stable_base_is_staged_by_content_hash_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases, _archive, commit, kernel_sha, initramfs_sha = (
                make_signed_release_fixture(root, stable_base=True)
            )
            with mock.patch.object(stage, "_verified_release_commit", return_value=commit):
                candidate = stage.verified_candidate_from_release(envelope, trust, agent, releases)
            self.assertEqual(candidate["kernel_sha256"], kernel_sha)
            self.assertEqual(candidate["initramfs_sha256"], initramfs_sha)
            self.assertRegex(candidate["stable_base_sha256"], r"^[0-9a-f]{64}$")

            esp, kernel, initrd, _legacy_candidate = self.fixture(root)
            data_root = root / "data"
            data_root.mkdir()
            with mock.patch.object(stage, "fsync_directory", return_value=None):
                result = stage.stage(esp, "a", candidate, kernel, initrd, data_root)
            expected = data_root / ".ordax" / "base" / "sha256" / candidate["stable_base_sha256"] / "stable-base.erofs"
            self.assertEqual(Path(result["stable_base_target"]), expected)
            self.assertTrue(expected.is_file())
            self.assertEqual(digest(expected.read_bytes()), candidate["stable_base_sha256"])
            self.assertEqual(expected.stat().st_nlink, 1)
            self.assertTrue((esp / "loader/entries/ordax-candidate+01-00.conf").is_file())

            previous_bytes = expected.read_bytes()
            next_image = bytearray(8192)
            next_image[0] = 1
            next_image[1024:1028] = bytes((0xe2, 0xe1, 0xf5, 0xe0))
            next_archive = root / "next-system.tar"
            with tarfile.open(next_archive, mode="w") as archive:
                info = tarfile.TarInfo("system/base-update/stable-base.erofs")
                info.size = len(next_image)
                info.mode = 0o644
                archive.addfile(info, io.BytesIO(bytes(next_image)))
            next_digest = digest(bytes(next_image))
            with mock.patch.object(stage, "fsync_directory", return_value=None):
                next_target = Path(stage._stage_content_addressed_stable_base(
                    next_archive, next_digest, data_root
                ))
            self.assertNotEqual(next_target, expected)
            self.assertEqual(expected.read_bytes(), previous_bytes)
            self.assertEqual(digest(next_target.read_bytes()), next_digest)

            expected.write_bytes(b"tampered")
            with self.assertRaisesRegex(stage.StageError, "immutable matching content"):
                stage._stage_content_addressed_stable_base(
                    Path(candidate["system_tar_path"]), candidate["stable_base_sha256"], data_root
                )

    def test_signed_v2_descriptor_rejects_stable_base_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases, _archive, _commit, _kernel, _initramfs = (
                make_signed_release_fixture(root, stable_base=True)
            )
            release_root = releases / ("a" * 40)
            archive_path = release_root / "artifacts" / "system.tar"
            # The archive itself is still bound by the signed manifest; mutate both
            # the descriptor and archive hash in a fixture envelope to exercise the
            # inner image-to-descriptor binding rather than the outer signature.
            with tarfile.open(archive_path, mode="r:*") as archive:
                members = [(m, archive.extractfile(m).read() if m.isfile() else b"") for m in archive]
            rewritten = []
            for member, payload in members:
                if member.name == "system/base-update/candidate.json":
                    document = json.loads(payload)
                    document["stable_base_sha256"] = "f" * 64
                    payload = json.dumps(document, separators=(",", ":")).encode()
                rewritten.append((member, payload))
            with tarfile.open(archive_path, mode="w") as archive:
                for member, payload in rewritten:
                    member.size = len(payload)
                    archive.addfile(member, io.BytesIO(payload))
            manifest_path = release_root / "release-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["artifacts"][0]["sha256"] = digest(archive_path.read_bytes())
            manifest["artifacts"][0]["size"] = archive_path.stat().st_size
            manifest_bytes = json.dumps(manifest, separators=(",", ":")).encode()
            manifest_path.write_bytes(manifest_bytes)
            envelope.write_text(json.dumps({
                "$schema": "prototype-ordax.release-envelope/1",
                "payload": base64.b64encode(manifest_bytes).decode(),
                "signature": base64.b64encode(b"0" * 64).decode(),
                "key_id": "ordax-prototype-release-v1",
            }, separators=(",", ":")), encoding="utf-8")
            with mock.patch.object(stage, "_verified_release_commit", return_value="a" * 40):
                with self.assertRaisesRegex(stage.StageError, "digest differs from descriptor"):
                    stage.verified_candidate_from_release(envelope, trust, agent, releases)

    def test_failed_canonical_release_verifier_is_fail_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases, _archive, _commit, _kernel, _initramfs = (
                make_signed_release_fixture(root)
            )
            agent.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            agent.chmod(0o755)

            with self.assertRaises(stage.StageError):
                stage.verified_candidate_from_release(envelope, trust, agent, releases)

    def test_signed_system_archive_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases, archive, _commit, _kernel, _initramfs = (
                make_signed_release_fixture(root)
            )
            payload = bytearray(archive.read_bytes())
            payload[0] ^= 1
            archive.write_bytes(payload)

            with self.assertRaises(stage.StageError):
                stage.verified_candidate_from_release(envelope, trust, agent, releases)

    def test_stage_cli_has_no_unsigned_or_alternate_trust_input(self):
        text = MODULE_PATH.read_text(encoding="utf-8")
        self.assertNotIn('parser.add_argument("--candidate"', text)
        self.assertIn('parser.add_argument("--envelope"', text)
        self.assertIn('choices=("a", "b", "legacy")', text)
        self.assertNotIn('parser.add_argument("--trust"', text)
        self.assertNotIn('parser.add_argument("--release-agent"', text)
        self.assertNotIn('parser.add_argument("--releases-root"', text)
        self.assertIn("DEFAULT_TRUST", text)
        self.assertIn("DEFAULT_RELEASE_AGENT", text)
        self.assertIn("DEFAULT_RELEASES_ROOT", text)
        self.assertIn('"verify-envelope"', text)
        self.assertNotIn('"verify-base-update-envelope"', text)


if __name__ == "__main__":
    unittest.main()

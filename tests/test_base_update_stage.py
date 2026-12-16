#!/usr/bin/env python3
"""Disposable-directory regressions for OrdaX base candidate staging."""

import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "bootstrap" / "base-update" / "stage.py"
spec = importlib.util.spec_from_file_location("ordax_base_update_stage_test", MODULE_PATH)
stage = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(stage)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_signed_release_fixture(root: Path):
    commit = "a" * 40
    kernel_sha = "b" * 64
    initramfs_sha = "c" * 64
    releases_root = root / "releases"
    release_root = releases_root / commit
    artifact_root = release_root / "artifacts"
    artifact_root.mkdir(parents=True)

    descriptor = json.dumps(
        {
            "$schema": "prototype-ordax.base-update-candidate/1",
            "kernel_sha256": kernel_sha,
            "initramfs_sha256": initramfs_sha,
        },
        separators=(",", ":"),
    ).encode("utf-8")
    archive_path = artifact_root / "system.tar"
    with tarfile.open(archive_path, mode="w") as archive:
        info = tarfile.TarInfo("system/base-update/candidate.json")
        info.size = len(descriptor)
        info.mode = 0o644
        archive.addfile(info, io.BytesIO(descriptor))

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
                    "release_sequence": None,
                },
                separators=(",", ":"),
            )
        )
        + "\n",
        encoding="utf-8",
    )
    agent.chmod(0o755)
    return agent, envelope, trust, releases_root, archive_path, commit, kernel_sha, initramfs_sha


def write_fake_agent(agent: Path, result: dict) -> None:
    agent.write_text(
        "#!/bin/sh\n"
        "printf '%s\\n' "
        + json.dumps(json.dumps(result, separators=(",", ":")))
        + "\n",
        encoding="utf-8",
    )
    agent.chmod(0o755)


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

    def test_stage_preserves_counted_current_entry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            current = esp / "loader" / "entries" / "ordax.conf"
            counted = esp / "loader" / "entries" / "ordax+03-00.conf"
            counted.write_bytes(current.read_bytes())
            current.unlink()
            protected_before = stage.snapshot_protected_files(esp)
            self.assertIsNotNone(protected_before["loader/entries/ordax.conf"])

            result = stage.stage(esp, "a", candidate, kernel, initrd)

            self.assertTrue(result["activation_ready"])
            self.assertEqual(stage.snapshot_protected_files(esp), protected_before)
            self.assertEqual(counted.read_bytes(), b"current-a\n")
            self.assertFalse(current.exists())

    def test_interrupted_stage_leftover_neither_blocks_nor_is_deleted(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            inactive = esp / "ordax/base/b"
            inactive.mkdir(parents=True)
            # Leftovers of an interrupted stage whose process carried this
            # very pid (pid reuse across boots): pid-only temporary names
            # made a healthy stage fail with a raw FileExistsError and the
            # failing attempt deleted the leftover it did not create.
            leftovers = []
            for name in ("vmlinuz", "initrd.gz"):
                leftover = inactive / f".{name}.ordax-stage-{os.getpid()}"
                leftover.write_bytes(b"partial-bytes-from-crash")
                leftovers.append(leftover)

            result = stage.stage(esp, "a", candidate, kernel, initrd)

            self.assertTrue(result["activation_ready"])
            for leftover in leftovers:
                self.assertEqual(leftover.read_bytes(), b"partial-bytes-from-crash")
            self.assertEqual(
                (inactive / "vmlinuz").read_bytes(), b"candidate-kernel-bytes"
            )
            self.assertEqual(
                (inactive / "initrd.gz").read_bytes(), b"candidate-initramfs-bytes"
            )
            remaining = {
                path.name
                for path in inactive.iterdir()
                if path.name.startswith(".")
            }
            self.assertEqual(remaining, {path.name for path in leftovers})

    def test_failed_stage_removes_only_its_own_staging(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp = root / "esp"
            slot = esp / "ordax" / "base" / "b"
            slot.mkdir(parents=True)
            source = root / "kernel-source"
            source.write_bytes(b"candidate-kernel-bytes")
            foreign = slot / f".vmlinuz.ordax-stage-{os.getpid()}-0123456789abcdef"
            foreign.write_bytes(b"another-attempts-staging")

            with self.assertRaises(stage.StageError):
                stage._atomic_copy(
                    esp, source, slot / "vmlinuz", "f" * 64
                )

            self.assertEqual(foreign.read_bytes(), b"another-attempts-staging")
            self.assertEqual(
                [path.name for path in slot.iterdir()], [foreign.name]
            )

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
                    "release_sequence": None,
                },
            )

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

    def sequence_state(
        self,
        root: Path,
        floor_sequence=None,
        floor_sha=None,
        floor_raw=None,
        floor_symlink=False,
    ):
        state = root / "state"
        base = state / "base"
        base.mkdir(parents=True)
        if floor_sha is not None:
            (base / "active-slot.json").write_text(
                json.dumps(
                    {
                        "$schema": "prototype-ordax.base-active-slot/1",
                        "releaseSha": floor_sha,
                        "activeSlot": "a",
                        "recoverySlot": "b",
                        "bootId": "0" * 32,
                    },
                    separators=(",", ":"),
                ),
                encoding="utf-8",
            )
        floor = base / "release-sequence.json"
        if floor_symlink:
            target = root / "floor-target.json"
            target.write_text("{}\n", encoding="utf-8")
            floor.symlink_to(target)
        elif floor_raw is not None:
            floor.write_bytes(floor_raw)
        elif floor_sequence is not None:
            floor.write_text(
                json.dumps(
                    {
                        "$schema": "prototype-ordax.base-release-sequence/1",
                        "releaseSequence": floor_sequence,
                        "releaseSha": floor_sha,
                    },
                    separators=(",", ":"),
                ),
                encoding="utf-8",
            )
        return state

    def test_sequence_below_floor_is_rejected_before_esp_mutation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            state = self.sequence_state(root, floor_sequence=10, floor_sha="a" * 40)
            candidate["release_sequence"] = 5
            protected_before = stage.snapshot_protected_files(esp)

            with self.assertRaisesRegex(
                stage.StageError, "does not exceed the established floor"
            ):
                stage.stage(esp, "a", candidate, kernel, initrd, state_root=state)

            self.assertEqual(stage.snapshot_protected_files(esp), protected_before)
            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())
            self.assertFalse(
                (esp / "loader/entries/ordax-candidate+01-00.conf").exists()
            )

    def test_sequence_equal_to_floor_is_rejected_before_esp_mutation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            state = self.sequence_state(root, floor_sequence=10, floor_sha="a" * 40)
            candidate["release_sequence"] = 10
            protected_before = stage.snapshot_protected_files(esp)

            with self.assertRaisesRegex(
                stage.StageError, "does not exceed the established floor"
            ):
                stage.stage(esp, "a", candidate, kernel, initrd, state_root=state)

            self.assertEqual(stage.snapshot_protected_files(esp), protected_before)
            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())
            self.assertFalse(
                (esp / "loader/entries/ordax-candidate+01-00.conf").exists()
            )

    def test_sequence_above_floor_stages_without_advancing_floor(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            state = self.sequence_state(root, floor_sequence=10, floor_sha="a" * 40)
            floor_path = state / "base/release-sequence.json"
            floor_before = floor_path.read_bytes()
            candidate["release_sequence"] = 11

            result = stage.stage(esp, "a", candidate, kernel, initrd, state_root=state)

            self.assertTrue(result["activation_ready"])
            self.assertEqual(result["release_sequence"], 11)
            self.assertEqual(result["sequence_floor"], 10)
            self.assertEqual(floor_path.read_bytes(), floor_before)

    def test_corrupt_sequence_floor_fails_closed(self):
        floor_record = {
            "$schema": "prototype-ordax.base-release-sequence/1",
            "releaseSequence": 10,
            "releaseSha": "a" * 40,
        }
        variants = {
            "invalid-json": b"not-json",
            "string-sequence": json.dumps(
                dict(floor_record, releaseSequence="10")
            ).encode("utf-8"),
            "zero": json.dumps(dict(floor_record, releaseSequence=0)).encode("utf-8"),
            "negative": json.dumps(dict(floor_record, releaseSequence=-3)).encode(
                "utf-8"
            ),
            "duplicate-keys": (
                '{"$schema": "prototype-ordax.base-release-sequence/1", '
                '"releaseSequence": 10, "releaseSequence": 11, '
                '"releaseSha": "' + "a" * 40 + '"}'
            ).encode("utf-8"),
        }
        for name, raw in variants.items():
            with self.subTest(variant=name):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    esp, kernel, initrd, candidate = self.fixture(root)
                    state = self.sequence_state(root, floor_raw=raw)
                    candidate["release_sequence"] = 99

                    with self.assertRaises(stage.StageError):
                        stage.stage(
                            esp, "a", candidate, kernel, initrd, state_root=state
                        )

                    self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())
                    self.assertFalse(
                        (esp / "loader/entries/ordax-candidate+01-00.conf").exists()
                    )

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            state = self.sequence_state(root, floor_symlink=True)
            candidate["release_sequence"] = 99

            with self.assertRaises(stage.StageError):
                stage.stage(esp, "a", candidate, kernel, initrd, state_root=state)

            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())

    def test_legacy_candidate_requires_no_floor_but_is_rejected_after_floor(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            state = self.sequence_state(root)

            result = stage.stage(esp, "a", candidate, kernel, initrd, state_root=state)

            self.assertTrue(result["activation_ready"])
            self.assertIsNone(result["release_sequence"])
            self.assertIsNone(result["sequence_floor"])

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, kernel, initrd, candidate = self.fixture(root)
            state = self.sequence_state(root, floor_sequence=10, floor_sha="a" * 40)

            with self.assertRaisesRegex(
                stage.StageError,
                "unsequenced release after sequence floor established",
            ):
                stage.stage(esp, "a", candidate, kernel, initrd, state_root=state)

            self.assertFalse((esp / "ordax/base/b/vmlinuz").exists())
            self.assertFalse(
                (esp / "loader/entries/ordax-candidate+01-00.conf").exists()
            )

    def sequenced_fixture(self, root: Path, schema: str, sequence):
        agent, envelope, trust, releases, _archive, commit, _k, _i = (
            make_signed_release_fixture(root)
        )
        manifest_path = releases / commit / "release-manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        manifest["$schema"] = schema
        if sequence is not None:
            manifest["release_sequence"] = sequence
        manifest_bytes = json.dumps(manifest, separators=(",", ":")).encode("utf-8")
        manifest_path.write_bytes(manifest_bytes)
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
        attested = (
            sequence if schema == "prototype-ordax.release-manifest/5" else None
        )
        write_fake_agent(
            agent,
            {
                "status": "verified",
                "source_commit": commit,
                "artifact_count": 1,
                "release_sequence": attested,
            },
        )
        return agent, envelope, trust, releases

    def test_sequenced_manifest_yields_release_sequence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases = self.sequenced_fixture(
                root, "prototype-ordax.release-manifest/5", 42
            )

            candidate = stage.verified_candidate_from_release(
                envelope, trust, agent, releases
            )

            self.assertEqual(candidate["release_sequence"], 42)

    def test_legacy_manifest_with_sequence_field_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases = self.sequenced_fixture(
                root, "prototype-ordax.release-manifest/1", 42
            )

            with self.assertRaises(stage.StageError):
                stage.verified_candidate_from_release(envelope, trust, agent, releases)

    def test_agent_result_without_sequence_key_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            agent, envelope, trust, releases, _a, commit, _k, _i = (
                make_signed_release_fixture(root)
            )
            write_fake_agent(
                agent,
                {
                    "status": "verified",
                    "source_commit": commit,
                    "artifact_count": 1,
                },
            )

            with self.assertRaisesRegex(
                stage.StageError, "release verification result has unexpected fields"
            ):
                stage.verified_candidate_from_release(envelope, trust, agent, releases)

    def test_agent_result_with_invalid_attested_sequence_is_rejected(self):
        for attested in (True, 0, 1 << 63, "42"):
            with self.subTest(attested=attested):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    agent, envelope, trust, releases = self.sequenced_fixture(
                        root, "prototype-ordax.release-manifest/5", 42
                    )
                    commit = next(iter(releases.iterdir())).name
                    write_fake_agent(
                        agent,
                        {
                            "status": "verified",
                            "source_commit": commit,
                            "artifact_count": 1,
                            "release_sequence": attested,
                        },
                    )

                    with self.assertRaisesRegex(
                        stage.StageError,
                        "release verification result sequence is invalid",
                    ):
                        stage.verified_candidate_from_release(
                            envelope, trust, agent, releases
                        )

    def test_agent_attested_sequence_must_match_signed_manifest(self):
        cases = (
            ("prototype-ordax.release-manifest/5", 42, 41),
            ("prototype-ordax.release-manifest/5", 42, None),
            ("prototype-ordax.release-manifest/1", None, 7),
        )
        for schema, manifest_sequence, attested in cases:
            with self.subTest(schema=schema, attested=attested):
                with tempfile.TemporaryDirectory() as temporary:
                    root = Path(temporary)
                    if manifest_sequence is None:
                        agent, envelope, trust, releases, _a, commit, _k, _i = (
                            make_signed_release_fixture(root)
                        )
                    else:
                        agent, envelope, trust, releases = self.sequenced_fixture(
                            root, schema, manifest_sequence
                        )
                        commit = next(iter(releases.iterdir())).name
                    write_fake_agent(
                        agent,
                        {
                            "status": "verified",
                            "source_commit": commit,
                            "artifact_count": 1,
                            "release_sequence": attested,
                        },
                    )

                    with self.assertRaisesRegex(
                        stage.StageError,
                        "release verification sequence diverges from signed "
                        "release manifest",
                    ):
                        stage.verified_candidate_from_release(
                            envelope, trust, agent, releases
                        )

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

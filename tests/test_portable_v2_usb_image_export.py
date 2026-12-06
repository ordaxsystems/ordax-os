#!/usr/bin/env python3
"""Test fail-closed export of a pristine QEMU USB disk image."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bootstrap/portable-v2/uefi_boot.py"
SPEC = importlib.util.spec_from_file_location("ordax_portable_uefi_export_test", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
UEFI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(UEFI)


class PortableV2USBImageExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ordax-usb-image-export-test-")
        self.root = Path(self.temp.name)
        self.work = self.root / "work"
        self.work.mkdir()
        self.source = self.work / "disk.raw"
        with self.source.open("wb") as stream:
            stream.truncate(2 * 1024 * 1024)
            stream.seek(4096)
            stream.write(b"ORDAX-USB-IMAGE-CANDIDATE")
        self.trust = self.root / "trust.json"
        self.trust.write_text(json.dumps({
            "$schema": "prototype-ordax.release-trust/1",
            "key_id": "ci-portable-v4-qemu",
            "public_key_base64": "test-only",
        }), encoding="utf-8")
        self.destination = self.root / "out" / "ordax-usb-dev-candidate.raw"
        self.destination.parent.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def export(self):
        return UEFI.export_disk_candidate(
            self.source,
            self.destination,
            trust_path=self.trust,
            source_commit="a" * 40,
            release_manifest_schema=4,
            work=self.work,
        )

    def test_exports_exact_pristine_raw_disk_with_nonrelease_receipt(self):
        def copy_file(argv):
            self.assertEqual(argv[:3], ["cp", "--sparse=always", "--"])
            shutil.copyfile(argv[-2], argv[-1])
            return subprocess.CompletedProcess(argv, 0)

        with patch.object(UEFI, "run", side_effect=copy_file):
            receipt = self.export()
        self.assertTrue(self.destination.is_file())
        self.assertEqual(self.destination.stat().st_size, self.source.stat().st_size)
        self.assertEqual(UEFI.direct.sha256_file(self.destination), UEFI.direct.sha256_file(self.source))
        self.assertEqual(receipt["format"], "raw-disk-image")
        self.assertEqual(receipt["source_commit"], "a" * 40)
        self.assertEqual(receipt["release_manifest_schema"], 4)
        self.assertEqual(receipt["trust_key_id"], "ci-portable-v4-qemu")
        self.assertEqual(receipt["trust_anchor_type"], "ci-generated-ephemeral")
        self.assertEqual(receipt["distribution_scope"], "internal-development-candidate")
        self.assertFalse(receipt["public_release"])
        self.assertFalse(receipt["updates_authorized"])
        self.assertFalse(receipt["secure_boot_proven"])
        self.assertFalse(receipt["physical_usb_boot_proven"])
        self.assertFalse(receipt["physical_write_authorized"])
        self.assertFalse(receipt["qemu_uefi_boot_proven"])

    def test_refuses_existing_destination_without_overwrite(self):
        self.destination.write_bytes(b"keep")
        with self.assertRaises(UEFI.ProofError):
            self.export()
        self.assertEqual(self.destination.read_bytes(), b"keep")

    def test_refuses_export_inside_disposable_work_directory(self):
        destination = self.work / "must-not-persist.raw"
        with self.assertRaises(UEFI.ProofError):
            UEFI.export_disk_candidate(
                self.source,
                destination,
                trust_path=self.trust,
                source_commit="a" * 40,
                release_manifest_schema=4,
                work=self.work,
            )
        self.assertFalse(destination.exists())

    def test_removes_export_if_copy_verification_fails(self):
        def corrupt_copy(argv):
            shutil.copyfile(argv[-2], argv[-1])
            with Path(argv[-1]).open("r+b") as stream:
                stream.seek(4096)
                stream.write(b"CORRUPTED")
            return subprocess.CompletedProcess(argv, 0)

        with patch.object(UEFI, "run", side_effect=corrupt_copy):
            with self.assertRaises(UEFI.ProofError):
                self.export()
        self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Regressions for fail-closed one-shot OrdaX base activation."""

import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "bootstrap" / "base-update" / "activate.py"
spec = importlib.util.spec_from_file_location("ordax_base_update_activate_test", MODULE_PATH)
activate = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(activate)


class BaseUpdateActivateTests(unittest.TestCase):
    def fixture(self, root: Path):
        esp = root / "esp"
        efivars = root / "efivars"
        entries = esp / "loader" / "entries"
        slot = esp / "ordax" / "base" / "b"
        entries.mkdir(parents=True)
        slot.mkdir(parents=True)
        efivars.mkdir()

        current = entries / "ordax.conf"
        recovery = entries / "ordax-recovery.conf"
        candidate = entries / "ordax-candidate+01-00.conf"
        current.write_text("title OrdaX Current\nlinux /ordax/base/a/vmlinuz\n", encoding="utf-8")
        recovery.write_text("title OrdaX Recovery\nlinux /ordax/base/a/vmlinuz\n", encoding="utf-8")
        (slot / "vmlinuz").write_bytes(b"candidate kernel")
        (slot / "initrd.gz").write_bytes(b"candidate initramfs")
        release_sha = "a" * 40
        candidate.write_text(
            "title OrdaX Candidate\n"
            "linux /ordax/base/b/vmlinuz\n"
            "initrd /ordax/base/b/initrd.gz\n"
            f"options console=tty0 ordax.mode=normal ordax.base_slot=b ordax.base_candidate={release_sha}\n",
            encoding="utf-8",
        )
        return esp, efivars, release_sha

    def test_arm_writes_only_loader_entry_oneshot_and_preserves_known_good_entries(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            current = esp / "loader/entries/ordax.conf"
            recovery = esp / "loader/entries/ordax-recovery.conf"
            before = (current.read_bytes(), recovery.read_bytes())

            result = activate.arm(esp, efivars, release_sha, "b")

            self.assertTrue(result["armed"])
            self.assertFalse(result["default_entry_changed"])
            self.assertFalse(result["reboot_requested"])
            self.assertEqual(result["entry_id"], "ordax-candidate.conf")
            self.assertEqual((current.read_bytes(), recovery.read_bytes()), before)

            variable = efivars / activate.VARIABLE_NAME
            payload = variable.read_bytes()
            self.assertEqual(struct.unpack("<I", payload[:4])[0], 0x7)
            self.assertEqual(
                payload[4:].decode("utf-16-le"),
                "ordax-candidate.conf\x00",
            )

    def test_candidate_identity_must_match_release_and_inactive_slot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            candidate = esp / "loader/entries/ordax-candidate+01-00.conf"

            candidate.write_text(
                candidate.read_text(encoding="utf-8").replace(
                    "ordax.base_slot=b", "ordax.base_slot=a"
                ),
                encoding="utf-8",
            )
            with self.assertRaises(activate.ActivateError):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_candidate_in_active_slot_is_rejected_before_efi_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            slot_a = esp / "ordax" / "base" / "a"
            slot_a.mkdir(parents=True)
            (slot_a / "vmlinuz").write_bytes(b"known-good kernel")
            (slot_a / "initrd.gz").write_bytes(b"known-good initramfs")
            candidate = esp / "loader/entries/ordax-candidate+01-00.conf"
            candidate.write_text(
                "title OrdaX Candidate\n"
                "linux /ordax/base/a/vmlinuz\n"
                "initrd /ordax/base/a/initrd.gz\n"
                f"options console=tty0 ordax.mode=normal ordax.base_slot=a ordax.base_candidate={release_sha}\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(activate.ActivateError, "active slot"):
                activate.arm(esp, efivars, release_sha, "a")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_undeterminable_active_slot_fails_closed_before_efi_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            current = esp / "loader/entries/ordax.conf"
            current.write_text(
                "title OrdaX Current\nlinux /EFI/BOOT/BOOTX64.EFI\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(activate.ActivateError, "active slot"):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def legacy_fixture(self, root: Path, *, preserved: bool = True, divergent: bool = False):
        esp, efivars, release_sha = self.fixture(root)
        entries = esp / "loader" / "entries"
        legacy_kernel = b"known-good kernel"
        legacy_initramfs = b"known-good initramfs"
        (esp / "ordax" / "vmlinuz").write_bytes(legacy_kernel)
        (esp / "ordax" / "initrd.gz").write_bytes(legacy_initramfs)
        (entries / "ordax.conf").write_text(
            "title OrdaX Current\n"
            "linux /ordax/vmlinuz\n"
            "initrd /ordax/initrd.gz\n"
            "options console=tty0 ordax.mode=normal\n",
            encoding="utf-8",
        )
        (entries / "ordax-recovery.conf").write_text(
            "title OrdaX Recovery\n"
            "linux /ordax/vmlinuz\n"
            "initrd /ordax/initrd.gz\n"
            "options console=tty0 ordax.mode=recovery\n",
            encoding="utf-8",
        )
        if preserved:
            baseline = esp / "ordax" / "base" / "a"
            baseline.mkdir(parents=True)
            (baseline / "vmlinuz").write_bytes(
                b"divergent kernel" if divergent else legacy_kernel
            )
            (baseline / "initrd.gz").write_bytes(legacy_initramfs)
        return esp, efivars, release_sha

    def test_enrolled_legacy_entry_arms_candidate_in_inactive_slot(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, efivars, release_sha = self.legacy_fixture(Path(temporary))

            result = activate.arm(esp, efivars, release_sha, "b")

            self.assertTrue(result["armed"])
            self.assertEqual(result["candidate_slot"], "b")
            self.assertTrue((efivars / activate.VARIABLE_NAME).exists())

    def test_unenrolled_legacy_entry_fails_closed_before_efi_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, efivars, release_sha = self.legacy_fixture(
                Path(temporary), preserved=False
            )

            with self.assertRaisesRegex(activate.ActivateError, "active slot"):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_legacy_entry_with_divergent_baseline_copy_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, efivars, release_sha = self.legacy_fixture(
                Path(temporary), divergent=True
            )

            with self.assertRaisesRegex(activate.ActivateError, "active slot"):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_missing_candidate_artifact_fails_before_efi_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            (esp / "ordax/base/b/vmlinuz").unlink()

            with self.assertRaises(activate.ActivateError):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_symlinked_candidate_entry_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            candidate = esp / "loader/entries/ordax-candidate+01-00.conf"
            target = root / "outside.conf"
            target.write_text(candidate.read_text(encoding="utf-8"), encoding="utf-8")
            candidate.unlink()
            candidate.symlink_to(target)

            with self.assertRaises(activate.ActivateError):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_symlinked_esp_mount_root_is_rejected_before_efi_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            redirect = root / "esp-redirect"
            redirect.symlink_to(esp, target_is_directory=True)

            with self.assertRaisesRegex(activate.ActivateError, "ESP root"):
                activate.arm(redirect, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_symlinked_esp_entry_directory_is_rejected_before_efi_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            entries = esp / "loader/entries"
            relocated = root / "redirected-entries"
            entries.rename(relocated)
            entries.symlink_to(relocated, target_is_directory=True)

            with self.assertRaisesRegex(activate.ActivateError, "ESP directory"):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_symlinked_efivarfs_mount_root_is_rejected_before_efi_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            redirect = root / "efivarfs-redirect"
            redirect.symlink_to(efivars, target_is_directory=True)

            with self.assertRaisesRegex(activate.ActivateError, "efivarfs root"):
                activate.arm(esp, redirect, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_preexisting_symlinked_efi_variable_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            outside = root / "outside"
            outside.write_bytes(b"do not touch")
            (efivars / activate.VARIABLE_NAME).symlink_to(outside)

            with self.assertRaises(activate.ActivateError):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertEqual(outside.read_bytes(), b"do not touch")

    def test_arm_reads_active_slot_from_counted_current_entry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            current = esp / "loader/entries/ordax.conf"
            counted = esp / "loader/entries/ordax+03-00.conf"
            counted.write_bytes(current.read_bytes())
            current.unlink()

            result = activate.arm(esp, efivars, release_sha, "b")

            self.assertTrue(result["armed"])
            self.assertFalse(result["default_entry_changed"])

    def test_plain_and_counted_current_entries_fail_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, efivars, release_sha = self.fixture(root)
            counted = esp / "loader/entries/ordax+03-00.conf"
            counted.write_text(
                "title OrdaX Current\nlinux /ordax/base/a/vmlinuz\n",
                encoding="utf-8",
            )

            with self.assertRaises(activate.ActivateError):
                activate.arm(esp, efivars, release_sha, "b")
            self.assertFalse((efivars / activate.VARIABLE_NAME).exists())

    def test_payload_rejects_any_other_entry_id(self):
        with self.assertRaises(activate.ActivateError):
            activate.efivar_payload("ordax.conf")


if __name__ == "__main__":
    unittest.main()

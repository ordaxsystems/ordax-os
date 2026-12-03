#!/usr/bin/env python3
"""Regress the portable-v2 OVMF/UEFI proof boundary."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / "docs/contracts/portable-v2-uefi-boot-proof.json").read_text(encoding="utf-8"))
SCRIPT = (ROOT / "bootstrap/portable-v2/uefi_boot.py").read_text(encoding="utf-8")


class PortableV2UEFIBootProofTests(unittest.TestCase):
    def test_contract_records_uefi_proof_without_claiming_secure_or_physical_boot(self):
        self.assertEqual(CONTRACT["$schema"], "prototype-ordax.portable-v2-uefi-boot-proof/1")
        self.assertEqual(CONTRACT["firmware"], "ovmf-non-secure-boot-ci-only")
        self.assertFalse(CONTRACT["secure_boot_proven"])
        self.assertTrue(CONTRACT["qemu_uefi_boot_proven"])
        self.assertFalse(CONTRACT["physical_usb_boot_proven"])
        self.assertFalse(CONTRACT["physical_write_authorized"])
        self.assertFalse(CONTRACT["public_physical_promotion_allowed"])
        self.assertEqual(
            CONTRACT["release_manifest_schema"],
            "prototype-ordax.release-manifest/4",
        )
        self.assertTrue(CONTRACT["surface_runtime_required"])
        self.assertTrue(CONTRACT["surface_runtime_content_addressed"])
        self.assertEqual(CONTRACT["last_proven_source_commit"], "7edc5c0693222d43a40dbf3538df8b9f91803042")
        self.assertEqual(CONTRACT["last_proven_workflow_run_id"], 47006293142)
        self.assertEqual(CONTRACT["proof_artifact_id"], 15674752399)
        self.assertEqual(CONTRACT["last_proven_release_manifest_schema_version"], 4)
        self.assertTrue(CONTRACT["last_proven_local_ai_runtime_required"])
        self.assertTrue(CONTRACT["last_proven_checks_all_passed"])
        self.assertEqual(
            CONTRACT["last_proven_local_ai_runtime_sha256"],
            "6fc19f2a61b67c104019681f15926c59e8b2a8d31b62ce065a9f286484f318e5",
        )
        self.assertTrue(CONTRACT["last_proven_workflow_run_url"].endswith("/47006293142"))
        self.assertEqual(CONTRACT["proof_artifact_sha256"], "c949e03aeea3082e1fc0da884fa83520b4b3404af9fa9c98065fd70da9c4ce65")
        self.assertEqual(
            CONTRACT["last_proven_surface_runtime_sha256"],
            "021101527124ab5569c7ad3d9c138aa0a191a91d8b98cf5fa56d67c887484603",
        )
        self.assertFalse(CONTRACT["last_proven_network_required_for_first_boot"])
        self.assertFalse(CONTRACT["last_proven_physical_target_device_touched"])
        self.assertFalse(CONTRACT["last_proven_guest_disk_retained"])
        self.assertFalse(CONTRACT["last_proven_ovmf_vars_retained"])
        self.assertFalse(CONTRACT["last_proven_secure_boot"])
        self.assertFalse(CONTRACT["last_proven_physical_usb_boot"])
        self.assertFalse(CONTRACT["last_proven_public_physical_promotion_allowed"])
        self.assertEqual(
            CONTRACT["required_serial_markers"][-3:],
            [
                "ORDAX_LOCAL_AI_RUNTIME_HANDOFF=VERIFIED",
                "ORDAX_LOCAL_AI_RUNTIME_SHA256=<exact-local-ai-runtime-sha256>",
                "ORDAX_LOCAL_AI_BACKEND=STARTED",
            ],
        )

    def test_loader_entries_are_portable_only(self):
        normal = (ROOT / CONTRACT["loader"]["normal_entry"]).read_text(encoding="utf-8")
        recovery = (ROOT / CONTRACT["loader"]["recovery_entry"]).read_text(encoding="utf-8")
        loader = (ROOT / CONTRACT["loader"]["config"]).read_text(encoding="utf-8")
        self.assertIn("default ordax-portable.conf", loader)
        self.assertIn("editor no", loader)
        for text in (normal, recovery):
            self.assertIn("linux /ordax/vmlinuz", text)
            self.assertIn("initrd /ordax/initrd.gz", text)
            self.assertIn("rdinit=/sbin/ordax-portable-init", text)
            self.assertIn("console=ttyS0", text)
        self.assertNotIn("ordax.mode=recovery", normal)
        self.assertIn("ordax.mode=recovery", recovery)
        self.assertNotIn("native-disk", normal)

    def test_uefi_proof_reproves_current_aligned_bundle_and_preserves_history(self):
        historical = CONTRACT["historical_system_bundle_alignment"]
        self.assertEqual(historical["status"], "historical-qemu-bundle-pre-intelligence-provenance-alignment")
        self.assertEqual(historical["evidence_contract"], "docs/contracts/portable-v2-qemu-boot-proof.json")
        self.assertFalse(historical["matching_bundle_proven"])
        self.assertEqual(historical["missing_entry_bytes"], 548)
        self.assertFalse(historical["canonical_alignment_reproven_after_remediation"])

        current = CONTRACT["system_bundle_alignment"]
        self.assertEqual(current["status"], "same-commit-byte-identical-qemu-and-canonical-portable-release-image")
        self.assertEqual(current["qemu_profile"], "independent/stable-mvp")
        self.assertEqual(current["source_commit"], "7edc5c0693222d43a40dbf3538df8b9f91803042")
        self.assertTrue(current["matching_bundle_proven"])
        self.assertTrue(current["canonical_alignment_reproven_after_remediation"])
        self.assertEqual(current["qemu_proof"]["workflow_run_id"], 47006293142)
        self.assertEqual(current["qemu_proof"]["artifact_id"], 15674752399)
        self.assertEqual(current["qemu_proof"]["system_erofs_sha256"], "50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727")
        self.assertEqual(CONTRACT["last_proven_system_erofs_sha256"], current["qemu_proof"]["system_erofs_sha256"])
        self.assertEqual(CONTRACT["last_proven_base_profile"], "independent/stable-mvp")
        self.assertTrue(CONTRACT["qemu_uefi_boot_proven"])
        self.assertFalse(CONTRACT["secure_boot_proven"])
        self.assertFalse(CONTRACT["physical_usb_boot_proven"])
        self.assertFalse(CONTRACT["physical_write_authorized"])

    def test_harness_reuses_direct_final_disk_and_never_touches_physical_media(self):
        for marker in (
            "direct.stage_disk(args, inputs, work)",
            "EFI/BOOT/BOOTX64.EFI",
            "ordax/vmlinuz",
            "ordax/initrd.gz",
            "find_ovmf()",
            '"-net", "none"',
            "ORDAX_PORTABLE_V2_HANDOFF=VERIFIED",
            "ORDAX_STABLE_INIT_HANDOFF=VERIFIED",
            "ORDAX_PORTABLE_RELEASE_MANIFEST_SCHEMA=",
            "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED",
            "ORDAX_SURFACE_RUNTIME_SHA256=",
            "ORDAX_LOCAL_AI_RUNTIME_HANDOFF=VERIFIED",
            "ORDAX_LOCAL_AI_RUNTIME_SHA256=",
            "ORDAX_LOCAL_AI_BACKEND=STARTED",
            '"surface_runtime_sha_exact": True',
            '"local_ai_runtime_sha_exact":',
            '"qemu_uefi_boot_proven": True',
            '"secure_boot_proven": False',
            '"physical_usb_boot_proven": False',
        ):
            self.assertIn(marker, SCRIPT)
        self.assertNotIn("/dev/sd", SCRIPT)
        self.assertNotIn("PhysicalDrive", SCRIPT)


if __name__ == "__main__":
    unittest.main()

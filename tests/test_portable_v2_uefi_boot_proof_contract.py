#!/usr/bin/env python3
"""Regress the portable-v2 OVMF/UEFI proof boundary."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads((ROOT / "docs/contracts/portable-v2-uefi-boot-proof.json").read_text(encoding="utf-8"))
SCRIPT = (ROOT / "bootstrap/portable-v2/uefi_boot.py").read_text(encoding="utf-8")
WORKFLOW = (ROOT / ".github/workflows/portable-v2-qemu-boot-proof.yml").read_text(encoding="utf-8")


class PortableV2UEFIBootProofTests(unittest.TestCase):
    def test_contract_records_uefi_proof_without_claiming_secure_or_physical_boot(self):
        self.assertEqual(CONTRACT["$schema"], "prototype-ordax.portable-v2-uefi-boot-proof/1")
        export = CONTRACT["internal_dev_image_export"]
        self.assertTrue(export["supported"])
        self.assertEqual(export["owner"], "bootstrap/portable-v2/uefi_boot.py")
        self.assertEqual(export["format"], "raw-disk-image")
        self.assertTrue(export["export_only_on_manual_workflow_dispatch"])
        self.assertTrue(export["export_pristine_disk_before_qemu_boot"])
        self.assertTrue(export["require_exact_size_and_sha256"])
        self.assertTrue(export["require_qemu_uefi_boot_pass"])
        self.assertEqual(export["trust_anchor_type"], "ci-generated-ephemeral")
        self.assertEqual(export["distribution_scope"], "internal-development-candidate")
        self.assertFalse(export["public_release"])
        self.assertFalse(export["updates_authorized"])
        self.assertFalse(export["secure_boot_proven"])
        self.assertFalse(export["physical_usb_boot_proven"])
        self.assertFalse(export["physical_write_authorized"])
        self.assertEqual(export["artifact_retention_days"], 7)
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
        self.assertEqual(CONTRACT["last_proven_source_commit"], "c67ed87c5424f9990e8bbc170a7a8d9978355189")
        self.assertEqual(CONTRACT["last_proven_workflow_run_id"], 46552928714)
        self.assertEqual(CONTRACT["proof_artifact_id"], 15444158215)
        self.assertEqual(CONTRACT["last_proven_release_manifest_schema_version"], 4)
        self.assertTrue(CONTRACT["last_proven_local_ai_runtime_required"])
        self.assertTrue(CONTRACT["last_proven_checks_all_passed"])
        self.assertEqual(
            CONTRACT["last_proven_local_ai_runtime_sha256"],
            "6fc19f2a61b67c104019681f15926c59e8b2a8d31b62ce065a9f286484f318e5",
        )
        self.assertTrue(CONTRACT["last_proven_workflow_run_url"].endswith("/46552928714"))
        self.assertEqual(CONTRACT["proof_artifact_sha256"], "d57e517476549f5240e51d799f8f1df5d2c3bbc0b163607607122e15454f2d6a")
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

    def test_internal_usb_image_export_is_manual_only_and_not_a_release(self):
        for marker in (
            "def export_disk_candidate(",
            "--export-disk",
            "ci-generated-ephemeral",
            "internal-development-candidate",
            "physical_write_authorized",
            "updates_authorized",
            "qemu_uefi_boot_proven",
        ):
            self.assertIn(marker, SCRIPT)
        self.assertIn("if: github.event_name == 'workflow_dispatch'", WORKFLOW)
        self.assertIn("ordax-usb-dev-candidate.img", WORKFLOW)
        self.assertIn("retention-days: 7", WORKFLOW)
        self.assertIn("independent_base_profile:", WORKFLOW)
        self.assertIn("default: minimal", WORKFLOW)
        self.assertNotIn("PhysicalDrive", SCRIPT)
        self.assertNotIn("/dev/sd", SCRIPT)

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
        self.assertIn("console=ttyS0,115200n8 console=tty0", normal)
        self.assertIn("console=ttyS0,115200n8 console=tty0", recovery)
        self.assertIn("portable normal boot must keep tty0 last", SCRIPT)
        self.assertIn("portable recovery boot must keep tty0 last", SCRIPT)

    def test_harness_reuses_direct_final_disk_and_never_touches_physical_media(self):
        for marker in (
            "direct.stage_disk(args, inputs, work)",
            "efiFallbackName",  # arch profile, not a hardcoded BOOTX64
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

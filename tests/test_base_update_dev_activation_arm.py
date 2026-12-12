#!/usr/bin/env python3
"""Regress exact-state development one-shot activation arming."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "system/services/base-update/dev_activation_arm.py"
AGENT = ROOT / "system/services/base-update/agent.sh"
CONTRACT = json.loads(
    (ROOT / "docs/contracts/base-update.json").read_text(encoding="utf-8")
)
SOURCE = "a" * 40


class DevelopmentActivationArmBoundaryTests(unittest.TestCase):
    def test_helper_requires_explicit_efivar_path_and_never_reboots(self):
        text = HELPER.read_text(encoding="utf-8")
        self.assertIn('parser.add_argument("--efivarfs-root", type=Path, required=True)', text)
        self.assertIn('parser.add_argument("--efi-root", type=Path, required=True)', text)
        self.assertIn("_efivarfs.preflight(", text)
        self.assertIn("_activate.arm(", text)
        self.assertLess(
            text.index("_efivarfs.preflight("),
            text.index("_activate.arm("),
        )
        self.assertIn("_readonly.readonly_preflight(", text)
        self.assertIn('"ro,nosuid,nodev,noexec"', text)
        self.assertIn('"reboot_requested": False', text)
        self.assertIn('"runtime_owner_wiring_enabled": False', text)
        self.assertIn('"automatic_reboot_enabled": False', text)
        self.assertNotIn("reboot -f", text)
        self.assertNotIn("busybox reboot", text)
        self.assertNotIn("power-request", text)

    def test_mismatched_readiness_sha_fails_before_activation(self):
        spec = importlib.util.spec_from_file_location(
            "ordax_dev_activation_arm_boundary_test",
            HELPER,
        )
        module = importlib.util.module_from_spec(spec)
        assert spec.loader is not None
        spec.loader.exec_module(module)
        read_exact_sha = module._read_exact_sha
        error = module.DevelopmentActivationArmError

        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "readiness-sha"
            path.write_text("b" * 40 + "\n", encoding="ascii")
            with self.assertRaisesRegex(error, "does not match candidate"):
                read_exact_sha(path, "activation readiness SHA state", SOURCE)

    def test_contract_keeps_runtime_owner_wiring_disabled(self):
        arm = CONTRACT["activation"]["development_runtime_arm"]
        self.assertEqual(
            arm["helper"],
            "system/services/base-update/dev_activation_arm.py",
        )
        self.assertEqual(
            arm["schema"],
            "prototype-ordax.dev-base-activation-arm/1",
        )
        for key in (
            "exact_staged_sha_required",
            "exact_readiness_sha_required",
            "readiness_state_required",
            "candidate_manifest_revalidated",
            "versioned_rootfs_revalidated",
            "live_esp_readonly_revalidation_required",
            "live_candidate_hash_revalidation_required",
            "esp_read_only_during_arm",
            "explicit_efivarfs_root_required",
            "only_loader_entry_oneshot_written",
            "disposable_efivarfs_only",
            "efivarfs_preflight_required",
            "fresh_efivarfs_preflight_immediately_before_write",
            "writable_efivarfs_required",
            "efivarfs_preflight_must_remain_non_authoritative",
            "efivarfs_preflight_variable_written_must_be_false",
            "explicit_efi_root_required",
        ):
            self.assertTrue(arm[key], key)
        self.assertFalse(arm["default_entry_changed"])
        self.assertFalse(arm["reboot_requested"])
        self.assertFalse(arm["automatic_reboot_enabled"])
        self.assertFalse(arm["runtime_owner_wiring_enabled"])
        self.assertTrue(arm["boot_counting_gate_merged"])
        self.assertTrue(arm["physical_efivarfs_evidence_required"])
        self.assertFalse(arm["real_efivarfs_proven"])
        self.assertFalse(arm["physical_notebook_proven"])
        self.assertEqual(
            arm["efivarfs_preflight_helper"],
            "system/services/base-update/efivarfs_preflight.py",
        )
        self.assertEqual(
            arm["efivarfs_preflight_schema"],
            "prototype-ordax.efivarfs-preflight/1",
        )
        self.assertEqual(
            arm["blocker"],
            "physical-efivarfs-evidence-required-before-runtime-owner-arm-wiring",
        )

    def test_persistent_owner_does_not_invoke_arm_helper(self):
        agent = AGENT.read_text(encoding="utf-8")
        self.assertNotIn("dev_activation_arm.py", agent)
        self.assertNotIn("prepare_dev_base_activation_arm", agent)


def _load_arm_module():
    spec = importlib.util.spec_from_file_location(
        "ordax_dev_activation_arm_error_contract_test",
        HELPER,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


_ARM_LAYOUT = {
    "layout": "ab",
    "stage_active_slot": "legacy",
    "active_slot": "legacy",
    "recovery_slot": "legacy",
    "candidate_entry_present": True,
    "candidate_slot": "a",
    "candidate_release_sha": SOURCE,
}
_ARM_RECORD = {
    "root": "/",
    "filesystem": "vfat",
    "source": "/dev/fake0",
    "options": {"ro", "nosuid", "nodev", "noexec"},
}


class DevelopmentActivationArmErrorContractTests(unittest.TestCase):
    """Neighbour helpers must never leak their error types past the arm.

    The CLI only translates DevelopmentActivationArmError; a raw
    EspReadonlyPreflightError/EspLayoutError from the mount, mount-record
    or layout helpers used to escape as a traceback.
    """

    def _module(self):
        module = _load_arm_module()
        module._read_exact_sha = lambda *args, **kwargs: None
        module._read_readiness = lambda *args, **kwargs: {"candidate_slot": "a"}
        module._channel.verify_materialized = lambda *args, **kwargs: {
            "kernel": {"sha256": "k"},
            "initramfs": {"sha256": "i"},
        }
        module._channel.verify_versioned_rootfs = lambda *args, **kwargs: None
        module._readonly.readonly_preflight = lambda **kwargs: {
            "layout": dict(_ARM_LAYOUT),
            "esp_device": "/dev/fake0",
        }
        module._sha256 = (
            lambda path: "k" if "vmlinuz" in str(path) else "i"
        )
        module._efivarfs.preflight = lambda **kwargs: {
            "status": "valid",
            "writable_mount": True,
            "write_authorized": False,
            "variable_written": False,
        }
        module._activate.arm = lambda *args, **kwargs: {
            "armed": True,
            "default_entry_changed": False,
            "reboot_requested": False,
            "entry_id": "entry",
            "selector": "selector",
        }
        return module

    def _call(self, module):
        return module.arm_ready_candidate(
            root_source=Path("/root-source"),
            mount_root=Path("/mount"),
            efivarfs_root=Path("/efivarfs"),
            efi_root=Path("/efi"),
            efivarfs_mountinfo=Path("/mountinfo-efi"),
            candidate_root=Path("/candidates"),
            version_root=Path("/versions"),
            source_commit=SOURCE,
            staged_sha_file=Path("/staged-sha"),
            readiness_sha_file=Path("/readiness-sha"),
            readiness_file=Path("/readiness"),
        )

    def _happy_mounts(self, module):
        records = iter([dict(_ARM_RECORD), None])
        module._readonly._mount_record = (
            lambda mountinfo, mountpoint: next(records)
        )
        module._layout.inspect_layout = lambda root: dict(_ARM_LAYOUT)

    def test_mount_failure_is_named(self):
        module = self._module()

        def fail(argv, label):
            raise module._readonly.EspReadonlyPreflightError(
                "development activation ESP mount command failed"
            )

        module._readonly._run_mount_command = fail
        with self.assertRaisesRegex(
            module.DevelopmentActivationArmError, "mount command failed"
        ):
            self._call(module)

    def test_mount_record_failure_is_named(self):
        module = self._module()
        module._readonly._run_mount_command = lambda argv, label: None

        def fail(mountinfo, mountpoint):
            raise module._readonly.EspReadonlyPreflightError(
                "mountinfo record is malformed"
            )

        module._readonly._mount_record = fail
        with self.assertRaisesRegex(
            module.DevelopmentActivationArmError, "mountinfo record is malformed"
        ):
            self._call(module)

    def test_layout_failure_is_named(self):
        module = self._module()
        module._readonly._run_mount_command = lambda argv, label: None
        module._readonly._mount_record = (
            lambda mountinfo, mountpoint: dict(_ARM_RECORD)
        )

        def fail(root):
            raise module._layout.EspLayoutError("ESP root is unavailable")

        module._layout.inspect_layout = fail
        with self.assertRaisesRegex(
            module.DevelopmentActivationArmError, "ESP root is unavailable"
        ):
            self._call(module)

    def test_umount_failure_after_arm_is_named(self):
        module = self._module()

        def run(argv, label):
            if label == "ESP unmount":
                raise module._readonly.EspReadonlyPreflightError(
                    "ESP unmount command failed"
                )

        module._readonly._run_mount_command = run
        self._happy_mounts(module)
        with self.assertRaisesRegex(
            module.DevelopmentActivationArmError, "ESP unmount command failed"
        ):
            self._call(module)

    def test_successful_arm_still_reports_armed(self):
        module = self._module()
        module._readonly._run_mount_command = lambda argv, label: None
        self._happy_mounts(module)
        result = self._call(module)
        self.assertEqual(result["status"], "armed")
        self.assertTrue(result["efi_variable_written"])
        self.assertFalse(result["reboot_requested"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Boundary regressions for physical development Base staging."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "system/services/base-update/dev_physical_stage.py"
CONTRACT = json.loads(
    (ROOT / "docs/contracts/base-update.json").read_text(encoding="utf-8")
)

SOURCE_COMMIT = "a" * 40
BASE_LAYOUT = {
    "candidate_entry_present": False,
    "candidate_release_sha": None,
    "candidate_slot": None,
    "stage_active_slot": "a",
    "active_slot": "a",
    "recovery_slot": "b",
    "layout": "ab",
}
IDEM_LAYOUT = {
    **BASE_LAYOUT,
    "candidate_entry_present": True,
    "candidate_release_sha": SOURCE_COMMIT,
    "candidate_slot": "b",
}


def _load_helper():
    spec = importlib.util.spec_from_file_location(
        "ordax_test_dev_physical_stage", HELPER
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PhysicalStageErrorContractTests(unittest.TestCase):
    """physical_stage() must only ever raise PhysicalDevStageError.

    The CLI catches exactly that type; mount/layout/mountinfo failures from
    the esp_readonly/esp_layout helpers used to leak their own error types
    and crash the CLI with a traceback instead of a named stage failure.
    """

    def setUp(self):
        self.ps = _load_helper()
        self.manifest = {
            "kernel": {"sha256": "k" * 64},
            "initramfs": {"sha256": "i" * 64},
        }
        channel = self.ps._dev_stage._channel
        self._patches = [
            mock.patch.object(
                channel, "verify_materialized", return_value=self.manifest
            ),
            mock.patch.object(
                channel, "verify_versioned_rootfs", return_value=None
            ),
            mock.patch.object(
                self.ps._discovery,
                "discover_esp",
                return_value={"esp_device": "/dev/sdz2"},
            ),
        ]
        for patcher in self._patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def _stage(self, **overrides):
        kwargs = {
            "repo_root": ROOT,
            "root_source": Path("/dev/sdz3"),
            "candidate_root": Path("/tmp/candidate"),
            "version_root": Path("/tmp/version"),
            "source_commit": SOURCE_COMMIT,
            "mount_root": Path("/tmp/esp-mount"),
        }
        kwargs.update(overrides)
        return self.ps.physical_stage(**kwargs)

    def _preflight(self, layout):
        return mock.patch.object(
            self.ps._readonly,
            "readonly_preflight",
            return_value={"layout": layout, "esp_device": "/dev/sdz2"},
        )

    def test_idempotence_mount_failure_is_named_stage_error(self):
        def fail(argv, label):
            raise self.ps._readonly.EspReadonlyPreflightError(
                f"{label} command failed"
            )

        with self._preflight(IDEM_LAYOUT), mock.patch.object(
            self.ps._readonly, "_run_mount_command", side_effect=fail
        ):
            with self.assertRaises(self.ps.PhysicalDevStageError):
                self._stage()

    def test_idempotence_layout_failure_is_named_stage_error(self):
        def bad_layout(mount_root):
            raise self.ps._layout.EspLayoutError("ESP layout is unreadable")

        with self._preflight(IDEM_LAYOUT), mock.patch.object(
            self.ps._readonly, "_run_mount_command", return_value=None
        ), mock.patch.object(
            self.ps._layout, "inspect_layout", side_effect=bad_layout
        ):
            with self.assertRaises(self.ps.PhysicalDevStageError):
                self._stage()

    def test_final_unmount_failure_is_named_stage_error(self):
        state = {"mounted": False}

        def mount_command(argv, label):
            if label == "ESP unmount":
                raise self.ps._readonly.EspReadonlyPreflightError(
                    "ESP unmount command failed"
                )
            state["mounted"] = True

        def record(mountinfo, mount_root):
            if not state["mounted"]:
                return None
            return {
                "root": "/",
                "filesystem": "vfat",
                "source": "/dev/sdz2",
                "options": {"rw", "nosuid", "nodev", "noexec"},
            }

        layouts = iter([BASE_LAYOUT, IDEM_LAYOUT])
        with self._preflight(BASE_LAYOUT), mock.patch.object(
            self.ps._readonly, "_run_mount_command", side_effect=mount_command
        ), mock.patch.object(
            self.ps._readonly, "_mount_record", side_effect=record
        ), mock.patch.object(
            self.ps._layout,
            "inspect_layout",
            side_effect=lambda mount_root: next(layouts),
        ), mock.patch.object(
            self.ps._dev_stage,
            "stage_ready_candidate",
            return_value={"activation_ready": True},
        ):
            with self.assertRaises(self.ps.PhysicalDevStageError) as caught:
                self._stage()
        self.assertIn("unmount", str(caught.exception))

    def test_idempotent_success_still_returns_already_staged(self):
        with tempfile.TemporaryDirectory() as temporary:
            mount_root = Path(temporary)
            kernel = mount_root / "ordax/base/b/vmlinuz"
            initramfs = mount_root / "ordax/base/b/initrd.gz"
            kernel.parent.mkdir(parents=True)
            kernel.write_bytes(b"kernel-bytes")
            initramfs.write_bytes(b"initramfs-bytes")
            self.manifest = {
                "kernel": {
                    "sha256": hashlib.sha256(b"kernel-bytes").hexdigest()
                },
                "initramfs": {
                    "sha256": hashlib.sha256(b"initramfs-bytes").hexdigest()
                },
            }
            channel = self.ps._dev_stage._channel
            with self._preflight(IDEM_LAYOUT), mock.patch.object(
                channel, "verify_materialized", return_value=self.manifest
            ), mock.patch.object(
                self.ps._readonly, "_run_mount_command", return_value=None
            ), mock.patch.object(
                self.ps._readonly, "_mount_record", return_value=None
            ), mock.patch.object(
                self.ps._layout, "inspect_layout", return_value=IDEM_LAYOUT
            ):
                result = self._stage(mount_root=mount_root)
        self.assertEqual(result["status"], "already-staged")
        self.assertTrue(result["idempotent"])
        self.assertTrue(result["mount_released"])


class PhysicalDevelopmentStageBoundaryTests(unittest.TestCase):
    def test_helper_is_stage_only_and_reuses_shared_stager(self):
        text = HELPER.read_text(encoding="utf-8")
        self.assertIn('HERE / "dev_stage.py"', text)
        self.assertIn("_dev_stage.stage_ready_candidate(", text)
        self.assertIn("_readonly.readonly_preflight(", text)
        self.assertIn("_discovery.discover_esp(", text)
        self.assertIn("_layout.inspect_layout(", text)
        self.assertIn('"rw,nosuid,nodev,noexec,umask=0022"', text)
        self.assertNotIn("activate.py", text)
        self.assertNotIn("promote.py", text)
        self.assertNotIn("LoaderEntryOneShot", text)
        self.assertNotIn("/sys/firmware/efi/efivars", text)
        self.assertNotIn("reboot -f", text)
        self.assertNotIn("busybox reboot", text)
        self.assertNotIn("power-request", text)

    def test_contract_keeps_runtime_wiring_disabled(self):
        stage = CONTRACT["runtime_owner"]["development_physical_stage"]
        self.assertEqual(
            stage["helper"],
            "system/services/base-update/dev_physical_stage.py",
        )
        self.assertEqual(
            stage["schema"],
            "prototype-ordax.dev-base-physical-stage/1",
        )
        self.assertTrue(stage["fresh_readonly_preflight_required_before_rw"])
        self.assertTrue(stage["same_parent_disk_revalidated_before_rw"])
        self.assertEqual(stage["rw_mount_filesystem"], "vfat")
        self.assertEqual(
            stage["rw_mount_options"],
            ["rw", "nosuid", "nodev", "noexec"],
        )
        self.assertTrue(stage["active_slot_derived_from_esp_layout"])
        self.assertTrue(stage["shared_ab_stager_only"])
        self.assertTrue(stage["inactive_slot_only"])
        self.assertTrue(stage["known_good_entries_unchanged"])
        self.assertTrue(stage["known_good_artifacts_unchanged"])
        self.assertTrue(stage["same_candidate_retry_idempotent"])
        self.assertTrue(stage["different_existing_candidate_blocks"])
        self.assertTrue(stage["mount_released_before_return"])
        self.assertFalse(stage["loader_entry_oneshot_written"])
        self.assertFalse(stage["efi_variables_written"])
        self.assertFalse(stage["reboot_requested"])
        self.assertFalse(stage["activation_performed"])
        self.assertTrue(stage["owner_runtime_wiring_enabled"])
        self.assertTrue(stage["automatic_stage_enabled"])
        self.assertEqual(
            stage["stage_sha_state_file"],
            "/state/ordax/base-update/dev-base-staged-sha",
        )
        self.assertEqual(
            stage["stage_result_state_file"],
            "/state/ordax/base-update/dev-base-stage-result.json",
        )
        self.assertEqual(
            stage["stage_log_file"],
            "/state/ordax/base-update/dev-physical-stage.log",
        )
        self.assertTrue(stage["runtime_requires_ready_sha"])
        self.assertTrue(stage["runtime_requires_matching_readonly_preflight_sha"])
        self.assertTrue(stage["cached_preflight_is_scheduling_gate_only"])
        self.assertTrue(stage["helper_performs_fresh_preflight_before_write"])
        self.assertTrue(stage["runtime_validates_result_source_sha"])
        self.assertTrue(stage["runtime_validates_activation_false"])
        self.assertTrue(stage["runtime_validates_efi_write_false"])
        self.assertTrue(stage["runtime_validates_reboot_false"])
        self.assertFalse(stage["stage_failure_blocks_surface"])
        self.assertFalse(stage["stage_failure_changes_current_boot"])
        self.assertTrue(stage["activation_owned_separately"])
        self.assertFalse(stage["physical_notebook_proven"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Focused regressions for development postboot Base confirmation.

The coordinator closes the post-promotion boot-counting window: on a
later, normal boot of the promoted slot it proves the same boot-local
agreement promotion required and delegates the atomic rename to
bootstrap/base-update/confirm.py. A trial boot is never confirmed.
"""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "system/services/base-update/dev_postboot_confirm.py"


def load_module():
    spec = spec_from_file_location("ordax_dev_postboot_confirm_test", MODULE)
    module = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


confirmation = load_module()

RELEASE_SHA = "a" * 40
SOURCE_SHA = "b" * 40
BOOT_ID = "0123456789abcdef0123456789abcdef"
PROMOTION_BOOT_ID = "fedcba9876543210fedcba9876543210"
OTHER_BOOT_ID = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
CONFIRMED_LAYOUT = {
    "layout": "ab",
    "active_slot": "b",
    "recovery_slot": "a",
    "candidate_entry_present": False,
}
MOUNT_RECORD = {
    "root": "/",
    "filesystem": "vfat",
    "source": "/dev/sda1",
    "options": {"rw", "nosuid", "nodev", "noexec"},
}


class ConfirmationBootIdentityTests(unittest.TestCase):
    def test_trial_boot_is_not_a_confirmation_boot(self):
        with self.assertRaises(confirmation.NotConfirmationBoot):
            confirmation._confirmation_boot_identity(
                f"quiet ordax.base_candidate={RELEASE_SHA} ordax.base_slot=b"
            )

    def test_boot_without_slot_identity_is_not_a_confirmation_boot(self):
        with self.assertRaises(confirmation.NotConfirmationBoot):
            confirmation._confirmation_boot_identity(
                "quiet splash ordax.mode=normal"
            )

    def test_counted_boot_slot_is_the_confirmation_identity(self):
        self.assertEqual(
            confirmation._confirmation_boot_identity(
                "console=tty0 ordax.mode=normal ordax.base_slot=b"
            ),
            "b",
        )

    def test_duplicate_slot_identity_fails_closed(self):
        with self.assertRaisesRegex(
            confirmation.PostbootConfirmationError,
            "slot identity is missing or invalid",
        ):
            confirmation._confirmation_boot_identity(
                "ordax.base_slot=a ordax.base_slot=b"
            )


class ConfirmRunningPromotionTests(unittest.TestCase):
    """End-to-end coordinator runs against a real fixture ESP.

    Only the physical borders are doubled (ESP discovery, mount/umount
    commands, mountinfo and the read-only postflight): the evidence
    evaluation and the ESP rename run through the real confirm.py and
    promote.py owners, so a healthy counted boot really confirms and a
    trial boot really does not.
    """

    def fixture(self, root: Path, *, counted_name="ordax+03-00.conf"):
        esp = root / "esp"
        state = root / "state"
        entries = esp / "loader" / "entries"
        entries.mkdir(parents=True)
        state.mkdir(parents=True)
        promote = confirmation._promote
        temporary, target = promote.prepare_active_record(
            state, RELEASE_SHA, "b", "a", PROMOTION_BOOT_ID
        )
        self.assertTrue(promote.finalize_active_record(temporary, target))

        counted = entries / counted_name
        counted.write_bytes(
            promote.entry_payload("OrdaX", "b", "normal")
        )
        (entries / "ordax-recovery.conf").write_bytes(
            promote.entry_payload("OrdaX - Recuperacao", "a", "recovery")
        )
        plain = entries / "ordax.conf"

        files = {
            "cmdline": root / "cmdline",
            "boot_id": root / "boot-id",
            "base_heartbeat": root / "base-heartbeat.json",
            "surface_heartbeat": root / "surface-heartbeat.json",
        }
        files["cmdline"].write_text(
            "console=tty0 ordax.mode=normal ordax.base_slot=b",
            encoding="utf-8",
        )
        files["boot_id"].write_text(BOOT_ID + "\n", encoding="utf-8")
        files["base_heartbeat"].write_text(
            json.dumps(
                {
                    "$schema": "prototype-ordax.base-heartbeat/1",
                    "candidateSha": RELEASE_SHA,
                    "sourceSha": SOURCE_SHA,
                    "slot": "b",
                    "bootId": BOOT_ID,
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        files["surface_heartbeat"].write_text(
            json.dumps(
                {
                    "sourceSha": SOURCE_SHA,
                    "bootId": BOOT_ID,
                    "observedEpoch": 1,
                },
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
        return esp, state, files, plain, counted

    def attempt(self, root: Path, *, extra_patches=(), setup=None, **file_overrides):
        esp, state, files, plain, counted = self.fixture(root)
        if setup is not None:
            setup(esp, state, files, plain, counted)
        for key, value in file_overrides.items():
            files[key].write_text(value, encoding="utf-8")
        patches = [
            patch.object(
                confirmation._discovery,
                "discover_esp",
                return_value={"esp_device": "/dev/sda1"},
            ),
            patch.object(
                confirmation._readonly, "_run_mount_command", return_value=None
            ),
            patch.object(
                confirmation._readonly,
                "_mount_record",
                side_effect=[dict(MOUNT_RECORD), None],
            ),
            patch.object(
                confirmation._readonly,
                "readonly_preflight",
                return_value={
                    "layout": dict(CONFIRMED_LAYOUT),
                    "esp_device": "/dev/sda1",
                },
            ),
            *extra_patches,
        ]
        for item in patches:
            item.__enter__()
        try:
            result = confirmation.confirm_running_promotion(
                root_source=root,
                esp_mount_root=esp,
                state_root=state,
                cmdline_file=files["cmdline"],
                boot_id_file=files["boot_id"],
                base_heartbeat_file=files["base_heartbeat"],
                surface_heartbeat_file=files["surface_heartbeat"],
            )
        finally:
            for item in reversed(patches):
                item.__exit__(None, None, None)
        return result, plain, counted

    def test_healthy_counted_boot_confirms_and_clears_counter(self):
        with tempfile.TemporaryDirectory() as temporary:
            result, plain, counted = self.attempt(Path(temporary))

            self.assertEqual(result["status"], "confirmed")
            self.assertTrue(result["health_verified"])
            self.assertTrue(result["postflight_verified"])
            self.assertTrue(result["current_entry_confirmed"])
            self.assertEqual(result["counted_entry_removed"], counted.name)
            self.assertFalse(result["reboot_requested"])
            self.assertFalse(result["efi_variable_written"])
            self.assertFalse(counted.exists())
            self.assertEqual(
                plain.read_bytes(),
                confirmation._promote.entry_payload("OrdaX", "b", "normal"),
            )

    def test_trial_boot_never_reaches_the_esp(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, state, files, plain, counted = self.fixture(Path(temporary))
            files["cmdline"].write_text(
                "console=tty0 ordax.mode=normal ordax.base_slot=b"
                f" ordax.base_candidate={RELEASE_SHA}",
                encoding="utf-8",
            )
            before = counted.read_bytes()
            with patch.object(
                confirmation._readonly, "_run_mount_command"
            ) as mount:
                with self.assertRaises(confirmation.NotConfirmationBoot):
                    confirmation.confirm_running_promotion(
                        root_source=Path(temporary),
                        esp_mount_root=esp,
                        state_root=state,
                        cmdline_file=files["cmdline"],
                        boot_id_file=files["boot_id"],
                        base_heartbeat_file=files["base_heartbeat"],
                        surface_heartbeat_file=files["surface_heartbeat"],
                    )
            mount.assert_not_called()
            self.assertEqual(counted.read_bytes(), before)
            self.assertFalse(plain.exists())

    def test_other_boot_heartbeat_fails_closed_before_mount(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, files, plain, counted = self.fixture(root)
            heartbeat = json.loads(files["base_heartbeat"].read_text())
            heartbeat["bootId"] = OTHER_BOOT_ID
            files["base_heartbeat"].write_text(json.dumps(heartbeat))
            before = counted.read_bytes()
            with patch.object(
                confirmation._readonly,
                "readonly_preflight",
                return_value={
                    "layout": dict(CONFIRMED_LAYOUT),
                    "esp_device": "/dev/sda1",
                },
            ), patch.object(
                confirmation._readonly, "_run_mount_command"
            ) as mount:
                with self.assertRaisesRegex(
                    confirmation.PostbootConfirmationError,
                    "promotion confirmation mismatch",
                ):
                    confirmation.confirm_running_promotion(
                        root_source=root,
                        esp_mount_root=esp,
                        state_root=state,
                        cmdline_file=files["cmdline"],
                        boot_id_file=files["boot_id"],
                        base_heartbeat_file=files["base_heartbeat"],
                        surface_heartbeat_file=files["surface_heartbeat"],
                    )
            mount.assert_not_called()
            self.assertEqual(counted.read_bytes(), before)
            self.assertFalse(plain.exists())

    def test_plain_current_entry_is_a_confirmed_noop(self):
        def make_plain(_esp, _state, _files, plain, counted):
            payload = counted.read_bytes()
            counted.unlink()
            plain.write_bytes(payload)

        with tempfile.TemporaryDirectory() as temporary:
            result, plain, counted = self.attempt(
                Path(temporary), setup=make_plain
            )

            self.assertEqual(result["status"], "not-required")
            self.assertFalse(result["current_entry_confirmed"])
            self.assertIsNone(result["counted_entry_removed"])
            self.assertTrue(result["postflight_verified"])
            self.assertFalse(counted.exists())
            self.assertEqual(
                plain.read_bytes(),
                confirmation._promote.entry_payload("OrdaX", "b", "normal"),
            )

    def test_preflight_layout_divergence_fails_closed_before_mount(self):
        divergent = dict(CONFIRMED_LAYOUT, active_slot="a")
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(
                confirmation.PostbootConfirmationError,
                "preflight ESP active slot differs",
            ):
                self.attempt(
                    Path(temporary),
                    extra_patches=[
                        patch.object(
                            confirmation._readonly,
                            "readonly_preflight",
                            return_value={
                                "layout": divergent,
                                "esp_device": "/dev/sda1",
                            },
                        ),
                    ],
                )

    def test_mount_failure_is_named(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(
                confirmation.PostbootConfirmationError, "mount command failed"
            ):
                self.attempt(
                    Path(temporary),
                    extra_patches=[
                        patch.object(
                            confirmation._readonly,
                            "_run_mount_command",
                            side_effect=confirmation._readonly.EspReadonlyPreflightError(
                                "mount command failed"
                            ),
                        ),
                    ],
                )


class AgentConfirmationWiringTests(unittest.TestCase):
    """The base-update agent owns the runtime call, like promotion's."""

    AGENT = ROOT / "system/services/base-update/agent.sh"

    def test_agent_confirms_only_non_candidate_boot_with_record(self):
        subprocess.run(["sh", "-n", str(self.AGENT)], check=True)
        agent = self.AGENT.read_text(encoding="utf-8")
        self.assertIn(
            "DEV_BASE_CONFIRMED_FILE=$HOST_STATE_ROOT/base-update/dev-base-confirmed-sha",
            agent,
        )
        self.assertIn(
            "DEV_BASE_CONFIRMATION_RESULT_FILE=$HOST_STATE_ROOT/base-update/dev-base-confirmation-result.json",
            agent,
        )
        self.assertIn("prepare_dev_base_postboot_confirmation()", agent)
        self.assertIn(
            "helper=/srv/ordax-system/services/base-update/dev_postboot_confirm.py",
            agent,
        )
        fn = agent.split(
            "prepare_dev_base_postboot_confirmation() {", 1
        )[1].split("\n}", 1)[0]
        # A trial boot returns before anything else: promoted, never
        # confirmed. A boot without slot identity has nothing to do.
        self.assertIn("grep -q 'ordax.base_candidate=' /proc/cmdline", fn)
        self.assertLess(
            fn.index("ordax.base_candidate="), fn.index("ordax.base_slot=")
        )
        self.assertIn("grep -q 'ordax.base_slot=' /proc/cmdline", fn)
        # The durable record is the only expectation, and its release
        # short-circuits later cycles once a receipt exists.
        self.assertIn("base/active-slot.json", fn)
        self.assertIn("dev-base-confirmed-sha", agent)
        self.assertIn("--state-root \"$OWNER_STATE_CHROOT\"", fn)
        self.assertIn('--base-heartbeat "$base_heartbeat"', fn)
        self.assertIn(
            "surface_heartbeat=/run/ordax-update/surface-heartbeat.json", fn
        )
        self.assertIn('--surface-heartbeat "$surface_heartbeat"', fn)
        self.assertIn('"status": "confirmed"', fn)
        self.assertIn('"status": "not-required"', fn)
        self.assertIn('"postflight_verified": true', fn)
        self.assertIn('"reboot_requested": false', fn)
        self.assertIn('"efi_variable_written": false', fn)
        self.assertNotIn("LoaderEntryOneShot", fn)
        self.assertNotIn("reboot", fn.replace("reboot_requested", ""))
        loop = agent.split("while :; do", 1)[1]
        self.assertLess(
            loop.index("prepare_dev_base_postboot_promotion"),
            loop.index("prepare_dev_base_postboot_confirmation"),
        )


if __name__ == "__main__":
    unittest.main()

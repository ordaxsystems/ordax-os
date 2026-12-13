#!/usr/bin/env python3
"""Regressions for post-promotion confirmation of an OrdaX A/B base.

A promoted current entry is committed boot-counted (ordax+03-00.conf,
same systemd-boot id as ordax.conf). A later healthy boot of the
promoted slot confirms it: the plain name is restored with the counted
entry's exact bytes and the counter is cleared. Anything that disagrees
-- another boot's heartbeat, a trial boot, a divergent record -- fails
closed and leaves the counted entry untouched, so the tries can still
run out and fall back to recovery on their own.
"""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "bootstrap" / "base-update" / "confirm.py"
spec = importlib.util.spec_from_file_location("ordax_base_update_confirm_test", MODULE_PATH)
confirm = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(confirm)


class BaseUpdateConfirmationTests(unittest.TestCase):
    RELEASE = "a" * 40
    BOOT_ID = "0123456789abcdef0123456789abcdef"
    OTHER_BOOT_ID = "fedcba9876543210fedcba9876543210"

    def record(self, **overrides):
        record = {
            "$schema": "prototype-ordax.base-active-slot/1",
            "releaseSha": self.RELEASE,
            "activeSlot": "b",
            "recoverySlot": "a",
            "bootId": self.BOOT_ID,
        }
        record.update(overrides)
        return record

    def evidence(self, **overrides):
        evidence = {
            "cmdline": "console=tty0 ordax.mode=normal ordax.base_slot=b",
            "boot_id": self.BOOT_ID,
            "base_heartbeat": {
                "$schema": "prototype-ordax.base-heartbeat/1",
                "candidateSha": self.RELEASE,
                "sourceSha": self.RELEASE,
                "slot": "b",
                "bootId": self.BOOT_ID,
            },
            "surface_heartbeat": {
                "sourceSha": self.RELEASE,
                "bootId": self.BOOT_ID,
                "observedEpoch": 1,
            },
            "active_record": self.record(),
        }
        evidence.update(overrides)
        return evidence

    def counted_payload(self, slot="b", extra_options=""):
        return (
            "title OrdaX\n"
            f"linux /ordax/base/{slot}/vmlinuz\n"
            f"initrd /ordax/base/{slot}/initrd.gz\n"
            f"options console=tty0 ordax.mode=normal ordax.base_slot={slot}{extra_options}\n"
        ).encode("utf-8")

    def fixture(self, root: Path, counted_name="ordax+02-01.conf"):
        esp = root / "esp"
        state = root / "state"
        entries = esp / "loader" / "entries"
        entries.mkdir(parents=True)
        (state / "base").mkdir(parents=True)
        (state / "base" / "active-slot.json").write_text(
            json.dumps(self.record(), sort_keys=True) + "\n",
            encoding="utf-8",
        )
        recovery = entries / "ordax-recovery.conf"
        recovery.write_text(
            "title OrdaX Recovery\n"
            "linux /ordax/base/a/vmlinuz\n"
            "initrd /ordax/base/a/initrd.gz\n"
            "options console=tty0 ordax.mode=recovery ordax.base_slot=a\n",
            encoding="utf-8",
        )
        counted = entries / counted_name
        counted.write_bytes(self.counted_payload())
        plain = entries / "ordax.conf"
        return esp, state, plain, recovery, counted

    def test_healthy_later_boot_confirms_and_clears_counter(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, _state, plain, _recovery, counted = self.fixture(Path(temporary))
            payload = counted.read_bytes()
            proof = confirm.evaluate_confirmation(**self.evidence())

            result = confirm.confirm_promotion(esp_root=esp, confirmation=proof)

            self.assertTrue(result["confirmed"])
            self.assertEqual(result["status"], "confirmed")
            self.assertEqual(result["tries_left_observed"], 2)
            self.assertEqual(result["tries_done_observed"], 1)
            self.assertEqual(result["counted_entry_removed"], "ordax+02-01.conf")
            self.assertFalse(counted.exists())
            self.assertEqual(plain.read_bytes(), payload)

    def test_other_boot_heartbeat_does_not_touch_counted(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, _state, plain, _recovery, counted = self.fixture(Path(temporary))
            before = counted.read_bytes()
            evidence = self.evidence()
            evidence["base_heartbeat"] = dict(
                evidence["base_heartbeat"], bootId=self.OTHER_BOOT_ID
            )

            with self.assertRaises(confirm.ConfirmationError):
                confirm.evaluate_confirmation(**evidence)

            self.assertEqual(counted.read_bytes(), before)
            self.assertFalse(plain.exists())

    def test_trial_boot_is_rejected_not_confirmed(self):
        evidence = self.evidence()
        evidence["cmdline"] += f" ordax.base_candidate={self.RELEASE}"

        with self.assertRaises(confirm.ConfirmationError):
            confirm.evaluate_confirmation(**evidence)

    def test_plain_current_entry_is_a_noop(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, _state, plain, _recovery, counted = self.fixture(Path(temporary))
            payload = counted.read_bytes()
            counted.unlink()
            plain.write_bytes(payload)
            proof = confirm.evaluate_confirmation(**self.evidence())

            result = confirm.confirm_promotion(esp_root=esp, confirmation=proof)

            self.assertFalse(result["confirmed"])
            self.assertEqual(result["status"], "not-required")
            self.assertEqual(plain.read_bytes(), payload)

    def test_crash_between_plain_write_and_counted_removal_completes(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, _state, plain, _recovery, counted = self.fixture(Path(temporary))
            payload = counted.read_bytes()
            plain.write_bytes(payload)
            proof = confirm.evaluate_confirmation(**self.evidence())

            result = confirm.confirm_promotion(esp_root=esp, confirmation=proof)

            self.assertTrue(result["confirmed"])
            self.assertFalse(counted.exists())
            self.assertEqual(plain.read_bytes(), payload)

    def test_counted_entry_with_candidate_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, _state, plain, _recovery, counted = self.fixture(Path(temporary))
            counted.write_bytes(
                self.counted_payload(
                    extra_options=f" ordax.base_candidate={self.RELEASE}"
                )
            )
            before = counted.read_bytes()
            proof = confirm.evaluate_confirmation(**self.evidence())

            with self.assertRaises(confirm.ConfirmationError):
                confirm.confirm_promotion(esp_root=esp, confirmation=proof)

            self.assertEqual(counted.read_bytes(), before)
            self.assertFalse(plain.exists())

    def test_divergent_active_record_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            esp, _state, plain, _recovery, counted = self.fixture(Path(temporary))
            before = counted.read_bytes()
            evidence = self.evidence(
                active_record=self.record(activeSlot="a", recoverySlot="b")
            )

            with self.assertRaises(confirm.ConfirmationError):
                confirm.evaluate_confirmation(**evidence)

            self.assertEqual(counted.read_bytes(), before)
            self.assertFalse(plain.exists())


if __name__ == "__main__":
    unittest.main()

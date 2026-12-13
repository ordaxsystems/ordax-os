#!/usr/bin/env python3
"""Regressions for boot-bound OrdaX base health and A/B promotion."""

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "bootstrap" / "base-update" / "promote.py"
spec = importlib.util.spec_from_file_location("ordax_base_update_promote_test", MODULE_PATH)
promote = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(promote)


class BaseUpdatePromotionTests(unittest.TestCase):
    RELEASE = "a" * 40
    BOOT_ID = "0123456789abcdef0123456789abcdef"

    def evidence(self):
        return {
            "cmdline": (
                "console=tty0 ordax.mode=normal ordax.base_slot=b "
                f"ordax.base_candidate={self.RELEASE}"
            ),
            "boot_id": self.BOOT_ID,
            "source_sha": self.RELEASE,
            "healthy_sha": self.RELEASE,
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
            "expected_release_sha": self.RELEASE,
            "expected_candidate_slot": "b",
            "previous_slot": "a",
            "now_epoch": 31,
        }

    def fixture(self, root: Path):
        esp = root / "esp"
        state = root / "state"
        entries = esp / "loader" / "entries"
        entries.mkdir(parents=True)
        state.mkdir()
        (state / "boot-refresh-required").write_text(self.RELEASE + "\n", encoding="utf-8")
        for slot in ("a", "b"):
            base = esp / "ordax" / "base" / slot
            base.mkdir(parents=True)
            (base / "vmlinuz").write_bytes(f"kernel-{slot}".encode())
            (base / "initrd.gz").write_bytes(f"initrd-{slot}".encode())

        current = entries / "ordax.conf"
        recovery = entries / "ordax-recovery.conf"
        candidate = entries / "ordax-candidate+00-01.conf"
        current.write_text(
            "title OrdaX\n"
            "linux /ordax/base/a/vmlinuz\n"
            "initrd /ordax/base/a/initrd.gz\n"
            "options console=tty0 ordax.mode=normal ordax.base_slot=a\n",
            encoding="utf-8",
        )
        recovery.write_text(
            "title OrdaX Recovery\n"
            "linux /ordax/base/a/vmlinuz\n"
            "initrd /ordax/base/a/initrd.gz\n"
            "options console=tty0 ordax.mode=recovery ordax.base_slot=a\n",
            encoding="utf-8",
        )
        candidate.write_text(
            "title OrdaX Candidate\n"
            "linux /ordax/base/b/vmlinuz\n"
            "initrd /ordax/base/b/initrd.gz\n"
            f"options console=tty0 ordax.mode=normal ordax.base_slot=b ordax.base_candidate={self.RELEASE}\n",
            encoding="utf-8",
        )
        return esp, state, current, recovery, candidate

    def test_all_boot_local_health_signals_must_agree(self):
        health = promote.evaluate_health(**self.evidence())
        self.assertTrue(health["healthy"])
        self.assertEqual(health["candidate_slot"], "b")
        self.assertEqual(health["previous_slot"], "a")
        self.assertTrue(all(health["checks"].values()))

    def test_stale_surface_heartbeat_fails_closed(self):
        evidence = self.evidence()
        evidence["now_epoch"] = 1 + promote.SURFACE_HEARTBEAT_MAX_AGE_SECONDS + 1
        with self.assertRaises(promote.PromotionError):
            promote.evaluate_health(**evidence)

    def test_future_surface_heartbeat_fails_closed(self):
        evidence = self.evidence()
        evidence["now_epoch"] = 1 - promote.SURFACE_HEARTBEAT_MAX_FUTURE_SKEW_SECONDS - 1
        with self.assertRaises(promote.PromotionError):
            promote.evaluate_health(**evidence)

    def test_fresh_surface_heartbeat_at_bounds_is_accepted(self):
        evidence = self.evidence()
        evidence["now_epoch"] = 1 + promote.SURFACE_HEARTBEAT_MAX_AGE_SECONDS
        health = promote.evaluate_health(**evidence)
        self.assertTrue(health["checks"]["surface_heartbeat_fresh"])
        evidence = self.evidence()
        evidence["now_epoch"] = 1 - promote.SURFACE_HEARTBEAT_MAX_FUTURE_SKEW_SECONDS
        health = promote.evaluate_health(**evidence)
        self.assertTrue(health["checks"]["surface_heartbeat_fresh"])

    def test_any_release_or_boot_mismatch_fails_closed(self):
        mutations = [
            ("source_sha", "b" * 40),
            ("healthy_sha", "b" * 40),
            ("boot_id", "fedcba9876543210fedcba9876543210"),
            ("expected_candidate_slot", "a"),
        ]
        for key, value in mutations:
            with self.subTest(key=key):
                evidence = self.evidence()
                evidence[key] = value
                with self.assertRaises(promote.PromotionError):
                    promote.evaluate_health(**evidence)

        evidence = self.evidence()
        evidence["base_heartbeat"] = dict(evidence["base_heartbeat"], bootId="fedcba9876543210fedcba9876543210")
        with self.assertRaises(promote.PromotionError):
            promote.evaluate_health(**evidence)

        evidence = self.evidence()
        evidence["surface_heartbeat"] = dict(evidence["surface_heartbeat"], sourceSha="b" * 40)
        with self.assertRaises(promote.PromotionError):
            promote.evaluate_health(**evidence)

    def test_compatible_checkout_requires_proof_and_current_surface_health(self):
        runtime = "b" * 40
        evidence = self.evidence()
        evidence["source_sha"] = runtime
        evidence["healthy_sha"] = runtime
        evidence["base_heartbeat"]["sourceSha"] = runtime
        evidence["surface_heartbeat"]["sourceSha"] = runtime
        with self.assertRaises(promote.PromotionError):
            promote.evaluate_health(**evidence)
        def proof(artifact, source):
            return (artifact, source) == (self.RELEASE, runtime)
        health = promote.evaluate_health(**evidence, prove_source_compatibility=proof)
        self.assertEqual(health["release_sha"], self.RELEASE)
        self.assertEqual(health["runtime_source_sha"], runtime)
        self.assertEqual(health["boot_source_sha"], runtime)
        evidence["surface_heartbeat"]["sourceSha"] = self.RELEASE
        with self.assertRaises(promote.PromotionError):
            promote.evaluate_health(**evidence, prove_source_compatibility=proof)

    def test_runtime_promotion_does_not_remove_supervisor_request(self):
        with tempfile.TemporaryDirectory() as temp:
            esp, state, *_ = self.fixture(Path(temp))
            receipt = promote.promote(
                esp_root=esp, state_root=state,
                health=promote.evaluate_health(**self.evidence()),
                clear_refresh_marker=False,
            )
            self.assertTrue(receipt["promoted"])
            self.assertEqual(receipt["boot_refresh_marker_status"], "deferred-to-supervisor")
            self.assertEqual((state / "boot-refresh-required").read_text().strip(), self.RELEASE)
            self.assertTrue((esp / "loader/entries/ordax+03-00.conf").exists())
            self.assertFalse((esp / "loader/entries/ordax.conf").exists())

    def test_duplicate_candidate_cmdline_identity_is_rejected(self):
        evidence = self.evidence()
        evidence["cmdline"] += " ordax.base_slot=b"
        with self.assertRaises(promote.PromotionError):
            promote.evaluate_health(**evidence)

    def test_healthy_candidate_promotes_current_and_preserves_previous_as_recovery(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, current, recovery, candidate = self.fixture(root)
            health = promote.evaluate_health(**self.evidence())

            result = promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertTrue(result["promoted"])
            self.assertEqual(result["active_slot"], "b")
            self.assertEqual(result["recovery_slot"], "a")
            self.assertFalse(candidate.exists())
            self.assertTrue(result["candidate_entry_removed"])
            self.assertTrue(result["current_entry_durable"])
            self.assertTrue(result["active_slot_record_written"])
            self.assertEqual(result["boot_refresh_marker_status"], "cleared")
            self.assertTrue(result["boot_refresh_marker_cleared"])
            self.assertFalse((state / "boot-refresh-required").exists())
            self.assertEqual(
                result["current_entry"], "/loader/entries/ordax+03-00.conf"
            )
            confirmation = result["post_promotion_confirmation"]
            self.assertTrue(confirmation["required"])
            self.assertEqual(
                confirmation["counted_entry"], "/loader/entries/ordax+03-00.conf"
            )
            self.assertEqual(confirmation["tries_left"], 3)
            self.assertEqual(confirmation["tries_done"], 0)
            self.assertEqual(
                confirmation["confirmation_helper"],
                "bootstrap/base-update/confirm.py",
            )
            self.assertFalse(
                confirmation["runtime_owner_confirmation_wiring_enabled"]
            )
            self.assertFalse(current.exists())
            counted = esp / "loader" / "entries" / "ordax+03-00.conf"
            current_text = counted.read_text(encoding="utf-8")
            recovery_text = recovery.read_text(encoding="utf-8")
            self.assertIn("linux /ordax/base/b/vmlinuz", current_text)
            self.assertIn("ordax.mode=normal ordax.base_slot=b", current_text)
            self.assertIn("linux /ordax/base/a/vmlinuz", recovery_text)
            self.assertIn("ordax.mode=recovery ordax.base_slot=a", recovery_text)

            active = json.loads((state / "base/active-slot.json").read_text(encoding="utf-8"))
            self.assertEqual(
                active,
                {
                    "$schema": "prototype-ordax.base-active-slot/1",
                    "activeSlot": "b",
                    "bootId": self.BOOT_ID,
                    "recoverySlot": "a",
                    "releaseSha": self.RELEASE,
                },
            )

    def test_promotion_rejects_unhealthy_or_mismatched_candidate_before_entry_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, current, recovery, candidate = self.fixture(root)
            before = (current.read_bytes(), recovery.read_bytes(), candidate.read_bytes())

            with self.assertRaises(promote.PromotionError):
                promote.promote(
                    esp_root=esp,
                    state_root=state,
                    health={
                        "$schema": "prototype-ordax.base-update-health/1",
                        "healthy": False,
                    },
                )
            self.assertEqual(
                (current.read_bytes(), recovery.read_bytes(), candidate.read_bytes()),
                before,
            )

            health = promote.evaluate_health(**self.evidence())
            candidate.write_text(
                candidate.read_text(encoding="utf-8").replace(
                    "ordax.base_candidate=" + self.RELEASE,
                    "ordax.base_candidate=" + "b" * 40,
                ),
                encoding="utf-8",
            )
            before = (current.read_bytes(), recovery.read_bytes())
            with self.assertRaises((promote.PromotionError, promote._activate.ActivateError)):
                promote.promote(esp_root=esp, state_root=state, health=health)
            self.assertEqual((current.read_bytes(), recovery.read_bytes()), before)

    def test_current_commit_reports_durability_uncertainty_after_replace(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, _state, _current, _recovery, _candidate = self.fixture(root)
            payload = promote.entry_payload("OrdaX", "b", "normal")

            with mock.patch.object(promote, "fsync_directory", side_effect=OSError("fsync unavailable")):
                durable = promote.commit_current_entry(esp, payload)

            self.assertFalse(durable)
            counted = esp / "loader" / "entries" / "ordax+03-00.conf"
            self.assertEqual(counted.read_bytes(), payload)

    def test_unsafe_boot_refresh_marker_is_never_followed_or_removed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, _current, _recovery, _candidate = self.fixture(root)
            marker = state / "boot-refresh-required"
            outside = root / "outside-marker"
            outside.write_text("do-not-touch\n", encoding="utf-8")
            marker.unlink()
            marker.symlink_to(outside)
            health = promote.evaluate_health(**self.evidence())

            result = promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertTrue(result["promoted"])
            self.assertEqual(result["boot_refresh_marker_status"], "unsafe")
            self.assertFalse(result["boot_refresh_marker_cleared"])
            self.assertTrue(marker.is_symlink())
            self.assertEqual(outside.read_text(encoding="utf-8"), "do-not-touch\n")

    def test_candidate_cleanup_precedes_current_commit_point(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        block = source.split("def promote(", 1)[1].split("\n\ndef main()", 1)[0]
        self.assertLess(block.index("candidate.unlink()"), block.index("commit_current_entry("))
        self.assertLess(block.index("prepare_active_record("), block.index("candidate.unlink()"))
        self.assertLess(
            block.index("candidate.unlink()"),
            block.index("remove_previous_current_entry("),
        )
        self.assertLess(
            block.index("remove_previous_current_entry("),
            block.index("commit_current_entry("),
        )
        self.assertGreater(block.index("clear_boot_refresh_marker("), block.index("commit_current_entry("))

    def test_symlinked_protected_or_candidate_entries_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, current, recovery, candidate = self.fixture(root)
            health = promote.evaluate_health(**self.evidence())
            outside = root / "outside"
            outside.write_text(current.read_text(encoding="utf-8"), encoding="utf-8")
            current.unlink()
            current.symlink_to(outside)
            with self.assertRaises(promote.PromotionError):
                promote.promote(esp_root=esp, state_root=state, health=health)
            self.assertTrue(candidate.exists())


    def test_malformed_candidate_entry_fails_as_promotion_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "ordax-candidate+01-00.conf"
            candidate.write_text("title OrdaX Candidate\n", encoding="utf-8")
            with self.assertRaises(promote.PromotionError):
                promote.validate_candidate_entry(candidate, self.RELEASE, "b")

    def test_stale_pid_staging_leftovers_do_not_block_promotion(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, current, recovery, _candidate = self.fixture(root)
            counted = esp / "loader" / "entries" / "ordax+03-00.conf"
            pid = os.getpid()
            stale = [
                recovery.with_name(f".{recovery.name}.ordax-promote-{pid}"),
                counted.with_name(f".{counted.name}.ordax-commit-{pid}"),
                state / "base" / f".active-slot.json.prepared-{pid}",
            ]
            stale[2].parent.mkdir(parents=True, exist_ok=True)
            for path in stale:
                path.write_text("interrupted attempt\n", encoding="utf-8")
            health = promote.evaluate_health(**self.evidence())

            result = promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertTrue(result["promoted"])
            self.assertFalse(current.exists())
            self.assertIn("ordax.base_slot=b", counted.read_text(encoding="utf-8"))
            self.assertIn("ordax.base_slot=a", recovery.read_text(encoding="utf-8"))
            for path in stale:
                self.assertEqual(
                    path.read_text(encoding="utf-8"), "interrupted attempt\n"
                )

    def test_promotion_replaces_spent_counted_current_entry(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, current, recovery, _candidate = self.fixture(root)
            spent = esp / "loader" / "entries" / "ordax+02-01.conf"
            spent.write_bytes(current.read_bytes())
            current.unlink()
            health = promote.evaluate_health(**self.evidence())

            result = promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertTrue(result["promoted"])
            self.assertFalse(spent.exists())
            counted = esp / "loader" / "entries" / "ordax+03-00.conf"
            self.assertIn("ordax.base_slot=b", counted.read_text(encoding="utf-8"))
            self.assertIn("ordax.base_slot=a", recovery.read_text(encoding="utf-8"))

    def test_occupied_or_ambiguous_counted_name_aborts_before_any_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, current, recovery, candidate = self.fixture(root)
            occupied = esp / "loader" / "entries" / "ordax+03-00.conf"
            occupied.write_bytes(promote.entry_payload("OrdaX", "b", "normal"))
            before = (
                current.read_bytes(),
                recovery.read_bytes(),
                candidate.read_bytes(),
                occupied.read_bytes(),
            )
            health = promote.evaluate_health(**self.evidence())

            with self.assertRaises(promote.PromotionError):
                promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertEqual(
                (
                    current.read_bytes(),
                    recovery.read_bytes(),
                    candidate.read_bytes(),
                    occupied.read_bytes(),
                ),
                before,
            )
            self.assertFalse((state / "base" / "active-slot.json").exists())

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, current, recovery, candidate = self.fixture(root)
            fresh = esp / "loader" / "entries" / "ordax+03-00.conf"
            fresh.write_bytes(current.read_bytes())
            current.unlink()
            before = (
                recovery.read_bytes(),
                candidate.read_bytes(),
                fresh.read_bytes(),
            )
            health = promote.evaluate_health(**self.evidence())

            with self.assertRaisesRegex(
                promote.PromotionError, "already occupied"
            ):
                promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertEqual(
                (
                    recovery.read_bytes(),
                    candidate.read_bytes(),
                    fresh.read_bytes(),
                ),
                before,
            )
            self.assertFalse((state / "base" / "active-slot.json").exists())

    def test_sequenced_promotion_persists_sequence_floor_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, *_ = self.fixture(root)
            health = promote.evaluate_health(**self.evidence())
            health["release_sequence"] = 7

            result = promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertTrue(result["promoted"])
            self.assertEqual(result["release_sequence"], 7)
            self.assertTrue(result["release_sequence_record_written"])
            record = json.loads(
                (state / "base/release-sequence.json").read_text(encoding="utf-8")
            )
            self.assertEqual(
                record,
                {
                    "$schema": "prototype-ordax.base-release-sequence/1",
                    "releaseSequence": 7,
                    "releaseSha": self.RELEASE,
                },
            )

    def test_legacy_promotion_writes_no_sequence_floor_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, state, *_ = self.fixture(root)
            health = promote.evaluate_health(**self.evidence())

            result = promote.promote(esp_root=esp, state_root=state, health=health)

            self.assertTrue(result["promoted"])
            self.assertIsNone(result["release_sequence"])
            self.assertFalse(result["release_sequence_record_written"])
            self.assertFalse((state / "base/release-sequence.json").exists())

    def test_read_release_sequence_from_stored_manifest(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            releases = root / "releases"
            release_root = releases / self.RELEASE
            release_root.mkdir(parents=True)
            manifest_path = release_root / "release-manifest.json"
            manifest = {
                "$schema": "prototype-ordax.release-manifest/1",
                "source_commit": self.RELEASE,
                "release_id": self.RELEASE,
            }
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertIsNone(promote.read_release_sequence(releases, self.RELEASE))

            manifest["$schema"] = "prototype-ordax.release-manifest/5"
            manifest["release_sequence"] = 12
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertEqual(promote.read_release_sequence(releases, self.RELEASE), 12)

            manifest["$schema"] = "prototype-ordax.release-manifest/1"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(promote.PromotionError):
                promote.read_release_sequence(releases, self.RELEASE)

    def test_replace_failure_is_named_promotion_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp, _state, _current, _recovery, _candidate = self.fixture(root)
            payload = promote.entry_payload("OrdaX - Recuperacao", "a", "recovery")
            with mock.patch.object(
                promote, "fsync_directory", side_effect=OSError("fsync unavailable")
            ):
                with self.assertRaises(promote.PromotionError):
                    promote.atomic_replace_regular(
                        esp, promote.RECOVERY_ENTRY, payload
                    )


if __name__ == "__main__":
    unittest.main()

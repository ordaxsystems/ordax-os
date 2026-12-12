from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "system" / "surface" / "runtime" / "native_store_catalog.py"
_spec = importlib.util.spec_from_file_location("native_store_catalog", MODULE_PATH)
store = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(store)

COMMIT = "a" * 40


def artifact(name: str, char: str) -> dict:
    return {"name": name, "sha256": char * 64, "size": 123}


def verified(sequence: int = 7, digest: str | None = None) -> dict:
    return {
        "schema": "ordax.verified-app-store-catalog/1",
        "state": "ready",
        "sequence": sequence,
        "catalogSha256": digest or (f"{sequence:x}"[-1] * 64),
        "source": {
            "repository": "ordaxsystems/ordax-apps",
            "commit": COMMIT,
        },
        "trust": {
            "domain": "runtime-components",
            "keyId": "ordax-runtime-components-v1",
        },
        "entries": [
            {
                "appId": "notes",
                "title": "Notas",
                "version": "0.4.3",
                "releaseMode": "component-slot",
                "sourceCommit": COMMIT,
                "artifacts": {
                    "package": artifact("notes.zip", "b"),
                    "release": artifact("notes.release.json", "c"),
                    "compatibility": artifact("notes.compatibility.json", "d"),
                    "componentEnvelope": artifact(
                        "notes.runtime-component-envelope.json",
                        "e",
                    ),
                },
            }
        ],
        "reason": None,
        "authority": "none",
    }


class NativeStoreCatalogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.watermark = self.root / "store-catalog-watermark.json"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_first_catalog_persists_watermark_and_exact_replay_is_idempotent(self) -> None:
        catalog = verified(7, "7" * 64)
        accepted, changed = store.accept_verified_catalog(catalog, self.watermark)
        self.assertTrue(changed)
        self.assertEqual(accepted, catalog)
        self.assertEqual(
            json.loads(self.watermark.read_text(encoding="utf-8")),
            {
                "schema": "ordax.store-catalog-watermark/1",
                "sequence": 7,
                "catalogSha256": "7" * 64,
            },
        )

        replay, changed = store.accept_verified_catalog(catalog, self.watermark)
        self.assertFalse(changed)
        self.assertEqual(replay, catalog)

    def test_lower_sequence_and_equal_sequence_different_digest_fail_closed(self) -> None:
        store.accept_verified_catalog(verified(8, "8" * 64), self.watermark)

        with self.assertRaisesRegex(store.StoreCatalogReplayError, "rollback"):
            store.accept_verified_catalog(verified(7, "7" * 64), self.watermark)

        with self.assertRaisesRegex(store.StoreCatalogReplayError, "equivocation"):
            store.accept_verified_catalog(verified(8, "9" * 64), self.watermark)

        persisted = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertEqual(persisted["sequence"], 8)
        self.assertEqual(persisted["catalogSha256"], "8" * 64)

    def test_higher_sequence_advances_watermark_only_after_validation(self) -> None:
        store.accept_verified_catalog(verified(7, "7" * 64), self.watermark)
        invalid = verified(8, "8" * 64)
        invalid["authority"] = "platform-component-lifecycle"
        with self.assertRaisesRegex(store.StoreCatalogError, "authority:none"):
            store.accept_verified_catalog(invalid, self.watermark)

        persisted = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertEqual(persisted["sequence"], 7)

        accepted, changed = store.accept_verified_catalog(
            verified(8, "8" * 64),
            self.watermark,
        )
        self.assertTrue(changed)
        self.assertEqual(accepted["sequence"], 8)
        persisted = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertEqual(persisted["sequence"], 8)

    def test_corrupt_or_symlink_watermark_never_resets_replay_history(self) -> None:
        self.watermark.write_text('{"schema":"broken"}\n', encoding="utf-8")
        with self.assertRaisesRegex(store.StoreCatalogError, "watermark (fields|identity)"):
            store.accept_verified_catalog(verified(9, "9" * 64), self.watermark)

        self.watermark.unlink()
        target = self.root / "elsewhere.json"
        target.write_text("{}\n", encoding="utf-8")
        try:
            self.watermark.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        with self.assertRaisesRegex(store.StoreCatalogError, "non-symlink"):
            store.accept_verified_catalog(verified(9, "9" * 64), self.watermark)

    def test_interrupted_watermark_temp_never_blocks_or_leaks(self) -> None:
        import os

        store.accept_verified_catalog(verified(7, "7" * 64), self.watermark)
        # Leftovers of persists interrupted by a crash/power loss: one under
        # this process's own pid (the old pid-fixed temp name collided with
        # it and failed the advance) and one under a dead pid (never reaped).
        own_pid = self.root / f".store-catalog-watermark.json.tmp.{os.getpid()}"
        own_pid.write_bytes(b'{"schema": partial')
        dead_pid = self.root / ".store-catalog-watermark.json.tmp.999999"
        dead_pid.write_bytes(b"partial")

        accepted, changed = store.accept_verified_catalog(
            verified(8, "8" * 64), self.watermark
        )
        self.assertTrue(changed)
        self.assertEqual(accepted["sequence"], 8)
        persisted = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertEqual(persisted["sequence"], 8)
        self.assertFalse(own_pid.exists())
        self.assertFalse(dead_pid.exists())

    def test_watermark_temp_reap_preserves_symlink_and_unrelated_files(self) -> None:
        store.accept_verified_catalog(verified(7, "7" * 64), self.watermark)
        target = self.root / "elsewhere.json"
        target.write_text("{}\n", encoding="utf-8")
        link = self.root / ".store-catalog-watermark.json.tmp.link"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation unavailable")
        unrelated = self.root / ".store-catalog-watermark.json.lock"
        unrelated.write_bytes(b"")

        store.accept_verified_catalog(verified(8, "8" * 64), self.watermark)
        self.assertTrue(link.is_symlink())
        self.assertTrue(unrelated.exists())

    def test_verified_projection_requires_canonical_component_envelope_identity(self) -> None:
        catalog = verified()
        del catalog["entries"][0]["artifacts"]["componentEnvelope"]
        with self.assertRaisesRegex(store.StoreCatalogError, "artifacts are not canonical"):
            store.validate_verified_catalog(catalog)

        catalog = verified()
        catalog["entries"][0]["artifacts"]["componentEnvelope"]["name"] = "other-envelope.json"
        with self.assertRaisesRegex(store.StoreCatalogError, "component envelope name"):
            store.validate_verified_catalog(catalog)

    def test_verified_projection_rejects_entry_trust_or_unknown_fields(self) -> None:
        catalog = verified()
        catalog["entries"][0]["trust"] = {
            "domain": "runtime-components",
            "requiredKeyId": "ordax-runtime-components-v1",
        }
        with self.assertRaisesRegex(store.StoreCatalogError, "entry fields"):
            store.validate_verified_catalog(catalog)

        catalog = verified()
        catalog["extra"] = True
        with self.assertRaisesRegex(store.StoreCatalogError, "fields are not canonical"):
            store.validate_verified_catalog(catalog)

    def test_native_boundary_invokes_only_fixed_verifier_command_then_commits_watermark(self) -> None:
        helper = self.root / "ordax-runtime-component-channel"
        helper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
        trust = self.root / "trust.json"
        trust.write_text("{}\n", encoding="utf-8")
        envelope = self.root / "catalog-envelope.json"
        envelope.write_text("{}\n", encoding="utf-8")
        calls = []

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))
            out = Path(argv[argv.index("--out") + 1])
            out.write_text(
                json.dumps(verified(11, "a" * 64), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            return Result()

        accepted, changed = store.verify_and_accept_store_catalog(
            helper_path=helper,
            trust_path=trust,
            envelope_path=envelope,
            watermark_path=self.watermark,
            runner=runner,
        )
        self.assertTrue(changed)
        self.assertEqual(accepted["sequence"], 11)
        self.assertEqual(len(calls), 1)
        argv, kwargs = calls[0]
        self.assertEqual(argv[0], str(helper))
        self.assertEqual(argv[1], "verify-store-catalog")
        self.assertNotIn("shell", kwargs)
        self.assertFalse(kwargs["check"])
        self.assertTrue(kwargs["capture_output"])
        self.assertEqual(
            json.loads(self.watermark.read_text(encoding="utf-8"))["sequence"],
            11,
        )

    def test_failed_crypto_verification_never_mutates_watermark(self) -> None:
        helper = self.root / "ordax-runtime-component-channel"
        helper.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
        trust = self.root / "trust.json"
        trust.write_text("{}\n", encoding="utf-8")
        envelope = self.root / "catalog-envelope.json"
        envelope.write_text("{}\n", encoding="utf-8")

        class Result:
            returncode = 1
            stdout = ""
            stderr = "signature invalid"

        with self.assertRaisesRegex(store.StoreCatalogError, "cryptographic verification failed"):
            store.verify_and_accept_store_catalog(
                helper_path=helper,
                trust_path=trust,
                envelope_path=envelope,
                watermark_path=self.watermark,
                runner=lambda *args, **kwargs: Result(),
            )
        self.assertFalse(self.watermark.exists())


    def test_snapshot_reader_reports_missing_envelope_without_invoking_verifier(self) -> None:
        helper = self.root / "ordax-runtime-component-channel"
        helper.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
        helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
        trust = self.root / "trust.json"
        trust.write_text("{}\n", encoding="utf-8")
        calls = []

        snapshot = store.read_native_store_catalog_snapshot(
            helper_path=helper,
            trust_path=trust,
            envelope_path=self.root / "missing-envelope.json",
            watermark_path=self.watermark,
            runner=lambda *args, **kwargs: calls.append((args, kwargs)),
        )

        self.assertEqual(snapshot["state"], "unavailable")
        self.assertEqual(snapshot["reason"], "catalog-envelope-unavailable")
        self.assertEqual(snapshot["authority"], "none")
        self.assertEqual(snapshot["entries"], [])
        self.assertEqual(calls, [])
        self.assertFalse(self.watermark.exists())

    def test_snapshot_reader_hides_verifier_failure_and_never_mutates_watermark(self) -> None:
        helper = self.root / "ordax-runtime-component-channel"
        helper.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
        trust = self.root / "trust.json"
        trust.write_text("{}\n", encoding="utf-8")
        envelope = self.root / "catalog-envelope.json"
        envelope.write_text("{}\n", encoding="utf-8")

        class Result:
            returncode = 1
            stdout = ""
            stderr = "signature invalid"

        snapshot = store.read_native_store_catalog_snapshot(
            helper_path=helper,
            trust_path=trust,
            envelope_path=envelope,
            watermark_path=self.watermark,
            runner=lambda *args, **kwargs: Result(),
        )

        self.assertEqual(snapshot["state"], "unavailable")
        self.assertEqual(snapshot["reason"], "catalog-verification-unavailable")
        self.assertFalse(self.watermark.exists())

    def test_snapshot_reader_returns_ready_only_after_verified_watermark_commit(self) -> None:
        helper = self.root / "ordax-runtime-component-channel"
        helper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        helper.chmod(helper.stat().st_mode | stat.S_IXUSR)
        trust = self.root / "trust.json"
        trust.write_text("{}\n", encoding="utf-8")
        envelope = self.root / "catalog-envelope.json"
        envelope.write_text("{}\n", encoding="utf-8")

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        def runner(argv, **kwargs):
            out = Path(argv[argv.index("--out") + 1])
            out.write_text(
                json.dumps(verified(12, "c" * 64), indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            return Result()

        snapshot = store.read_native_store_catalog_snapshot(
            helper_path=helper,
            trust_path=trust,
            envelope_path=envelope,
            watermark_path=self.watermark,
            runner=runner,
        )

        self.assertEqual(snapshot["state"], "ready")
        self.assertEqual(snapshot["sequence"], 12)
        persisted = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertEqual(persisted["sequence"], 12)
        self.assertEqual(persisted["catalogSha256"], "c" * 64)


    def test_promote_reaps_interrupted_envelope_staging(self) -> None:
        envelope = self.root / "catalog-envelope.json"
        candidate = self.root / "candidate.json"
        candidate.write_bytes(b"signed-envelope")
        old_stage = self.root / ".catalog-envelope.json.stage-dead"
        old_stage.write_bytes(b"x" * 16)
        past = time.time() - 3600
        os.utime(old_stage, (past, past))
        young_stage = self.root / ".catalog-envelope.json.stage-live"
        young_stage.write_bytes(b"y" * 4)
        link_stage = self.root / ".catalog-envelope.json.stage-link"
        link_stage.symlink_to(young_stage)
        os.utime(link_stage, (past, past), follow_symlinks=False)
        store.promote_verified_store_catalog_envelope(
            verified_catalog=verified(),
            candidate_envelope_path=candidate,
            envelope_path=envelope,
            watermark_path=self.watermark,
        )
        self.assertEqual(envelope.read_bytes(), b"signed-envelope")
        self.assertFalse(old_stage.exists())
        self.assertTrue(young_stage.exists())
        self.assertTrue(link_stage.is_symlink())

    def test_promote_rejects_candidate_bytes_that_differ_from_verified_digest(self) -> None:
        envelope = self.root / "catalog-envelope.json"
        candidate = self.root / "candidate.json"
        candidate.write_bytes(b"tampered-envelope")
        import hashlib as _hashlib
        with self.assertRaisesRegex(store.StoreCatalogError, "does not match"):
            store.promote_verified_store_catalog_envelope(
                verified_catalog=verified(),
                candidate_envelope_path=candidate,
                envelope_path=envelope,
                watermark_path=self.watermark,
                candidate_sha256=_hashlib.sha256(b"signed-envelope").hexdigest(),
            )
        self.assertFalse(envelope.exists())

    def test_catalog_age_stamps_only_on_remote_promote_and_survives_local_accept(self) -> None:
        envelope = self.root / "catalog-envelope.json"
        candidate = self.root / "candidate.json"
        candidate.write_bytes(b"{}")
        # Local acceptance alone never fabricates freshness.
        store.accept_verified_catalog(verified(7), self.watermark)
        watermark = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertNotIn("lastVerifiedAtEpoch", watermark)
        self.assertIsNone(store.catalog_age_seconds(watermark, now_epoch=2_000_000))
        # Remote promote stamps even when the sequence does not advance.
        store.promote_verified_store_catalog_envelope(
            verified_catalog=verified(7),
            candidate_envelope_path=candidate,
            envelope_path=envelope,
            watermark_path=self.watermark,
            now_epoch=1_000_000,
        )
        watermark = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertEqual(watermark["lastVerifiedAtEpoch"], 1_000_000)
        self.assertEqual(
            store.catalog_age_seconds(watermark, now_epoch=1_000_000 + 3 * 86_400),
            3 * 86_400,
        )
        # A newer sequence accepted locally (crash recovery) keeps the stamp.
        store.accept_verified_catalog(verified(8), self.watermark)
        watermark = json.loads(self.watermark.read_text(encoding="utf-8"))
        self.assertEqual(watermark["lastVerifiedAtEpoch"], 1_000_000)
        # RTC reset far behind the stamp: age unknown, never fake-fresh.
        self.assertIsNone(store.catalog_age_seconds(watermark, now_epoch=500_000))
        # Small clock jitter clamps to zero.
        self.assertEqual(store.catalog_age_seconds(watermark, now_epoch=999_900), 0)
        # Legacy watermark without the field stays readable.
        legacy = {"schema": store.WATERMARK_SCHEMA, "sequence": 7, "catalogSha256": "7" * 64}
        self.assertEqual(store.validate_watermark(legacy), legacy)
        with self.assertRaises(store.StoreCatalogError):
            store.validate_watermark({**legacy, "lastVerifiedAtEpoch": True})


if __name__ == "__main__":
    unittest.main()

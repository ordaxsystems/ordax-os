"""Fail-closed release-trust promotion without a media-writer contract."""

import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tools" / "release-signing" / "promote_public_trust.py"
SPEC = importlib.util.spec_from_file_location("ordax_public_trust_promotion_test", MODULE_PATH)
PROMOTION = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(PROMOTION)


def write_json(path: Path, value: dict) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, indent=2) + "\n").encode("utf-8")
    path.write_bytes(payload)
    return payload


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


class ReleaseTrustPromotionTests(unittest.TestCase):
    def fixture(self, root: Path):
        minimal = {
            "$schema": "prototype-ordax.minimal-bootstrap/4",
            "status": "canonical-bytes-pending",
            "all_artifacts_resolved": False,
            "physical_write_allowed": False,
            "artifact_groups": [{
                "id": "bootstrap-release-trust",
                "resolved": False,
                "artifacts": [],
            }],
        }
        write_json(root / "docs/contracts/minimal-bootstrap.json", minimal)

        policy = json.loads(
            (ROOT / "docs/contracts/release-trust-policy.json").read_text(encoding="utf-8")
        )
        write_json(root / "docs/contracts/release-trust-policy.json", policy)

        (root / "bootstrap/trust").mkdir(parents=True, exist_ok=True)
        (root / "docs/evidence").mkdir(parents=True, exist_ok=True)
        promotion_dir = root / "promotion"
        promotion_dir.mkdir()
        trust = {
            "$schema": "prototype-ordax.release-trust/1",
            "key_id": "ordax-prototype-release-v1",
            "public_key_base64": base64.b64encode(bytes(range(32))).decode("ascii"),
        }
        trust_bytes = write_json(promotion_dir / "release-ed25519.json", trust)

        manifest = {
            "$schema": "prototype-ordax.release-manifest/1",
            "source_repository": "ordaxsystems/ordax-os",
            "source_commit": "1" * 40,
            "release_id": "1" * 40,
            "created_from_ci_recipe": "trust/recovery-proof/1",
            "artifacts": [{
                "name": "system.tar",
                "role": "system",
                "url": "https://example.invalid/trust-proof/system.tar",
                "sha256": "2" * 64,
                "size": 1,
            }],
        }
        manifest_bytes = write_json(promotion_dir / "trust-proof-manifest.json", manifest)
        envelope = {
            "$schema": "prototype-ordax.release-envelope/1",
            "payload": base64.b64encode(manifest_bytes).decode("ascii"),
            "signature": base64.b64encode(bytes(64)).decode("ascii"),
            "key_id": "ordax-prototype-release-v1",
        }
        envelope_bytes = write_json(
            promotion_dir / "trust-proof-recovery-envelope.json", envelope
        )
        evidence = {
            "$schema": "prototype-ordax.release-trust-ceremony-evidence/1",
            "status": "pass",
            "key_id": "ordax-prototype-release-v1",
            "public_trust_sha256": sha256(trust_bytes),
            "proof_manifest_sha256": sha256(manifest_bytes),
            "recovery_envelope_sha256": sha256(envelope_bytes),
            "primary_public_derivation_match": True,
            "recovered_public_derivation_match": True,
            "recovered_private_path_distinct": True,
            "recovered_signing_proof": True,
            "offline_encrypted_backup_recovery_verified": True,
            "private_key_in_public_evidence": False,
            "ready_to_pin_public_anchor": True,
        }
        write_json(promotion_dir / "ceremony-public-evidence.json", evidence)

        verifier = root / "release-verifier"
        verifier.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        verifier.chmod(0o755)
        return promotion_dir, verifier

    @staticmethod
    def verified_process():
        return subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="RELEASE_ENVELOPE_VERIFIED=YES\nSIGNATURE_VERIFIED=YES\n",
            stderr="",
        )

    @mock.patch.object(PROMOTION.subprocess, "run")
    def test_prepare_only_emits_public_trust_and_bootstrap_contracts(self, run):
        run.return_value = self.verified_process()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            promotion_dir, verifier = self.fixture(root)
            result = PROMOTION.prepare_repository_promotion(root, promotion_dir, verifier)
            self.assertTrue(result["ready"])
            self.assertFalse(result["physical_write_allowed"])
            self.assertIn("bootstrap/trust/release-ed25519.json", result["outputs"])
            self.assertIn("docs/contracts/minimal-bootstrap.json", result["outputs"])
            self.assertIn("docs/contracts/release-trust-policy.json", result["outputs"])
            self.assertNotIn("physical-write-authorization.json", result["outputs"])
            run.assert_called_once()

    @unittest.skipIf(
        os.name == "nt",
        "directory fsync in the atomic promotion path is validated on the Linux CI runner",
    )
    @mock.patch.object(PROMOTION.subprocess, "run")
    def test_apply_pins_trust_without_authorizing_physical_writes(self, run):
        run.return_value = self.verified_process()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            promotion_dir, verifier = self.fixture(root)
            result = PROMOTION.apply_repository_promotion(root, promotion_dir, verifier)
            self.assertEqual(result["status"], "promoted")
            self.assertTrue(result["ready"])
            self.assertFalse(result["physical_write_allowed"])
            minimal = json.loads(
                (root / "docs/contracts/minimal-bootstrap.json").read_text(encoding="utf-8")
            )
            self.assertTrue(minimal["all_artifacts_resolved"])
            self.assertFalse(minimal["physical_write_allowed"])
            group = minimal["artifact_groups"][0]
            self.assertTrue(group["resolved"])
            self.assertEqual(len(group["artifacts"]), 1)
            policy = json.loads(
                (root / "docs/contracts/release-trust-policy.json").read_text(encoding="utf-8")
            )
            self.assertEqual(policy["gates"], {
                "key_material_generated": True,
                "public_anchor_pinned": True,
                "minimal_bootstrap_resolved": True,
            })
            self.assertFalse(
                (root / "docs/contracts/physical-write-authorization.json").exists()
            )

    @mock.patch.object(PROMOTION.subprocess, "run")
    def test_corrupt_public_evidence_is_rejected_before_verifier(self, run):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            promotion_dir, verifier = self.fixture(root)
            evidence_path = promotion_dir / "ceremony-public-evidence.json"
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            evidence["proof_manifest_sha256"] = "f" * 64
            write_json(evidence_path, evidence)
            with self.assertRaisesRegex(
                PROMOTION.PromotionError, "proof manifest hash does not match"
            ):
                PROMOTION.prepare_repository_promotion(root, promotion_dir, verifier)
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()

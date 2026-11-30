#!/usr/bin/env python3
"""Keep physical authorization and release-proof bindings on canonical owners."""

import hashlib
import importlib.util
import json
import re
import unicodedata
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
AUTH_PATH = ROOT / "docs" / "contracts" / "physical-write-authorization.json"
PROOF_PATH = ROOT / "docs" / "evidence" / "canonical-v4-release-proof.json"
HISTORICAL_SIGNING_PATH = ROOT / "docs" / "evidence" / "canonical-v4-offline-signing-2026-10-10.md"
READINESS_PATH = ROOT / "tools" / "creator" / "stable_mvp_usb_readiness.py"


def load_readiness():
    spec = importlib.util.spec_from_file_location(
        "ordax_stable_mvp_physical_freshness",
        READINESS_PATH,
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


readiness = load_readiness()


class PhysicalAuthorizationFreshnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.authorization = json.loads(AUTH_PATH.read_text(encoding="utf-8"))
        cls.proof_bytes = PROOF_PATH.read_bytes()
        cls.proof = json.loads(cls.proof_bytes.decode("utf-8"))
        cls.historical_signing = HISTORICAL_SIGNING_PATH.read_text(encoding="utf-8")
        cls.readiness_status = readiness.evaluate(ROOT)

    def test_current_proof_and_owner_consent_have_independent_gates(self):
        auth = self.authorization
        proof = self.proof
        self.assertEqual(
            auth["status"],
            "blocked-explicit-physical-authorization-pending",
        )
        self.assertIs(auth["physical_write_allowed"], False)
        self.assertIs(auth["explicit_owner_authorization"], False)
        self.assertIsNone(auth["authorization_context_sha256"])
        self.assertIs(auth["requirements"]["canonical_v4_release_proof_bound"], True)

        binding = auth["release_binding"]
        self.assertEqual(binding["proof_path"], "docs/evidence/canonical-v4-release-proof.json")
        self.assertEqual(binding["source_commit"], proof["source_commit"])
        self.assertEqual(binding["release_manifest_sha256"], proof["release_manifest_sha256"])
        self.assertEqual(binding["release_envelope_sha256"], proof["release_envelope_sha256"])
        self.assertEqual(
            auth["bindings"]["canonical_v4_release_proof_sha256"],
            hashlib.sha256(self.proof_bytes).hexdigest(),
        )
        self.assertIs(proof["signed_handoff_verified"], True)
        self.assertIs(proof["canonical_materialization_verified"], True)
        self.assertIs(proof["release_activated"], False)
        self.assertIs(proof["physical_target_selected"], False)
        self.assertIs(proof["physical_write_authorized"], False)
        self.assertIs(proof["physical_write_performed"], False)

        self.assertIs(self.readiness_status["canonical_v4_release_proof_current"], True)
        self.assertIs(self.readiness_status["physical_target_selected"], False)
        self.assertIs(self.readiness_status["physical_write_performed"], False)

    def test_historical_offline_signature_is_distinct_from_current_materialized_proof(self):
        historical = re.search(
            r"Commit congelado da release: `([0-9a-f]{40})`",
            self.historical_signing,
        )
        self.assertIsNotNone(historical)
        self.assertNotEqual(historical.group(1), self.proof["source_commit"])
        historical_text = unicodedata.normalize(
            "NFKD", self.historical_signing
        ).encode("ascii", "ignore").decode("ascii").lower()
        self.assertIn("sem publicacao", historical_text)
        self.assertIn("nao houve publicacao", historical_text)
        self.assertIn("materializacao", historical_text)
        self.assertIs(self.proof["canonical_materialization_verified"], True)
        self.assertEqual(
            self.authorization["release_binding"]["source_commit"],
            self.proof["source_commit"],
        )

    def test_readiness_uses_canonical_gate_authority(self):
        self.assertEqual(
            readiness.GATE_AUTHORITY_DOCUMENT,
            "docs/PROMOTION-GATES.md",
        )
        self.assertTrue((ROOT / readiness.GATE_AUTHORITY_DOCUMENT).is_file())
        self.assertEqual(
            self.readiness_status["physical_authorization_status"],
            self.authorization["status"],
        )

    def test_remaining_order_keeps_consent_before_target_and_write(self):
        gates = readiness.remaining_gates("explicit-owner-authorization-pending")
        consent = gates.index("explicit-owner-authorization")
        target = gates.index("physical-target-selection-and-live-revalidation")
        confirmation = gates.index("target-specific-destructive-confirmation-and-windows-uac")
        write = gates.index("physical-write-and-exact-17-artifact-readback")
        self.assertLess(consent, target)
        self.assertLess(target, confirmation)
        self.assertLess(confirmation, write)


if __name__ == "__main__":
    unittest.main()

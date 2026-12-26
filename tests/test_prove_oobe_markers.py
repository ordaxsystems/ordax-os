#!/usr/bin/env python3
"""OOBE proof markers and gate: the pending witness, the absent
receipt and the offline broker evidence are required, on top of the
shared boot chain from prove_boot.py.

Synthetic serial/evidence only -- no QEMU. The prove_boot dependency
is the real module (its marker helpers are pure), loaded from the
tree exactly as the sibling proof tests load their subjects.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SHA = "b" * 40


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


prove_boot = _load(
    "ordax_prove_boot_oobe_test", "tools/owner-usb-dev-image/prove_boot.py")
oobe = _load(
    "ordax_prove_oobe_test", "tools/owner-usb-dev-image/prove_oobe.py")

GOOD_LOG = "\n".join([
    f"boot {SHA}",
    "ORDAX_OWNER_DEV_HANDOFF=READY",
    f"Base versionada conhecida como boa: {SHA} (slot a).",
    f"Checkout local verificado: {SHA}",
    "OrdaX Development Base",
    "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED",
    "iniciando a Surface local",
    f"ORDAX_SURFACE_HEALTH=READY sha={SHA}",
])

WITNESS_PENDING = json.dumps({
    "schema": "ordax.owner-supervisor-first-poll/1",
    "stage": "first-run-pending",
    "observedAt": "2026-12-13T00:00:00Z",
})
WITNESS_VERIFIED = json.dumps({
    "schema": "ordax.owner-supervisor-first-poll/1",
    "stage": "git-remote-completed",
    "observedAt": "2026-12-13T00:00:00Z",
})
LINK_OFFLINE = "schema=ordax.link-state-summary/1\nstate=no-wifi-interface\n"


def _evidence(witness=WITNESS_PENDING, link=LINK_OFFLINE):
    return {"supervisor_boot_witness": witness,
            "link_state_summary": link}


def _evaluate(log=GOOD_LOG, evidence=None, present=False, sha=SHA):
    return oobe.evaluate_oobe_markers(
        prove_boot, log, sha,
        _evidence() if evidence is None else evidence, present)


class ProveOobeMarkerTests(unittest.TestCase):
    def test_pending_witness_absent_receipt_and_broker_pass(self):
        markers = _evaluate()
        required = {name: m for name, m in markers.items() if m["required"]}
        self.assertTrue(required)
        for name, marker in required.items():
            self.assertEqual(marker["status"], "pass", name)
        self.assertEqual(
            markers["first_run_pending_witnessed"]["code"],
            "supervisor-witness-first-run-pending")
        self.assertEqual(
            markers["first_run_receipt_absent_after_boot"]["code"],
            "first-run-receipt-absent")
        self.assertEqual(
            markers["offline_first_run_journey_available"]["code"],
            "broker-link-state-no-wifi-interface")

    def test_seeded_image_witness_stage_fails_by_name(self):
        # A desktop (seeded) boot produces exactly this evidence; the
        # OOBE markers must refuse it, not reinterpret it.
        markers = _evaluate(evidence=_evidence(witness=WITNESS_VERIFIED),
                            present=True)
        pending = markers["first_run_pending_witnessed"]
        self.assertEqual(pending["status"], "fail")
        self.assertEqual(
            pending["code"], "supervisor-witness-stage-git-remote-completed")
        absent = markers["first_run_receipt_absent_after_boot"]
        self.assertEqual(absent["status"], "fail")
        self.assertEqual(
            absent["code"], "first-run-receipt-present-on-oobe-image")

    def test_missing_witness_fails_closed(self):
        markers = _evaluate(evidence=_evidence(witness=None))
        pending = markers["first_run_pending_witnessed"]
        self.assertEqual(pending["status"], "fail")
        self.assertEqual(
            pending["code"], "supervisor-witness-absent-or-invalid")

    def test_receipt_inspection_unavailable_fails_closed(self):
        markers = _evaluate(present=None)
        absent = markers["first_run_receipt_absent_after_boot"]
        self.assertEqual(absent["status"], "fail")
        self.assertEqual(
            absent["code"], "first-run-receipt-inspection-unavailable")

    def test_fatal_surface_token_fails_the_shared_chain(self):
        markers = _evaluate(
            log=GOOD_LOG + "\nsurface-web-process-terminated\n")
        self.assertEqual(
            markers["surface_not_failed_in_window"]["status"], "fail")

    def test_offline_journey_needs_broker_evidence(self):
        markers = _evaluate(evidence=_evidence(link=None))
        journey = markers["offline_first_run_journey_available"]
        self.assertEqual(journey["status"], "fail")
        self.assertEqual(journey["code"], "broker-evidence-not-persisted")
        markers = _evaluate(evidence=_evidence(
            link="schema=ordax.link-state-summary/1\nstate=bogus\n"))
        self.assertEqual(
            markers["offline_first_run_journey_available"]["status"],
            "fail")

    def test_wrong_commit_fails_shared_chain(self):
        markers = _evaluate(sha="c" * 40)
        self.assertEqual(markers["source_commit_exact"]["status"], "fail")
        self.assertEqual(
            markers["local_checkout_main_clean"]["status"], "fail")


class ProveOobeVariantPairingTests(unittest.TestCase):
    def _refusal_code(self, receipt_payload):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps(receipt_payload),
                               encoding="utf-8")
            with self.assertRaises(prove_boot.ProofError) as caught:
                oobe.prove_oobe(root / "absent.img", receipt, SHA,
                                root / "out.json", prove_boot=prove_boot)
            return caught.exception.code

    def test_seeded_receipt_is_refused_by_name(self):
        self.assertEqual(
            self._refusal_code({"first_run_seed": "completed"}),
            "image-not-oobe-variant")

    def test_receipt_without_variant_field_is_refused(self):
        # Pre-variant receipts are the desktop variant by definition.
        self.assertEqual(self._refusal_code({}), "image-not-oobe-variant")


class ProveOobeGateTests(unittest.TestCase):
    def _proof(self, **overrides):
        proof = {
            "$schema": oobe.OOBE_SCHEMA,
            "status": "pass",
            "source_commit": SHA,
            "variant": oobe.OOBE_VARIANT,
            "qemu_oobe_boot_proven": True,
            "markers": _evaluate(),
        }
        proof.update(overrides)
        return proof

    def _gate(self, proof):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / "image.img"
            image.write_bytes(b"x")
            proof_path = root / "proof.json"
            if proof is not None:
                proof_path.write_text(json.dumps(proof),
                                      encoding="utf-8")
            return oobe.gate(image, proof_path)

    def test_gate_passes_a_green_oobe_proof(self):
        self.assertEqual(self._gate(self._proof()), 0)

    def test_gate_fails_a_failed_proof(self):
        self.assertEqual(self._gate(self._proof(status="fail")), 1)

    def test_gate_refuses_the_desktop_proof_claim(self):
        self.assertEqual(
            self._gate(self._proof(
                **{"$schema": prove_boot.PROOF_SCHEMA})), 1)
        self.assertEqual(self._gate(self._proof(variant="completed")), 1)

    def test_gate_fails_when_a_required_marker_failed(self):
        proof = self._proof()
        proof["markers"]["first_run_pending_witnessed"] = {
            "status": "fail",
            "code": "supervisor-witness-absent-or-invalid",
            "required": True,
        }
        self.assertEqual(self._gate(proof), 1)

    def test_gate_skips_without_an_image(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(
                oobe.gate(root / "absent.img", root / "proof.json"), 0)

    def test_gate_fails_when_proof_file_is_missing(self):
        self.assertEqual(self._gate(None), 1)


if __name__ == "__main__":
    unittest.main()

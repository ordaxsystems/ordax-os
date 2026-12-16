from pathlib import Path
import unittest
try:
    from area_workflow import workflow_text
except ImportError:  # run as tests.<module>
    from tests.area_workflow import workflow_text

ROOT = Path(__file__).resolve().parents[1]
PREFLIGHT_SCRIPT = ROOT / "tools/release-signing/windows/Preflight-PortableV4-Canonical.ps1"
PREPARE_SCRIPT = ROOT / "tools/release-signing/windows/3-Prepare-PortableV4-SigningHandoff.ps1"
SIGN_SCRIPT = ROOT / "tools/release-signing/windows/4-Sign-Initial-OrdaXRelease.ps1"
VERIFY_SCRIPT = ROOT / "tools/release-signing/windows/5-Verify-PortableV4-SignedHandoff.ps1"
MATERIALIZE_SCRIPT = ROOT / "tools/release-signing/windows/6-Materialize-Verify-PortableV4-Canonical.ps1"
PROOF_SCRIPT = ROOT / "tools/release-signing/windows/7-Verify-PortableV4-Canonical-Proof.ps1"
SIGN_CMD = ROOT / "tools/release-signing/windows/4-Sign-Initial-OrdaXRelease.cmd"
VERIFY_CMD = ROOT / "tools/release-signing/windows/5-Verify-PortableV4-SignedHandoff.cmd"
MATERIALIZE_CMD = ROOT / "tools/release-signing/windows/6-Materialize-Verify-PortableV4-Canonical.cmd"
PROOF_CMD = ROOT / "tools/release-signing/windows/7-Verify-PortableV4-Canonical-Proof.cmd"
SIGNING_WORKFLOW = workflow_text("release-signing")
SIGNING_DOC = ROOT / "docs/RELEASE-SIGNING.md"
BUNDLE_DOC = ROOT / "docs/RELEASE-BUNDLE.md"
PIPELINE_DOC = ROOT / "docs/RELEASE-PIPELINE.md"
HANDOFF_CONTRACT = ROOT / "docs/contracts/portable-v4-signing-handoff.json"


class ReleaseV4SigningRunbookTests(unittest.TestCase):
    def test_canonical_v4_operator_preflight_is_read_only_and_stable_url_only(self):
        script = PREFLIGHT_SCRIPT.read_text(encoding="utf-8")
        for marker in (
            "PORTABLE_V4_CANONICAL_OPERATOR_PREFLIGHT=PASS",
            "PRIVATE_KEY_CONTENT_READ_BY_PREFLIGHT=NO",
            "SIGNATURE_CREATED=NO",
            "RELEASE_PUBLISHED=NO",
            "RELEASE_ACTIVATED=NO",
            "PHYSICAL_TARGET_SELECTED=NO",
            "PHYSICAL_WRITE_AUTHORIZED=NO",
            "PHYSICAL_WRITE_PERFORMED=NO",
            "stable public HTTPS URL without credentials, query or fragment",
            "prototype-ordax.release-trust/1",
            "prototype-ordax.local-ai-source-lock/1",
            "prototype-ordax.canonical-v4-operator-artifact/1",
            "OPERATOR_RECEIPTS_MATCH_SOURCE_COMMIT=YES",
            "OPERATOR_RECEIPT_BYTES_REVERIFIED=YES",
            "SystemReceiptPath",
            "SurfaceReceiptPath",
            "LocalAiReceiptPath",
            "Get-FileHash",
        ):
            self.assertIn(marker, script)
        self.assertNotIn("ordax-release-signing.exe sign", script)
        self.assertNotIn("materialize-portable-v4", script)
        self.assertNotIn("activate-exact", script)
        self.assertNotIn("PhysicalDrive", script)
        self.assertNotIn("Get-Content -LiteralPath $PrivateKeyPath", script)
        self.assertIn("operator receipt source commit does not match SourceCommit", script)

    def test_public_v4_handoff_preparer_never_accepts_private_material(self):
        script = PREPARE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("--manifest-schema', '4'", script)
        self.assertIn("system.erofs,native-surface-runtime.erofs,local-ai-runtime.erofs", script)
        self.assertIn("Copy-VerifiedFile", script)
        self.assertIn("PRIVATE_KEY_INCLUDED=NO", script)
        self.assertIn("RELEASE_PUBLISHED=NO", script)
        self.assertIn("RELEASE_ACTIVATED=NO", script)
        self.assertIn("PHYSICAL_WRITE_AUTHORIZED=NO", script)
        self.assertIn("must use HTTPS with no embedded credentials", script)
        self.assertNotIn("PrivateKeyPath", script)
        self.assertNotIn("ordax-release-private.pem", script)

    def test_windows_signing_runbook_is_manifest_v4_aware(self):
        script = SIGN_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("prototype-ordax.release-manifest/4", script)
        self.assertIn("prototype-ordax.release-manifest/5", script)
        self.assertIn("RELEASE_MANIFEST_SCHEMA=", script)
        self.assertIn("RELEASE_BOUND_ARTIFACTS=", script)
        self.assertIn("system.erofs, native-surface-runtime.erofs and local-ai-runtime.erofs", script)
        self.assertIn("Signing alone does not publish or activate a release and does not authorize physical media", script)
        self.assertNotIn("may be published with system.tar", script)

    def test_public_handoff_includes_official_release_agent_and_post_sign_verifier(self):
        script = PREPARE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("ReleaseAgentPath", script)
        self.assertIn("ordax-release-agent.exe", script)
        self.assertIn("5-Verify-PortableV4-SignedHandoff.ps1", script)
        self.assertIn("5-Verify-PortableV4-SignedHandoff.cmd", script)
        self.assertIn("6-Materialize-Verify-PortableV4-Canonical.ps1", script)
        self.assertIn("6-Materialize-Verify-PortableV4-Canonical.cmd", script)
        self.assertIn("Copy-VerifiedFile $ReleaseAgentPath", script)
        self.assertIn("Copy-VerifiedFile $MaterializeScriptPath", script)
        self.assertNotIn("PrivateKeyPath", script)

    def test_post_sign_verification_uses_agent_and_never_materializes_or_activates(self):
        script = VERIFY_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("verify-envelope", script)
        self.assertIn("SIGNED_PAYLOAD_MATCHES_MANIFEST_BYTES=YES", script)
        self.assertIn("LOCAL_ARTIFACTS_MATCH_SIGNED_MANIFEST=YES", script)
        self.assertIn("PORTABLE_MATERIALIZATION_PERFORMED=NO", script)
        self.assertIn("PHYSICAL_TARGET_SELECTED=NO", script)
        self.assertIn("PHYSICAL_WRITE_PERFORMED=NO", script)
        self.assertNotIn("materialize-portable-v4", script)
        self.assertNotIn("activate-exact", script)
        self.assertNotIn("install ", script)
        self.assertNotIn("PrivateKeyPath", script)

    def test_canonical_materialization_step_is_exact_non_activating_and_non_physical(self):
        script = MATERIALIZE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("materialize-portable-v4", script)
        self.assertIn("verify-portable-v4-exact", script)
        self.assertIn("ExpectedCommit must be an exact lowercase 40-hex Git commit.", script)
        self.assertIn("Materialization root must be empty", script)
        self.assertIn("stable public HTTPS URL without query or fragment", script)
        self.assertIn("prototype-ordax.portable-v4-canonical-materialization-verification/1", script)
        self.assertIn("canonical_envelope_url", script)
        self.assertIn("stable public HTTPS URL", script)
        self.assertIn("RELEASE_ACTIVATED=NO", script)
        self.assertIn("PHYSICAL_TARGET_SELECTED=NO", script)
        self.assertIn("PHYSICAL_WRITE_PERFORMED=NO", script)
        self.assertNotIn("activate-exact", script)
        self.assertNotIn("ordax-portable-state", script)
        self.assertNotIn("PhysicalDrive", script)
        self.assertNotIn("PrivateKeyPath", script)

    def test_canonical_proof_step_binds_signed_and_materialized_receipts(self):
        script = PROOF_SCRIPT.read_text(encoding="utf-8")
        for marker in (
            "prototype-ordax.portable-v4-signed-handoff-verification/1",
            "prototype-ordax.portable-v4-canonical-materialization-verification/1",
            "prototype-ordax.portable-v4-canonical-release-proof/1",
            "Signed and materialized manifest SHA-256 differ.",
            "Signed and materialized envelope SHA-256 differ.",
            "Signed and materialized artifact SHA-256 differ for",
            "PORTABLE_V4_CANONICAL_RELEASE_PROOF=PASS",
            "PHYSICAL_WRITE_AUTHORIZED=NO",
            "PHYSICAL_WRITE_PERFORMED=NO",
        ):
            self.assertIn(marker, script)
        self.assertNotIn("PrivateKeyPath", script)
        self.assertNotIn("activate-exact", script)
        self.assertNotIn("PhysicalDrive", script)
        self.assertNotIn("Invoke-WebRequest", script)

    def test_public_handoff_carries_canonical_proof_step(self):
        script = PREPARE_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("7-Verify-PortableV4-Canonical-Proof.ps1", script)
        self.assertIn("7-Verify-PortableV4-Canonical-Proof.cmd", script)
        self.assertIn("Copy-VerifiedFile $ProofScriptPath", script)
        self.assertIn("Copy-VerifiedFile $ProofLauncherPath", script)

    def test_windows_launchers_do_not_advertise_legacy_v1_publication(self):
        sign_cmd = SIGN_CMD.read_text(encoding="utf-8")
        verify_cmd = VERIFY_CMD.read_text(encoding="utf-8")
        materialize_cmd = MATERIALIZE_CMD.read_text(encoding="utf-8")
        proof_cmd = PROOF_CMD.read_text(encoding="utf-8")
        self.assertNotIn("system.tar", sign_cmd)
        self.assertIn("tres artefatos v4", sign_cmd)
        self.assertIn("5-Verify-PortableV4-SignedHandoff.cmd", sign_cmd)
        self.assertIn("NAO publica", verify_cmd)
        self.assertIn("NAO seleciona pendrive", verify_cmd)
        self.assertIn("NAO escreve midia fisica", verify_cmd)
        self.assertNotIn("ExecutionPolicy Bypass", materialize_cmd)
        self.assertIn("6-Materialize-Verify-PortableV4-Canonical.ps1", materialize_cmd)
        self.assertNotIn("ExecutionPolicy Bypass", proof_cmd)
        self.assertIn("7-Verify-PortableV4-Canonical-Proof.ps1", proof_cmd)

    def test_signing_tooling_publishes_windows_release_agent_for_operator_verification(self):
        workflow = SIGNING_WORKFLOW
        self.assertIn("GOOS=windows GOARCH=amd64", workflow)
        self.assertIn("ordax-release-agent-windows-amd64.exe", workflow)
        self.assertIn("tools/release-signing/operator_receipt.py", workflow)
        self.assertIn("system-receipt.json", workflow)
        self.assertIn("surface-receipt.json", workflow)
        self.assertIn("local-ai-receipt.json", workflow)

    def test_signing_doc_describes_v4_ai_binding_and_canonical_boundary(self):
        text = SIGNING_DOC.read_text(encoding="utf-8")
        self.assertIn("For v4", text)
        self.assertIn("local-ai-runtime.erofs", text)
        self.assertIn("ordax.local-ai/1", text)
        self.assertIn("operator-controlled canonical sequence outside Git", text)
        self.assertIn("6-Materialize-Verify-PortableV4-Canonical.ps1", text)
        self.assertIn("does not authorize publication, activation or physical-media writes", text)

    def test_signing_handoff_contract_keeps_pre_publication_boundary_explicit(self):
        import json
        contract = json.loads(HANDOFF_CONTRACT.read_text(encoding="utf-8"))
        self.assertEqual(
            contract["$schema"],
            "prototype-ordax.portable-v4-signing-handoff-contract/1",
        )
        self.assertEqual(
            contract["post_sign_verification_receipt_schema"],
            "prototype-ordax.portable-v4-signed-handoff-verification/1",
        )
        self.assertEqual(
            contract["operator_artifact_receipt_schema"],
            "prototype-ordax.canonical-v4-operator-artifact/1",
        )
        operator_boundary = contract["operator_input_boundary"]
        self.assertTrue(operator_boundary["receipt_required_for_each_manual_builder"])
        self.assertTrue(operator_boundary["same_source_commit_required"])
        self.assertTrue(operator_boundary["preflight_rehashes_artifact_bytes"])
        self.assertTrue(operator_boundary["preflight_rechecks_artifact_sizes"])
        self.assertTrue(operator_boundary["local_ai_source_lock_bound_by_receipt"])
        self.assertFalse(operator_boundary["publication_performed"])
        self.assertFalse(operator_boundary["signing_performed"])
        self.assertFalse(operator_boundary["physical_write_authorized"])
        self.assertFalse(operator_boundary["physical_write_performed"])
        self.assertEqual(
            [artifact["name"] for artifact in contract["canonical_artifacts"]],
            ["system.erofs", "native-surface-runtime.erofs", "local-ai-runtime.erofs"],
        )
        self.assertTrue(contract["sign_boundary"]["canonical_private_key_external_to_handoff"])
        self.assertTrue(contract["post_sign_verify_boundary"]["official_release_agent_verify_envelope_required"])
        self.assertFalse(contract["post_sign_verify_boundary"]["portable_materialization_performed"])
        self.assertFalse(contract["post_sign_verify_boundary"]["publication_performed"])
        self.assertFalse(contract["post_sign_verify_boundary"]["activation_performed"])
        self.assertFalse(contract["post_sign_verify_boundary"]["physical_write_performed"])
        self.assertEqual(
            contract["canonical_materialization_receipt_schema"],
            "prototype-ordax.portable-v4-canonical-materialization-verification/1",
        )
        self.assertTrue(contract["canonical_materialization_boundary"]["official_release_agent_materialize_portable_v4_required"])
        self.assertTrue(contract["canonical_materialization_boundary"]["official_release_agent_verify_portable_v4_exact_required"])
        self.assertEqual(
            contract["canonical_materialization_boundary"]["canonical_materialization_ci_workflow"],
            ".github/workflows/canonical-v4-materialization.yml",
        )
        self.assertTrue(contract["canonical_materialization_boundary"]["canonical_materialization_ci_uses_exact_source_commit"])
        self.assertTrue(contract["canonical_materialization_boundary"]["canonical_materialization_ci_receipt_schema_matches_local_step"])
        self.assertFalse(contract["canonical_materialization_boundary"]["release_activated"])
        self.assertFalse(contract["canonical_materialization_boundary"]["physical_target_selection_performed"])
        self.assertFalse(contract["canonical_materialization_boundary"]["physical_write_performed"])
        self.assertTrue(contract["next_boundary"]["release_agent_materialize_portable_v4_required"])
        self.assertTrue(contract["next_boundary"]["release_agent_verify_portable_v4_exact_required"])
        self.assertTrue(contract["next_boundary"]["canonical_materialization_step_implemented"])
        self.assertEqual(
            contract["canonical_release_proof_receipt_schema"],
            "prototype-ordax.portable-v4-canonical-release-proof/1",
        )
        self.assertTrue(contract["canonical_release_proof_boundary"]["signed_handoff_receipt_required"])
        self.assertTrue(contract["canonical_release_proof_boundary"]["canonical_materialization_receipt_required"])
        self.assertTrue(contract["canonical_release_proof_boundary"]["canonical_envelope_url_required"])
        self.assertFalse(contract["canonical_release_proof_boundary"]["release_activated"])
        self.assertFalse(contract["canonical_release_proof_boundary"]["physical_write_authorized"])
        self.assertFalse(contract["canonical_release_proof_boundary"]["physical_write_performed"])
        self.assertTrue(contract["next_boundary"]["canonical_proof_step_implemented"])
        self.assertTrue(contract["next_boundary"]["physical_media_authority_separate"])
        distribution = contract["physical_media_distribution"]
        self.assertEqual(distribution["status"], "deferred-proposal-only")
        self.assertEqual(
            distribution["proposal"],
            "docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md",
        )
        self.assertFalse(distribution["complete_image_available"])
        self.assertFalse(distribution["physical_write_authorized"])
        self.assertFalse(distribution["physical_write_performed"])


    def test_bundle_and_pipeline_identify_v4_as_mvp_path(self):
        bundle = BUNDLE_DOC.read_text(encoding="utf-8")
        pipeline = PIPELINE_DOC.read_text(encoding="utf-8")
        for text in (bundle, pipeline):
            self.assertIn("system.erofs", text)
            self.assertIn("native-surface-runtime.erofs", text)
            self.assertIn("local-ai-runtime.erofs", text)
            self.assertIn("release-manifest/4", text)
        self.assertIn("materialize-portable-v4", pipeline)
        self.assertIn("verify-portable-v4-exact", pipeline)
        self.assertIn("physical media distribution is deferred by ADR-032", pipeline)


if __name__ == "__main__":
    unittest.main()

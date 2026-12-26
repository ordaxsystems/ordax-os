from pathlib import Path
import unittest
try:
    from area_workflow import workflow_text
except ImportError:  # run as tests.<module>
    from tests.area_workflow import workflow_text

ROOT = Path(__file__).resolve().parents[1]
INITIALIZER = (ROOT / "tools/release-signing/windows/Initialize-OrdaXReleaseTrust.ps1").read_text(encoding="utf-8")
FINALIZER = (ROOT / "tools/release-signing/windows/Complete-OrdaXReleaseTrust.ps1").read_text(encoding="utf-8")
TOOLKIT = workflow_text("windows-release-trust-toolkit")
PREFLIGHT_WRAPPER = (ROOT / "tools/release-signing/windows/1-Verify-OrdaXTrustToolkit.cmd").read_text(encoding="utf-8")
INITIALIZER_WRAPPER = (ROOT / "tools/release-signing/windows/2-Initialize-OrdaXTrust.cmd").read_text(encoding="utf-8")


class ReleaseTrustSourceBindingTests(unittest.TestCase):
    def test_read_only_preflight_precedes_key_generation(self):
        self.assertIn("[switch]$PreflightOnly", INITIALIZER)
        self.assertIn("if ($PreflightOnly)", INITIALIZER)
        self.assertIn("TOOLKIT_TRUST_PREFLIGHT=PASS", INITIALIZER)
        self.assertIn("PRIVATE_KEY_TOUCHED=NO", INITIALIZER)
        self.assertIn("FILESYSTEM_MUTATION=NO", INITIALIZER)
        self.assertLess(INITIALIZER.index("if ($PreflightOnly)"), INITIALIZER.index("New-Item -ItemType Directory"))
        self.assertIn("-PreflightOnly", PREFLIGHT_WRAPPER)
        self.assertIn("Initialize-OrdaXReleaseTrust.ps1", PREFLIGHT_WRAPPER)
        self.assertIn("2-Initialize-OrdaXTrust.cmd", PREFLIGHT_WRAPPER)
        self.assertIn("Initialize-OrdaXReleaseTrust.ps1", INITIALIZER_WRAPPER)
        self.assertIn("-GenerateKey", INITIALIZER_WRAPPER)

    def test_trust_toolkit_provenance_is_bound_to_main_and_exact_components(self):
        schema = "prototype-ordax.windows-release-trust-toolkit/1"
        self.assertIn(schema, INITIALIZER)
        self.assertIn(schema, FINALIZER)
        self.assertIn(schema, TOOLKIT)
        self.assertIn("source_repository = 'ordaxsystems/ordax-os'", TOOLKIT)
        self.assertIn("source_event = $env:GITHUB_EVENT_NAME", TOOLKIT)
        self.assertIn("source_ref = $env:GITHUB_REF", TOOLKIT)
        self.assertIn("source_commit = $env:GITHUB_SHA", TOOLKIT)
        self.assertIn("canonical_trust_ceremony_eligible", TOOLKIT)
        self.assertIn("release_signer_built = $true", TOOLKIT)
        self.assertIn("public_trust_policy_present", TOOLKIT)
        self.assertIn("private_key_excluded = $true", TOOLKIT)
        self.assertIn("release_signer = @{ sha256 = $signer }", TOOLKIT)
        self.assertIn("trust_initializer = @{ sha256 = $initializer }", TOOLKIT)
        self.assertIn("trust_recovery_finalizer = @{ sha256 = $finalizer }", TOOLKIT)

    def test_no_usb_writer_or_creator_dependency_in_trust_toolkit(self):
        for text in (INITIALIZER, FINALIZER, TOOLKIT):
            self.assertNotIn("creator", text.lower())
            self.assertNotIn("physical-write-authorization", text)
            self.assertNotIn("portable_writer", text)
            self.assertNotIn("ordax-creator", text.lower())

    def test_trust_scripts_require_only_trust_toolkit_prerequisites(self):
        for source in (INITIALIZER, FINALIZER):
            self.assertIn("$ToolkitProvenance.canonical_trust_prerequisites", source)
            self.assertIn("$TrustPrerequisites.release_signer_built -ne $true", source)
            self.assertIn("$TrustPrerequisites.public_trust_policy_present -ne $true", source)
            self.assertIn("$TrustPrerequisites.private_key_excluded -ne $true", source)
            self.assertNotIn("portable_runtime_v3", source)
            self.assertNotIn("portable_writer", source)
            self.assertNotIn("physical_authorization", source)

    def test_private_key_custody_and_source_identity_are_still_enforced(self):
        self.assertIn("The private key must be outside the downloaded toolkit/repository directory.", INITIALIZER)
        self.assertIn("Assert-PrivateOutsideToolkit $PrimaryPrivateKeyPath", FINALIZER)
        self.assertIn("Assert-PrivateOutsideToolkit $RecoveredPrivateKeyPath", FINALIZER)
        self.assertIn("$InitialSourceCommit -ne $ToolkitSourceCommit", FINALIZER)
        self.assertIn("[string]$ProofManifest.source_commit -ne $ToolkitSourceCommit", FINALIZER)
        self.assertIn("[string]$ProofManifest.release_id -ne $ToolkitSourceCommit", FINALIZER)


if __name__ == "__main__":
    unittest.main()

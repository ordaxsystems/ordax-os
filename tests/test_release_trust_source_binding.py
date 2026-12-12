from pathlib import Path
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


def test_read_only_preflight_precedes_key_generation():
    assert "[switch]$PreflightOnly" in INITIALIZER
    assert "if ($PreflightOnly)" in INITIALIZER
    assert "TOOLKIT_TRUST_PREFLIGHT=PASS" in INITIALIZER
    assert "PRIVATE_KEY_TOUCHED=NO" in INITIALIZER
    assert "FILESYSTEM_MUTATION=NO" in INITIALIZER
    assert INITIALIZER.index("if ($PreflightOnly)") < INITIALIZER.index("New-Item -ItemType Directory")
    assert "-PreflightOnly" in PREFLIGHT_WRAPPER
    assert "Initialize-OrdaXReleaseTrust.ps1" in PREFLIGHT_WRAPPER
    assert "2-Initialize-OrdaXTrust.cmd" in PREFLIGHT_WRAPPER
    assert "Initialize-OrdaXReleaseTrust.ps1" in INITIALIZER_WRAPPER
    assert "-GenerateKey" in INITIALIZER_WRAPPER


def test_trust_toolkit_provenance_is_bound_to_main_and_exact_components():
    schema = "prototype-ordax.windows-release-trust-toolkit/1"
    assert schema in INITIALIZER and schema in FINALIZER
    assert schema in TOOLKIT
    assert "source_repository = 'ordaxsystems/ordax-os'" in TOOLKIT
    assert "source_event = $env:GITHUB_EVENT_NAME" in TOOLKIT
    assert "source_ref = $env:GITHUB_REF" in TOOLKIT
    assert "source_commit = $env:GITHUB_SHA" in TOOLKIT
    assert "canonical_trust_ceremony_eligible" in TOOLKIT
    assert "release_signer_built = $true" in TOOLKIT
    assert "public_trust_policy_present" in TOOLKIT
    assert "private_key_excluded = $true" in TOOLKIT
    assert "release_signer = @{ sha256 = $signer }" in TOOLKIT
    assert "trust_initializer = @{ sha256 = $initializer }" in TOOLKIT
    assert "trust_recovery_finalizer = @{ sha256 = $finalizer }" in TOOLKIT


def test_no_usb_writer_or_creator_dependency_in_trust_toolkit():
    for text in (INITIALIZER, FINALIZER, TOOLKIT):
        assert "creator" not in text.lower()
        assert "physical-write-authorization" not in text
        assert "portable_writer" not in text
        assert "ordax-creator" not in text.lower()


def test_trust_scripts_require_only_trust_toolkit_prerequisites():
    for source in (INITIALIZER, FINALIZER):
        assert "$ToolkitProvenance.canonical_trust_prerequisites" in source
        assert "$TrustPrerequisites.release_signer_built -ne $true" in source
        assert "$TrustPrerequisites.public_trust_policy_present -ne $true" in source
        assert "$TrustPrerequisites.private_key_excluded -ne $true" in source
        assert "portable_runtime_v3" not in source
        assert "portable_writer" not in source
        assert "physical_authorization" not in source


def test_private_key_custody_and_source_identity_are_still_enforced():
    assert "The private key must be outside the downloaded toolkit/repository directory." in INITIALIZER
    assert "Assert-PrivateOutsideToolkit $PrimaryPrivateKeyPath" in FINALIZER
    assert "Assert-PrivateOutsideToolkit $RecoveredPrivateKeyPath" in FINALIZER
    assert "$InitialSourceCommit -ne $ToolkitSourceCommit" in FINALIZER
    assert "[string]$ProofManifest.source_commit -ne $ToolkitSourceCommit" in FINALIZER
    assert "[string]$ProofManifest.release_id -ne $ToolkitSourceCommit" in FINALIZER

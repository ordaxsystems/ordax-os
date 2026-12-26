from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CEREMONY = (ROOT / "docs/RELEASE-TRUST-CEREMONY.md").read_text(encoding="utf-8")
PROMOTER = (ROOT / "tools/release-signing/promote_public_trust.py").read_text(encoding="utf-8")


class ReleaseTrustCeremonyFreshnessTests(unittest.TestCase):
    def test_public_trust_promotion_keeps_physical_write_fail_closed(self):
        section = CEREMONY.split("## Public-anchor promotion", 1)[1].split("## CI signing", 1)[0]
        self.assertIn("MINIMAL_BOOTSTRAP_ALL_ARTIFACTS_RESOLVED=YES", section)
        self.assertIn("Physical media writing is a separate, deferred distribution proposal.", section)
        self.assertIn("PHYSICAL_WRITE_ALLOWED=NO", section)
        self.assertIn("It is not an authorization to write physical media.", section)

    def test_ceremony_matches_promoter_gate_semantics(self):
        self.assertIn('gates["minimal_bootstrap_resolved"] = True', PROMOTER)
        self.assertIn('"physical_write_allowed": False', PROMOTER)

    def test_ceremony_requires_one_provenance_bound_windows_toolkit(self):
        required = CEREMONY.split("## Required local ceremony", 1)[1].split("## Independent public derivation", 1)[0]
        self.assertIn("2-Initialize-OrdaXTrust.cmd", required)
        self.assertIn("prototype-ordax.windows-release-trust-toolkit/1", required)
        self.assertIn("source_commit", required)
        self.assertIn("40 lowercase hexadecimal characters", required)
        self.assertIn("SHA-256 of `ordax-release-signing.exe` matches the toolkit provenance", required)
        self.assertIn("SHA-256 of `Initialize-OrdaXReleaseTrust.ps1` matches the toolkit provenance", required)
        self.assertIn("do not mix files from different toolkit runs", required)
        self.assertIn("placeholder commit", required)

    def test_public_trust_promotion_uses_single_zip_for_check_and_apply(self):
        section = CEREMONY.split("## Public-anchor promotion", 1)[1].split("## CI signing", 1)[0]
        self.assertEqual(section.count("--promotion-zip"), 2)
        self.assertNotIn("--promotion-dir", section)
        self.assertIn("OrdaX-Public-Trust-Handoff.zip", section)
        self.assertIn("manual extraction is not required", section)

    def test_rotation_docs_match_implemented_but_not_activated_boundary(self):
        section = CEREMONY.split("## Rotation", 1)[1].split("Current fail-closed state", 1)[0]
        self.assertIn("signed trust-transition protocol v1 is now implemented and CI-proven", section)
        self.assertIn("Stateful device activation", section)
        self.assertIn("production rotation is not yet complete", section)


if __name__ == "__main__":
    unittest.main()

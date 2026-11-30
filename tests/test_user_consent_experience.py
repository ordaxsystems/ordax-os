"""UX consent rules stay separate from signing and system capabilities."""
from pathlib import Path
import json
import unittest

ROOT = Path(__file__).resolve().parents[1]
UX = ROOT / "docs/contracts/user-consent-experience.json"


class UserConsentExperienceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads(UX.read_text(encoding="utf-8"))

    def test_policy_has_no_retired_media_writer_or_native_installer_authority(self):
        policy = self.policy
        self.assertEqual(policy["$schema"], "prototype-ordax.user-consent-experience/1")
        self.assertEqual(policy["status"], "ux-policy-only-not-an-authorization-or-signing-authority")
        self.assertEqual(
            policy["authority_references"],
            {
                "account_terms_and_privacy": "docs/contracts/public-legal-readiness.json",
                "account_registration_receipt": "identity-provider-server-owned-versioned-legal-receipt",
            },
        )
        self.assertNotIn("creator_portable_usb", policy)
        self.assertNotIn("native_installation", policy)
        self.assertFalse((ROOT / "docs/contracts/physical-write-authorization.json").exists())
        self.assertFalse((ROOT / "docs/contracts/native-installation.json").exists())
        self.assertTrue((ROOT / "docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md").is_file())

    def test_registration_and_login_keep_one_versioned_terms_decision(self):
        self.assertEqual(self.policy["account_registration"]["legal_acceptance_control_count"], 1)
        self.assertTrue(self.policy["account_registration"]["acceptance_receipt_server_authoritative"])
        self.assertEqual(self.policy["account_login"]["legal_acceptance_control_count"], 0)
        self.assertTrue(self.policy["account_login"]["no_duplicate_registration_receipt_on_login"])

    def test_plugin_login_reuses_account_without_granting_all_app_scopes(self):
        plugin = self.policy["plugin"]
        self.assertEqual(plugin["legal_acceptance_control_count"], 0)
        self.assertEqual(plugin["logged_in"], "use-authorized-ordax-account-session")
        self.assertTrue(plugin["no_new_legal_receipt_during_plugin_login"])
        self.assertEqual(
            plugin["external_app_data_scopes"],
            "request_separate_scoped_authorization_only_when_not_already_granted",
        )
        self.assertTrue(plugin["login_does_not_imply_unlimited_external_app_permissions"])


if __name__ == "__main__":
    unittest.main()

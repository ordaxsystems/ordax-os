"""The UX consent SSOT must not become a disk-write authority."""
import json
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
USER_CONSENT="docs/contracts/user-consent-experience.json"
class UserConsentContractConsumersTests(unittest.TestCase):
 def test_account_reuses_existing_consent_ux_contract(self):
  source=json.loads((ROOT/USER_CONSENT).read_text(encoding="utf-8"))
  self.assertEqual(source["$schema"],"prototype-ordax.user-consent-experience/1")
  legal=json.loads((ROOT/"docs/contracts/public-legal-readiness.json").read_text(encoding="utf-8"))
  self.assertEqual(legal["user_consent_contract"],USER_CONSENT)
  self.assertNotIn("creator_portable_usb",source)
  self.assertNotIn("native_installation",source)
 def test_ux_does_not_grant_or_authorize_media_mutation(self):
  source=json.loads((ROOT/USER_CONSENT).read_text(encoding="utf-8"))
  self.assertNotIn("physical_write_authorization",source)
  self.assertNotIn("native_installation",source)
  self.assertFalse((ROOT/"docs/contracts/native-installation.json").exists())
  self.assertFalse((ROOT/"docs/contracts/physical-write-authorization.json").exists())
if __name__=="__main__": unittest.main()

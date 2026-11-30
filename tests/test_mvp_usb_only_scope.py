#!/usr/bin/env python3
"""The public USB mode is not advertised without a complete official image."""
import json
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
class MVPUSBOnlyScopeTests(unittest.TestCase):
 def test_public_distribution_remains_usb_only_but_unavailable(self):
  profiles=json.loads((ROOT/"docs/contracts/distribution-profiles.json").read_text(encoding="utf-8"))
  stable=profiles["profiles"]["stable-mvp"]
  self.assertEqual(stable["mvp_execution_mode"],"usb-only")
  self.assertFalse(stable.get("native_install_capability_enabled",False))
  self.assertFalse(stable.get("internal_disk_destructive_write_allowed",False))
  self.assertFalse(stable.get("dual_boot_available",False))
  self.assertFalse((ROOT/"docs/contracts/native-installation.json").exists())
  self.assertFalse((ROOT/"creator").exists())
  self.assertFalse((ROOT/"tools/creator").exists())
 def test_future_image_is_only_a_proposal(self):
  proposal=(ROOT/"docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md").read_text(encoding="utf-8")
  self.assertIn("PROPOSTA FUTURA",proposal)
  self.assertIn("Rufus",proposal)
  self.assertIn("A imagem",proposal)
  self.assertFalse((ROOT/".github/workflows/windows-prototype-toolkit.yml").exists())
  self.assertFalse((ROOT/".github/workflows/creator-owner-dev-git.yml").exists())
 def test_supervisor_remains_the_only_runtime_update_owner(self):
  profiles=json.loads((ROOT/"docs/contracts/distribution-profiles.json").read_text(encoding="utf-8"))
  self.assertEqual(profiles["profiles"]["owner-development"]["runtime_update_owner"],"system/supervisor")
  self.assertEqual(profiles["profiles"]["stable-mvp"]["staged_release_health_owner"],"system/supervisor")
  self.assertTrue((ROOT/"system/supervisor").is_file())
 def test_root_and_account_routes_remain_separate(self):
  contract=json.loads((ROOT/"docs/contracts/public-site.json").read_text(encoding="utf-8"))
  self.assertEqual(contract["routes"]["landing"],"/")
  self.assertEqual(contract["routes"]["account"],"/conta/")
  self.assertFalse(contract["product_distribution"]["authenticated_workspace_may_replace_landing"])
  self.assertFalse(contract["account_area"]["public_root_may_render_authenticated_workspace"])
  self.assertTrue(contract["account_area"]["ordax_web_is_separate_product_mode"])
 def test_monetization_is_prepared_but_not_defined(self):
  foundation=json.loads((ROOT/"docs/contracts/foundation.json").read_text(encoding="utf-8"))
  plans=foundation["plans"]
  self.assertFalse(plans["billing_implemented"])
  self.assertFalse(plans["pricing_defined"])
  self.assertFalse(plans["commercial_tiers_defined"])
  self.assertFalse(plans["commercial_device_limit_defined"])
  self.assertFalse(plans["second_device_fee_policy_defined"])
  self.assertTrue(plans["entitlement_architecture_prepared"])
if __name__=="__main__": unittest.main()

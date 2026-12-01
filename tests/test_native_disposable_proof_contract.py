#!/usr/bin/env python3
"""Native disk installation is deferred and has no active writer."""
import json
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
class NativeInstallerRetirementTests(unittest.TestCase):
 def test_native_install_contracts_and_writer_are_absent(self):
  self.assertFalse((ROOT/"docs/contracts/native-installation.json").exists())
  self.assertFalse((ROOT/"system/adapters/native/native-install-targets.mjs").exists())
  self.assertFalse((ROOT/"system/contracts/native-install-targets.mjs").exists())
  self.assertFalse((ROOT/"system/surface/runtime/native_install_broker.sh").exists())
  self.assertFalse((ROOT/"tools/creator").exists())
 def test_native_boot_is_reference_only_and_not_an_installation_claim(self):
  boot=json.loads((ROOT/"docs/contracts/native-boot.json").read_text(encoding="utf-8"))
  self.assertFalse(boot["physical_write_authorized"])
  self.assertEqual(boot["proof_state"]["physical_native_boot_proof"],"pending")
  self.assertFalse(boot["initramfs"]["physical_write_authorized"])
  self.assertEqual(boot["distribution_writer"],"none-retired")
  esp=json.loads((ROOT/"docs/contracts/native-esp.json").read_text(encoding="utf-8"))
  self.assertEqual(esp["distribution_writer"],"none-retired")
 def test_future_distribution_requires_a_complete_signed_image(self):
  proposal=(ROOT/"docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md").read_text(encoding="utf-8")
  self.assertIn("PROPOSTA FUTURA",proposal)
  self.assertIn("assinatura",proposal.lower())
  self.assertFalse((ROOT/".github/workflows/windows-prototype-toolkit.yml").exists())
if __name__=="__main__": unittest.main()

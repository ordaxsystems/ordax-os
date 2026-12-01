#!/usr/bin/env python3
"""Bootstrap media is not a completed distribution image or writer path."""
import json
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
class PhysicalMediaContractTests(unittest.TestCase):
 def test_bootstrap_seed_is_distinct_from_future_full_image(self):
  media=json.loads((ROOT/"docs/contracts/physical-media.json").read_text(encoding="utf-8"))
  self.assertFalse(media.get("physical_write_authorized",False))
  self.assertFalse((ROOT/"docs/contracts/physical-prepared-media.json").exists())
  proposal=(ROOT/"docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md").read_text(encoding="utf-8")
  self.assertIn("seed",proposal.lower())
  self.assertIn("instalação completa",proposal.lower())
  self.assertIn("não deve ser anunciado",proposal.lower())
 def test_no_active_ordax_media_writer_or_authorization_contract(self):
  self.assertFalse((ROOT/"tools/creator").exists())
  self.assertFalse((ROOT/"creator").exists())
  self.assertFalse((ROOT/"docs/contracts/physical-write-authorization.json").exists())
  self.assertFalse((ROOT/".github/workflows/physical-write-promotion.yml").exists())
  self.assertFalse((ROOT/".github/workflows/creator-physical-publisher.yml").exists())
 def test_supervisor_remains_the_update_and_recovery_authority(self):
  profiles=json.loads((ROOT/"docs/contracts/distribution-profiles.json").read_text(encoding="utf-8"))
  self.assertEqual(profiles["profiles"]["owner-development"]["runtime_update_owner"],"system/supervisor")
  self.assertEqual(profiles["profiles"]["stable-mvp"]["staged_release_health_owner"],"system/supervisor")
if __name__=="__main__": unittest.main()

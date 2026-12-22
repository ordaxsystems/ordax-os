import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "system" / "surface" / "runtime" / "native_account_gateway.py"
sys.path.insert(0, str(MODULE.parent))
CONTRACT = ROOT / "docs" / "contracts" / "native-account-session.json"
GUIDE = ROOT / "docs" / "ACCOUNT-SYNC-AND-PLANS.md"

spec = importlib.util.spec_from_file_location("ordax_native_account_session_contract", MODULE)
gateway = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules[spec.name] = gateway
spec.loader.exec_module(gateway)


class NativeAccountSessionContractTests(unittest.TestCase):
    def test_registration_policy_cannot_block_native_surface_mount(self):
        source = (ROOT / "system/composition/native/main.mjs").read_text(encoding="utf-8")
        before_mount = source.split("const surface = mountSurface(", 1)[0]
        self.assertNotIn("await identityActions.refresh()", before_mount)
        connectivity = source.split("const resumeAccountConnectivity = async", 1)[1].split("\n  };", 1)[0]
        self.assertIn("await identityActions.refresh()", connectivity)
        self.assertLess(source.index("bootScreen.ready()"), source.index("void resumeAccountConnectivity().catch"))

    def test_contract_requires_memory_only_tokens_on_removable_media(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        invariants = contract["invariants"]
        self.assertEqual(contract["status"], "conditional-encrypted-passphrase-vault")
        self.assertFalse(invariants["provider_tokens_exposed_to_surface_javascript"])
        self.assertFalse(invariants["provider_tokens_synchronized"])
        self.assertFalse(invariants["access_token_persisted_plaintext"])
        self.assertFalse(invariants["refresh_token_persisted_plaintext"])
        self.assertEqual(invariants["session_survives_native_host_restart"], "when-kernel-user-keyring-available")
        self.assertEqual(invariants["session_survives_device_reboot"], "strong-local-passphrase-and-verified-online-gateway-only")
        self.assertTrue(invariants["legacy_plaintext_session_path_is_purged_on_start"])

    def test_source_has_no_plaintext_cookie_persistence_path(self):
        source = MODULE.read_text(encoding="utf-8")
        self.assertNotIn("_persist_session", source)
        self.assertNotIn("_load_session", source)
        self.assertNotIn("json.dump(", source)
        self.assertIn("_purge_legacy_plaintext_session", source)
        self.assertIn("self._cookies: dict[str, str] = {}", source)

    def test_documented_native_session_does_not_claim_plaintext_disk_persistence(self):
        guide = GUIDE.read_text(encoding="utf-8")
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        section = guide.split("## Device-private account session", 1)[1]
        self.assertIn("sole owner of access/refresh cookies **in memory**", section)
        self.assertIn("full notebook reboot clears the kernel session", section)
        self.assertIn("cleanup-only and must never be loaded", section)
        self.assertIn("docs/contracts/native-account-session.json", section)
        self.assertEqual(contract["status"], "conditional-encrypted-passphrase-vault")
        self.assertNotIn("owns an OrdaX gateway session in private device state (mode `0600`)", section)

    def test_native_usb_gateway_targets_existing_approved_platform_endpoint(self):
        # Native-only client endpoint; this does NOT approve public signup,
        # migrate the provider authority, or change the memory-only session.
        endpoint = (ROOT / "system/services/account/gateway-base-url").read_text(
            encoding="utf-8"
        ).strip()
        self.assertEqual(
            endpoint,
            "https://jhfphsjptrpmtnzkpwud.supabase.co/functions/v1/ordax-account-gateway",
        )
        self.assertEqual(gateway._validated_base_url(endpoint), endpoint)
        self.assertNotIn("eobcxuyvhkvdmkbaihwh", endpoint)

    def test_short_pin_persistence_requires_hardware_backing_and_physical_proof(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        gate = contract["short_pin_reboot_gate"]
        self.assertFalse(gate["enabled"])
        required = set(gate["requires"])
        self.assertIn("hardware-backed-nonexportable-key", required)
        self.assertIn("device-local-pin-unlock-binding", required)
        self.assertIn("physical-removable-media-threat-proof", required)
        self.assertEqual(
            gate["pin_role"],
            "short-pin-only-with-future-hardware-backed-key-proof",
        )

    def test_conditional_vault_contract_matches_2110_policy(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        vault = contract["conditional_persistent_vault"]
        self.assertTrue(vault["enabled"])
        self.assertEqual(vault["minimum_local_passphrase_characters"], 16)
        self.assertEqual(
            vault["short_pin_policy"],
            "screen-lock-only-never-persist-refresh-on-copyable-usb",
        )
        self.assertEqual(vault["encrypted_path"], "/var/lib/ordax/account/session.vault")
        self.assertIn("AES-256-GCM", vault["cipher"])
        self.assertIn("scrypt N=65536", vault["kdf"])
        self.assertTrue(vault["fail_closed_on_unavailable_crypto"])
        self.assertTrue((ROOT / vault["owner"]).is_file())
        self.assertTrue((ROOT / vault["local_unlock_owner"]).is_file())

    def test_vault_constants_match_contract_across_owners(self):
        import re

        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        vault = contract["conditional_persistent_vault"]
        runtime = ROOT / "system" / "surface" / "runtime"
        vault_source = (runtime / "native_account_vault.py").read_text(encoding="utf-8")
        minimum = re.search(r"^VAULT_MIN_PASSPHRASE_CHARS = (\d+)$", vault_source, re.M)
        self.assertIsNotNone(minimum)
        self.assertEqual(int(minimum.group(1)), vault["minimum_local_passphrase_characters"])
        host_source = (runtime / "native_host_server.py").read_text(encoding="utf-8")
        vault_file = re.search(r'^ACCOUNT_VAULT_FILE = "([^"]+)"$', host_source, re.M)
        self.assertIsNotNone(vault_file)
        self.assertEqual(vault_file.group(1), vault["encrypted_path"])
        gateway_source = (runtime / "native_account_gateway.py").read_text(encoding="utf-8")
        self.assertIn("def unlock_local_session", gateway_source)
        self.assertIn("def clear_local_session_vault", gateway_source)
        self.assertIn(".unlock_local_session(", host_source)
        self.assertIn(".clear_local_session_vault()", host_source)

    def test_physical_proof_cannot_flip_without_receipt(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        vault = contract["conditional_persistent_vault"]
        receipt = str(vault.get("physical_proof_receipt", "")).strip()
        if vault["physical_proof"] == "pending":
            # No receipt may be claimed before the physical proof exists;
            # this branch must assert something instead of passing empty.
            self.assertEqual(receipt, "")
        else:
            # A flipped proof needs a real, repo-relative receipt file,
            # not just any non-empty string.
            receipt_path = Path(receipt)
            self.assertFalse(receipt_path.is_absolute(), receipt)
            self.assertNotIn("..", receipt_path.parts, receipt)
            self.assertTrue((ROOT / receipt_path).is_file(), receipt)

    def test_offline_and_legacy_invariants_stay_honest(self):
        contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
        invariants = contract["invariants"]
        self.assertFalse(invariants["offline_local_os_use_requires_cloud_session"])
        self.assertFalse(invariants["legacy_plaintext_session_path_is_loaded"])
        self.assertIn("silent-offline-cloud-authentication", contract["non_goals"])
        self.assertFalse(contract["legacy_cleanup"]["filesystem_links_followed"])
        self.assertEqual(contract["legacy_cleanup"]["purge_failure"], "fail-closed")


if __name__ == "__main__":
    unittest.main()

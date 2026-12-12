import importlib.util
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
spec = importlib.util.spec_from_file_location(
    "owner_local_accounts", RUNTIME / "owner_local_accounts.py"
)
accounts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(accounts)

OWNER_PIN = "135790"
MEMBER_PIN = "2468"


class OwnerLocalAccountsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / "accounts" / "local-accounts.json"

    def tearDown(self):
        self.tmp.cleanup()

    def create_owner(self):
        return accounts.create_account(self.state, "Washington Dono", OWNER_PIN)

    def create_member(self, name="Maria Família", pin=MEMBER_PIN):
        return accounts.create_account(
            self.state, name, pin, principal_pin=OWNER_PIN
        )

    def test_empty_state_lists_nothing_and_creates_no_file(self):
        self.assertEqual(
            accounts.list_accounts(self.state),
            {"accounts": [], "activeAccountId": None},
        )
        self.assertFalse(self.state.exists())

    def test_first_account_is_principal_active_and_state_is_0600(self):
        owner = self.create_owner()
        self.assertEqual(owner["id"], "washington-dono")
        self.assertEqual(owner["role"], "principal")
        self.assertTrue(owner["isPrincipal"])
        self.assertTrue(owner["isActive"])
        self.assertEqual(
            stat.S_IMODE(os.stat(self.state).st_mode), 0o600
        )
        raw = self.state.read_text(encoding="utf-8")
        self.assertNotIn(OWNER_PIN, raw)
        payload = json.loads(raw)
        self.assertEqual(payload["schema"], accounts.SCHEMA)
        record = payload["accounts"][0]["pin"]
        self.assertEqual(record["kdf"], "scrypt")
        self.assertEqual((record["n"], record["r"], record["p"]), (1 << 15, 8, 1))
        self.assertEqual(len(record["saltHex"]), 64)
        self.assertEqual(len(record["verifierHex"]), 64)

    def test_public_views_never_expose_pin_material(self):
        self.create_owner()
        member = self.create_member()
        for view in [member, *accounts.list_accounts(self.state)["accounts"]]:
            self.assertNotIn("pin", view)
            self.assertNotIn("saltHex", view)
            self.assertNotIn("verifierHex", view)

    def test_creating_member_requires_principal_pin(self):
        self.create_owner()
        for principal_pin in (None, "", "000000", MEMBER_PIN):
            with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
                accounts.create_account(
                    self.state, "Intruso", "9999", principal_pin=principal_pin
                )
            self.assertEqual(ctx.exception.reason, "principal_pin_required")
            self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(len(accounts.list_accounts(self.state)["accounts"]), 1)

    def test_duplicate_names_get_unique_ids_and_accents_fold(self):
        self.create_owner()
        first = self.create_member("João Silva")
        second = self.create_member("Joao Silva")
        self.assertEqual(first["id"], "joao-silva")
        self.assertEqual(second["id"], "joao-silva-2")
        self.assertEqual(first["role"], "member")
        self.assertFalse(first["isActive"])

    def test_switch_requires_target_pin_and_persists(self):
        owner = self.create_owner()
        member = self.create_member()
        with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
            accounts.switch_account(self.state, member["id"], OWNER_PIN)
        self.assertEqual(ctx.exception.reason, "invalid_pin")
        self.assertEqual(ctx.exception.status, 401)
        self.assertEqual(
            accounts.list_accounts(self.state)["activeAccountId"], owner["id"]
        )

        switched = accounts.switch_account(self.state, member["id"], MEMBER_PIN)
        self.assertTrue(switched["isActive"])
        listing = accounts.list_accounts(self.state)
        self.assertEqual(listing["activeAccountId"], member["id"])
        self.assertEqual(
            [a["id"] for a in listing["accounts"] if a["isActive"]],
            [member["id"]],
        )
        self.assertEqual(stat.S_IMODE(os.stat(self.state).st_mode), 0o600)

    def test_switch_unknown_account_is_404(self):
        self.create_owner()
        with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
            accounts.switch_account(self.state, "ninguem", MEMBER_PIN)
        self.assertEqual(ctx.exception.reason, "account_not_found")
        self.assertEqual(ctx.exception.status, 404)

    def test_principal_owner_can_never_be_removed(self):
        owner = self.create_owner()
        self.create_member()
        for pin in (OWNER_PIN, MEMBER_PIN, "0000"):
            with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
                accounts.remove_account(self.state, owner["id"], pin)
            self.assertEqual(ctx.exception.reason, "principal_protected")
            self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(len(accounts.list_accounts(self.state)["accounts"]), 2)

    def test_remove_member_with_own_pin_and_active_falls_back_to_owner(self):
        owner = self.create_owner()
        member = self.create_member()
        accounts.switch_account(self.state, member["id"], MEMBER_PIN)
        with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
            accounts.remove_account(self.state, member["id"], "0000")
        self.assertEqual(ctx.exception.reason, "invalid_pin")

        removed = accounts.remove_account(self.state, member["id"], MEMBER_PIN)
        self.assertEqual(removed["id"], member["id"])
        listing = accounts.list_accounts(self.state)
        self.assertEqual([a["id"] for a in listing["accounts"]], [owner["id"]])
        self.assertEqual(listing["activeAccountId"], owner["id"])

    def test_remove_member_with_principal_pin(self):
        self.create_owner()
        member = self.create_member()
        accounts.remove_account(self.state, member["id"], OWNER_PIN)
        self.assertEqual(len(accounts.list_accounts(self.state)["accounts"]), 1)

    def test_verify_account_pin(self):
        owner = self.create_owner()
        self.assertTrue(
            accounts.verify_account_pin(self.state, owner["id"], OWNER_PIN)
        )
        self.assertFalse(
            accounts.verify_account_pin(self.state, owner["id"], "000000")
        )
        self.assertFalse(
            accounts.verify_account_pin(self.state, "ninguem", OWNER_PIN)
        )
        self.assertFalse(accounts.verify_account_pin(self.state, owner["id"], None))

    def test_same_pin_gets_different_salts_and_verifiers(self):
        self.create_owner()
        self.create_member(pin=OWNER_PIN)
        payload = json.loads(self.state.read_text(encoding="utf-8"))
        first, second = (a["pin"] for a in payload["accounts"])
        self.assertNotEqual(first["saltHex"], second["saltHex"])
        self.assertNotEqual(first["verifierHex"], second["verifierHex"])

    def test_invalid_name_and_pin_format_are_rejected(self):
        for name in ("", "   ", None, 42, "x" * 65):
            with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
                accounts.create_account(self.state, name, OWNER_PIN)
            self.assertEqual(ctx.exception.reason, "invalid_display_name")
        for pin in ("", "123", None, 1234, "x" * 129, "12\x0034"):
            with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
                accounts.create_account(self.state, "Dono", pin)
            self.assertEqual(ctx.exception.reason, "invalid_pin_format")
        self.assertFalse(self.state.exists())

    def test_corrupt_state_is_reported_and_never_overwritten(self):
        self.state.parent.mkdir(parents=True)
        self.state.write_text("{not json", encoding="utf-8")
        for call in (
            lambda: accounts.list_accounts(self.state),
            lambda: accounts.create_account(self.state, "Dono", OWNER_PIN),
        ):
            with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
                call()
            self.assertEqual(ctx.exception.reason, "state_corrupt")
        self.assertEqual(self.state.read_text(encoding="utf-8"), "{not json")

    def test_tampered_state_without_principal_is_corrupt(self):
        self.create_owner()
        payload = json.loads(self.state.read_text(encoding="utf-8"))
        payload["accounts"][0]["role"] = "member"
        self.state.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
            accounts.list_accounts(self.state)
        self.assertEqual(ctx.exception.reason, "state_corrupt")

    def test_symlink_state_is_not_followed(self):
        target = Path(self.tmp.name) / "elsewhere.json"
        target.write_text("{}", encoding="utf-8")
        self.state.parent.mkdir(parents=True)
        self.state.symlink_to(target)
        with self.assertRaises(accounts.OwnerLocalAccountError) as ctx:
            accounts.list_accounts(self.state)
        self.assertEqual(ctx.exception.reason, "state_unreadable")

    def test_no_temp_files_left_behind(self):
        self.create_owner()
        self.create_member()
        names = sorted(p.name for p in self.state.parent.iterdir())
        self.assertEqual(
            names, ["local-accounts.json", "local-accounts.json.lock"]
        )
        self.assertEqual(
            stat.S_IMODE(os.stat(self.state.parent / names[1]).st_mode), 0o600
        )

    def test_removing_member_with_principal_pin_does_not_rate_limit_member(self):
        self.create_owner()
        for _ in range(6):
            member = self.create_member("Membro Repetido")
            accounts.remove_account(self.state, member["id"], OWNER_PIN)
        # The member PIN was never guessed; the recreated account (same
        # id) must not inherit rate-limit failures from principal removals.
        member = self.create_member("Membro Repetido")
        self.assertTrue(
            accounts.verify_account_pin(self.state, member["id"], MEMBER_PIN)
        )


if __name__ == "__main__":
    unittest.main()

"""Owner-local password vault: CRUD by origin, no master password, no leaks."""
from pathlib import Path
import importlib.util
import json
import os
import stat
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "browser_password_vault",
    ROOT / "system/surface/runtime/browser_password_vault.py",
)
vault = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = vault
spec.loader.exec_module(vault)

FAKE = "fake-test-password-not-real"


class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.join(self.tmp.name, "browser", "vault")
        self.store = vault.BrowserPasswordVault(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_crud_by_origin_and_upsert(self):
        meta = self.store.save("https://Example.com/", "dono@example.com", FAKE, "principal")
        self.assertEqual(meta["origin"], "https://example.com")
        self.assertNotIn("password", meta)
        again = self.store.save("https://example.com:443", "dono@example.com", FAKE + "2")
        self.assertEqual(again["id"], meta["id"])  # upsert, same entry
        self.store.save("https://outro.example.com", "dono", FAKE)
        self.assertEqual(len(self.store.list_entries()), 2)
        self.assertEqual(len(self.store.list_entries("https://example.com")), 1)
        revealed = self.store.reveal(meta["id"])
        self.assertEqual(revealed["password"], FAKE + "2")
        self.assertEqual(self.store.delete(meta["id"]), {"id": meta["id"], "deleted": True})
        self.assertEqual(len(self.store.list_entries()), 1)
        with self.assertRaises(vault.VaultError) as ctx:
            self.store.reveal(meta["id"])
        self.assertEqual(ctx.exception.code, "entry-not-found")

    def test_no_plaintext_on_disk_and_private_modes(self):
        self.store.save("https://example.com", "dono", FAKE)
        raw = Path(self.store.vault_path).read_bytes()
        self.assertNotIn(FAKE.encode(), raw)
        self.assertNotIn(b"dono", raw)
        self.assertEqual(stat.S_IMODE(os.stat(self.store.vault_path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.store.key_path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(self.root).st_mode), 0o700)
        status = self.store.status()
        self.assertFalse(status["masterPasswordRequired"])
        # A fresh instance (new host boot) reads it with no typed password.
        reopened = vault.BrowserPasswordVault(self.root)
        self.assertEqual(len(reopened.list_entries()), 1)

    def test_tamper_and_missing_key_are_honest_errors(self):
        self.store.save("https://example.com", "dono", FAKE)
        payload = json.loads(Path(self.store.vault_path).read_text())
        payload["ciphertext"] = payload["ciphertext"][:-4] + "AAAA"
        Path(self.store.vault_path).write_text(json.dumps(payload))
        with self.assertRaises(vault.VaultError) as ctx:
            self.store.list_entries()
        self.assertEqual(ctx.exception.code, "vault-unreadable")
        self.assertNotIn(FAKE, str(ctx.exception))

        other = vault.BrowserPasswordVault(os.path.join(self.tmp.name, "v2"))
        other.save("https://example.com", "dono", FAKE)
        os.unlink(other.key_path)
        with self.assertRaises(vault.VaultError) as ctx:
            other.list_entries()
        self.assertEqual(ctx.exception.code, "vault-key-missing")
        # Saving must not silently overwrite a keyless vault either.
        with self.assertRaises(vault.VaultError):
            other.save("https://example.com", "dono", FAKE)

    def test_origin_validation(self):
        for bad in (
            "example.com", "ftp://example.com", "https://user:pw@example.com",
            "https://example.com/login", "https://example.com/?x=1",
            "https://%31%32%37.0.0.1", "", None, 42,
        ):
            with self.assertRaises(vault.VaultError, msg=repr(bad)):
                vault.canonical_origin(bad)
        self.assertEqual(vault.canonical_origin("http://127.0.0.1:8080"), "http://127.0.0.1:8080")
        self.assertEqual(vault.canonical_origin("https://EXAMPLE.com:8443/"), "https://example.com:8443")

    def test_autofill_requires_exact_origin_and_script_never_submits(self):
        meta = self.store.save("https://example.com", 'do"no', FAKE + '"\\')
        user, password = self.store.credential_for_autofill(meta["id"], "https://example.com")
        self.assertEqual((user, password), ('do"no', FAKE + '"\\'))
        for wrong in ("https://sub.example.com", "http://example.com", "https://example.com:8443"):
            with self.assertRaises(vault.VaultError) as ctx:
                self.store.credential_for_autofill(meta["id"], wrong)
            self.assertEqual(ctx.exception.code, "autofill-origin-mismatch")
        script = vault.build_autofill_script(user, password)
        self.assertIn(json.dumps(password), script)  # JSON-encoded literal
        self.assertNotIn("submit", script)
        self.assertNotIn(".click(", script)

    def test_invalid_fields_rejected_without_secret_in_error(self):
        for args in (
            ("https://example.com", "", FAKE),
            ("https://example.com", "dono", ""),
            ("https://example.com", "dono", None),
        ):
            with self.assertRaises(vault.VaultError) as ctx:
                self.store.save(*args)
            self.assertNotIn(FAKE, str(ctx.exception))
        self.assertEqual(self.store.list_entries(), [])


if __name__ == "__main__":
    unittest.main()

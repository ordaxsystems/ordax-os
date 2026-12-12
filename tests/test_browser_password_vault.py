"""Owner-local password vault: CRUD by origin, no master password, no leaks."""
from pathlib import Path
import importlib.util
import json
import os
import stat
import sys
import tempfile
import threading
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
        # Browser-normalized IPv4 spellings must land on the same origin
        # the tab URI will carry, or autofill can never match.
        for spelling in ("http://0x7f.1", "http://0177.0.0.1",
                         "http://2130706433", "http://127.1"):
            self.assertEqual(vault.canonical_origin(spelling), "http://127.0.0.1", spelling)
        for bad in ("https://example.com:0", "http://999.1", "http://1.2.3.4.5"):
            with self.assertRaises(vault.VaultError, msg=bad):
                vault.canonical_origin(bad)

    def test_save_never_writes_a_vault_too_big_to_read_back(self):
        self.store.save("https://example.com", "dono", FAKE)
        original = Path(self.store.vault_path).read_bytes()
        # Plaintext under the cap whose base64 file would exceed it:
        # the old check let this replace the readable vault with one
        # _load_entries then refused forever.
        entries = [{
            "id": "cred-" + "0" * 16, "origin": "https://example.com",
            "username": "dono", "password": "x" * (vault.MAX_VAULT_BYTES * 3 // 4),
            "label": "", "createdAt": "t", "updatedAt": "t",
        }]
        with self.assertRaises(vault.VaultError) as ctx:
            self.store._store_entries(entries)
        self.assertEqual(ctx.exception.code, "vault-full")
        self.assertEqual(Path(self.store.vault_path).read_bytes(), original)
        self.assertEqual(len(self.store.list_entries()), 1)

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


    def test_concurrent_saves_do_not_lose_entries(self):
        errors = []
        def save(index):
            try:
                vault.BrowserPasswordVault(self.root).save(
                    f"https://e{index}.example", "dono", FAKE)
            except Exception as exc:  # noqa: BLE001 - collected below
                errors.append(exc)
        threads = [threading.Thread(target=save, args=(i,)) for i in range(20)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.store.list_entries()), 20)
        with self.assertRaises(vault.VaultError):
            vault.canonical_origin("https://example.com:0")
    def test_autofill_accepts_login_page_url_of_same_origin(self):
        meta = self.store.save("https://example.com", "dono", FAKE)
        for url in (
            "https://example.com/login",
            "https://example.com/login?next=%2Fconta#topo",
            "https://EXAMPLE.com:443/entrar",
        ):
            user, password = self.store.credential_for_autofill(meta["id"], url)
            self.assertEqual((user, password), ("dono", FAKE))
        for wrong in (
            "https://sub.example.com/login",
            "https://user@example.com/login",
            "https://example.com@evil.example/login",
        ):
            with self.assertRaises(vault.VaultError):
                self.store.credential_for_autofill(meta["id"], wrong)
        script = vault.build_autofill_script("dono", FAKE)
        self.assertIn("location.origin", script)  # cross-origin form refused
        self.assertIn("m==='get'", script)  # explicit GET would leak in URL

    def test_concurrent_saves_never_drop_credentials(self):
        stores = [self.store, vault.BrowserPasswordVault(self.root)]
        errors = []

        def save(index):
            try:
                stores[index % 2].save(f"https://site{index}.example.com", "u", FAKE)
            except Exception as exc:  # noqa: BLE001 - collected and asserted
                errors.append(exc)

        threads = [threading.Thread(target=save, args=(i,)) for i in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.store.list_entries()), 20)

    def test_control_characters_and_duplicate_entries_rejected(self):
        for args in (
            ("https://example.com", "dono\nroot", FAKE, ""),
            ("https://example.com", "dono", FAKE, "rotulo\x07"),
        ):
            with self.assertRaises(vault.VaultError):
                self.store.save(*args)
        meta = self.store.save("https://example.com", "dono", FAKE)
        entries = self.store._load_entries()
        entries.append(dict(entries[0]))  # duplicate id + credential twin
        self.store._store_entries(entries)
        with self.assertRaises(vault.VaultError) as ctx:
            self.store.list_entries()
        self.assertEqual(ctx.exception.code, "vault-corrupt")
        self.assertNotIn(FAKE, str(ctx.exception))
        self.assertTrue(meta["id"])


if __name__ == "__main__":
    unittest.main()

"""Host wiring contract for owner vault/extensions (host itself needs GTK)."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOST = (ROOT / "system/surface/runtime/ordax_browser_host.py").read_text(encoding="utf-8")
VAULT = (ROOT / "system/surface/runtime/browser_password_vault.py").read_text(encoding="utf-8")
EXTENSIONS = (ROOT / "system/surface/runtime/browser_extensions.py").read_text(encoding="utf-8")


class HostContractTests(unittest.TestCase):
    def test_bridge_commands_wired(self):
        for command in (
            "vault.list", "vault.save", "vault.reveal", "vault.delete",
            "vault.autofill", "extensions.list", "extensions.install",
            "extensions.set-enabled", "extensions.remove",
        ):
            self.assertIn(f'"{command}"', HOST)

    def test_modules_are_engine_independent(self):
        for text in (VAULT, EXTENSIONS):
            self.assertNotIn("import gi", text)
            self.assertNotIn("WebKit2", text.replace("WebKitGTK", ""))

    def test_autofill_only_visible_explicit_exact_origin(self):
        section = HOST[HOST.index("def autofill_vault_entry"):HOST.index("def handle_extensions_command")]
        self.assertIn("tab_id != self.active_tab_id", section)
        self.assertIn('self.viewport.get("visible")', section)
        self.assertIn("credential_for_autofill", section)
        # The full tab URI goes to the vault, which extracts its origin
        # (canonical_origin(uri) rejected every /login page).
        self.assertIn("entry_id, uri", section)
        self.assertIn("origin_of_url(tab_origin)", VAULT)
        # The secret-bearing script is never logged/printed.
        self.assertNotIn("print(", section)

    def test_no_secret_logging_in_owner_paths(self):
        section = HOST[HOST.index("# -- owner vault / extensions"):HOST.index("@property\n    def active_tab_id")]
        for line in section.splitlines():
            if "print(" in line:
                self.assertNotIn("password", line)
                self.assertNotIn("payload", line)

    def test_extensions_injected_only_into_external_views(self):
        self.assertIn("def create_external_view", HOST)
        self.assertIn("apply_extension_injections(view)", HOST)
        # Surface view never receives extension scripts.
        surface_section = HOST[HOST.index("self.surface_view ="):HOST.index("self.overlay =")]
        self.assertNotIn("extension", surface_section.lower())
        self.assertIn("remove_all_scripts()", HOST)
        self.assertIn("new_for_world", HOST)
        # Manifest exclusions reach WebKit as the blocklist, never dropped.
        section = HOST[HOST.index("def apply_extension_injections"):HOST.index("@property\n    def active_tab_id")]
        self.assertIn('spec.get("blocklist")', section)
        self.assertEqual(section.count("blocklist,"), 2)

    def test_honest_unverified_and_no_master_password(self):
        self.assertIn('"verified": False', EXTENSIONS)
        self.assertIn("webkitgtk-no-webextension-api", EXTENSIONS)
        self.assertIn('"masterPasswordRequired": False', VAULT)
        self.assertIn("0o600", VAULT)


if __name__ == "__main__":
    unittest.main()

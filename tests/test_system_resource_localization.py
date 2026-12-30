from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONTROLS = ROOT / "system/surface/ui/system-overview-controls.mjs"
CATALOG = ROOT / "system/services/i18n/catalog/system.mjs"


class SystemResourceLocalizationTests(unittest.TestCase):
    def test_memory_and_storage_views_use_shared_localization_owner(self):
        controls = CONTROLS.read_text(encoding="utf-8")
        for message_id in (
            "system.page.memory",
            "system.resources.action.refresh",
            "system.resources.memory.availableOf",
            "system.page.storage.free",
            "system.resources.stale",
            "system.page.storage.used",
            "system.resources.memory.availableOf",
            "system.page.storage",
            "system.resources.waiting",
            "system.page.storage.where",
            "system.resources.storage.used",
            "system.resources.storage.freeOf",
            "system.resources.storage.scope",
        ):
            self.assertIn(f'"{message_id}"', controls)
        for rendered_source_copy in (
            '"Uso do dispositivo"',
            '"Memória em uso"',
            '"Espaço usado"',
            '"Lendo armazenamento do usuário…"'
        ):
            self.assertNotIn(rendered_source_copy, controls)

    def test_resource_catalog_has_pt_br_and_en_us(self):
        catalog = CATALOG.read_text(encoding="utf-8")
        self.assertIn('"system.page.memory": "Memória"', catalog)
        self.assertIn('"system.page.memory": "Memory"', catalog)
        self.assertIn('"system.resources.storage.used": "Espaço usado"', catalog)
        self.assertIn('"system.resources.storage.used": "Space used"', catalog)
        self.assertEqual(catalog.count('"system.resources.storage.scope"'), 2)


if __name__ == "__main__":
    unittest.main()

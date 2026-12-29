#!/usr/bin/env python3
"""Captive UI locale wiring: the Settings network section must forward the
panel's locale translate to the captive-portal banner (and the Bluetooth
mount beside it). Without the injection, captivePortalBanner falls back to
the pt-BR source catalog, so the banner ignored the owner's chosen locale
even though all 5 locale catalogs carry the captivePortal.* keys and every
other capability mount in the same file receives `translate: t`.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / "system/surface/ui/settings-overview-controls.mjs"
BLUETOOTH = ROOT / "system/surface/ui/bluetooth-controls.mjs"


def _render_block(source: str) -> str:
    start = source.index("const renderCaptivePortal")
    end = source.index("// Owner host ports", start)
    return source[start:end]


class CaptiveUiLocaleTests(unittest.TestCase):
    def setUp(self):
        self.settings = SETTINGS.read_text()
        self.block = _render_block(self.settings)

    def test_banner_receives_panel_translate(self):
        call = re.search(r"captivePortalBanner\(documentObject, probe, \{(.*?)\}\);",
                         self.block, re.S)
        self.assertIsNotNone(call)
        self.assertIn("translate: t", call.group(1))

    def test_bluetooth_mount_receives_panel_translate(self):
        call = re.search(r"mountBluetoothControls\(place, \{(.*?)\}\)\);",
                         self.block, re.S)
        self.assertIsNotNone(call)
        self.assertIn("translate: t", call.group(1))

    def test_panel_translate_comes_from_localization(self):
        self.assertIn("const t = localization.translate;", self.settings)

    def test_banner_default_is_source_catalog_fallback(self):
        # The banner itself stays honest when no translate is injected:
        # pt-BR source strings, never a raw message id.
        ui = BLUETOOTH.read_text()
        self.assertIn("translate = fallbackTranslate", ui)
        self.assertIn("OWNER_ACCESSIBILITY_BLUETOOTH_SOURCE_MESSAGES[id] ?? id", ui)


if __name__ == "__main__":
    unittest.main()

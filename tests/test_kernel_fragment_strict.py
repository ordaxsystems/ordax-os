#!/usr/bin/env python3
"""The kernel fragment parser must never drop a selector silently."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "ordax_kernel_build", ROOT / "bootstrap/kernel/build.py"
)
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)


def parse(text: str) -> dict:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "test.fragment"
        path.write_text(text, encoding="utf-8")
        return BUILD.parse_fragment(path)


class KernelFragmentStrictTest(unittest.TestCase):
    def test_shipping_fragment_and_overlay_parse(self):
        fragment = BUILD.parse_fragment(
            ROOT / "bootstrap/kernel/config/ordax.fragment"
        )
        self.assertEqual(fragment["CONFIG_RFKILL"], "CONFIG_RFKILL=y")
        for symbol in (
            "CONFIG_MMC",
            "CONFIG_MMC_BLOCK",
            "CONFIG_MMC_SDHCI",
            "CONFIG_MMC_SDHCI_PCI",
            "CONFIG_MMC_SDHCI_ACPI",
        ):
            self.assertEqual(fragment[symbol], f"{symbol}=y", symbol)
        overlay = BUILD.parse_fragment(
            ROOT / "bootstrap/kernel/config/overlays/tpm2.fragment"
        )
        self.assertIn("CONFIG_TCG_TPM", overlay)

    def test_valid_forms(self):
        parsed = parse(
            "# comment\n\nCONFIG_A=y\nCONFIG_B=m\nCONFIG_C=100\n"
            'CONFIG_D="text"\n# CONFIG_E is not set\n'
        )
        self.assertEqual(len(parsed), 5)

    def test_malformed_lines_fail_by_name(self):
        for text in (
            "CONFIG_RFKILL =y\n",
            "CONFIG_MMC=y # sd card\n",
            "config_mmc=y\n",
            "CONFIG_MMC\n",
            "#CONFIG_MMC=y\n",
            "# CONFIG_MMC is unset\n",
        ):
            with self.assertRaises(BUILD.BuildError, msg=text) as caught:
                parse(text)
            self.assertIn(":1:", str(caught.exception))

    def test_invalid_values_fail(self):
        for text in ("CONFIG_A=maybe\n", "CONFIG_A=\n", "CONFIG_A=y m\n"):
            with self.assertRaises(BUILD.BuildError, msg=text):
                parse(text)
        with self.assertRaises(BUILD.BuildError) as caught:
            parse("CONFIG_A=n\n")
        self.assertIn("# CONFIG_A is not set", str(caught.exception))

    def test_duplicate_symbol_fails(self):
        with self.assertRaises(BUILD.BuildError) as caught:
            parse("CONFIG_A=y\nCONFIG_B=m\nCONFIG_A=m\n")
        self.assertIn("duplicate CONFIG_A", str(caught.exception))
        self.assertIn("line 1", str(caught.exception))


if __name__ == "__main__":
    unittest.main()

"""ARM64 resolved-config gate + QEMU virt argv/probe contract.

Resolution against the pinned Buildroot/kernel trees runs in the
dispatch workflow (arm64-build.yml); these tests pin the pure logic
with fixtures so a dropped symbol can never pass silently.
"""

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


resolved = load("arm64_resolved", "bootstrap/arch/arm64_resolved.py")
arch = load("arch_profiles_resolved", "bootstrap/arch/arch_profiles.py")


class ParseAndDroppedTest(unittest.TestCase):
    def test_parse_assignments_and_not_set_last_wins(self):
        parsed = resolved.parse_config(
            "BR2_aarch64=y\n# BR2_PACKAGE_X is not set\n"
            "CONFIG_FOO=m\nCONFIG_FOO=y\n# comment\n")
        self.assertEqual(parsed, {"BR2_aarch64": "y",
                                  "BR2_PACKAGE_X": "n",
                                  "CONFIG_FOO": "y"})

    def test_dropped_names_absent_and_capped(self):
        # The measured 2026-12-12 failures: ABSENT (x86-only depends)
        # and capped y->m (RFKILL=m capping CFG80211).
        requested = {"BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_I915": "y",
                     "CONFIG_CFG80211": "y", "CONFIG_EFI": "y"}
        got = {"CONFIG_CFG80211": "m", "CONFIG_EFI": "y"}
        self.assertEqual(
            resolved.dropped(requested, got),
            [{"symbol": "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_I915",
              "requested": "y", "resolved": "ABSENT"},
             {"symbol": "CONFIG_CFG80211", "requested": "y",
              "resolved": "m"}])

    def test_arm64_fragment_exists_and_has_no_x86_symbols(self):
        profile = arch.get_profile("arm64")
        fragment = ROOT / profile["kernelFragment"]
        self.assertTrue(fragment.is_file())
        text = fragment.read_text(encoding="utf-8")
        for symbol in ("CONFIG_X86_LOCAL_APIC", "CONFIG_DRM_I915",
                       "CONFIG_EFI_MIXED", "CONFIG_KVM_INTEL"):
            self.assertNotIn(symbol + "=", text)
        for symbol in ("CONFIG_SERIAL_AMBA_PL011=y",
                       "CONFIG_VIRTIO_MMIO=y", "CONFIG_RFKILL=y",
                       "CONFIG_DRM_PANFROST=m"):
            self.assertIn(symbol, text)


class QemuVirtTest(unittest.TestCase):
    def test_argv_is_virt_pl011_virtio(self):
        argv = resolved.qemu_virt_argv("Image", initrd="initrd.cpio",
                                       firmware="QEMU_EFI.fd",
                                       disk="ordax.img")
        self.assertEqual(argv[0], "qemu-system-aarch64")
        self.assertIn("virt", argv)
        self.assertIn("console=ttyAMA0 quiet", argv)
        self.assertTrue(any("pflash" in a and "QEMU_EFI.fd" in a
                            for a in argv))
        self.assertTrue(any(a.startswith("if=virtio") for a in argv))

    def test_probe_names_missing_never_fakes_ready(self):
        with mock.patch.object(resolved.shutil, "which",
                               return_value=None):
            probe = resolved.qemu_probe()
        self.assertEqual(probe["status"], "unavailable")
        self.assertIn("qemu-system-aarch64", probe["missing"])
        self.assertIn("no kernel/image booted", probe["claims"])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Games: gamepad/Vulkan/capture symbols verified in pinned sources.

Kernel symbols verified in Linux 6.6.158 Kconfig; Buildroot symbols in
2026.08 Config.in (sha256 in independent-base/source.json). Steam/Proton
must stay honest: not baked, not claimed. Physical proof pending.
"""
import json
from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]
K = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text()
S = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
M = json.loads((ROOT / "docs/contracts/hardware-support-matrix.json").read_text())
ST = json.loads((ROOT / "bootstrap/stable-base/source.json").read_text())
INIT = (ROOT / "bootstrap/stable-base/ordax-stable-init").read_text()
DOC = (ROOT / "docs/GAMES.md").read_text()

class Games(unittest.TestCase):
    def test_kernel_gamepad(self):
        for s in ("CONFIG_LEDS_CLASS=y CONFIG_LEDS_CLASS_MULTICOLOR=m "
                  "CONFIG_INPUT_JOYDEV=m CONFIG_JOYSTICK_XPAD=m "
                  "CONFIG_JOYSTICK_XPAD_FF=y CONFIG_HID_PLAYSTATION=m "
                  "CONFIG_HID_NINTENDO=m CONFIG_HID_STEAM=m CONFIG_HID_SONY=m "
                  "CONFIG_HID_MICROSOFT=m CONFIG_INPUT_UINPUT=m CONFIG_UHID=m "
                  "CONFIG_FUSE_FS=y").split():
            self.assertIn(s + "\n", K, s)
    def test_userspace_vulkan_capture(self):
        for s in ("BR2_PACKAGE_MESA3D_VULKAN_DRIVER_AMD=y "
                  "BR2_PACKAGE_MESA3D_VULKAN_DRIVER_SWRAST=y "
                  "BR2_PACKAGE_VULKAN_LOADER=y "
                  "BR2_PACKAGE_SDL2=y BR2_PACKAGE_SDL2_OPENGLES=y "
                  "BR2_PACKAGE_SDL2_WAYLAND=y "
                  "BR2_PACKAGE_LIBEVDEV=y BR2_PACKAGE_GST1_PLUGINS_BAD=y "
                  "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_WAYLAND=y "
                  "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_VA=y "
                  "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_VPX=y "
                  "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_MATROSKA=y").split():
            self.assertIn(s + "\n", S, s)
        # No guessed/absent packages may enter.
        for bad in ("BR2_PACKAGE_STEAM", "BR2_PACKAGE_GAMESCOPE",
                    "BR2_PACKAGE_MANGOHUD", "BR2_PACKAGE_WF_RECORDER",
                    "BR2_PACKAGE_WINE=y",
                    # ANV needs glibc in pinned Buildroot: on musl it
                    # was silently dropped, so it must not be claimed.
                    "BR2_PACKAGE_MESA3D_VULKAN_DRIVER_INTEL=y",
                    "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_R600=y",
                    # Diagnostic-only weight, loader stays.
                    "BR2_PACKAGE_VULKAN_TOOLS=y"):
            self.assertNotIn(bad, S, bad)
    def test_matrix_and_coldplug(self):
        opt = {i["id"]: i for i in M["optional_observed_capabilities"]}
        for id_ in ("gamepad", "vulkan"):
            self.assertEqual(opt[id_]["physical_status"], "pending")
            for req in opt[id_]["kernel_requirements"]:
                self.assertIn(req, K)
        mods = opt["gamepad"]["module_basenames"]
        for mod in mods:
            self.assertIn(mod, ST["kernel_modules"]["required_basenames"])
            self.assertIn(mod, ST["kernel_modules"]["hardware_coldplug_entrypoints"])
            self.assertIn(mod, INIT)
        self.assertIn("steam-proton-gaming",
                      {i["id"] for i in M["not_claimed_for_mvp"]})
    def test_doc_honest_path(self):
        for needle in ("glibc", "musl", "BR2_i386", "não são",
                       "app local", "wf-recorder", "ANV", "lavapipe"):
            self.assertIn(needle, DOC)
if __name__ == "__main__":
    unittest.main()

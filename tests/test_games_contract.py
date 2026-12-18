#!/usr/bin/env python3
"""Games: gamepad/Vulkan/capture symbols verified in pinned sources.

Kernel symbols verified in Linux 6.6.158 Kconfig; Buildroot symbols in
2026.08 Config.in (sha256 in independent-base/source.json). Steam/Proton
must stay honest: not baked, not claimed. Physical proof pending.

Lean profile (owner decision 2026-12-14): the games USERSPACE
(Vulkan/SDL/capture) is not in the boot-critical runtime; it is
preserved in the full profile (ordax_surface_full_defconfig.txt) as a
future layer. Kernel gamepad support stays in the image.
"""
import json
from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]
K = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text()
S = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
FULL = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_full_defconfig.txt").read_text()
M = json.loads((ROOT / "docs/contracts/hardware-support-matrix.json").read_text())
ST = json.loads((ROOT / "bootstrap/stable-base/source.json").read_text())
INIT = (ROOT / "bootstrap/stable-base/ordax-stable-init").read_text()
DEV_INIT = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text()
DOC = (ROOT / "docs/GAMES.md").read_text()
SURFACE = (ROOT / "system/surface/bin/ordax-surface").read_text()

class Games(unittest.TestCase):
    def test_kernel_gamepad(self):
        for s in ("CONFIG_LEDS_CLASS=y CONFIG_LEDS_CLASS_MULTICOLOR=m "
                  "CONFIG_INPUT_JOYDEV=m CONFIG_JOYSTICK_XPAD=m "
                  "CONFIG_JOYSTICK_XPAD_FF=y CONFIG_HID_PLAYSTATION=m "
                  "CONFIG_HID_NINTENDO=m CONFIG_HID_STEAM=m CONFIG_HID_SONY=m "
                  "CONFIG_HID_MICROSOFT=m CONFIG_INPUT_UINPUT=m CONFIG_UHID=m "
                  "CONFIG_BT_HIDP=m CONFIG_FUSE_FS=y").split():
            self.assertIn(s + "\n", K, s)
    def test_userspace_vulkan_capture(self):
        # Lean defconfig must NOT carry the games userspace; the full
        # profile reference must carry every verified symbol.
        for s in ("BR2_PACKAGE_MESA3D_VULKAN_DRIVER_AMD=y "
                  "BR2_PACKAGE_MESA3D_VULKAN_DRIVER_SWRAST=y "
                  "BR2_PACKAGE_VULKAN_LOADER=y "
                  "BR2_PACKAGE_SDL2=y BR2_PACKAGE_SDL2_OPENGLES=y "
                  "BR2_PACKAGE_SDL2_WAYLAND=y BR2_PACKAGE_SDL2_X11=y "
                  "BR2_PACKAGE_SDL2_KMSDRM=y BR2_PACKAGE_SDL2_OPENGL=y "
                  "BR2_PACKAGE_SDL3=y BR2_PACKAGE_SDL3_OPENGLES=y "
                  "BR2_PACKAGE_SDL3_WAYLAND=y BR2_PACKAGE_SDL3_X11=y "
                  "BR2_PACKAGE_SDL3_KMSDRM=y BR2_PACKAGE_SDL3_OPENGL=y "
                  "BR2_PACKAGE_LIBEVDEV=y BR2_PACKAGE_GST1_PLUGINS_BAD=y "
                  "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_WAYLAND=y "
                  "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_VA=y "
                  "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_VPX=y "
                  "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_MATROSKA=y").split():
            self.assertNotIn(s + "\n", S, s)
            self.assertIn(s + "\n", FULL, s)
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
            self.assertNotIn(bad, FULL, bad)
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
    def test_owner_boot_coldplugs_gamepad(self):
        # Regression: optional hardware modules were packaged and
        # coldplugged only by the stable init; the owner/dev boot
        # (the notebook path) loaded network modules only, so a
        # gamepad never got a driver. Both inits must coldplug the
        # exact same optional list, covering every matrix gamepad
        # basename plus the Sony/Microsoft/Bluetooth HID drivers.
        import re
        def module_list(text):
            for m in re.finditer(r"for module in ([a-z0-9_ ]+); do", text):
                mods = m.group(1).split()
                if "xpad" in mods:
                    return mods
            self.fail("optional hardware module list not found")
        dev = module_list(DEV_INIT)
        self.assertEqual(dev, module_list(INIT))
        opt = {i["id"]: i for i in M["optional_observed_capabilities"]}
        for mod in opt["gamepad"]["module_basenames"]:
            self.assertIn(mod, dev)
        for mod in ("hid_sony", "hid_microsoft", "hidp"):
            self.assertIn(mod, dev)
        # fuse is built-in (CONFIG_FUSE_FS=y): modprobing it fails
        # named on every boot and masks real failures.
        self.assertNotIn("fuse", dev)
        # Every boot path initializes hardware (network +
        # optional), never network alone. Since F2343/P2 the two
        # graphical paths launch it deferred -- launch_hardware_init
        # runs initialize_hardware in background, concurrent with
        # the Surface start -- and the recovery tail keeps the
        # blocking call ahead of the pull. The delegation itself
        # (network leg, then optional leg) is unchanged; only its
        # point in the graphical queue moved.
        self.assertIn("initialize_optional_hardware\n", DEV_INIT)
        self.assertGreaterEqual(DEV_INIT.count("launch_hardware_init\n"), 2)
        launch = DEV_INIT[DEV_INIT.index("launch_hardware_init() {"):]
        launch = launch[:launch.index("\n}\n")]
        self.assertIn("\n        initialize_hardware\n", launch)
        recovery = DEV_INIT[
            DEV_INIT.index("record_boot_handoff recovery-no-checkout"):]
        self.assertIn("\ninitialize_hardware\n", recovery)
    def test_runtime_payload_required(self):
        # Symbols alone shipped no proof: without the ICD JSON the
        # Vulkan loader finds no driver, and libSDL3 was absent. In the
        # lean profile the payload is NOT required (it belongs to the
        # full profile layer); the verified symbol set stays pinned
        # against the preserved full defconfig so the layer can be
        # rebuilt from it without re-verification.
        src = json.loads((ROOT / "bootstrap/surface-runtime/source.json").read_text())
        for p in ("usr/lib/libvulkan.so.1", "usr/lib/libvulkan_radeon.so",
                  "usr/lib/libvulkan_lvp.so",
                  "usr/share/vulkan/icd.d/radeon_icd.x86_64.json",
                  "usr/share/vulkan/icd.d/lvp_icd.x86_64.json",
                  "usr/lib/libSDL2-2.0.so.0", "usr/lib/libSDL3.so.0",
                  "usr/lib/libevdev.so.2"):
            self.assertNotIn(p, src["required_runtime_paths"], p)
        build = (ROOT / "bootstrap/surface-runtime/build.py").read_text()
        for s in ("BR2_PACKAGE_SDL2_X11=y", "BR2_PACKAGE_SDL2_KMSDRM=y",
                  "BR2_PACKAGE_SDL3=y", "BR2_PACKAGE_SDL3_WAYLAND=y",
                  "BR2_PACKAGE_SDL3_X11=y", "BR2_PACKAGE_SDL3_KMSDRM=y"):
            self.assertNotIn(s, build, s)
            self.assertIn(s, FULL, s)
    def test_shader_cache_persistent(self):
        # Regression: Mesa cache followed the per-SHA tmpfs
        # XDG_CACHE_HOME, recompiling every shader each boot.
        self.assertIn(
            "export MESA_SHADER_CACHE_DIR=/var/lib/ordax-user/.cache/mesa_shader_cache",
            SURFACE)
        self.assertIn("MESA_SHADER_CACHE_MAX_SIZE", SURFACE)
        self.assertNotIn("MESA_SHADER_CACHE_DIR=/tmp", SURFACE)
        # Owner override wins; creation is fail-soft.
        self.assertIn('[ -z "${MESA_SHADER_CACHE_DIR:-}" ]', SURFACE)
        self.assertIn("mesa_shader_cache", DOC)
    def test_doc_honest_path(self):
        for needle in ("glibc", "musl", "BR2_i386", "não são",
                       "app local", "wf-recorder", "ANV", "lavapipe",
                       "hidp", "SDL3", "SDL_Vulkan_CreateSurface"):
            self.assertIn(needle, DOC)
if __name__ == "__main__":
    unittest.main()

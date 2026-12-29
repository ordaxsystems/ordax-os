"""Cage protocol contract for MCP screenshot/input tools.

Cage (wlroots) creates wlr-screencopy, virtual-keyboard and
virtual-pointer managers unconditionally; there is no cage flag or
wlroots build option to enable them. The contract is therefore:
cage + grim/wlrctl/wtype in the runtime, launcher starts cage without
disabling anything, and the agent discovers the session env.
"""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CageWaylandProtocolsContract(unittest.TestCase):
    def test_runtime_ships_cage_and_tools(self):
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        for symbol in ("BR2_PACKAGE_CAGE=y", "BR2_PACKAGE_ORDAX_GRIM=y",
                       "BR2_PACKAGE_ORDAX_WLRCTL=y", "BR2_PACKAGE_ORDAX_WTYPE=y"):
            self.assertIn(symbol, defconfig)
        source = json.loads((ROOT / "bootstrap/surface-runtime/source.json").read_text())
        for path in ("usr/bin/cage", "usr/bin/grim", "usr/bin/wlrctl", "usr/bin/wtype"):
            self.assertIn(path, source["required_runtime_paths"])

    def test_touchpad_tap_patch_wired_via_global_patch_dir(self):
        # libinput defaults leave tap-to-click off and cage has no input
        # configuration: without this patch a notebook touchpad moves
        # the pointer but never clicks by tapping.
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
        self.assertIn(
            'BR2_GLOBAL_PATCH_DIR="$(BR2_EXTERNAL_ORDAX_SURFACE_PATH)/patches"',
            defconfig)
        patch = (ROOT / "bootstrap/surface-runtime/external/patches/cage"
                 / "0001-seat-touchpad-tap-clickfinger-natural-scroll.patch").read_text()
        for needle in ("wlr_libinput_get_device_handle",
                       "libinput_device_config_tap_set_enabled",
                       "LIBINPUT_CONFIG_TAP_MAP_LRM",
                       "LIBINPUT_CONFIG_CLICK_METHOD_CLICKFINGER",
                       "libinput_device_config_scroll_set_natural_scroll_enabled",
                       "ORDAX_TOUCHPAD_TAP",
                       "dependency('libinput')"):
            self.assertIn(needle, patch)
        # wlrctl creates a virtual pointer; asking wlroots for its libinput
        # handle asserts and kills the desktop, so the guard comes first.
        self.assertLess(
            patch.index("if (!wlr_input_device_is_libinput(device))"),
            patch.index("= wlr_libinput_get_device_handle(device)"))

    def test_launcher_starts_cage_without_protocol_flags(self):
        launcher = (ROOT / "system/surface/bin/ordax-surface").read_text()
        self.assertIn("\nCAGE=/usr/bin/cage\n", launcher)
        self.assertIn('"$CAGE" -s --', launcher)  # -s = VT switching only
        for disabling in ("WLR_NO_", "screencopy=0", "virtual-keyboard=0",
                          "virtual-pointer=0"):
            self.assertNotIn(disabling, launcher)

    def test_agent_maps_tools_to_protocols(self):
        agent = (ROOT / "system/services/mcp-agent/agent.py").read_text()
        readme = (ROOT / "system/services/mcp-agent/README.md").read_text()
        for tool in ("grim", "wlrctl", "wtype"):
            self.assertIn(tool, agent)
        for protocol in ("wlr-screencopy", "virtual-keyboard", "virtual-pointer"):
            self.assertIn(protocol, readme)


if __name__ == "__main__":
    unittest.main()

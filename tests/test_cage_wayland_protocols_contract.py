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

    def test_launcher_starts_cage_without_protocol_flags(self):
        launcher = (ROOT / "system/surface/bin/ordax-surface").read_text()
        self.assertIn("/usr/bin/cage -s --", launcher)  # -s = VT switching only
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

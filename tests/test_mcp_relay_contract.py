"""Relay/agent tool-list parity and input-tool runtime contract.

The relay Worker mirrors agent.py TOOL_DEFS by hand; drift means the
agent's tools exist on the stick but are invisible (or uncallable)
through the relay. Screenshot/input tools need grim/wlrctl/wtype, which
pinned Buildroot 2026.08 does not ship; agent errors stay honest.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class McpRelayContractTest(unittest.TestCase):
    def test_relay_tools_mirror_agent_tool_defs(self):
        agent = read("system/services/mcp-agent/agent.py")
        block = agent[agent.index("TOOL_DEFS = ["):agent.index("\n]\n", agent.index("TOOL_DEFS = ["))]
        agent_tools = re.findall(r'\(\"([a-z_]+)\",\s*\n?\s*\"([^\"]+)\"', block)
        worker = read("tools/mcp-relay/worker.mjs")
        block = worker[worker.index("const TOOLS = ["):worker.index("].map(")]
        relay_tools = re.findall(r'^  \[\"([a-z_]+)\",\s*\"([^\"]+)\"', block, re.M)
        self.assertEqual(len(agent_tools), 23)
        self.assertEqual(relay_tools, agent_tools)

    def test_relay_timeout_is_named_and_drops_stale_queue(self):
        worker = read("tools/mcp-relay/worker.mjs")
        self.assertIn("relay_timeout:", worker)
        self.assertIn("stick_offline:", worker)
        self.assertIn("this.queue.splice(queuedAt, 1)", worker)
        # Long terminal_exec waits for its own timeout, not a flat 120s.
        self.assertIn("timeoutMs(name, args)", worker)

    def test_nonexistent_buildroot_symbols_not_requested(self):
        # Verified 2026-12-12 against official buildroot-2026.08.tar.xz
        # (sha256 pinned in bootstrap/independent-base/source.json):
        # package/ has no grim, wlrctl or wtype, so these symbols do not
        # exist and requesting them fails verify_resolved. Do not re-add
        # until vendored as an external package; agent errors are honest.
        defconfig = read("bootstrap/surface-runtime/configs/ordax_surface_defconfig")
        build = read("bootstrap/surface-runtime/build.py")
        for symbol in ("BR2_PACKAGE_GRIM=y", "BR2_PACKAGE_WLRCTL=y",
                       "BR2_PACKAGE_WTYPE=y"):
            self.assertNotIn(symbol, defconfig.splitlines())
            self.assertNotIn(f'"{symbol}"', build)
        agent = read("system/services/mcp-agent/agent.py")
        for honest in ("screenshot unavailable: grim not installed",
                       "click unavailable: wlrctl not installed"):
            self.assertIn(honest, agent)


if __name__ == "__main__":
    unittest.main()

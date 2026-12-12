"""Relay/agent tool-list parity and grim-in-runtime contract.

The relay Worker mirrors agent.py TOOL_DEFS by hand; drift means the
agent's tools exist on the stick but are invisible (or uncallable)
through the relay. Screenshot needs grim in the Surface runtime.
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
        self.assertEqual(len(agent_tools), 22)
        self.assertEqual(relay_tools, agent_tools)

    def test_relay_timeout_is_named_and_drops_stale_queue(self):
        worker = read("tools/mcp-relay/worker.mjs")
        self.assertIn("relay_timeout:", worker)
        self.assertIn("stick_offline:", worker)
        self.assertIn("this.queue.splice(queuedAt, 1)", worker)
        # Long terminal_exec waits for its own timeout, not a flat 120s.
        self.assertIn("timeoutMs(name, args)", worker)

    def test_input_tools_in_surface_runtime_and_required(self):
        defconfig = read("bootstrap/surface-runtime/configs/ordax_surface_defconfig")
        build = read("bootstrap/surface-runtime/build.py")
        for symbol in ("BR2_PACKAGE_WLRCTL=y", "BR2_PACKAGE_WTYPE=y"):
            self.assertIn(symbol, defconfig.splitlines())
            self.assertIn(f'"{symbol}"', build)

    def test_grim_in_surface_runtime_and_required(self):
        defconfig = read("bootstrap/surface-runtime/configs/ordax_surface_defconfig")
        self.assertIn("BR2_PACKAGE_GRIM=y", defconfig.splitlines())
        build = read("bootstrap/surface-runtime/build.py")
        self.assertIn('"BR2_PACKAGE_GRIM=y"', build)


if __name__ == "__main__":
    unittest.main()

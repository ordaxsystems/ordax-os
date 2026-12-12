"""Relay/agent tool-list parity and input-tool runtime contract.

The relay Worker mirrors agent.py TOOL_DEFS by hand; drift means the
agent's tools exist on the stick but are invisible (or uncallable)
through the relay. Parity is deep-equal over the full declarations
(name, description, properties, required, enum), not just names:
a schema-only drift used to pass green. Screenshot/input tools use
grim/wlrctl/wtype vendored as ORDAX_ external packages (the pinned
Buildroot ships none of them); agent errors stay honest when absent.
"""
import importlib.util
import json
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def load_agent():
    spec = importlib.util.spec_from_file_location(
        "stick_mcp_agent", ROOT / "system/services/mcp-agent/agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class McpRelayContractTest(unittest.TestCase):
    def test_relay_tools_mirror_agent_tool_defs(self):
        agent_tools = load_agent().TOOL_DEFS
        self.assertEqual(len(agent_tools), 29)
        # Ask the relay itself for tools/list: the exact payload a
        # client sees, compared deep-equal against the agent mirror.
        script = """
import { Stick } from "./tools/mcp-relay/worker.mjs";
const stick = new Stick();
const res = await stick.fetch(new Request("http://relay/mcp", {
  method: "POST",
  body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/list" }),
}));
const payload = await res.json();
process.stdout.write(JSON.stringify(payload.result.tools));
"""
        out = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        relay_tools = json.loads(out.stdout)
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
        # package/ has no grim, wlrctl or wtype, so the unprefixed
        # symbols do not exist and requesting them fails
        # verify_resolved. They are vendored instead as ORDAX_ external
        # packages, which the defconfig must keep selecting; agent
        # errors stay honest when a binary is absent at runtime.
        defconfig = read("bootstrap/surface-runtime/configs/ordax_surface_defconfig")
        build = read("bootstrap/surface-runtime/build.py")
        for symbol in ("BR2_PACKAGE_GRIM=y", "BR2_PACKAGE_WLRCTL=y",
                       "BR2_PACKAGE_WTYPE=y"):
            self.assertNotIn(symbol, defconfig.splitlines())
            self.assertNotIn(f'"{symbol}"', build)
        for vendored in ("BR2_PACKAGE_ORDAX_GRIM=y",
                         "BR2_PACKAGE_ORDAX_WLRCTL=y",
                         "BR2_PACKAGE_ORDAX_WTYPE=y"):
            self.assertIn(vendored, defconfig.splitlines())
        agent = read("system/services/mcp-agent/agent.py")
        for honest in ("screenshot unavailable: grim not installed",
                       "click unavailable: wlrctl not installed"):
            self.assertIn(honest, agent)


if __name__ == "__main__":
    unittest.main()

import importlib.util
import json
import os
import urllib.error
import urllib.request
import stat
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StickMcpAgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ORDAX_STATE_DIR"] = self.tmp.name
        self.agent = load("stick_mcp_agent", ROOT / "system/services/mcp-agent/agent.py")

    def tearDown(self):
        self.tmp.cleanup()
        os.environ.pop("ORDAX_STATE_DIR", None)

    def test_no_key_agent_stays_off(self):
        self.assertIsNone(self.agent.load_key())
        self.assertEqual(self.agent.main(), 0)

    def test_preprovisioned_key_loaded(self):
        key_dir = Path(self.tmp.name) / "mcp"
        key_dir.mkdir(parents=True)
        (key_dir / "key").write_text("k" * 40 + "\n")
        self.assertEqual(self.agent.load_key(), "k" * 40)

    def test_tools_execute(self):
        self.assertTrue(self.agent.execute({"tool": "system_info"})["ok"])
        out = self.agent.execute(
            {"tool": "terminal_exec", "arguments": {"command": "echo oi"}})
        self.assertEqual(out["result"]["output"].strip(), "oi")
        self.assertFalse(self.agent.execute({"tool": "nope"})["ok"])

    def test_builder_seeds_key_0600_or_nothing(self):
        builder = load("owner_usb_builder", ROOT / "tools/owner-usb-dev-image/build.py")
        mount = Path(self.tmp.name) / "mnt"
        mount.mkdir()
        os.environ.pop("ORDAX_STICK_MCP_KEY", None)
        self.assertFalse(builder.seed_mcp_key(mount))
        self.assertFalse((mount / "state/ordax/mcp/key").exists())
        os.environ["ORDAX_STICK_MCP_KEY"] = "s" * 40
        try:
            self.assertTrue(builder.seed_mcp_key(mount))
        finally:
            os.environ.pop("ORDAX_STICK_MCP_KEY", None)
        key = mount / "state/ordax/mcp/key"
        self.assertEqual(key.read_text().strip(), "s" * 40)
        self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)

    def test_autostart_contract_fail_soft(self):
        text = (ROOT / "system/surface/bin/ordax-surface").read_text()
        self.assertIn("ensure_mcp_agent()", text)
        self.assertIn(
            "stick MCP agent bootstrap failed; continuing Surface startup", text)
        self.assertIn('MCP_AGENT_SOURCE=$SYSTEM_ROOT/services/mcp-agent/agent.py', text)
        workflow = (ROOT / ".github/workflows/dev-base-channel.yml").read_text()
        self.assertIn("ORDAX_STICK_MCP_KEY: ${{ secrets.ORDAX_STICK_MCP_KEY }}", workflow)

    def _lan_post(self, port, rpc, key=None):
        headers = {"Content-Type": "application/json"}
        if key is not None:
            headers["Authorization"] = f"Bearer {key}"
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/mcp",
            data=json.dumps(rpc).encode(), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = resp.read()
                return resp.status, json.loads(body) if body else None
        except urllib.error.HTTPError as exc:
            body = exc.read()
            return exc.code, json.loads(body) if body else None

    def test_lan_server_requires_bearer_and_serves_tools_list(self):
        key = "k" * 40
        server = self.agent.start_lan_server(key, host="127.0.0.1", port=0)
        self.assertIsNotNone(server)
        try:
            port = server.server_address[1]
            rpc = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            self.assertEqual(self._lan_post(port, rpc)[0], 401)
            self.assertEqual(self._lan_post(port, rpc, key="x" * 40)[0], 401)
            status, payload = self._lan_post(port, rpc, key=key)
            self.assertEqual(status, 200)
            names = [t["name"] for t in payload["result"]["tools"]]
            self.assertEqual(names, list(self.agent.TOOLS))
            status, payload = self._lan_post(port, {
                "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "terminal_exec",
                           "arguments": {"command": "echo lan-oi"}}}, key=key)
            self.assertEqual(status, 200)
            self.assertFalse(payload["result"]["isError"])
            self.assertIn("lan-oi", payload["result"]["content"][0]["text"])
        finally:
            server.shutdown()
            server.server_close()

    def test_lan_server_bind_failure_is_fail_soft(self):
        key = "k" * 40
        first = self.agent.start_lan_server(key, host="127.0.0.1", port=0)
        self.assertIsNotNone(first)
        try:
            busy = first.server_address[1]
            # Same port again: returns None instead of raising, so the
            # relay long-poll in main() keeps running.
            self.assertIsNone(
                self.agent.start_lan_server(key, host="127.0.0.1", port=busy))
        finally:
            first.shutdown()
            first.server_close()


if __name__ == "__main__":
    unittest.main()

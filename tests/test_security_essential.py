#!/usr/bin/env python3
"""Essential security without product barriers.

Locked local session closes sensitive owner APIs and withholds capability
tokens; unlocked owner-direct use is unchanged. MCP text tools refuse
secret-bearing paths; LAN share expires and streams.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))
host = importlib.import_module("native_host_server")
media = importlib.import_module("owner_media_share")

_spec = importlib.util.spec_from_file_location(
    "stick_mcp_agent", ROOT / "system" / "services" / "mcp-agent" / "agent.py")
agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent)


class LockedGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("user", "run", "slots"):
            (self.root / name).mkdir()
        handler = partial(host.NativeHostHandler, directory=str(self.root))
        self.server = host.NativeHostServer(
            ("127.0.0.1", 0), handler,
            user_root=str(self.root / "user"),
            power_request_path=str(self.root / "power"),
            network_session_dir=str(self.root / "run"),
            product_mode="usb", distribution_profile="owner-development",
            component_slot_root=str(self.root / "slots"),
            account_gateway_origin="",
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.01}, daemon=True)
        self.thread.start()
        self.origin = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown(); self.thread.join(timeout=2)
        self.server.server_close(); self.temp.cleanup()

    def get(self, path):
        try:
            with urlopen(f"{self.origin}{path}", timeout=5) as r:
                return r.status, json.loads(r.read() or b"{}")
        except HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def post(self, path, value):
        req = Request(f"{self.origin}{path}",
                      data=json.dumps(value).encode(), method="POST",
                      headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read() or b"{}")
        except HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def test_locked_closes_owner_apis_and_tokens_unlocked_direct(self):
        # Unlocked: owner-direct terminal works, tokens present.
        status, body = self.post("/__ordax/native/terminal",
                                 {"command": "echo aberto"})
        self.assertEqual(status, 200)
        self.assertIn("aberto", body["stdout"])
        status, session = self.get("/__ordax/native/session")
        self.assertTrue(session["networkToken"])

        self.server.local_session_locked = True
        for path, payload in (
            ("/__ordax/native/terminal", {"command": "echo vazou"}),
            ("/__ordax/native/owner-backup", {"action": "export"}),
            ("/__ordax/native/clipboard", {"text": "x"}),
            ("/__ordax/native/store-local-install", {"source": "x"}),
            ("/__ordax/native/owner-wireguard", {"action": "list"}),
            ("/__ordax/native/sync-state", {"payload": {}}),
            ("/__ordax/native/sync-checkpoint", {"checkpoint": {}}),
            ("/__ordax/native/project-state", {"payload": {}}),
            ("/__ordax/native/intelligence-memory", {"payload": {}}),
            ("/__ordax/native/diagnostic-journal", {"payload": {}}),
            ("/__ordax/native/network-management", {"action": "connect"}),
        ):
            status, _ = self.post(path, payload)
            self.assertEqual(status, 423, path)
        for path in ("/__ordax/native/clipboard",
                     "/__ordax/native/intelligence-memory",
                     "/__ordax/native/sync-state",
                     "/__ordax/native/sync-checkpoint",
                     "/__ordax/native/project-state",
                     "/__ordax/native/owner-notifications"):
            status, _ = self.get(path)
            self.assertEqual(status, 423, path)
        status, session = self.get("/__ordax/native/session")
        self.assertEqual(status, 200)
        self.assertEqual(session["networkToken"], "")
        self.assertEqual(session["diagnosticToken"], "")
        self.assertTrue(session["token"])  # lock-screen power menu

    def test_lock_clears_clipboard_and_osk_stays_usable(self):
        cleared = []

        class FakeClipboard:
            def clear(self):
                cleared.append(True)
                return True

        self.server.system_clipboard = FakeClipboard()
        original = host.LOCAL_SESSION_CREDENTIAL_FILE
        host.LOCAL_SESSION_CREDENTIAL_FILE = str(self.root / "credential.json")
        try:
            host.write_local_session_credential("segredo1")
            status, _ = self.post("/__ordax/native/local-session",
                                  {"action": "lock"})
        finally:
            host.LOCAL_SESSION_CREDENTIAL_FILE = original
        self.assertEqual(status, 200)
        self.assertTrue(self.server.local_session_locked)
        self.assertEqual(cleared, [True])
        lock_ui = (ROOT / "system/surface/ui/local-session-lock.mjs").read_text()
        self.assertIn('classList?.contains("ordax-osk")', lock_ui)
        vault_ui = (ROOT / "system/surface/ui/browser-vault-controls.mjs").read_text()
        self.assertIn("revealTimeoutMs", vault_ui)
        self.assertIn("clearRevealTimers()", vault_ui)

    def test_static_listing_and_methods_closed(self):
        (self.root / "asset.txt").write_text("ok")
        status, _ = self.get("/")
        self.assertEqual(status, 404)
        req = Request(f"{self.origin}/asset.txt", method="PUT", data=b"x")
        try:
            with urlopen(req, timeout=5) as r:
                status = r.status
        except HTTPError as exc:
            status = exc.code
        self.assertEqual(status, 405)


class McpSecretPathTests(unittest.TestCase):
    def test_text_tools_refuse_secret_paths_but_not_code_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = root / "ordax" / "mcp" / "key"
            secret.parent.mkdir(parents=True)
            secret.write_text("segredo")
            with self.assertRaises(ValueError):
                agent.tool_read_text_file({"path": str(secret)})
            with self.assertRaises(ValueError):
                agent.tool_write_text_file(
                    {"path": str(secret), "content": "x"})
            env = root / ".env"
            env.write_text("A=1")
            with self.assertRaises(ValueError):
                agent.tool_read_text_file({"path": str(env)})
            code = root / "token_utils.py"
            code.write_text("x = 1\n")
            self.assertIn("x = 1",
                          agent.tool_read_text_file({"path": str(code)})["content"])


class LanShareTests(unittest.TestCase):
    def test_expired_share_and_streaming_download(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.bin").write_bytes(b"x" * 7000)
            share = media.LanShare(root, host="127.0.0.1", token="t" * 24,
                                   ttl_seconds=3600)
            info = share.start()
            try:
                with urlopen(
                        f"http://127.0.0.1:{info['port']}/{'t' * 24}/a.bin",
                        timeout=5) as r:
                    self.assertEqual(len(r.read()), 7000)
                share.expires_at = 0
                try:
                    urlopen(f"http://127.0.0.1:{info['port']}/{'t' * 24}/a.bin",
                            timeout=5)
                    self.fail("expired share served a file")
                except HTTPError as exc:
                    self.assertEqual(exc.code, 410)
            finally:
                share.stop()


class RelayContractTests(unittest.TestCase):
    def test_relay_fails_closed_without_secret(self):
        worker = (ROOT / "tools" / "mcp-relay" / "worker.mjs").read_text()
        self.assertIn("relay secret not configured", worker)
        self.assertIn('request.method !== "POST"', worker)
        self.assertNotIn("if (env.ORDAX_STICK_MCP_KEY) {", worker)
        # Key-hash comparison is constant-time, never short-circuiting.
        self.assertIn("timingSafeEqualHex(hash, expected)", worker)
        self.assertNotIn("hash !== expected", worker)


if __name__ == "__main__":
    unittest.main()

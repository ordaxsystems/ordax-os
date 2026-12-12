"""LAN transport security: derived key + TLS pin, master never on LAN."""
import base64
import hashlib
import hmac
import importlib.util
import json
import os
import socket
import ssl
import stat
import struct
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MASTER = "m" * 64


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LanTlsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["ORDAX_STATE_DIR"] = self.tmp.name
        os.environ.pop("ORDAX_MCP_LAN_TLS", None)
        os.environ.pop("ORDAX_OPENSSL_BIN", None)
        self.agent = load("stick_mcp_agent_tls",
                          ROOT / "system/services/mcp-agent/agent.py")
        self.servers = []

    def tearDown(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()
        self.tmp.cleanup()
        os.environ.pop("ORDAX_STATE_DIR", None)
        os.environ.pop("ORDAX_MCP_LAN_TLS", None)
        os.environ.pop("ORDAX_OPENSSL_BIN", None)

    def start(self, **kw):
        server = self.agent.start_lan_server(
            MASTER, host="127.0.0.1", port=0, **kw)
        self.assertIsNotNone(server)
        self.servers.append(server)
        return server

    def post(self, port, key=None, scheme="https", raw_headers=None):
        headers = {"Content-Type": "application/json"}
        if key is not None:
            headers["Authorization"] = f"Bearer {key}"
        if raw_headers:
            headers.update(raw_headers)
        req = urllib.request.Request(
            f"{scheme}://127.0.0.1:{port}/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 1,
                             "method": "tools/list"}).encode(),
            headers=headers, method="POST")
        ctx = ssl._create_unverified_context() if scheme == "https" else None
        try:
            with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null")

    def test_derivation_is_domain_separated_hmac(self):
        derived = self.agent.derive_lan_key(MASTER)
        self.assertEqual(derived, hmac.new(
            MASTER.encode(), b"ordax-mcp-lan-v1",
            hashlib.sha256).hexdigest())
        self.assertNotEqual(derived, MASTER)
        self.assertNotEqual(derived, self.agent.derive_lan_key("n" * 64))

    def test_tls_cert_persistent_pinned_and_private(self):
        context, identity, error = self.agent.ensure_lan_tls()
        self.assertIsNone(error)
        self.assertIsNotNone(context)
        cert = Path(self.tmp.name) / "mcp/lan-tls/cert.pem"
        key = Path(self.tmp.name) / "mcp/lan-tls/key.pem"
        self.assertEqual(stat.S_IMODE(key.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(cert.parent.stat().st_mode), 0o700)
        der = base64.b64decode("".join(
            line for line in cert.read_text().splitlines()
            if line and not line.startswith("-----")))
        self.assertEqual(identity["fingerprint_sha256"],
                         hashlib.sha256(der).hexdigest())
        self.assertTrue(identity["spki_pin_sha256"])
        # Second call reuses the same cert: fingerprint is stable to pin.
        _ctx2, identity2, _err = self.agent.ensure_lan_tls()
        self.assertEqual(identity, identity2)
        # Corrupt pair regenerates instead of breaking the LAN hand.
        key.write_text("not a key")
        _ctx3, identity3, error3 = self.agent.ensure_lan_tls()
        self.assertIsNone(error3)
        self.assertNotEqual(identity3["fingerprint_sha256"],
                            identity["fingerprint_sha256"])

    def test_https_derived_only_master_rejected(self):
        server = self.start()
        port = server.server_address[1]
        derived = self.agent.derive_lan_key(MASTER)
        self.assertEqual(self.post(port)[0], 401)
        self.assertEqual(self.post(port, key=MASTER)[0], 401)
        self.assertEqual(self.post(port, key=derived)[0], 200)
        # Plain HTTP to the TLS port must not serve anything.
        with self.assertRaises(Exception):
            self.post(port, key=derived, scheme="http")
        # The server object never holds the master key.
        self.assertEqual(server.lan_key, derived)
        self.assertNotIn(MASTER, vars(server).values())

    def test_client_can_verify_with_pinned_cert_file(self):
        server = self.start()
        port = server.server_address[1]
        cert = Path(self.tmp.name) / "mcp/lan-tls/cert.pem"
        ctx = ssl.create_default_context(cafile=str(cert))
        req = urllib.request.Request(
            f"https://127.0.0.1:{port}/mcp",
            data=json.dumps({"jsonrpc": "2.0", "id": 1,
                             "method": "ping"}).encode(),
            headers={"Authorization":
                     f"Bearer {self.agent.derive_lan_key(MASTER)}"},
            method="POST")
        with urllib.request.urlopen(req, timeout=10, context=ctx) as resp:
            self.assertEqual(resp.status, 200)

    def test_tls_unavailable_falls_back_derived_http_never_master(self):
        os.environ["ORDAX_OPENSSL_BIN"] = "/nonexistent/openssl"
        server = self.start()
        self.assertIsNone(server.tls_identity)
        self.assertEqual(server.tls_error, "openssl-binary-missing")
        port = server.server_address[1]
        derived = self.agent.derive_lan_key(MASTER)
        self.assertEqual(self.post(port, key=MASTER, scheme="http")[0], 401)
        self.assertEqual(self.post(port, key=derived, scheme="http")[0], 200)

    def test_auth_throttle_and_non_ascii_bearer(self):
        self.agent.LAN_AUTH_FAIL_LIMIT = 3
        self.agent.LAN_AUTH_FAIL_DELAY = 0
        server = self.start(use_tls=False)
        port = server.server_address[1]
        for _ in range(3):
            self.assertEqual(
                self.post(port, key="wrong", scheme="http")[0], 401)
        # Even the right key is throttled from a flooding source IP.
        derived = self.agent.derive_lan_key(MASTER)
        self.assertEqual(self.post(port, key=derived, scheme="http")[0], 429)

    def test_non_ascii_bearer_is_401_not_crash(self):
        server = self.start(use_tls=False)
        port = server.server_address[1]
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        try:
            sock.sendall(
                b"POST /mcp HTTP/1.1\r\nHost: x\r\n"
                b"Authorization: Bearer caf\xe9\r\n"
                b"Content-Length: 2\r\n\r\n{}")
            self.assertIn(b" 401 ", sock.recv(4096))
        finally:
            sock.close()

    def test_ambiguous_framing_refused(self):
        server = self.start(use_tls=False)
        port = server.server_address[1]
        derived = self.agent.derive_lan_key(MASTER)
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        try:
            sock.sendall(
                f"POST /mcp HTTP/1.1\r\nHost: x\r\n"
                f"Authorization: Bearer {derived}\r\n"
                f"Content-Length: 2\r\nContent-Length: 999\r\n\r\n{{}}"
                .encode())
            self.assertIn(b" 400 ", sock.recv(4096))
        finally:
            sock.close()

    def test_network_status_and_mdns_publish_fingerprint_not_key(self):
        key_dir = Path(self.tmp.name) / "mcp"
        key_dir.mkdir(parents=True, exist_ok=True)
        (key_dir / "key").write_text(MASTER + "\n")
        out = self.agent.execute({"tool": "network_status"})["result"]
        self.assertEqual(out["lan_scheme"], "https")
        self.assertRegex(out["lan_tls_fingerprint_sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(out["lan_tls_spki_pin_sha256"])
        blob = json.dumps(out)
        self.assertNotIn(MASTER, blob)
        self.assertNotIn(self.agent.derive_lan_key(MASTER), blob)
        query = (struct.pack(">HHHHHH", 1, 0, 1, 0, 0, 0)
                 + self.agent._dns_name("_ordax-mcp._tcp.local")
                 + struct.pack(">HH", 16, 1))
        resp = self.agent.mdns_response_for(query, "192.168.1.50")
        self.assertIn(b"scheme=https", resp)
        self.assertIn(b"fp=" + out["lan_tls_fingerprint_sha256"].encode(),
                      resp)
        self.assertNotIn(MASTER.encode(), resp)

    def test_derived_key_and_tls_key_are_redacted_and_refused(self):
        key_dir = Path(self.tmp.name) / "mcp"
        key_dir.mkdir(parents=True, exist_ok=True)
        (key_dir / "key").write_text(MASTER + "\n")
        derived = self.agent.derive_lan_key(MASTER)
        self.assertNotIn(derived,
                         self.agent.redact_secrets(f"leak {derived} end"))
        self.assertTrue(self.agent._is_sensitive_path(
            "state/ordax/mcp/lan-tls/key.pem"))
        self.assertTrue(self.agent._is_sensitive_path(
            "state/ordax/mcp/lan-tls/cert.pem"))

    def test_openssl_binary_in_runtime_recipe(self):
        defconfig = (ROOT / "bootstrap/surface-runtime/configs/"
                     "ordax_surface_defconfig").read_text()
        build = (ROOT / "bootstrap/surface-runtime/build.py").read_text()
        self.assertIn("BR2_PACKAGE_LIBOPENSSL_BIN=y", defconfig)
        self.assertIn('"BR2_PACKAGE_LIBOPENSSL_BIN=y"', build)


    def test_stalled_tls_handshake_does_not_block_lan(self):
        # One silent TCP client used to freeze the accept loop (wrap
        # on the listening socket): every legitimate LAN client timed
        # out until the stalled socket closed.
        server = self.start()
        port = server.server_address[1]
        derived = self.agent.derive_lan_key(MASTER)
        stall = socket.create_connection(("127.0.0.1", port), timeout=5)
        try:
            status, payload = self.post(port, key=derived)
            self.assertEqual(status, 200)
            self.assertEqual(len(payload["result"]["tools"]), 29)
        finally:
            stall.close()

    def test_bound_status_is_what_server_serves(self):
        server = self.start()
        status = self.agent.lan_tls_status()
        self.assertTrue(status["enabled"])
        self.assertEqual(status["fingerprint_sha256"],
                         server.tls_identity["fingerprint_sha256"])
        # Corrupting the cert on disk afterwards must not change what
        # network_status/mDNS advertise: the bound server still serves
        # the captured identity.
        key = Path(self.tmp.name) / "mcp/lan-tls/key.pem"
        key.write_text("corrupt")
        self.assertEqual(self.agent.lan_tls_status(), status)
        self.assertEqual(
            self.agent._existing_tls_identity()["fingerprint_sha256"],
            status["fingerprint_sha256"])


if __name__ == "__main__":
    unittest.main()

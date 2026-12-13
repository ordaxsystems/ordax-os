"""Disposable, real Native HTTP first-run route proof; no physical storage is touched."""

from functools import partial
import http.client
import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "system" / "surface" / "runtime" / "native_host_server.py"
spec = importlib.util.spec_from_file_location("ordax_native_first_run_http_proof", HOST)
native = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(native)


class NativeFirstRunHttpTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="ordax-oobe-http-")
        self.root = Path(self.temporary.name)
        (self.root / "index.html").write_text("<!doctype html><title>OrdaX</title>", encoding="utf-8")
        self.receipt = self.root / "first-run.json"
        self.original_receipt = native.FIRST_RUN_FILE
        native.FIRST_RUN_FILE = str(self.receipt)
        handler = partial(native.NativeHostHandler, directory=str(self.root))
        try:
            self.server = native.NativeHostServer(
                ("127.0.0.1", 0),
                handler,
                user_root=str(self.root),
                power_request_path=str(self.root / "power-request"),
                network_session_dir=str(self.root),
            )
        except BaseException:
            native.FIRST_RUN_FILE = self.original_receipt
            self.temporary.cleanup()
            raise
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        native.FIRST_RUN_FILE = self.original_receipt
        self.temporary.cleanup()

    def request(self, method="GET", *, path=native.FIRST_RUN_PATH, value=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        outgoing = dict(headers or {})
        body = None
        if value is not None:
            body = json.dumps(value, separators=(",", ":")).encode("utf-8")
            outgoing["Content-Type"] = "application/json"
        try:
            connection.request(method, path, body=body, headers=outgoing)
            response = connection.getresponse()
            status = response.status
            response_body = response.read()
            return status, response_body
        finally:
            connection.close()

    def complete(self, account_mode="local-only"):
        return {
            **native.initial_first_run_state(),
            "completed": True,
            "accountMode": account_mode,
        }

    def await_link_state(self, expected, timeout=5.0):
        # Connect is async by design: POST answers "connecting" at once
        # and the named failure is observed through lock-free status.
        deadline = time.monotonic() + timeout
        body = b""
        while time.monotonic() < deadline:
            status, body = self.request(
                "GET", path=native.NETWORK_MANAGEMENT_PATH,
                headers={native.NETWORK_TOKEN_HEADER: self.server.network_token},
            )
            self.assertEqual(status, 200)
            state = (json.loads(body).get("linkState") or {}).get("state")
            if state == expected:
                return body
            time.sleep(0.02)
        self.fail(f"linkState never became {expected!r}; last body: {body!r}")

    def test_wifi_psk_derivation_falls_back_when_openssl_pbkdf2_is_missing(self):
        expected = "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e"
        with mock.patch.object(native.hashlib, "pbkdf2_hmac", None):
            self.assertEqual(native.derive_wpa_psk("IEEE", "password"), expected)

    def test_wifi_connect_internal_exception_keeps_native_http_reachable(self):
        # Native failures (including the old missing-PBKDF2 AttributeError)
        # must not terminate the HTTP response and become a false "Surface
        # unreachable" error. No POST replay and no secrets cross the wire.
        with mock.patch.object(native, "queue_network_broker_request",
                               side_effect=AttributeError("secret-password-must-not-leak")) as queued:
            status, body = self.request(
                "POST", path=native.NETWORK_MANAGEMENT_PATH,
                headers={native.NETWORK_TOKEN_HEADER: self.server.network_token},
                value={"action": "connect", "ssid": "IEEE", "password": "password"},
            )
        queued.assert_called_once()
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["linkState"]["state"], "connecting")
        self.assertNotIn(b"secret", body)
        failure = self.await_link_state("network-native-failure")
        self.assertNotIn(b"secret", failure)
        self.assertEqual(self.request()[0], 200)

    def test_wifi_connect_reports_missing_key_derivation_before_broker_dispatch(self):
        with mock.patch.object(native, "network_broker_available", return_value=True), \
                mock.patch.object(native, "hashlib", spec=[]):
            status, body = self.request(
                "POST", path=native.NETWORK_MANAGEMENT_PATH,
                headers={native.NETWORK_TOKEN_HEADER: self.server.network_token},
                value={"action": "connect", "ssid": "IEEE", "password": "password"},
            )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["linkState"]["state"], "connecting")
        self.await_link_state("wifi-key-derivation-unavailable")
        self.assertFalse(Path(self.server.network_paths["request"]).exists())
        self.assertEqual(self.request()[0], 200)

    def test_real_http_completion_is_durable_and_replay_is_idempotent(self):
        status, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), native.initial_first_run_state())
        self.assertFalse(self.receipt.exists())

        completed = self.complete()
        status, body = self.request(
            "POST",
            value=completed,
            headers={
                "Origin": f"http://127.0.0.1:{self.port}",
                "Sec-Fetch-Site": "same-origin",
            },
        )
        self.assertEqual((status, body), (204, b""))
        self.assertTrue(self.receipt.exists())
        self.assertEqual(json.loads(self.receipt.read_text(encoding="utf-8")), completed)
        self.assertEqual(self.request()[0], 200)
        self.assertEqual(json.loads(self.request()[1]), completed)
        self.assertEqual(self.request("POST", value=completed)[0], 204)
        self.assertEqual(json.loads(self.receipt.read_text(encoding="utf-8")), completed)

    def test_real_http_rejects_conflicting_identity_and_malformed_state(self):
        self.assertEqual(self.request("POST", value=self.complete())[0], 204)
        self.assertEqual(self.request("POST", value=self.complete("identity"))[0], 500)
        self.assertEqual(self.request("POST", value=native.initial_first_run_state())[0], 500)
        self.assertEqual(self.request("POST", value={"completed": True})[0], 400)
        self.assertEqual(json.loads(self.request()[1]), self.complete())

    def test_real_http_boundary_rejects_foreign_origin_and_host(self):
        completed = self.complete()
        foreign = {
            "Origin": "https://foreign.example",
            "Sec-Fetch-Site": "cross-site",
        }
        self.assertEqual(self.request("POST", value=completed, headers=foreign)[0], 403)
        self.assertEqual(self.request("GET", headers=foreign)[0], 403)
        self.assertEqual(self.request("POST", value=completed, headers={
            "Host": f"foreign.example:{self.port}",
        })[0], 403)
        self.assertFalse(self.receipt.exists())

    def test_existing_corrupt_receipt_is_never_overwritten(self):
        self.receipt.write_text("{corrupt", encoding="utf-8")
        self.assertEqual(json.loads(self.request()[1]), native.initial_first_run_state())
        self.assertEqual(self.request("POST", value=self.complete())[0], 500)
        self.assertEqual(self.receipt.read_text(encoding="utf-8"), "{corrupt")

    def test_existing_non_utf8_receipt_reads_as_initial_and_is_never_overwritten(self):
        self.receipt.write_bytes(b"\xff\xfe{broken")
        self.assertEqual(json.loads(self.request()[1]), native.initial_first_run_state())
        self.assertEqual(self.request("POST", value=self.complete())[0], 500)
        self.assertEqual(self.receipt.read_bytes(), b"\xff\xfe{broken")


if __name__ == "__main__":
    unittest.main()

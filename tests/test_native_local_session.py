import hashlib
import hmac
import importlib.util
import http.client
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "system/surface/runtime/native_host_server.py"
ADAPTER = ROOT / "system/adapters/native/local-session.mjs"
CONTRACT = ROOT / "system/contracts/local-session.mjs"
COMPOSITION = ROOT / "system/composition/native/main.mjs"
FIRST_RUN = ROOT / "system/surface/ui/first-run.mjs"
SETTINGS = ROOT / "system/surface/ui/settings-overview-controls.mjs"
SETTINGS_I18N = ROOT / "system/services/i18n/catalog/settings.mjs"
SETTINGS_SECTIONS = ROOT / "system/services/surface/settings-sections.mjs"
LOCK = ROOT / "system" / "surface" / "ui" / "local-session-lock.mjs"
LOCAL_SESSION_I18N = ROOT / "system" / "services" / "i18n" / "catalog" / "local-session.mjs"

spec = importlib.util.spec_from_file_location("ordax_native_local_session_test", HOST)
host = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(host)


class NativeLocalSessionTests(unittest.TestCase):
    def setUp(self):
        self.original_credential_file = host.LOCAL_SESSION_CREDENTIAL_FILE
        self.tempdir = tempfile.TemporaryDirectory()
        host.LOCAL_SESSION_CREDENTIAL_FILE = str(Path(self.tempdir.name) / "local-session-credential.json")

    def tearDown(self):
        host.LOCAL_SESSION_CREDENTIAL_FILE = self.original_credential_file
        self.tempdir.cleanup()

    def test_scrypt_credential_is_atomic_private_and_never_plaintext(self):
        secret = "local-passphrase-42"
        host.write_local_session_credential(secret)
        path = Path(host.LOCAL_SESSION_CREDENTIAL_FILE)
        self.assertTrue(path.is_file())
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        raw = path.read_text(encoding="utf-8")
        self.assertNotIn(secret, raw)
        payload = json.loads(raw)
        self.assertEqual(payload["schema"], "ordax.local-session-credential/1")
        self.assertEqual(payload["kdf"], "scrypt")
        self.assertEqual(payload["n"], 1 << 15)
        self.assertEqual(payload["r"], 8)
        self.assertEqual(payload["p"], 1)
        self.assertRegex(payload["saltHex"], r"^[0-9a-f]{64}$")
        self.assertRegex(payload["verifierHex"], r"^[0-9a-f]{64}$")
        self.assertTrue(host.verify_local_session_secret(secret))
        self.assertFalse(host.verify_local_session_secret("wrong-secret"))

    def test_credential_presence_means_new_host_session_starts_locked(self):
        host.write_local_session_credential("local-passphrase-42")
        server = SimpleNamespace(local_session_locked=True)
        snapshot = host.local_session_snapshot(server)
        self.assertEqual(snapshot["schema"], "ordax.local-session/1")
        self.assertEqual(snapshot["state"], "locked")
        self.assertTrue(snapshot["credentialConfigured"])
        self.assertTrue(snapshot["canLock"])
        self.assertEqual(
            snapshot["protectionScope"],
            "surface-session-not-storage-encryption",
        )

    def test_malformed_credential_presence_still_keeps_new_session_locked(self):
        path = Path(host.LOCAL_SESSION_CREDENTIAL_FILE)
        path.write_text('{"schema":"corrupt"}\n', encoding="utf-8")
        server = SimpleNamespace(local_session_locked=True)
        snapshot = host.local_session_snapshot(server)
        self.assertEqual(snapshot["state"], "locked")
        self.assertTrue(snapshot["credentialConfigured"])
        with self.assertRaises(ValueError):
            host.read_local_session_credential()

    def test_removing_credential_returns_session_to_unlocked_non_lockable_state(self):
        host.write_local_session_credential("local-passphrase-42")
        host.remove_local_session_credential()
        server = SimpleNamespace(local_session_locked=False)
        snapshot = host.local_session_snapshot(server)
        self.assertEqual(snapshot["state"], "unlocked")
        self.assertFalse(snapshot["credentialConfigured"])
        self.assertFalse(snapshot["canLock"])

    @unittest.skipUnless(os.name == "posix", "Credential file safety requires POSIX")
    def test_unsafe_credential_entries_never_authenticate(self):
        path = Path(host.LOCAL_SESSION_CREDENTIAL_FILE)
        for case in ("symbolic-link", "hard-link", "directory", "fifo", "public-mode", "oversized", "invalid-utf8"):
            with self.subTest(case=case):
                host.write_local_session_credential("local-passphrase-42")
                target = path.with_name("other-credential")
                if case in ("symbolic-link", "hard-link"):
                    target.write_bytes(path.read_bytes())
                    target.chmod(0o600)
                    path.unlink()
                    if case == "symbolic-link":
                        path.symlink_to(target)
                    else:
                        os.link(target, path)
                elif case == "directory":
                    path.unlink()
                    path.mkdir()
                elif case == "fifo":
                    path.unlink()
                    os.mkfifo(path, 0o600)
                elif case == "public-mode":
                    path.chmod(0o644)
                elif case == "oversized":
                    path.write_bytes(path.read_bytes() + b" " * host.MAX_LOCAL_SESSION_CREDENTIAL_BYTES)
                elif case == "invalid-utf8":
                    path.write_bytes(b"\xff\xfe")
                self.assertTrue(host.local_session_credential_present())
                with self.assertRaises(ValueError):
                    host.verify_local_session_secret("local-passphrase-42")
                if path.is_dir():
                    path.rmdir()
                else:
                    path.unlink()

    @unittest.skipUnless(os.name == "posix", "Native credential descriptors require POSIX")
    def test_replacement_between_lstat_and_open_fails_closed(self):
        path = Path(host.LOCAL_SESSION_CREDENTIAL_FILE)
        host.write_local_session_credential("local-passphrase-42")
        target = path.with_name("replacement")
        target.write_bytes(path.read_bytes())
        target.chmod(0o600)
        original_open = os.open

        def replace_on_open(filename, flags, *args, **kwargs):
            if filename == str(path):
                path.unlink()
                path.symlink_to(target)
            return original_open(filename, flags, *args, **kwargs)

        with patch.object(host.os, "open", side_effect=replace_on_open):
            with self.assertRaises(ValueError):
                host.verify_local_session_secret("local-passphrase-42")

    def test_unreadable_credential_cannot_establish_absence(self):
        with patch.object(host.os, "lstat", side_effect=PermissionError("denied")):
            self.assertTrue(host.local_session_credential_present())
            with self.assertRaises(ValueError):
                host.read_local_session_credential()

    def test_lost_credential_cannot_unlock_live_session(self):
        host.write_local_session_credential("local-passphrase-42")
        state = SimpleNamespace(local_session_locked=True)
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).unlink()
        snapshot = host.local_session_snapshot(state)
        self.assertTrue(state.local_session_locked)
        self.assertEqual(snapshot["state"], "locked")
        self.assertTrue(snapshot["credentialConfigured"])

    def test_power_lock_helper_locks_session_and_vault_when_credential_configured(self):
        host.write_local_session_credential("local-passphrase-42")
        gateway = SimpleNamespace(
            locked=False,
            lock_local_session=lambda: setattr(gateway, "locked", True),
        )
        server = SimpleNamespace(
            local_session_lock=threading.Lock(),
            local_session_locked=False,
            account_gateway=gateway,
        )
        self.assertTrue(host.lock_local_session_for_power(server))
        self.assertTrue(server.local_session_locked)
        self.assertTrue(gateway.locked)
        # Already locked: idempotent, no error, still locked.
        self.assertTrue(host.lock_local_session_for_power(server))

    def test_power_lock_helper_is_noop_without_credential(self):
        server = SimpleNamespace(
            local_session_lock=threading.Lock(),
            local_session_locked=False,
            account_gateway=None,
        )
        self.assertFalse(host.lock_local_session_for_power(server))
        self.assertFalse(server.local_session_locked)

    @unittest.skipUnless(os.name == "posix", "Native HTTP power test requires POSIX")
    def test_http_suspend_locks_unlocked_session_before_sleeping(self):
        host.write_local_session_credential("local-passphrase-42")
        server = host.NativeHostServer(
            ("127.0.0.1", 0), host.NativeHostHandler,
            user_root=self.tempdir.name,
            power_request_path=str(Path(self.tempdir.name) / "power-request"),
            network_session_dir=self.tempdir.name,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))
        self.assertTrue(server.local_session_locked)

        def post(path, payload, headers=None):
            connection = http.client.HTTPConnection(*server.server_address, timeout=2)
            try:
                connection.request(
                    "POST", path,
                    body=json.dumps(payload),
                    headers={"Content-Type": "application/json", **(headers or {})},
                )
                response = connection.getresponse()
                response.read()
                return response.status
            finally:
                connection.close()

        self.assertEqual(
            post(host.LOCAL_SESSION_PATH, {"action": "unlock", "secret": "local-passphrase-42"}),
            200,
        )
        self.assertFalse(server.local_session_locked)

        started = []
        with patch.object(host, "suspend_token", return_value="mem"), \
                patch.object(host, "start_suspend_thread", side_effect=lambda paths: started.append(paths) or True):
            self.assertEqual(
                post(
                    host.POWER_PATH, {"action": "suspend"},
                    headers={"X-OrdaX-Power-Token": server.power_token},
                ),
                202,
            )
        self.assertEqual(len(started), 1)
        # The lock must already be in force when the suspend begins, so
        # resume lands on the lock screen instead of the open desktop.
        self.assertTrue(server.local_session_locked)

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires Linux")
    def test_http_snapshot_does_not_unlock_after_credential_loss(self):
        host.write_local_session_credential("local-passphrase-42")
        server = host.NativeHostServer(
            ("127.0.0.1", 0), host.NativeHostHandler,
            user_root=self.tempdir.name,
            power_request_path=str(Path(self.tempdir.name) / "power-request"),
            network_session_dir=self.tempdir.name,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))
        self.assertTrue(server.local_session_locked)
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).unlink()
        connection = http.client.HTTPConnection(*server.server_address, timeout=2)
        try:
            connection.request("GET", host.LOCAL_SESSION_PATH)
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            snapshot = json.loads(response.read())
            self.assertEqual(snapshot["state"], "locked")
            self.assertTrue(snapshot["credentialConfigured"])
            self.assertTrue(server.local_session_locked)
        finally:
            connection.close()

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires POSIX")
    def test_lost_credential_blocks_unlock_and_reconfiguration_over_http(self):
        host.write_local_session_credential("local-passphrase-42")
        server = host.NativeHostServer(
            ("127.0.0.1", 0), host.NativeHostHandler,
            user_root=self.tempdir.name,
            power_request_path=str(Path(self.tempdir.name) / "power-request"),
            network_session_dir=self.tempdir.name,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))
        self.assertTrue(server.local_session_locked)
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).unlink()

        for action in ("unlock", "configure-credential"):
            with self.subTest(action=action):
                connection = http.client.HTTPConnection(*server.server_address, timeout=2)
                try:
                    payload = json.dumps({"action": action, "secret": "replacement-secret"})
                    connection.request(
                        "POST", host.LOCAL_SESSION_PATH,
                        body=payload,
                        headers={"Content-Type": "application/json"},
                    )
                    response = connection.getresponse()
                    response.read()
                    self.assertEqual(response.status, 409)
                    self.assertTrue(server.local_session_locked)
                finally:
                    connection.close()


    @unittest.skipUnless(os.name == "posix", "Native HTTP file gate needs POSIX")
    def test_file_routes_reject_locked_session_before_any_native_filesystem_io(self):
        host.write_local_session_credential("local-passphrase-42")
        server = host.NativeHostServer(
            ("127.0.0.1", 0), host.NativeHostHandler,
            user_root=self.tempdir.name,
            power_request_path=str(Path(self.tempdir.name) / "power-request"),
            network_session_dir=self.tempdir.name,
        )
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), worker.join(timeout=2)))
        self.assertTrue(server.local_session_locked)
        Path(self.tempdir.name, "private.txt").write_text("secret", encoding="utf-8")

        for endpoint in sorted(host.USER_FILE_PATHS):
            for method in ("GET", "HEAD", "POST"):
                with self.subTest(endpoint=endpoint, method=method):
                    connection = http.client.HTTPConnection(*server.server_address, timeout=2)
                    try:
                        connection.request(method, endpoint)
                        response = connection.getresponse()
                        response.read()
                        self.assertEqual(response.status, 423)
                    finally:
                        connection.close()

        # Without a credential, an intentionally unlocked local session keeps
        # its existing Files surface behavior, including directory listing.
        with server.local_session_lock:
            server.local_session_locked = False
        connection = http.client.HTTPConnection(*server.server_address, timeout=2)
        try:
            connection.request("GET", host.FILES_PATH + "?path=/")
            response = connection.getresponse()
            payload = response.read()
            self.assertEqual(response.status, 200)
            self.assertIn(b"private.txt", payload)
        finally:
            connection.close()
        with server.local_session_lock:
            server.local_session_locked = True
        connection = http.client.HTTPConnection(*server.server_address, timeout=2)
        try:
            connection.request("GET", host.FILES_PATH + "?path=/")
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, 423)
        finally:
            connection.close()

    @unittest.skipUnless(os.name == "posix", "Native HTTP file gate needs POSIX")
    def test_session_lock_applies_during_read_and_aborts_its_response(self):
        server = host.NativeHostServer(
            ("127.0.0.1", 0), host.NativeHostHandler,
            user_root=self.tempdir.name,
            power_request_path=str(Path(self.tempdir.name) / "power-request"),
            network_session_dir=self.tempdir.name,
        )
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), worker.join(timeout=2)))
        with server.local_session_lock:
            server.local_session_locked = False
        entered = threading.Event()
        release = threading.Event()
        lock_applied = threading.Event()
        original = host.list_user_directory

        def paused_listing(root, logical_path):
            entered.set()
            if not release.wait(timeout=3):
                raise TimeoutError("file operation timed out in test")
            return original(root, logical_path)

        def request():
            connection = http.client.HTTPConnection(*server.server_address, timeout=5)
            try:
                connection.request("GET", host.FILES_PATH + "?path=/")
                response = connection.getresponse()
                body = response.read()
                return response.status, body
            finally:
                connection.close()

        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            with patch.object(host, "list_user_directory", side_effect=paused_listing):
                pending = pool.submit(request)
                self.assertTrue(entered.wait(timeout=2))
                def lock_session():
                    with server.local_session_lock:
                        server.local_session_locked = True
                        lock_applied.set()
                applying = pool.submit(lock_session)
                # Reads no longer hold the lock: locking applies at once
                # instead of waiting for a slow media/file client to drain.
                self.assertTrue(lock_applied.wait(timeout=2))
                release.set()
                status, body = pending.result(timeout=4)
                # The admitted read must not deliver private bytes after
                # the lock engaged.
                self.assertEqual(status, 423)
                self.assertNotIn(b"private", body)
                applying.result(timeout=4)
                self.assertTrue(lock_applied.is_set())
        connection = http.client.HTTPConnection(*server.server_address, timeout=2)
        try:
            connection.request("GET", host.FILES_PATH + "?path=/")
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, 423)
        finally:
            connection.close()

    def test_stream_writes_abort_when_session_locks_mid_delivery(self):
        server = SimpleNamespace(
            local_session_lock=threading.Lock(),
            local_session_locked=False,
            local_session_generation=0,
        )
        handler = object.__new__(host.NativeHostHandler)
        handler.server = server
        handler.close_connection = False
        written = []

        class LockingWriter:
            def write(self, chunk):
                written.append(bytes(chunk))
                if len(written) == 1:
                    with server.local_session_lock:
                        server.local_session_locked = True
                        server.local_session_generation += 1

        handler.wfile = LockingWriter()
        handler.connection = SimpleNamespace(shutdown=lambda how: None)
        self.assertTrue(handler._admit_session_stream())
        payload = b"x" * (host.SESSION_STREAM_CHUNK_BYTES * 4)
        self.assertFalse(handler._write_stream_body(payload))
        self.assertEqual(len(written), 1)
        self.assertTrue(handler.close_connection)
        # Unlocking again does not resurrect the aborted generation.
        with server.local_session_lock:
            server.local_session_locked = False
        self.assertFalse(handler._session_stream_admitted())

    def test_owner_apps_file_streams_and_rejects_locked_session(self):
        media = Path(self.tempdir.name, "clip.mp4")
        media.write_bytes(b"m" * (host.SESSION_STREAM_CHUNK_BYTES * 3))
        server = host.NativeHostServer(
            ("127.0.0.1", 0), host.NativeHostHandler,
            user_root=self.tempdir.name,
            power_request_path=str(Path(self.tempdir.name) / "power-request"),
            network_session_dir=self.tempdir.name,
        )
        server.owner_apps = SimpleNamespace(media_roots=(self.tempdir.name,))
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), worker.join(timeout=2)))
        from urllib.parse import quote
        url = host.OWNER_APPS_FILE_PATH + "?path=" + quote(str(media))
        with server.local_session_lock:
            server.local_session_locked = False
        connection = http.client.HTTPConnection(*server.server_address, timeout=5)
        try:
            connection.request("GET", url)
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(len(response.read()), media.stat().st_size)
        finally:
            connection.close()
        with server.local_session_lock:
            server.local_session_locked = True
            server.local_session_generation += 1
        connection = http.client.HTTPConnection(*server.server_address, timeout=5)
        try:
            connection.request("GET", url)
            response = connection.getresponse()
            self.assertEqual(response.status, 423)
            self.assertNotIn(b"mmm", response.read())
        finally:
            connection.close()

    def _recovery_code(self, key=b"test-owner-key-not-a-secret"):
        digest = hmac.new(
            key, b"ordax-local-session-recovery-v1", hashlib.sha256
        ).hexdigest()[:24]
        return "-".join(digest[i:i + 4] for i in range(0, 24, 4))

    def _start_locked_server(self, key_bytes=b"test-owner-key-not-a-secret"):
        host.write_local_session_credential("local-passphrase-42")
        server = host.NativeHostServer(
            ("127.0.0.1", 0), host.NativeHostHandler,
            user_root=self.tempdir.name,
            power_request_path=str(Path(self.tempdir.name) / "power-request"),
            network_session_dir=self.tempdir.name,
        )
        if key_bytes is None:
            server.owner_mcp_key_files = (str(Path(self.tempdir.name) / "missing-key"),)
        else:
            key_file = Path(self.tempdir.name) / "mcp-key"
            key_file.write_bytes(key_bytes + b"\n")
            server.owner_mcp_key_files = (str(key_file),)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))
        self.assertTrue(server.local_session_locked)
        return server

    def _post_unlock(self, server, secret):
        return self._post_action(server, "unlock", secret)

    def _post_action(self, server, action, secret=None):
        payload = {"action": action}
        if secret is not None:
            payload["secret"] = secret
        # 10s, not 2s: each PIN verify is a deliberate scrypt on a
        # possibly loaded shared VM, and the host serializes requests.
        connection = http.client.HTTPConnection(*server.server_address, timeout=10)
        try:
            connection.request(
                "POST", host.LOCAL_SESSION_PATH,
                body=json.dumps(payload),
                headers={"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            body = response.read()
            return response.status, body
        finally:
            connection.close()

    def test_recovery_code_is_domain_separated_from_owner_subject(self):
        key_file = Path(self.tempdir.name) / "mcp-key"
        key_file.write_bytes(b"test-owner-key-not-a-secret\n")
        code = self._recovery_code()
        self.assertTrue(host.verify_owner_recovery_code(code, (str(key_file),)))
        self.assertTrue(
            host.verify_owner_recovery_code(code.replace("-", " ").upper(), (str(key_file),))
        )
        # The public ownerSubjectId hash must never work as recovery code.
        subject = host.owner_subject_id((str(key_file),))
        self.assertFalse(host.verify_owner_recovery_code(subject, (str(key_file),)))
        self.assertFalse(host.verify_owner_recovery_code("0" * 24, (str(key_file),)))
        self.assertFalse(host.verify_owner_recovery_code(code, (str(Path(self.tempdir.name) / "missing"),)))

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires POSIX")
    def test_recovery_code_unlocks_and_wrong_attempts_stay_rate_limited(self):
        server = self._start_locked_server()
        status, _ = self._post_unlock(server, "wrong-secret")
        self.assertEqual(status, 401)
        self.assertTrue(server.local_session_locked)
        self.assertGreater(server.local_session_failures, 0)
        # Rate limit applies to recovery attempts too.
        status, _ = self._post_unlock(server, self._recovery_code())
        self.assertEqual(status, 429)
        self.assertTrue(server.local_session_locked)
        server.local_session_retry_after = 0.0
        status, body = self._post_unlock(server, self._recovery_code())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["state"], "unlocked")
        self.assertFalse(server.local_session_locked)
        self.assertEqual(server.local_session_failures, 0)

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires POSIX")
    def test_recovery_code_unlocks_after_credential_loss(self):
        server = self._start_locked_server()
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).unlink()
        status, _ = self._post_unlock(server, self._recovery_code())
        self.assertEqual(status, 200)
        self.assertFalse(server.local_session_locked)

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires POSIX")
    def test_without_seeded_key_recovery_code_does_not_unlock(self):
        server = self._start_locked_server(key_bytes=None)
        status, _ = self._post_unlock(server, self._recovery_code())
        self.assertEqual(status, 401)
        self.assertTrue(server.local_session_locked)
        server.local_session_retry_after = 0.0
        status, _ = self._post_unlock(server, "local-passphrase-42")
        self.assertEqual(status, 200)
        self.assertFalse(server.local_session_locked)

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires POSIX")
    def test_corrupt_credential_recovery_then_reconfigure_new_pin(self):
        server = self._start_locked_server()
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).write_text(
            '{"schema":"corrupt"}\n', encoding="utf-8"
        )
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).chmod(0o600)
        # While locked, reconfiguring over the corrupt credential is refused.
        status, _ = self._post_action(server, "configure-credential", "new-pin-123456")
        self.assertEqual(status, 409)
        status, _ = self._post_action(server, "remove-credential", "new-pin-123456")
        self.assertEqual(status, 423)
        # Recovery unlock frees the session; then a new PIN can replace
        # the corrupt credential instead of 503 forever.
        status, _ = self._post_unlock(server, self._recovery_code())
        self.assertEqual(status, 200)
        status, body = self._post_action(server, "configure-credential", "new-pin-123456")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["credentialConfigured"])
        self.assertTrue(host.verify_local_session_secret("new-pin-123456"))
        status, _ = self._post_action(server, "lock")
        self.assertEqual(status, 200)
        self.assertTrue(server.local_session_locked)
        status, _ = self._post_unlock(server, "new-pin-123456")
        self.assertEqual(status, 200)
        self.assertFalse(server.local_session_locked)

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires POSIX")
    def test_corrupt_credential_recovery_then_remove(self):
        server = self._start_locked_server()
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).write_text(
            '{"schema":"corrupt"}\n', encoding="utf-8"
        )
        Path(host.LOCAL_SESSION_CREDENTIAL_FILE).chmod(0o600)
        status, _ = self._post_unlock(server, self._recovery_code())
        self.assertEqual(status, 200)
        status, body = self._post_action(server, "remove-credential", "any-secret-123")
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["credentialConfigured"])
        self.assertFalse(Path(host.LOCAL_SESSION_CREDENTIAL_FILE).exists())

    @unittest.skipUnless(os.name == "posix", "Native HTTP session test requires POSIX")
    def test_remove_credential_wrong_pin_shares_unlock_backoff(self):
        server = self._start_locked_server()
        status, _ = self._post_unlock(server, "local-passphrase-42")
        self.assertEqual(status, 200)
        status, _ = self._post_action(server, "remove-credential", "wrong-secret")
        self.assertEqual(status, 401)
        self.assertGreater(server.local_session_failures, 0)
        # Even the right PIN is refused during the backoff window.
        status, _ = self._post_action(
            server, "remove-credential", "local-passphrase-42"
        )
        self.assertEqual(status, 429)
        server.local_session_retry_after = 0.0
        status, _ = self._post_action(
            server, "remove-credential", "local-passphrase-42"
        )
        self.assertEqual(status, 200)
        self.assertEqual(server.local_session_failures, 0)

    def test_lock_screen_documents_recovery_paths(self):
        lock = LOCK.read_text(encoding="utf-8")
        catalog = LOCAL_SESSION_I18N.read_text(encoding="utf-8")
        # The hint is localized: the lock card renders it next to the unlock
        # form (same field accepts the owner recovery code), and the catalog
        # documents both recovery paths in every locale.
        self.assertIn('recovery.textContent = t("localSession.lock.recoveryHint")', lock)
        self.assertIn("card.append(brand, title, copy, form, status, recovery)", lock)
        self.assertIn(
            '"localSession.lock.recoveryHint": "Esqueceu o PIN? Digite aqui o '
            'código de recuperação do dono',
            catalog,
        )
        self.assertIn("owner's recovery code", catalog)
        self.assertEqual(catalog.count("restart_surface"), 2)

    def test_machine_readable_credential_safety_matches_host(self):
        policy = json.loads((ROOT / "docs/contracts/local-session.json").read_text(encoding="utf-8"))
        self.assertEqual(policy["credential"]["maximum_file_bytes"], host.MAX_LOCAL_SESSION_CREDENTIAL_BYTES)
        for property_name in (
            "symbolic_links_allowed",
            "hard_links_allowed",
            "non_regular_entries_allowed",
            "missing_or_corrupt_credential_may_unlock_active_session",
        ):
            self.assertFalse(policy["credential"][property_name])
        self.assertEqual(policy["credential"]["file_mode"], "0600")

    def test_native_http_boundary_is_loopback_and_rate_limited(self):
        text = HOST.read_text(encoding="utf-8")
        self.assertIn('LOCAL_SESSION_PATH = "/__ordax/native/local-session"', text)
        self.assertIn('LOCAL_SESSION_CREDENTIAL_FILE = "/var/lib/ordax/local-session-credential.json"', text)
        self.assertIn("hashlib.scrypt(", text)
        self.assertIn("hmac.compare_digest(actual, expected)", text)
        self.assertIn("self.local_session_retry_after", text)
        self.assertIn("self._empty(429)", text)
        get_section = text.split("def do_GET", 1)[1].split("def do_POST", 1)[0]
        self.assertIn("LOCAL_SESSION_PATH", get_section)
        post_section = text.split("def do_POST", 1)[1]
        self.assertIn("parsed_path == LOCAL_SESSION_PATH", post_section)
        self.assertNotIn("LOCAL_SESSION_CREDENTIAL_FILE", FIRST_RUN.read_text(encoding="utf-8"))

    def test_product_wiring_keeps_local_session_separate_from_online_identity(self):
        adapter = ADAPTER.read_text(encoding="utf-8")
        contract = CONTRACT.read_text(encoding="utf-8")
        composition = COMPOSITION.read_text(encoding="utf-8")
        first_run = FIRST_RUN.read_text(encoding="utf-8")
        settings = SETTINGS.read_text(encoding="utf-8")
        settings_sections = SETTINGS_SECTIONS.read_text(encoding="utf-8")
        settings_i18n = SETTINGS_I18N.read_text(encoding="utf-8")
        lock = LOCK.read_text(encoding="utf-8")
        local_session_i18n = LOCAL_SESSION_I18N.read_text(encoding="utf-8")
        self.assertIn('LOCAL_SESSION_SCHEMA = "ordax.local-session/1"', contract)
        self.assertIn('"/__ordax/native/local-session"', adapter)
        self.assertIn("createNativeLocalSession", composition)
        self.assertIn("mountLocalSessionLock(root, localSession, surface)", composition)
        self.assertIn("assertSurfaceRenderLifecycle", lock)
        self.assertIn("localization.subscribe", lock)
        self.assertIn("unsubscribeLocalization", lock)
        self.assertIn('"localSession.lock.message.rateLimited"', lock)
        self.assertIn('t("localSession.lock.title")', lock)
        self.assertIn('"localSession.lock.title": "Session locked"', local_session_i18n)
        self.assertIn('"localSession.lock.action.unlock": "Unlock"', local_session_i18n)
        self.assertNotIn('"Sessão bloqueada"', lock)
        self.assertNotIn('"PIN ou senha local incorreto."', lock)
        self.assertIn('"security"', first_run)
        self.assertIn("localSessionPort.configureCredential", first_run)
        # Sections have one canonical owner: Settings renders its navigation
        # from SETTINGS_SECTIONS, so the security section is reachable and
        # localized through the same list the search index consumes.
        self.assertIn(
            'Object.freeze({ id: "security", messageId: "settings.section.security" })',
            settings_sections,
        )
        self.assertIn(
            'from "../../services/surface/settings-sections.mjs"', settings
        )
        self.assertIn("for (const section of SETTINGS_SECTIONS)", settings)
        self.assertIn("t(section.messageId)", settings)
        self.assertIn('activeSection === "security"', settings)
        self.assertIn('"settings.section.security": "Segurança"', settings_i18n)
        self.assertIn('"settings.security.title": "Lock this OrdaX"', settings_i18n)
        self.assertIn('"settings.security.message.incorrect": "Incorrect local PIN or password."', settings_i18n)
        self.assertIn('t("settings.security.title")', settings)
        self.assertIn('t(localSessionMessageId)', settings)
        self.assertNotIn('"Bloqueio deste OrdaX"', settings)
        self.assertNotIn('"PIN ou senha local incorreto."', settings)
        self.assertNotIn("supabase", adapter.lower())
        self.assertNotIn("identity-session", adapter)
        self.assertNotIn("account", contract.lower())


if __name__ == "__main__":
    unittest.main()

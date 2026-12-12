"""Regression tests for same-boot Native account continuity without USB secrets."""
from __future__ import annotations

import ctypes
from email.message import Message
from pathlib import Path
import sys
import tempfile
import unittest

RUNTIME = Path(__file__).resolve().parents[1] / "system" / "surface" / "runtime"
sys.path.insert(0, str(RUNTIME))
from native_account_gateway import NativeAccountGateway, NativeAccountGatewayError
from native_account_hot_session import KernelSessionUnavailable, NativeKernelAccountSession

_SYS_ADD_KEY = 248
_SYS_KEYCTL = 250
_KEYCTL_UPDATE = 2
_KEYCTL_REVOKE = 3
_KEYCTL_UNLINK = 9
_KEYCTL_SEARCH = 10
_KEYCTL_READ = 11
_KEYCTL_SET_TIMEOUT = 15


class FakeKeyring:
    """In-memory stand-in for the kernel keyring syscalls of one key."""

    def __init__(self):
        self.keys = {}
        self.revoked = set()
        self.timeouts = {}
        self._next = 100

    def syscall(self, operation, *args):
        if operation == _SYS_ADD_KEY:
            _type, _description, payload_pointer, length, _ring = args
            self._next += 1
            self.keys[self._next] = ctypes.string_at(payload_pointer.value, length.value)
            return self._next
        command = args[0].value
        if command == _KEYCTL_SEARCH:
            live = [key for key in self.keys if key not in self.revoked]
            if not live:
                raise OSError(126, "ENOKEY")
            return live[0]
        key = args[1].value
        if command == _KEYCTL_READ:
            payload = self.keys[key]
            buffer = args[2]
            if not buffer.value:
                return len(payload)
            ctypes.memmove(buffer.value, payload, len(payload))
            return len(payload)
        if command == _KEYCTL_UPDATE:
            self.keys[key] = ctypes.string_at(args[2].value, args[3].value)
            return key
        if command == _KEYCTL_REVOKE:
            self.revoked.add(key)
            return 0
        if command == _KEYCTL_UNLINK:
            self.keys.pop(key, None)
            self.revoked.discard(key)
            return 0
        if command == _KEYCTL_SET_TIMEOUT:
            self.timeouts[key] = args[2].value
            return 0
        raise AssertionError(f"unexpected keyctl command {command}")


def kernel_store(keyring):
    store = NativeKernelAccountSession.__new__(NativeKernelAccountSession)
    store._description = b"ordax.native.account.test"
    store._libc = None
    store._syscall = keyring.syscall
    return store


class FakeKernelMemory:
    def __init__(self):
        self.value = {}
        self.reads = 0

    def load(self):
        self.reads += 1
        return dict(self.value)

    def save(self, cookies):
        self.value = dict(cookies)


class FakeResponse:
    status = 200

    def __init__(self, headers):
        self.headers = Message()
        for value in headers:
            self.headers.add_header("Set-Cookie", value)

    def read(self, _maximum):
        return b'{"authenticated":true}'

    def close(self):
        pass


class FakeOpener:
    def __init__(self, headers):
        self.headers = headers

    def open(self, _request, timeout=None):
        return FakeResponse(self.headers)


class NativeHotSessionTests(unittest.TestCase):
    def test_verified_cookies_survive_new_gateway_instance_same_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_file = Path(tmp) / "session.json"
            memory = FakeKernelMemory()
            first = NativeAccountGateway("https://accounts.example", str(original_file), hot_session_store=memory)
            first._opener = FakeOpener((
                "ordax_access=opaque-access; Secure; HttpOnly",
                "ordax_refresh=opaque-refresh; Secure; HttpOnly",
            ))
            self.assertEqual(first.login("user@example.com", "password-only-in-memory").status, 200)
            self.assertEqual(memory.value, {"ordax_access": "opaque-access", "ordax_refresh": "opaque-refresh"})
            self.assertFalse(original_file.exists(), "USB plaintext session must not exist")

            restarted = NativeAccountGateway("https://accounts.example", str(original_file), hot_session_store=memory)
            self.assertEqual(restarted._cookies, memory.value)
            self.assertEqual(restarted._product_access_token(), "opaque-access")
            restarted._opener = FakeOpener(())
            restarted.logout()
            self.assertEqual(memory.value, {})
            after_logout = NativeAccountGateway("https://accounts.example", str(original_file), hot_session_store=memory)
            self.assertEqual(after_logout._cookies, {})
            self.assertFalse(original_file.exists())

    def test_kernel_failure_does_not_store_tokens_in_usb_or_block_login(self):
        class Unavailable:
            def load(self):
                raise OSError("ENOSYS")
            def save(self, _cookies):
                raise OSError("ENOSYS")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.json"
            client = NativeAccountGateway("https://accounts.example", str(path), hot_session_store=Unavailable())
            self.assertEqual(client._cookies, {})
            client._opener = FakeOpener((
                "ordax_access=a; HttpOnly; Secure",
                "ordax_refresh=b; HttpOnly; Secure",
            ))
            self.assertEqual(client.login("user@example.com", "secret").status, 200)
            self.assertFalse(path.exists())

    def test_plaintext_legacy_session_is_purged_before_keyring_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.json"
            path.write_text('{"ordax_refresh":"unsafe-on-usb"}', encoding="utf-8")
            memory = FakeKernelMemory()
            memory.value = {"ordax_access":"current", "ordax_refresh":"current"}
            client = NativeAccountGateway("https://accounts.example", str(path), hot_session_store=memory)
            self.assertFalse(path.exists())
            self.assertEqual(client._cookies, memory.value)

    def test_partial_or_invalid_save_preserves_stored_hot_session(self):
        store = kernel_store(FakeKeyring())
        full = {"ordax_access": "opaque-access", "ordax_refresh": "opaque-refresh"}
        store.save(full)
        self.assertEqual(store.load(), full)
        with self.assertRaises(KernelSessionUnavailable) as partial:
            store.save({"ordax_refresh": "opaque-refresh"})
        self.assertEqual(str(partial.exception), "account-session-incomplete")
        self.assertEqual(store.load(), full, "a partial mirror must not erase the stored session")
        with self.assertRaises(KernelSessionUnavailable) as invalid:
            store.save({"ordax_access": "bad;value", "ordax_refresh": "opaque-refresh"})
        self.assertEqual(str(invalid.exception), "account-session-invalid-cookie")
        self.assertEqual(store.load(), full)

    def test_empty_save_still_clears_stored_hot_session(self):
        store = kernel_store(FakeKeyring())
        store.save({"ordax_access": "opaque-access", "ordax_refresh": "opaque-refresh"})
        store.save({})
        self.assertEqual(store.load(), {}, "explicit teardown must still erase the kernel key")

    def test_gateway_access_only_deletion_keeps_hot_session_recoverable(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "session.json")
            store = kernel_store(FakeKeyring())
            first = NativeAccountGateway(
                "https://accounts.example", path, hot_session_store=store
            )
            first._opener = FakeOpener((
                "ordax_access=opaque-access; Secure; HttpOnly",
                "ordax_refresh=opaque-refresh; Secure; HttpOnly",
            ))
            self.assertEqual(first.login("user@example.com", "password-only-in-memory").status, 200)
            full = {"ordax_access": "opaque-access", "ordax_refresh": "opaque-refresh"}
            self.assertEqual(store.load(), full)

            # The server revokes only the access cookie; the refresh cookie
            # stays valid, so the hot session must survive the mirror.
            first._opener = FakeOpener(("ordax_access=; Max-Age=0",))
            self.assertEqual(first.registration_policy().status, 200)
            self.assertEqual(first._cookies, {"ordax_refresh": "opaque-refresh"})
            self.assertEqual(store.load(), full)

            restarted = NativeAccountGateway(
                "https://accounts.example", path, hot_session_store=store
            )
            self.assertEqual(restarted._cookies, full)

    def test_kernel_cache_is_linux_amd64_memory_only_and_does_not_touch_file_api(self):
        source = (RUNTIME / "native_account_hot_session.py").read_text(encoding="utf-8")
        self.assertIn("_KEY_SPEC_USER_KEYRING = -4", source)
        self.assertIn("_KEYCTL_REVOKE", source)
        self.assertIn("_SESSION_TTL_SECONDS", source)
        self.assertNotIn("os.write", source)
        self.assertNotIn("open(", source)
        self.assertTrue(hasattr(NativeKernelAccountSession, "clear"))


if __name__ == "__main__":
    unittest.main()

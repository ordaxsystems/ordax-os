import importlib.util
import os
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "system" / "surface" / "runtime" / "native_host_server.py"

spec = importlib.util.spec_from_file_location("ordax_native_power_broker_test", SERVER)
native_host = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(native_host)


class NativePowerBrokerTests(unittest.TestCase):
    def test_supported_actions_require_private_fifo_boundary(self):
        with tempfile.TemporaryDirectory() as temporary:
            request_path = Path(temporary) / "power-request"
            self.assertEqual(native_host.supported_power_actions(str(request_path)), ())
            os.mkfifo(request_path, 0o600)
            # A stale FIFO without a broker reader must not advertise power.
            self.assertEqual(native_host.supported_power_actions(str(request_path)), ())
            reader = os.open(request_path, os.O_RDONLY | os.O_NONBLOCK)
            try:
                self.assertEqual(
                    native_host.supported_power_actions(str(request_path)),
                    ("restart", "shutdown"),
                )
                # Capability discovery is non-destructive and writes no action.
                self.assertEqual(os.read(reader, 64), b"")
            finally:
                os.close(reader)
            self.assertEqual(native_host.supported_power_actions(str(request_path)), ())
            link = Path(temporary) / "linked-power-request"
            link.symlink_to(request_path)
            self.assertEqual(native_host.supported_power_actions(str(link)), ())

    def test_power_action_is_queued_to_fifo_not_executed_in_chroot(self):
        with tempfile.TemporaryDirectory() as temporary:
            request_path = Path(temporary) / "power-request"
            os.mkfifo(request_path, 0o600)
            reader = os.open(request_path, os.O_RDONLY | os.O_NONBLOCK)
            try:
                native_host.queue_power_action(str(request_path), "restart")
                received = os.read(reader, 64).decode("ascii")
            finally:
                os.close(reader)

            self.assertEqual(received, "restart\n")

    def test_unknown_power_action_is_rejected_before_queue(self):
        with tempfile.TemporaryDirectory() as temporary:
            request_path = Path(temporary) / "power-request"
            os.mkfifo(request_path, 0o600)
            with self.assertRaises(ValueError):
                native_host.queue_power_action(str(request_path), "hibernate")


if __name__ == "__main__":
    unittest.main()


class SuspendTests(unittest.TestCase):
    def test_suspend_token_prefers_mem_then_freeze(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary) / "state"
            state.write_text("freeze mem disk\n")
            self.assertEqual(native_host.suspend_token(str(state)), "mem")
            state.write_text("freeze disk\n")
            self.assertEqual(native_host.suspend_token(str(state)), "freeze")
            state.write_text("disk\n")
            self.assertIsNone(native_host.suspend_token(str(state)))
            self.assertIsNone(native_host.suspend_token(str(Path(temporary) / "absent")))

    def test_suspend_unsupported_is_named_error_not_hang(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary) / "state"
            state.write_text("disk\n")
            with self.assertRaises(native_host.SuspendUnsupportedError):
                native_host.request_suspend(str(state))

    def test_suspend_writes_token_and_recovers_after_resume(self):
        with tempfile.TemporaryDirectory() as temporary:
            state = Path(temporary) / "state"
            state.write_text("freeze mem\n")
            result = native_host.request_suspend(str(state))
            self.assertEqual(state.read_text(), "mem\n")
            self.assertEqual(result["state"], "mem")
            self.assertIn("network", result["recovery"])
            self.assertIn("clock", result["recovery"])

    def test_resume_recovery_never_raises_without_broker(self):
        result = native_host.recover_after_resume(
            native_host.network_broker_paths("/nonexistent-session-dir")
        )
        self.assertTrue(result["network"].startswith("unavailable"))

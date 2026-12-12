"""System clipboard provider (wl-copy/wl-paste) contract."""

from __future__ import annotations

import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from system.surface.runtime import system_clipboard
from system.surface.runtime.system_clipboard import (
    SystemClipboardError,
    WaylandSystemClipboard,
)

ENV = {"PATH": "/usr/bin", "WAYLAND_DISPLAY": "wayland-0", "XDG_RUNTIME_DIR": "/run/user/1000"}


class FakeRunner:
    def __init__(self, *, paste_stdout=b"", returncode=0, stderr=b"", raises=None):
        self.calls = []
        self.paste_stdout = paste_stdout
        self.returncode = returncode
        self.stderr = stderr
        self.raises = raises

    def __call__(self, argv, *, input_bytes, timeout, env, max_stdout_bytes):
        self.calls.append((argv, input_bytes, timeout, env, max_stdout_bytes))
        if self.raises is not None:
            raise self.raises
        stdout = self.paste_stdout if argv[0].endswith("wl-paste") else b""
        return subprocess.CompletedProcess(argv, self.returncode, stdout, self.stderr)


def provider(runner, **kwargs):
    return WaylandSystemClipboard(
        copy_binary="/usr/bin/wl-copy",
        paste_binary="/usr/bin/wl-paste",
        runner=runner,
        environ=dict(ENV),
        **kwargs,
    )


class SystemClipboardProviderTests(unittest.TestCase):
    def test_copy_sends_text_over_stdin_with_utf8_type(self):
        runner = FakeRunner()
        self.assertTrue(provider(runner).copy_text("olá\nmundo"))
        argv, input_bytes, timeout, env, cap = runner.calls[0]
        self.assertEqual(argv, ["/usr/bin/wl-copy", "--type", "text/plain;charset=utf-8"])
        self.assertEqual(input_bytes, "olá\nmundo".encode("utf-8"))
        self.assertEqual(timeout, system_clipboard.CLIPBOARD_TIMEOUT_SECONDS)
        self.assertEqual(cap, system_clipboard.MAX_CLIPBOARD_TEXT_BYTES)
        self.assertEqual(env["WAYLAND_DISPLAY"], "wayland-0")
        self.assertNotIn("HOME", env)

    def test_paste_requests_text_without_appended_newline(self):
        runner = FakeRunner(paste_stdout="colado".encode("utf-8"))
        self.assertEqual(provider(runner).paste_text(), "colado")
        argv, input_bytes, *_ = runner.calls[0]
        self.assertEqual(argv, ["/usr/bin/wl-paste", "--type", "text", "--no-newline"])
        self.assertEqual(input_bytes, b"")

    def test_empty_clipboard_pastes_empty_string_not_error(self):
        runner = FakeRunner(returncode=1, stderr=b"Nothing is copied\n")
        self.assertEqual(provider(runner).paste_text(), "")

    def test_missing_binary_and_missing_wayland_fail_honestly(self):
        runner = FakeRunner()
        missing = WaylandSystemClipboard(environ={"PATH": "", **{k: v for k, v in ENV.items() if k != "PATH"}}, runner=runner)
        self.assertEqual(missing.status()["reason"], "provider-missing")
        with self.assertRaises(SystemClipboardError) as caught:
            missing.copy_text("x")
        self.assertEqual(caught.exception.reason, "provider-missing")

        no_wayland = WaylandSystemClipboard(
            copy_binary="/usr/bin/wl-copy", paste_binary="/usr/bin/wl-paste",
            runner=runner, environ={"PATH": "/usr/bin"},
        )
        self.assertEqual(no_wayland.status(), {
            "schema": "ordax.system-clipboard/1", "available": False, "reason": "host-unavailable",
        })
        with self.assertRaises(SystemClipboardError) as caught:
            no_wayland.paste_text()
        self.assertEqual(caught.exception.reason, "host-unavailable")
        self.assertEqual(runner.calls, [])

        # Relative display without XDG_RUNTIME_DIR cannot connect.
        relative = WaylandSystemClipboard(
            copy_binary="/usr/bin/wl-copy", paste_binary="/usr/bin/wl-paste",
            runner=runner, environ={"PATH": "/usr/bin", "WAYLAND_DISPLAY": "wayland-0"},
        )
        self.assertEqual(relative.status()["reason"], "host-unavailable")
        self.assertTrue(provider(runner).status()["available"])

    def test_client_failure_timeout_and_oversize_are_honest(self):
        failed = provider(FakeRunner(returncode=1, stderr=b"compositor said no\n"))
        with self.assertRaises(SystemClipboardError) as caught:
            failed.copy_text("x")
        self.assertEqual(caught.exception.reason, "operation-failed")
        self.assertIn("compositor said no", str(caught.exception))

        timed = provider(FakeRunner(raises=subprocess.TimeoutExpired(["wl-copy"], 3.0)))
        with self.assertRaises(SystemClipboardError) as caught:
            timed.paste_text()
        self.assertEqual(caught.exception.reason, "timeout")

        with self.assertRaises(SystemClipboardError) as caught:
            provider(FakeRunner()).copy_text("x" * (system_clipboard.MAX_CLIPBOARD_TEXT_BYTES + 1))
        self.assertEqual(caught.exception.reason, "too-large")

        oversize = provider(FakeRunner(paste_stdout=b"x" * (system_clipboard.MAX_CLIPBOARD_TEXT_BYTES + 1)))
        with self.assertRaises(SystemClipboardError) as caught:
            oversize.paste_text()
        self.assertEqual(caught.exception.reason, "too-large")

        invalid = provider(FakeRunner(paste_stdout=b"\xff\xfe"))
        with self.assertRaises(SystemClipboardError) as caught:
            invalid.paste_text()
        self.assertEqual(caught.exception.reason, "invalid-text")

    def test_clear_uses_wl_copy_clear(self):
        runner = FakeRunner()
        self.assertTrue(provider(runner).clear())
        self.assertEqual(runner.calls[0][0], ["/usr/bin/wl-copy", "--clear"])


class BoundedRunnerTests(unittest.TestCase):
    """The real runner against fake client scripts (no compositor)."""

    def _script(self, directory: str, name: str, body: str) -> str:
        path = Path(directory) / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
        return str(path)

    def test_forked_child_holding_stderr_does_not_block_copy(self):
        # wl-copy forks a selection server that keeps stderr open after
        # the parent exits; the runner must not wait for stderr EOF.
        with tempfile.TemporaryDirectory() as directory:
            copy = self._script(
                directory, "wl-copy",
                "cat >/dev/null\n(sleep 5 >&2) &\nexit 0\n",
            )
            clipboard = WaylandSystemClipboard(
                copy_binary=copy, paste_binary=copy, environ=dict(ENV),
            )
            started = time.monotonic()
            self.assertTrue(clipboard.copy_text("texto"))
            self.assertLess(time.monotonic() - started, 2.0)

    def test_oversize_stdout_is_killed_and_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            paste = self._script(
                directory, "wl-paste",
                "while :; do printf 'xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx'; done\n",
            )
            clipboard = WaylandSystemClipboard(
                copy_binary=paste, paste_binary=paste, environ=dict(ENV),
            )
            with self.assertRaises(SystemClipboardError) as caught:
                clipboard.paste_text()
            self.assertEqual(caught.exception.reason, "too-large")

    def test_hung_client_times_out(self):
        with tempfile.TemporaryDirectory() as directory:
            paste = self._script(directory, "wl-paste", "sleep 30\n")
            original = system_clipboard.CLIPBOARD_TIMEOUT_SECONDS
            system_clipboard.CLIPBOARD_TIMEOUT_SECONDS = 0.3
            try:
                clipboard = WaylandSystemClipboard(
                    copy_binary=paste, paste_binary=paste, environ=dict(ENV),
                )
                with self.assertRaises(SystemClipboardError) as caught:
                    clipboard.paste_text()
            finally:
                system_clipboard.CLIPBOARD_TIMEOUT_SECONDS = original
            self.assertEqual(caught.exception.reason, "timeout")

    def test_real_round_trip_through_files(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory) / "clipboard.txt"
            copy = self._script(directory, "wl-copy", f"cat > {store}\n")
            paste = self._script(directory, "wl-paste", f"cat {store}\n")
            clipboard = WaylandSystemClipboard(
                copy_binary=copy, paste_binary=paste, environ=dict(ENV),
            )
            self.assertTrue(clipboard.copy_text("ida e volta ✓"))
            self.assertEqual(clipboard.paste_text(), "ida e volta ✓")


    def test_sensitive_copy_auto_clears_only_if_unchanged(self):
        import time as _time
        runner = FakeRunner(paste_stdout="segredo".encode())
        clipboard = provider(runner)
        self.assertTrue(clipboard.copy_text("segredo", clear_after_seconds=0.05))
        _time.sleep(0.3)
        argv_list = [call[0] for call in runner.calls]
        self.assertIn(["/usr/bin/wl-copy", "--clear"], argv_list)
        # Newer owner copy is never erased by the old secret's timer.
        runner2 = FakeRunner(paste_stdout="outra coisa".encode())
        clipboard2 = provider(runner2)
        clipboard2.copy_text("segredo", clear_after_seconds=0.05)
        _time.sleep(0.3)
        self.assertNotIn(["/usr/bin/wl-copy", "--clear"],
                         [call[0] for call in runner2.calls])
        with self.assertRaises(SystemClipboardError):
            clipboard.copy_text("x", clear_after_seconds=0)


if __name__ == "__main__":
    unittest.main()

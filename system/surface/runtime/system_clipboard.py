"""System clipboard through the standard Wayland wl-copy/wl-paste clients.

This provider is the host-side owner for copying and pasting plain text
outside the WebView (where ``navigator.clipboard`` may be absent or
denied). It does not install packages or assume a distribution: the
binaries come from the immutable Surface runtime (vendored
wl-clipboard, see ``bootstrap/surface-runtime/external``), and every
failure is reported honestly instead of faking success.

Bounds: text is capped at ``MAX_CLIPBOARD_TEXT_BYTES``, each client run
has a hard timeout, stdout is read with a cap (a huge clipboard from
another app cannot exhaust host memory) and stderr is kept only as a
short diagnostic. Text travels over stdin/stdout, never argv, so it is
not visible in the process list.

``wl-copy`` forks a child that keeps serving the selection after the
parent exits. That child inherits stderr, so waiting for stderr EOF
would block until the selection is replaced; the bounded runner below
therefore finishes once the parent exited and stdout reached EOF
(wl-copy redirects its own stdout to /dev/null before forking), then
drains whatever stderr is already available.
"""

from __future__ import annotations

import os
import selectors
import shutil
import subprocess
import threading
import time
from typing import Any, Callable

SYSTEM_CLIPBOARD_SCHEMA = "ordax.system-clipboard/1"
MAX_CLIPBOARD_TEXT_BYTES = 1024 * 1024
MAX_STDERR_BYTES = 4096
CLIPBOARD_TIMEOUT_SECONDS = 3.0
COPY_MIME_TYPE = "text/plain;charset=utf-8"
# wl-paste's "text" selector prefers text/plain;charset=utf-8, then
# text/plain, then any text type; it never returns binary content.
PASTE_TYPE_SELECTOR = "text"


class SystemClipboardError(ValueError):
    """A clipboard operation could not be completed, with a stable reason.

    ``reason`` is one of ``provider-missing`` (wl-copy/wl-paste not
    installed), ``host-unavailable`` (no Wayland session),
    ``operation-failed`` (the client or compositor rejected it),
    ``timeout``, ``too-large`` or ``invalid-text``.
    """

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


class _OutputTooLarge(Exception):
    pass


def _bounded_run(
    argv: list[str],
    *,
    input_bytes: bytes,
    timeout: float,
    env: dict[str, str],
    max_stdout_bytes: int,
) -> subprocess.CompletedProcess[bytes]:
    """Run ``argv`` with capped stdin/stdout/stderr and a hard deadline.

    Raises ``subprocess.TimeoutExpired`` on deadline and
    ``_OutputTooLarge`` when stdout exceeds the cap; in both cases the
    direct child is killed and reaped before raising.
    """
    proc = subprocess.Popen(
        argv,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    stdout = bytearray()
    stderr = bytearray()
    pending = memoryview(input_bytes)
    stdout_eof = False
    deadline = time.monotonic() + timeout
    selector = selectors.DefaultSelector()
    for stream in (proc.stdout, proc.stderr):
        os.set_blocking(stream.fileno(), False)
    os.set_blocking(proc.stdin.fileno(), False)
    selector.register(proc.stdout, selectors.EVENT_READ, "stdout")
    selector.register(proc.stderr, selectors.EVENT_READ, "stderr")
    if pending:
        selector.register(proc.stdin, selectors.EVENT_WRITE, "stdin")
    else:
        proc.stdin.close()
    try:
        while True:
            if proc.poll() is not None and stdout_eof:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                proc.kill()
                proc.wait()
                raise subprocess.TimeoutExpired(argv, timeout)
            for key, _mask in selector.select(min(remaining, 0.05)):
                if key.data == "stdin":
                    try:
                        written = os.write(key.fd, pending[:65536])
                        pending = pending[written:]
                    except (BlockingIOError, InterruptedError):
                        continue
                    except (BrokenPipeError, OSError):
                        pending = pending[:0]
                    if not pending:
                        selector.unregister(proc.stdin)
                        proc.stdin.close()
                    continue
                try:
                    chunk = os.read(key.fd, 65536)
                except (BlockingIOError, InterruptedError):
                    continue
                if not chunk:
                    selector.unregister(key.fileobj)
                    if key.data == "stdout":
                        stdout_eof = True
                    continue
                if key.data == "stdout":
                    stdout += chunk
                    if len(stdout) > max_stdout_bytes:
                        proc.kill()
                        proc.wait()
                        raise _OutputTooLarge(
                            f"clipboard output exceeds {max_stdout_bytes} bytes"
                        )
                elif len(stderr) < MAX_STDERR_BYTES:
                    stderr += chunk[: MAX_STDERR_BYTES - len(stderr)]
        # The parent exited; a forked wl-copy child may still hold
        # stderr open while serving the selection. Drain only what is
        # already there instead of waiting for an EOF that comes when
        # the selection is replaced.
        while len(stderr) < MAX_STDERR_BYTES:
            try:
                chunk = os.read(proc.stderr.fileno(), MAX_STDERR_BYTES - len(stderr))
            except (BlockingIOError, InterruptedError, OSError):
                break
            if not chunk:
                break
            stderr += chunk
        return subprocess.CompletedProcess(argv, proc.wait(), bytes(stdout), bytes(stderr))
    finally:
        selector.close()
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
        if proc.poll() is None:
            proc.kill()
            proc.wait()


class WaylandSystemClipboard:
    """Plain-text system clipboard via wl-copy/wl-paste."""

    def __init__(
        self,
        *,
        copy_binary: str | None = None,
        paste_binary: str | None = None,
        runner: Callable[..., subprocess.CompletedProcess[bytes]] = _bounded_run,
        environ: dict[str, str] | None = None,
    ):
        self.environ = dict(os.environ if environ is None else environ)
        path = self.environ.get("PATH")
        self.copy_binary = copy_binary or shutil.which("wl-copy", path=path)
        self.paste_binary = paste_binary or shutil.which("wl-paste", path=path)
        self.runner = runner
        self._lock = threading.RLock()

    def _wayland_reason(self) -> str | None:
        display = self.environ.get("WAYLAND_DISPLAY", "")
        if not display:
            return "host-unavailable"
        # libwayland resolves a relative display name under
        # XDG_RUNTIME_DIR; without it the connection cannot succeed.
        if not os.path.isabs(display) and not self.environ.get("XDG_RUNTIME_DIR"):
            return "host-unavailable"
        return None

    def status(self) -> dict[str, Any]:
        """Presence of the provider and session, without touching content.

        ``available`` means both clients are installed and a Wayland
        session is named; it does not probe the compositor or read the
        user's clipboard. Operations still fail honestly if the
        compositor rejects them.
        """
        if not self.copy_binary or not self.paste_binary:
            reason: str | None = "provider-missing"
        else:
            reason = self._wayland_reason()
        return {
            "schema": SYSTEM_CLIPBOARD_SCHEMA,
            "available": reason is None,
            "reason": reason,
        }

    def _run(self, binary: str | None, args: list[str], input_bytes: bytes, *, empty_ok: bool = False) -> bytes:
        if not binary:
            raise SystemClipboardError(
                "provider-missing", "wl-copy/wl-paste is not installed"
            )
        if self._wayland_reason() is not None:
            raise SystemClipboardError(
                "host-unavailable", "Wayland session is unavailable"
            )
        env = {
            key: value
            for key, value in self.environ.items()
            if key in {"PATH", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY"}
        }
        env["LC_ALL"] = "C"
        try:
            result = self.runner(
                [binary, *args],
                input_bytes=input_bytes,
                timeout=CLIPBOARD_TIMEOUT_SECONDS,
                env=env,
                max_stdout_bytes=MAX_CLIPBOARD_TEXT_BYTES,
            )
        except subprocess.TimeoutExpired as exc:
            raise SystemClipboardError(
                "timeout", "clipboard client did not finish in time"
            ) from exc
        except _OutputTooLarge as exc:
            raise SystemClipboardError(
                "too-large", "clipboard text exceeds the size limit"
            ) from exc
        except OSError as exc:
            raise SystemClipboardError(
                "provider-missing", f"clipboard client could not start: {exc}"
            ) from exc
        if len(result.stdout or b"") > MAX_CLIPBOARD_TEXT_BYTES:
            raise SystemClipboardError(
                "too-large", "clipboard text exceeds the size limit"
            )
        if result.returncode != 0:
            detail = (result.stderr or b"").decode("utf-8", "replace").strip()
            # An empty clipboard is a normal state, not a failure.
            if empty_ok and detail == "Nothing is copied":
                return b""
            message = "clipboard operation failed"
            if detail:
                message = f"{message}: {detail[:200]}"
            raise SystemClipboardError("operation-failed", message)
        return result.stdout or b""

    def copy_text(
        self, text: str, *, clear_after_seconds: float | None = None
    ) -> bool:
        """Copy ``text`` to the system clipboard; True only on success.

        With ``clear_after_seconds`` (sensitive copy, e.g. a vault
        password) a daemon timer clears the selection after the delay,
        but only if it still holds exactly this text -- a newer copy by
        the owner is never erased by an old secret's timer.
        """
        if not isinstance(text, str):
            raise SystemClipboardError("invalid-text", "clipboard text must be a string")
        if clear_after_seconds is not None and not (
            isinstance(clear_after_seconds, (int, float))
            and not isinstance(clear_after_seconds, bool)
            and 0 < clear_after_seconds <= 300
        ):
            raise SystemClipboardError(
                "invalid-text", "clear_after_seconds must be within (0, 300]"
            )
        encoded = text.encode("utf-8")
        if len(encoded) > MAX_CLIPBOARD_TEXT_BYTES:
            raise SystemClipboardError(
                "too-large", "clipboard text exceeds the size limit"
            )
        with self._lock:
            self._run(self.copy_binary, ["--type", COPY_MIME_TYPE], encoded)
        if clear_after_seconds is not None:
            timer = threading.Timer(
                float(clear_after_seconds), self._clear_if_matches, args=(text,)
            )
            timer.daemon = True
            timer.start()
        return True

    def _clear_if_matches(self, expected: str) -> None:
        try:
            with self._lock:
                raw = self._run(
                    self.paste_binary,
                    ["--type", PASTE_TYPE_SELECTOR, "--no-newline"],
                    b"",
                    empty_ok=True,
                )
                if raw.decode("utf-8", "replace") == expected:
                    self._run(self.copy_binary, ["--clear"], b"")
        except Exception:
            pass  # best-effort expiry; never crash the host from a timer

    def paste_text(self) -> str:
        """Return the clipboard text, or ``""`` when nothing is copied."""
        with self._lock:
            # --no-newline keeps the content faithful: wl-paste would
            # otherwise append a newline that was never copied.
            raw = self._run(
                self.paste_binary,
                ["--type", PASTE_TYPE_SELECTOR, "--no-newline"],
                b"",
                empty_ok=True,
            )
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SystemClipboardError(
                "invalid-text", "clipboard content is not valid UTF-8 text"
            ) from exc

    def clear(self) -> bool:
        """Clear the system clipboard; True only on success."""
        with self._lock:
            self._run(self.copy_binary, ["--clear"], b"")
        return True

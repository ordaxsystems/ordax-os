"""Owner-apps player endpoint: direct URL + Range, never a whole-file blob.

The Surface player points at /__ordax/native/owner-apps-file.  Before this,
the handler read_bytes() the entire file and answered 200 with no
Accept-Ranges, so seek re-downloaded everything and a large film sat in
host RAM.  These tests pin the streaming contract: fd open confined to the
media roots, 206 slices, HEAD without body, 416, If-Range, and rejection
of anything outside the roots (including a symlink escaping them).
"""
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
import native_host_server as native_host  # noqa: E402


class _FakeHandler:
    def __init__(self, headers):
        self.headers = headers
        self.status = None
        self.sent_headers = {}
        self.wfile = io.BytesIO()

    def _session_stream_admitted(self):
        return True

    def send_response(self, status):
        self.status = status

    def send_header(self, name, value):
        self.sent_headers[name] = value

    def end_headers(self):
        pass


class OwnerAppsFileRangeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "media"
        self.root.mkdir()
        self.payload = bytes(range(256)) * 64  # 16 KiB, position-visible
        (self.root / "filme.mp4").write_bytes(self.payload)

    def tearDown(self):
        self._tmp.cleanup()

    def _serve(self, headers, head_only=False, raw=None):
        opened = native_host.open_owner_apps_file(
            raw if raw is not None else str(self.root / "filme.mp4"),
            [self.root])
        self.assertIsNotNone(opened)
        mime, fd, size, etag = opened
        handler = _FakeHandler(headers(etag) if callable(headers) else headers)
        try:
            native_host.NativeHostHandler._write_media_preview(
                handler, mime, fd, size, etag, head_only=head_only)
        finally:
            os.close(fd)
        return handler, mime, etag

    def test_seek_range_returns_206_slice_only(self):
        handler, mime, _etag = self._serve({"Range": "bytes=1000-1999"})
        self.assertEqual(handler.status, 206)
        self.assertEqual(mime, "video/mp4")
        self.assertEqual(handler.sent_headers["Content-Range"],
                         f"bytes 1000-1999/{len(self.payload)}")
        self.assertEqual(handler.sent_headers["Accept-Ranges"], "bytes")
        self.assertEqual(handler.wfile.getvalue(), self.payload[1000:2000])

    def test_full_and_suffix_and_unsatisfiable(self):
        handler, _m, _e = self._serve({})
        self.assertEqual(handler.status, 200)
        self.assertEqual(handler.wfile.getvalue(), self.payload)
        handler, _m, _e = self._serve({"Range": "bytes=-10"})
        self.assertEqual(handler.status, 206)
        self.assertEqual(handler.wfile.getvalue(), self.payload[-10:])
        handler, _m, _e = self._serve(
            {"Range": f"bytes={len(self.payload)}-"})
        self.assertEqual(handler.status, 416)
        self.assertEqual(handler.sent_headers["Content-Range"],
                         f"bytes */{len(self.payload)}")
        self.assertEqual(handler.wfile.getvalue(), b"")

    def test_head_and_if_range(self):
        handler, _m, etag = self._serve(
            {"Range": "bytes=0-99"}, head_only=True)
        self.assertEqual(handler.status, 206)
        self.assertEqual(handler.sent_headers["Content-Length"], "100")
        self.assertEqual(handler.wfile.getvalue(), b"")
        # Stale validator: full current body, never a slice of a new file
        # spliced onto the old one.
        handler, _m, _e = self._serve(
            {"Range": "bytes=0-99", "If-Range": '"stale"'})
        self.assertEqual(handler.status, 200)
        self.assertEqual(handler.wfile.getvalue(), self.payload)
        handler, _m, _e = self._serve(
            lambda tag: {"Range": "bytes=0-99", "If-Range": tag})
        self.assertEqual(handler.status, 206)
        self.assertEqual(handler.wfile.getvalue(), self.payload[:100])

    def test_outside_roots_and_symlink_escape_rejected(self):
        outside = Path(self._tmp.name) / "segredo.mp4"
        outside.write_bytes(b"segredo")
        self.assertIsNone(native_host.open_owner_apps_file(
            str(outside), [self.root]))
        link = self.root / "atalho.mp4"
        link.symlink_to(outside)
        self.assertIsNone(native_host.open_owner_apps_file(
            str(link), [self.root]))
        self.assertIsNone(native_host.open_owner_apps_file("", [self.root]))
        self.assertIsNone(native_host.open_owner_apps_file(
            str(self.root), [self.root]))  # directory is not media
        self.assertIsNone(native_host.open_owner_apps_file(
            str(self.root / "sumiu.mp4"), [self.root]))


if __name__ == "__main__":
    unittest.main()

import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
from http_byte_range import (  # noqa: E402
    RangeNotSatisfiableError,
    if_range_matches,
    parse_byte_range,
)
import native_host_server as native_host  # noqa: E402
from owner_media_share import LanShare  # noqa: E402


class ParseByteRangeTest(unittest.TestCase):
    def test_closed_open_and_suffix_ranges(self):
        self.assertEqual(parse_byte_range("bytes=2-5", 10), (2, 5))
        self.assertEqual(parse_byte_range("bytes=8-", 10), (8, 9))
        self.assertEqual(parse_byte_range("bytes=-3", 10), (7, 9))
        self.assertEqual(parse_byte_range("bytes=-99", 10), (0, 9))
        self.assertEqual(parse_byte_range("bytes=0-99", 10), (0, 9))

    def test_unsatisfiable_ranges_raise(self):
        for header in ("bytes=10-", "bytes=10-20", "bytes=-0"):
            with self.assertRaises(RangeNotSatisfiableError):
                parse_byte_range(header, 10)
        with self.assertRaises(RangeNotSatisfiableError):
            parse_byte_range("bytes=0-", 0)

    def test_malformed_or_multi_range_is_ignored(self):
        for header in (None, "", "items=0-1", "bytes=0-1,4-5",
                       "bytes=5-2", "bytes=-", "bytes=abc-def",
                       "bytes=" + "9" * 40 + "-"):
            self.assertIsNone(parse_byte_range(header, 10), header)

    def test_if_range_only_strong_etag_matches(self):
        self.assertTrue(if_range_matches(None, '"abc"'))
        self.assertTrue(if_range_matches('"abc"', '"abc"'))
        self.assertFalse(if_range_matches('W/"abc"', '"abc"'))
        self.assertFalse(if_range_matches('"other"', '"abc"'))
        self.assertFalse(if_range_matches("Wed, 21 Oct 2015 07:28:00 GMT", '"abc"'))


class _FakeHandler:
    """Minimal stand-in exercising the real _write_media_preview."""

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


class NativeMediaStreamTest(unittest.TestCase):
    def _serve(self, headers, payload=b"0123456789", head_only=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "clip.mp4").write_bytes(payload)
            _name, mime, fd, size, etag = native_host.open_user_media_preview(
                str(root), "/clip.mp4")
            handler = _FakeHandler(headers(etag) if callable(headers) else headers)
            try:
                native_host.NativeHostHandler._write_media_preview(
                    handler, mime, fd, size, etag, head_only=head_only)
            finally:
                os.close(fd)
            return handler, etag

    def test_seek_range_returns_206_slice(self):
        handler, _etag = self._serve({"Range": "bytes=4-6"})
        self.assertEqual(handler.status, 206)
        self.assertEqual(handler.sent_headers["Content-Range"], "bytes 4-6/10")
        self.assertEqual(handler.sent_headers["Accept-Ranges"], "bytes")
        self.assertEqual(handler.wfile.getvalue(), b"456")

    def test_suffix_and_full_and_unsatisfiable(self):
        handler, _ = self._serve({"Range": "bytes=-2"})
        self.assertEqual(handler.wfile.getvalue(), b"89")
        handler, _ = self._serve({})
        self.assertEqual(handler.status, 200)
        self.assertEqual(handler.wfile.getvalue(), b"0123456789")
        handler, _ = self._serve({"Range": "bytes=10-"})
        self.assertEqual(handler.status, 416)
        self.assertEqual(handler.sent_headers["Content-Range"], "bytes */10")
        self.assertEqual(handler.wfile.getvalue(), b"")

    def test_stale_if_range_serves_full_current_body(self):
        handler, etag = self._serve(
            {"Range": "bytes=4-6", "If-Range": '"stale"'})
        self.assertEqual(handler.status, 200)
        self.assertEqual(handler.wfile.getvalue(), b"0123456789")
        handler, _ = self._serve(lambda etag: {"Range": "bytes=4-6", "If-Range": etag})
        self.assertEqual(handler.status, 206)

    def test_head_has_headers_without_body(self):
        handler, _ = self._serve({}, head_only=True)
        self.assertEqual(handler.status, 200)
        self.assertEqual(handler.sent_headers["Content-Length"], "10")
        self.assertEqual(handler.wfile.getvalue(), b"")

    def test_open_rejects_unsupported_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "program.exe").write_bytes(b"MZ")
            with self.assertRaises(native_host.FileSpaceMediaPreviewTypeError):
                native_host.open_user_media_preview(str(root), "/program.exe")
            outside = root / "outside.mp4"
            outside.write_bytes(b"x")
            (root / "escape.mp4").symlink_to(outside)
            with self.assertRaises(OSError):
                native_host.open_user_media_preview(str(root), "/escape.mp4")


class OwnerDevFileTest(unittest.TestCase):
    """The viewers' files are streamed on the Owner USB and exist nowhere else."""

    def test_streamed_only_with_the_owner_apps(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "conta.pdf").write_bytes(b"%PDF-1.7 abc")
            (root / "a.mp3").write_bytes(b"ID3\x04\x00\x00\x00\x00\x00\x02xx" + b"\xff\xfbsom")
            (root / "senha.txt").write_bytes(b"x")
            server = native_host.NativeHostServer(
                ("127.0.0.1", 0), native_host.NativeHostHandler, user_root=tmp,
                power_request_path=str(root / "power"), network_session_dir=tmp)
            server.local_session_locked = False
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()

            def ask(path, method="GET", **headers):
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                try:
                    connection.request(method, f"/__ordax/native/dev-file?path=/{path}", headers=headers)
                    response = connection.getresponse()
                    return response.status, response.headers["Content-Type"], response.read()
                finally:
                    connection.close()

            try:
                self.assertEqual(ask("conta.pdf")[0], 404)
                server.owner_dev_apps = object()
                self.assertEqual(ask("conta.pdf", "HEAD"), (200, "application/pdf", b""))
                self.assertEqual(ask("conta.pdf", Range="bytes=9-"), (206, "application/pdf", b"abc"))
                self.assertEqual(ask("a.mp3"), (200, "audio/mpeg", b"\xff\xfbsom"))
                self.assertEqual(ask("a.mp3", Range="bytes=2-3"), (206, "audio/mpeg", b"so"))
                self.assertEqual(ask("senha.txt")[0], 415)
                self.assertEqual(ask("../conta.pdf")[0], 400)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)


class OwnerDevDataTest(unittest.TestCase):
    """Notes keeps its data in a drawer apart from the signed apps' store."""

    def test_notes_are_kept_and_nothing_else_is(self):
        with tempfile.TemporaryDirectory() as tmp:
            system = Path(__file__).resolve().parents[1] / "system"
            server = native_host.NativeHostServer(
                ("127.0.0.1", 0), native_host.NativeHostHandler, user_root=tmp,
                power_request_path=f"{tmp}/power", network_session_dir=tmp)
            server.local_session_locked = False
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()

            def ask(app, body, kind="application/json"):
                connection = http.client.HTTPConnection(*server.server_address, timeout=5)
                try:
                    connection.request("POST", f"/__ordax/native/dev-app-data/{app}", json.dumps(body), {"Content-Type": kind})
                    response = connection.getresponse()
                    return response.status, response.read()
                finally:
                    connection.close()

            put = {"action": "put", "key": "head", "valueBase64": "b2k=", "expectedRevision": 0}
            try:
                self.assertEqual(ask("notes", put)[0], 404)
                apps = native_host.owner_dev_apps
                server.owner_dev_apps = apps.create("owner-development", str(system), f"{tmp}/store")
                with mock.patch.object(apps, "DATA_ROOT", f"{tmp}/data"):
                    self.assertEqual(ask("notes", put)[0], 200)
                    self.assertIn(b'"valueBase64"', ask("notes", {"action": "get", "key": "head"})[1])
                    status, conflict = ask("notes", put)
                    self.assertEqual((status, json.loads(conflict)["actualRevision"]), (409, 1))
                    self.assertEqual(ask("notes", {"action": "list", "appId": "files"})[0], 400)
                    self.assertEqual(ask("notes", put, "text/plain")[0], 400)
                    self.assertEqual(ask("files", put)[0], 404)
                    server.local_session_locked = True
                    self.assertEqual(ask("notes", {"action": "list"})[0], 423)
            finally:
                server.shutdown()
                server.server_close()
                worker.join(timeout=5)


class LanShareRangeTest(unittest.TestCase):
    def test_media_streams_inline_with_seek(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "filme.mp4").write_bytes(b"0123456789")
            share = LanShare(root, host="127.0.0.1", token="tok123")
            share.start()
            try:
                url = f"http://127.0.0.1:{share.port}/tok123/filme.mp4"
                request = urllib.request.Request(
                    url, headers={"Range": "bytes=3-5"})
                with urllib.request.urlopen(request, timeout=5) as response:
                    self.assertEqual(response.status, 206)
                    self.assertEqual(response.headers["Content-Type"], "video/mp4")
                    self.assertEqual(
                        response.headers["Content-Range"], "bytes 3-5/10")
                    self.assertIsNone(response.headers.get("Content-Disposition"))
                    self.assertEqual(response.read(), b"345")
                request = urllib.request.Request(
                    url, headers={"Range": "bytes=99-"})
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    urllib.request.urlopen(request, timeout=5)
                self.assertEqual(caught.exception.code, 416)
                self.assertEqual(
                    caught.exception.headers["Content-Range"], "bytes */10")
                head = urllib.request.Request(url, method="HEAD")
                with urllib.request.urlopen(head, timeout=5) as response:
                    self.assertEqual(response.headers["Content-Length"], "10")
                    self.assertEqual(response.headers["Accept-Ranges"], "bytes")
                    self.assertEqual(response.read(), b"")
            finally:
                share.stop()


if __name__ == "__main__":
    unittest.main()

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "local_ai_build", ROOT / "bootstrap/local-ai-runtime/build.py"
)
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)

DATA = b"ordax-model-bytes" * 100
SHA = hashlib.sha256(DATA).hexdigest()
URL = "https://huggingface.co/org/model/resolve/abc/model.gguf?download=true"


class FakeResponse:
    def __init__(self, body, status=200, headers=None, url=URL, fail_after=None):
        self.body = body
        self.status = status
        self.headers = headers or {}
        self._url = url
        self.fail_after = fail_after
        self.pos = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self):
        return self._url

    def read(self, size=-1):
        if self.fail_after is not None and self.pos >= self.fail_after:
            raise ConnectionResetError("dropped")
        end = self.pos + size
        if self.fail_after is not None:
            end = min(end, self.fail_after)
        chunk = self.body[self.pos:end]
        self.pos += len(chunk)
        return chunk


class ModelDownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name) / "model.gguf"

    def tearDown(self):
        self.tmp.cleanup()

    def download(self, opener, **kw):
        return BUILD.download_exact(
            URL, self.dest, SHA, len(DATA), opener=opener, sleep=lambda _: None, **kw
        )

    def test_drop_mid_download_resumes_with_range(self):
        requests = []

        def opener(request, timeout):
            requests.append(request)
            if len(requests) == 1:
                return FakeResponse(DATA, fail_after=500)
            offset = int(request.headers["Range"].removeprefix("bytes=").rstrip("-"))
            return FakeResponse(
                DATA[offset:], status=206,
                headers={"Content-Range": f"bytes {offset}-{len(DATA)-1}/{len(DATA)}"},
            )

        self.download(opener)
        self.assertEqual(self.dest.read_bytes(), DATA)
        self.assertEqual(len(requests), 2)
        self.assertIn("Range", requests[1].headers)

    def test_server_ignoring_range_restarts_cleanly(self):
        part = self.dest.with_name(self.dest.name + ".part")
        part.write_bytes(DATA[:400])

        def opener(request, timeout):
            return FakeResponse(DATA, status=200)

        self.download(opener)
        self.assertEqual(self.dest.read_bytes(), DATA)

    def test_complete_part_is_promoted_without_network(self):
        part = self.dest.with_name(self.dest.name + ".part")
        part.write_bytes(DATA)

        def opener(request, timeout):
            raise AssertionError("network must not be touched")

        self.download(opener)
        self.assertEqual(self.dest.read_bytes(), DATA)

    def test_digest_mismatch_discards_partial(self):
        def opener(request, timeout):
            return FakeResponse(b"x" * len(DATA))

        with self.assertRaises(BUILD.RuntimeBuildError):
            self.download(opener)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.dest.with_name(self.dest.name + ".part").exists())

    def test_exhausted_retries_keep_partial_for_next_run(self):
        def opener(request, timeout):
            return FakeResponse(DATA, fail_after=300)

        with self.assertRaises(BUILD.RuntimeBuildError) as ctx:
            self.download(opener, attempts=2)
        self.assertIn("kept for resume", str(ctx.exception))
        part = self.dest.with_name(self.dest.name + ".part")
        self.assertTrue(part.exists())
        self.assertGreater(part.stat().st_size, 0)

    def test_http_redirect_is_refused(self):
        def opener(request, timeout):
            return FakeResponse(DATA, url="http://cdn.example/model.gguf")

        with self.assertRaises(BUILD.RuntimeBuildError):
            self.download(opener)

    def test_wrong_content_range_is_refused(self):
        part = self.dest.with_name(self.dest.name + ".part")
        part.write_bytes(DATA[:400])

        def opener(request, timeout):
            return FakeResponse(
                DATA[400:], status=206,
                headers={"Content-Range": f"bytes 0-{len(DATA)-1}/{len(DATA)}"},
            )

        with self.assertRaises(BUILD.RuntimeBuildError):
            self.download(opener)


if __name__ == "__main__":
    unittest.main()

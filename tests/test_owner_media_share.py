import hashlib
import io
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/surface/runtime"))
from owner_media_share import (  # noqa: E402
    LanShare, OwnerMediaError, ScreenRecorder, capture_screenshot,
    check_app_updates, media_inventory,
)


class OwnerMediaShareTest(unittest.TestCase):
    def test_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp)
            (dev / "video0").touch()
            (dev / "snd").mkdir()
            (dev / "snd/pcmC0D0c").touch()
            (dev / "snd/pcmC0D0p").touch()
            inv = media_inventory(dev)
            self.assertTrue(inv["cameraAvailable"])
            self.assertTrue(inv["microphoneAvailable"])
            self.assertEqual(len(inv["speakers"]), 1)

    def test_screenshot_honest_unavailable_and_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OwnerMediaError):
                capture_screenshot(tmp, which=lambda _n: None)
            def runner(argv, **_kw):
                Path(argv[1]).write_bytes(b"\x89PNG")
                class Done: returncode = 0
                return Done()
            out = capture_screenshot(tmp, runner=runner, which=lambda _n: "/usr/bin/grim")
            self.assertEqual(out["state"], "captured")

    def test_recorder_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(OwnerMediaError):
                ScreenRecorder(tmp, which=lambda _n: None).start()

    def test_lan_share_token_and_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "ola.txt").write_text("oi")
            share = LanShare(root, host="127.0.0.1", token="tok123")
            share.start()
            try:
                url = f"http://127.0.0.1:{share.port}/tok123/ola.txt"
                self.assertEqual(urllib.request.urlopen(url, timeout=5).read(), b"oi")
                with self.assertRaises(Exception):
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{share.port}/tok123/../ola.txt", timeout=5)
                with self.assertRaises(Exception):
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{share.port}/errado/ola.txt", timeout=5)
            finally:
                share.stop()

    def test_app_updates_hash_compare(self):
        payload = b"archive-v2"
        apps = [
            {"appId": "a", "source": "https://x/a.zip",
             "archiveSha256": hashlib.sha256(b"archive-v1").hexdigest()},
            {"appId": "b", "source": None, "archiveSha256": "0" * 64},
        ]
        out = check_app_updates(apps, opener=lambda _u: io.BytesIO(payload))
        self.assertTrue(out["apps"][0]["updateAvailable"])
        self.assertEqual(out["apps"][1]["state"], "no-remote-source")
        self.assertEqual(out["updatesAvailable"], 1)


if __name__ == "__main__":
    unittest.main()

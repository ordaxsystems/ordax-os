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
            sysv = Path(tmp) / "sys-video"
            sysv.mkdir()
            inv = media_inventory(dev, sysv)
            self.assertNotIn("name", inv["cameras"][0])
            self.assertTrue(inv["cameraAvailable"])
            self.assertTrue(inv["microphoneAvailable"])
            self.assertEqual(len(inv["speakers"]), 1)

    def test_inventory_dedupes_metadata_node_and_pcm(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp) / "dev"; sysv = Path(tmp) / "sys"
            dev.mkdir(); (dev / "snd").mkdir()
            for name in ("video0", "video1", "video2"):
                (dev / name).touch()
            (dev / "pcmC0D0c").touch()  # stray root copy must not duplicate
            (dev / "snd/pcmC0D0c").touch(); (dev / "snd/pcmC0D0p").touch()
            physical = Path(tmp) / "usb-cam"; physical.mkdir()
            other = Path(tmp) / "usb-cam2"; other.mkdir()
            for node, index, device in (("video0", "0", physical),
                                        ("video1", "1", physical),
                                        ("video2", "0", other)):
                (sysv / node).mkdir(parents=True)
                (sysv / node / "name").write_text("USB Camera")
                (sysv / node / "index").write_text(index)
                (sysv / node / "device").symlink_to(device)
            inv = media_inventory(dev, sysv)
            self.assertEqual([c["id"] for c in inv["cameras"]], ["video0", "video2"])
            self.assertEqual(inv["cameras"][0]["name"], "USB Camera")
            self.assertEqual(len(inv["microphones"]), 1)
            self.assertTrue(inv["microphones"][0]["path"].endswith("snd/pcmC0D0c"))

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

    def test_screenshot_timeout_is_named_and_keeps_previous(self):
        import subprocess as _sp
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "screenshot.png"
            target.write_bytes(b"\x89PNG-good-previous")
            def slow_runner(argv, **kw):
                Path(argv[1]).write_bytes(b"\x89PNG-partial")
                raise _sp.TimeoutExpired(cmd=argv, timeout=kw.get("timeout", 15))
            with self.assertRaises(OwnerMediaError) as ctx:
                capture_screenshot(tmp, runner=slow_runner,
                                   which=lambda _n: "/usr/bin/grim")
            self.assertEqual(ctx.exception.reason, "screenshot-failed-grim-timeout")
            self.assertEqual(target.read_bytes(), b"\x89PNG-good-previous")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["screenshot.png"])

    def test_screenshot_failure_keeps_previous_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "screenshot.png"
            target.write_bytes(b"\x89PNG-good-previous")
            def fail_runner(_argv, **_kw):
                class Done: returncode = 1
                return Done()
            with self.assertRaises(OwnerMediaError):
                capture_screenshot(tmp, runner=fail_runner,
                                   which=lambda _n: "/usr/bin/grim")
            self.assertEqual(target.read_bytes(), b"\x89PNG-good-previous")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["screenshot.png"])

    def test_screenshot_success_replaces_and_leaves_no_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "screenshot.png"
            target.write_bytes(b"old")
            def runner(argv, **_kw):
                Path(argv[1]).write_bytes(b"\x89PNG-new")
                class Done: returncode = 0
                return Done()
            out = capture_screenshot(tmp, runner=runner, which=lambda _n: "/usr/bin/grim")
            self.assertEqual(out["bytes"], len(b"\x89PNG-new"))
            self.assertEqual(target.read_bytes(), b"\x89PNG-new")
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ["screenshot.png"])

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

    def test_lan_share_range_head_and_reshare_after_expiry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "filme.bin").write_bytes(b"0123456789")
            share = LanShare(root, host="127.0.0.1", token="tok123",
                             ttl_seconds=3600)
            share.start()
            try:
                base = f"http://127.0.0.1:{share.port}/tok123/filme.bin"
                req = urllib.request.Request(base, headers={"Range": "bytes=2-5"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.status, 206)
                    self.assertEqual(resp.headers["Content-Range"], "bytes 2-5/10")
                    self.assertEqual(resp.read(), b"2345")
                req = urllib.request.Request(base, headers={"Range": "bytes=-3"})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.read(), b"789")
                req = urllib.request.Request(base, headers={"Range": "bytes=99-"})
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=5)
                self.assertEqual(ctx.exception.code, 416)
                req = urllib.request.Request(base, method="HEAD")
                with urllib.request.urlopen(req, timeout=5) as resp:
                    self.assertEqual(resp.headers["Content-Length"], "10")
                    self.assertEqual(resp.read(), b"")
                # Expired: wrong token sees 404 (no oracle), right sees 410,
                # and re-sharing rotates to a live URL.
                share.expires_at = 0
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(
                        f"http://127.0.0.1:{share.port}/errado/filme.bin", timeout=5)
                self.assertEqual(ctx.exception.code, 404)
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(base, timeout=5)
                self.assertEqual(ctx.exception.code, 410)
                out = share.start()
                self.assertNotIn("tok123", out["url"])
                new_url = out["url"].replace("ordax.local", "127.0.0.1") + "filme.bin"
                self.assertEqual(
                    urllib.request.urlopen(new_url, timeout=5).read(), b"0123456789")
            finally:
                share.stop()
            share.stop()  # idempotent, no shutdown deadlock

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

    def test_app_updates_head_etag_avoids_download_and_dedupes(self):
        calls = []
        class Head:
            status = 200
            headers = {"ETag": '"v1"', "Content-Length": "999"}
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def read(self, _n=-1): raise AssertionError("body downloaded")
        def opener(req):
            calls.append(req.get_method())
            return Head()
        app = {"appId": "a", "source": "https://x/a.zip",
               "archiveSha256": "0" * 64, "archiveBytes": 10,
               "archiveEtag": '"v1"'}
        out = check_app_updates([app, dict(app, appId="b")], opener=opener)
        self.assertEqual(calls, ["HEAD"])  # shared source checked once
        self.assertEqual([a["state"] for a in out["apps"]],
                         ["up-to-date", "up-to-date"])

    def test_app_updates_signed_source_failure_is_named(self):
        import urllib.error
        def opener(req):
            raise urllib.error.HTTPError(req.full_url, 403, "no", {}, None)
        app = {"appId": "a", "source": "https://x/a.zip",
               "archiveSha256": "0" * 64, "sourceHadQuery": True}
        out = check_app_updates([app], opener=opener)
        self.assertEqual(out["apps"][0]["state"],
                         "source-signed-url-not-reusable")


if __name__ == "__main__":
    unittest.main()

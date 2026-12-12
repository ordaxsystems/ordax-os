#!/usr/bin/env python3
"""Owner local apps: URL install (bounded, safe archive), list, uninstall.

No external network: downloads go through an injected fake opener, plus one
real download from a loopback HTTP server through the default opener.
"""

from __future__ import annotations

import hashlib
import os
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
import warnings
import zipfile
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

import owner_local_apps as ola


def make_zip(entries: dict[str, bytes], *, modes: dict[str, int] | None = None) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        for name, data in entries.items():
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = (modes or {}).get(name)
            if mode is not None:
                info.external_attr = mode << 16
                info.create_system = 3
            bundle.writestr(info, data)
    return buffer.getvalue()


def make_tar_gz(entries: dict[str, bytes], *, extra=None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as bundle:
        for name, data in entries.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
        if extra is not None:
            extra(bundle)
    return buffer.getvalue()


class FakeResponse:
    def __init__(self, body: bytes, *, url: str, status: int = 200,
                 headers: dict | None = None):
        self._body = io.BytesIO(body)
        self._url = url
        self.status = status
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value

    def read(self, size: int = -1) -> bytes:
        return self._body.read(size)

    def geturl(self) -> str:
        return self._url

    def close(self) -> None:
        self._body.close()


class FakeOpener:
    """Maps URL -> body bytes, FakeResponse, or exception; records requests."""

    def __init__(self, routes: dict):
        self.routes = routes
        self.requests: list[str] = []

    def open(self, request, timeout=None):
        url = request.full_url
        self.requests.append(url)
        route = self.routes[url]
        if isinstance(route, BaseException):
            raise route
        if isinstance(route, FakeResponse):
            return route
        return FakeResponse(
            route, url=url, headers={"Content-Length": str(len(route))}
        )


class OwnerLocalAppsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.install_root = self.root / "slots"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def payload(self, source: str, **extra) -> dict:
        return {
            "source": source,
            "warningAcknowledged": True,
            "verified": False,
            **extra,
        }

    def install(self, url: str, body: bytes, **kwargs):
        opener = kwargs.pop("opener", FakeOpener({url: body}))
        return ola.install_local_app_from_url(
            self.payload(url, **kwargs.pop("payload_extra", {})),
            install_root=self.install_root,
            opener=opener,
            **kwargs,
        )

    def assert_reason(self, reason: str, status: int, fn, *args, **kwargs):
        with self.assertRaises(ola.OwnerLocalAppError) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.reason, reason)
        self.assertEqual(caught.exception.status, status)

    # -- happy paths -------------------------------------------------------

    def test_zip_install_unwraps_wrapper_and_writes_unverified_receipt(self):
        archive = make_zip({
            "notes-1.0/index.html": b"<h1>notes</h1>",
            "notes-1.0/app.js": b"export {}",
            # A receipt shipped inside the archive must never be trusted.
            "notes-1.0/.ordax-local-install.json": b'{"verified": true}',
        })
        url = "https://example.test/releases/notes.zip?token=signed-secret"
        result = self.install(url, archive)
        self.assertEqual(result["state"], "installed")
        self.assertEqual(result["appId"], "notes")
        self.assertIs(result["verified"], False)
        self.assertTrue(result["warning"])
        self.assertEqual(result["format"], "zip")
        self.assertEqual(
            result["archiveSha256"], hashlib.sha256(archive).hexdigest()
        )
        # Signed query is used for the download but never persisted.
        self.assertEqual(result["source"], "https://example.test/releases/notes.zip")
        installed = self.install_root / "local" / "notes"
        self.assertEqual(
            (installed / "index.html").read_text(encoding="utf-8"), "<h1>notes</h1>"
        )
        receipt = json.loads(
            (installed / ".ordax-local-install.json").read_text(encoding="utf-8")
        )
        self.assertIs(receipt["verified"], False)
        self.assertTrue(receipt["sourceHadQuery"])
        self.assertEqual(receipt["archiveRootStripped"], "notes-1.0")
        self.assertNotIn("signed-secret", json.dumps(receipt))

    def test_tar_gz_install_at_archive_root_with_explicit_app_id(self):
        archive = make_tar_gz({
            "index.html": b"<h1>tar</h1>",
            "assets/style.css": b"body{}",
        })
        result = self.install(
            "http://127.0.0.1:9/download?id=7",
            archive,
            payload_extra={"appId": "tar-app"},
        )
        self.assertEqual(result["format"], "tar.gz")
        self.assertEqual(result["fileCount"], 2)
        installed = self.install_root / "local" / "tar-app"
        self.assertTrue((installed / "assets" / "style.css").is_file())

    def test_real_loopback_http_server_with_default_opener(self):
        archive = make_zip({"index.html": b"<h1>loopback</h1>"})

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/redir":
                    self.send_response(302)
                    self.send_header("Location", "/loop-app.zip")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(len(archive)))
                self.end_headers()
                self.wfile.write(archive)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            result = ola.install_local_app_from_url(
                self.payload(f"http://127.0.0.1:{port}/redir", appId="loop-app"),
                install_root=self.install_root,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual(result["appId"], "loop-app")
        installed = self.install_root / "local" / "loop-app"
        self.assertEqual(
            (installed / "index.html").read_text(encoding="utf-8"),
            "<h1>loopback</h1>",
        )
        receipt = json.loads(
            (installed / ".ordax-local-install.json").read_text(encoding="utf-8")
        )
        self.assertTrue(receipt["finalSource"].endswith("/loop-app.zip"))

    def test_reinstall_replaces_previous_contents(self):
        url = "https://example.test/notes.zip"
        self.install(url, make_zip({"index.html": b"v1", "old.txt": b"old"}))
        self.install(url, make_zip({"index.html": b"v2"}))
        installed = self.install_root / "local" / "notes"
        self.assertEqual((installed / "index.html").read_bytes(), b"v2")
        self.assertFalse((installed / "old.txt").exists())
        leftovers = [
            entry.name
            for entry in (self.install_root / "local").iterdir()
            if entry.name.startswith(".notes.")
        ]
        self.assertEqual(leftovers, [])

    def test_executable_bit_kept_setuid_stripped(self):
        archive = make_zip(
            {"run.sh": b"#!/bin/sh\n", "index.html": b"x"},
            modes={"run.sh": stat.S_IFREG | 0o4755},
        )
        self.install("https://example.test/tool.zip", archive)
        mode = stat.S_IMODE(
            (self.install_root / "local" / "tool" / "run.sh").stat().st_mode
        )
        self.assertEqual(mode, 0o700)

    # -- list / uninstall --------------------------------------------------

    def test_list_and_uninstall_round_trip_with_receipt(self):
        self.install(
            "https://example.test/notes.zip",
            make_zip({"index.html": b"notes"}),
        )
        # A directory install (host path) with no receipt is still listed.
        manual = self.install_root / "local" / "manual-app"
        manual.mkdir(parents=True)
        (manual / "index.html").write_text("manual", encoding="utf-8")
        # Staging leftovers and invalid names are not apps.
        (self.install_root / "local" / ".notes.tmp.123").mkdir()
        (self.install_root / "local" / "Not_An_App").mkdir()

        listing = ola.list_local_apps(self.install_root)
        self.assertEqual(listing["schema"], "ordax.store-local-install-list/1")
        self.assertIs(listing["verified"], False)
        by_id = {app["appId"]: app for app in listing["apps"]}
        self.assertEqual(sorted(by_id), ["manual-app", "notes"])
        self.assertTrue(by_id["notes"]["receiptPresent"])
        self.assertEqual(by_id["notes"]["format"], "zip")
        self.assertFalse(by_id["manual-app"]["receiptPresent"])
        self.assertIs(by_id["manual-app"]["verified"], False)

        receipt = ola.uninstall_local_app(
            "notes", install_root=self.install_root, now=1_700_000_000
        )
        self.assertEqual(receipt["schema"], "ordax.store-local-uninstall/1")
        self.assertEqual(receipt["state"], "uninstalled")
        self.assertIs(receipt["verified"], False)
        self.assertEqual(receipt["removedAt"], 1_700_000_000)
        self.assertEqual(receipt["source"], "https://example.test/notes.zip")
        # No separate data partition owner-local: the receipt must say the
        # app directory (and data inside it) was removed, not imply the
        # verified-install "data remains separate" fate.
        self.assertEqual(receipt["dataFate"], "app-directory-removed")
        self.assertFalse((self.install_root / "local" / "notes").exists())
        persisted = json.loads(Path(receipt["receiptPath"]).read_text("utf-8"))
        self.assertEqual(persisted["appId"], "notes")
        self.assertEqual(
            [app["appId"] for app in ola.list_local_apps(self.install_root)["apps"]],
            ["manual-app"],
        )

    # -- interrupted uninstall recovery -----------------------------------

    def _dead_pid(self) -> int:
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        return child.pid

    def _stage_interrupted_uninstall(self, app_id: str, pid: int) -> Path:
        local = self.install_root / "local"
        app = local / app_id
        app.mkdir(parents=True, exist_ok=True)
        (app / "index.html").write_text("payload", encoding="utf-8")
        trash = local / f".{app_id}.uninstalling.{pid}.abcd1234"
        os.replace(app, trash)
        return trash

    def test_interrupted_uninstall_without_receipt_is_restored(self):
        trash = self._stage_interrupted_uninstall("notes", self._dead_pid())
        self.assertEqual(
            [a["appId"] for a in ola.list_local_apps(self.install_root)["apps"]],
            [],
        )
        result = ola.reap_interrupted_uninstalls(self.install_root)
        self.assertEqual(
            result["recovered"], [{"appId": "notes", "action": "restored"}]
        )
        self.assertFalse(trash.exists())
        restored = self.install_root / "local" / "notes" / "index.html"
        self.assertEqual(restored.read_text(encoding="utf-8"), "payload")
        self.assertEqual(
            [a["appId"] for a in ola.list_local_apps(self.install_root)["apps"]],
            ["notes"],
        )

    def test_interrupted_uninstall_with_receipt_is_removed(self):
        trash = self._stage_interrupted_uninstall("notes", self._dead_pid())
        receipts = self.install_root / "local" / ".uninstall-receipts"
        receipts.mkdir()
        (receipts / "notes.1700000000.json").write_text(
            "{}", encoding="utf-8"
        )
        result = ola.reap_interrupted_uninstalls(self.install_root)
        self.assertEqual(
            result["recovered"], [{"appId": "notes", "action": "removed"}]
        )
        self.assertFalse(trash.exists())
        self.assertFalse((self.install_root / "local" / "notes").exists())

    def test_interrupted_uninstall_of_live_pid_is_untouched(self):
        trash = self._stage_interrupted_uninstall("notes", os.getpid())
        result = ola.reap_interrupted_uninstalls(self.install_root)
        self.assertEqual(result["recovered"], [])
        self.assertTrue((trash / "index.html").is_file())

    def test_uninstall_reaps_interrupted_uninstall_of_other_app(self):
        trash = self._stage_interrupted_uninstall("notes", self._dead_pid())
        other = self.install_root / "local" / "other"
        other.mkdir(parents=True)
        (other / "index.html").write_text("other", encoding="utf-8")
        ola.uninstall_local_app("other", install_root=self.install_root)
        self.assertFalse(trash.exists())
        self.assertTrue(
            (self.install_root / "local" / "notes" / "index.html").is_file()
        )

    def test_list_missing_root_is_empty(self):
        listing = ola.list_local_apps(self.root / "does-not-exist")
        self.assertEqual(listing["apps"], [])

    def test_uninstall_missing_invalid_and_symlink(self):
        self.assert_reason(
            "local-uninstall-app-not-found", 404,
            ola.uninstall_local_app, "ghost", install_root=self.install_root,
        )
        self.assert_reason(
            "local-install-app-id-invalid", 400,
            ola.uninstall_local_app, "../etc", install_root=self.install_root,
        )
        target = self.root / "outside"
        target.mkdir()
        (target / "keep.txt").write_text("keep", encoding="utf-8")
        local = self.install_root / "local"
        local.mkdir(parents=True)
        (local / "linked").symlink_to(target, target_is_directory=True)
        self.assert_reason(
            "local-uninstall-app-is-symlink", 403,
            ola.uninstall_local_app, "linked", install_root=self.install_root,
        )
        self.assertTrue((target / "keep.txt").is_file())

    # -- request validation ------------------------------------------------

    def test_warning_acknowledgement_and_verified_claim(self):
        url = "https://example.test/notes.zip"
        opener = FakeOpener({url: make_zip({"index.html": b"x"})})
        self.assert_reason(
            "local-install-warning-not-acknowledged", 400,
            ola.install_local_app_from_url,
            {"source": url, "warningAcknowledged": False},
            install_root=self.install_root, opener=opener,
        )
        self.assert_reason(
            "local-install-verified-claim-rejected", 400,
            ola.install_local_app_from_url,
            self.payload(url, verified=True),
            install_root=self.install_root, opener=opener,
        )
        self.assertEqual(opener.requests, [])

    def test_url_validation(self):
        archive = make_zip({"index.html": b"x"})
        for url, reason in [
            ("file:///etc/passwd", "local-install-url-invalid"),
            ("ftp://example.test/notes.zip", "local-install-url-invalid"),
            ("https://user:pass@example.test/notes.zip",
             "local-install-url-credentials-rejected"),
            ("https://example.test:99999/notes.zip", "local-install-url-invalid"),
            ("not a url", "local-install-url-invalid"),
        ]:
            with self.subTest(url=url):
                self.assert_reason(
                    reason, 400, self.install, url, archive,
                )
        self.assert_reason(
            "local-install-app-id-invalid", 400,
            self.install, "https://example.test/notes.zip", archive,
            payload_extra={"appId": "Bad Id"},
        )

    def test_redirect_off_http_is_rejected(self):
        url = "https://example.test/notes.zip"
        response = FakeResponse(
            make_zip({"index.html": b"x"}), url="file:///etc/passwd"
        )
        self.assert_reason(
            "local-install-url-invalid", 400,
            self.install, url, b"", opener=FakeOpener({url: response}),
        )

    def test_upstream_failure_is_502(self):
        url = "https://example.test/notes.zip"
        failure = HTTPError(url, 404, "missing", hdrs=None, fp=None)
        self.assert_reason(
            "local-install-download-failed", 502,
            self.install, url, b"", opener=FakeOpener({url: failure}),
        )
        self.assert_reason(
            "local-install-download-failed", 502,
            self.install, url, b"",
            opener=FakeOpener({url: FakeResponse(b"nope", url=url, status=500)}),
        )

    # -- bounds ------------------------------------------------------------

    def test_download_bound_by_content_length_and_by_streaming(self):
        url = "https://example.test/big.zip"
        body = make_zip({"index.html": b"x" * 4096})
        # Declared length over the bound: rejected before reading the body.
        self.assert_reason(
            "local-install-download-too-large", 413,
            self.install, url, body, max_download_bytes=128,
        )
        # No Content-Length: the streaming counter still bounds it.
        response = FakeResponse(body, url=url)
        self.assert_reason(
            "local-install-download-too-large", 413,
            self.install, url, b"",
            opener=FakeOpener({url: response}), max_download_bytes=128,
        )
        self.assertFalse((self.install_root / "local" / "big").exists())

    def test_download_dribble_fails_named_deadline_and_installs_nothing(self):
        # A peer dribbling 1 byte per read, each read just inside the
        # per-socket timeout, must hit the total transfer budget instead
        # of pinning the install/update forever.
        url = "https://example.test/dribble.zip"
        body = make_zip({"index.html": b"x" * 512})
        clock_now = [0.0]

        class DribbleResponse(FakeResponse):
            def read(self, size: int = -1) -> bytes:
                clock_now[0] += 29.0
                return self._body.read(1)

        response = DribbleResponse(
            body, url=url, headers={"Content-Length": str(len(body))})
        self.assert_reason(
            "local-install-download-deadline-exceeded", 504,
            self.install, url, b"",
            opener=FakeOpener({url: response}),
            clock=lambda: clock_now[0],
        )
        self.assertEqual(ola.list_local_apps(self.install_root)["apps"], [])
        local = self.install_root / "local"
        leftovers = [p.name for p in local.iterdir()] if local.exists() else []
        self.assertEqual(leftovers, [])

    def test_download_within_total_budget_installs(self):
        # Same archive delivered promptly under a fake clock installs fine:
        # the budget is grace + size at the minimum sustained rate.
        url = "https://example.test/prompt.zip"
        body = make_zip({"index.html": b"ok"})
        clock_now = [0.0]

        class PromptResponse(FakeResponse):
            def read(self, size: int = -1) -> bytes:
                clock_now[0] += 1.0
                return self._body.read(size)

        response = PromptResponse(
            body, url=url, headers={"Content-Length": str(len(body))})
        result = self.install(
            url, b"", opener=FakeOpener({url: response}),
            clock=lambda: clock_now[0],
        )
        self.assertEqual(result["state"], "installed")

    def test_extracted_bound_rejects_zip_bomb(self):
        archive = make_zip({"index.html": b"0" * 100_000})
        self.assertLess(len(archive), 4096)
        self.assert_reason(
            "local-install-archive-too-large", 413,
            self.install, "https://example.test/bomb.zip", archive,
            max_extracted_bytes=4096,
        )

    def test_default_bounds_are_2_gib_with_space_reserve(self):
        self.assertEqual(ola.MAX_DOWNLOAD_BYTES, 2 * 1024 * 1024 * 1024)
        self.assertEqual(ola.MAX_EXTRACTED_BYTES, 2 * 1024 * 1024 * 1024)
        self.assertEqual(ola.MAX_ARCHIVE_ENTRIES, 100_000)
        self.assertEqual(
            ola.INSTALL_SPACE_RESERVE_BYTES, 512 * 1024 * 1024)

    def test_insufficient_space_refused_by_name(self):
        self.assert_reason(
            "local-install-insufficient-space", 507,
            ola.ensure_install_space, self.root, 10**18,
        )
        self.assertIsInstance(
            ola.ensure_install_space(self.root, 0), int)

    # -- archive safety ----------------------------------------------------

    def test_zip_traversal_absolute_and_backslash_rejected(self):
        for name in ("../evil.txt", "a/../../evil.txt", "/evil.txt",
                     "..\\evil.txt", "a/./b.txt"):
            with self.subTest(name=name):
                archive = make_zip({name: b"evil", "index.html": b"x"})
                self.assert_reason(
                    "local-install-archive-unsafe-path", 400,
                    self.install, "https://example.test/evil.zip", archive,
                )
        self.assertFalse((self.root / "evil.txt").exists())
        self.assertFalse((self.install_root / "local" / "evil").exists())

    def test_zip_symlink_and_duplicate_entries_rejected(self):
        archive = make_zip(
            {"index.html": b"x", "link": b"/etc/passwd"},
            modes={"link": stat.S_IFLNK | 0o777},
        )
        self.assert_reason(
            "local-install-archive-unsafe-entry", 400,
            self.install, "https://example.test/link.zip", archive,
        )
        buffer = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            with zipfile.ZipFile(buffer, "w") as bundle:
                bundle.writestr("index.html", b"one")
                bundle.writestr("index.html", b"two")
        self.assert_reason(
            "local-install-archive-duplicate-entry", 400,
            self.install, "https://example.test/dup.zip", buffer.getvalue(),
        )

    def test_tar_traversal_and_escaping_links_rejected(self):
        archive = make_tar_gz({"../evil.txt": b"evil", "index.html": b"x"})
        self.assert_reason(
            "local-install-archive-unsafe-path", 400,
            self.install, "https://example.test/evil.tar.gz", archive,
        )

        def add_symlink(bundle):
            info = tarfile.TarInfo("link")
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            bundle.addfile(info)

        archive = make_tar_gz({"index.html": b"x"}, extra=add_symlink)
        self.assert_reason(
            "local-install-archive-unsafe-entry", 400,
            self.install, "https://example.test/link.tar.gz", archive,
        )

        # Hardlink escaping the archive / to a missing target: refused.
        for target, reason in (
            ("../etc/passwd", "local-install-archive-unsafe-path"),
            ("missing.bin", "local-install-archive-unsafe-entry"),
        ):
            def add_bad_hardlink(bundle, target=target):
                info = tarfile.TarInfo("hard")
                info.type = tarfile.LNKTYPE
                info.linkname = target
                bundle.addfile(info)

            archive = make_tar_gz(
                {"index.html": b"x"}, extra=add_bad_hardlink)
            self.assert_reason(
                reason, 400,
                self.install, "https://example.test/hard.tar.gz", archive,
            )

    def test_tar_xz_bz2_and_internal_hardlink_copy(self):
        # Wine/Steam payloads ship as .tar.xz and are full of hardlinks;
        # both used to kill the documented owner-local install path.
        for mode, fmt, url in (
            ("w:xz", "tar.xz", "https://example.test/wine-11.0.tar.xz"),
            ("w:bz2", "tar.bz2", "https://example.test/wine.tar.bz2"),
        ):
            with self.subTest(format=fmt):
                buffer = io.BytesIO()
                with tarfile.open(fileobj=buffer, mode=mode) as bundle:
                    data = b"#!/bin/sh\necho wine\n"
                    info = tarfile.TarInfo("wine-11.0/bin/wine")
                    info.size = len(data)
                    info.mode = 0o755
                    bundle.addfile(info, io.BytesIO(data))
                    hard = tarfile.TarInfo("wine-11.0/bin/wine64")
                    hard.type = tarfile.LNKTYPE
                    hard.linkname = "wine-11.0/bin/wine"
                    bundle.addfile(hard)
                result = self.install(
                    url, buffer.getvalue(),
                    payload_extra={"appId": "wine"},
                )
                self.assertEqual(result["format"], fmt)
                app = self.install_root / "local" / "wine"
                wine64 = app / "bin" / "wine64"
                self.assertFalse(wine64.is_symlink())
                self.assertEqual(wine64.read_bytes(), data)
                self.assertTrue(wine64.stat().st_mode & 0o100)
                self.assertEqual(result["binDirs"], [str(app / "bin")])
                listed = ola.list_local_apps(self.install_root)["apps"]
                self.assertEqual(listed[0]["format"], fmt)

    def test_internal_symlinks_preserved_zip_and_tar(self):
        archive = make_zip(
            {
                "app/lib/tool": b"#!/bin/sh\necho hi\n",
                "app/bin/tool": b"../lib/tool",
                "app/node_modules/.bin/cli": b"../cli/index.js",
                "app/node_modules/cli/index.js": b"#!/usr/bin/env node\n",
            },
            modes={
                "app/lib/tool": stat.S_IFREG | 0o755,
                "app/bin/tool": stat.S_IFLNK | 0o777,
                "app/node_modules/.bin/cli": stat.S_IFLNK | 0o777,
            },
        )
        result = self.install("https://example.test/app.zip", archive)
        app = self.install_root / "local" / "app"
        self.assertTrue((app / "bin" / "tool").is_symlink())
        self.assertEqual(
            (app / "bin" / "tool").readlink(), Path("../lib/tool"))
        self.assertEqual(result["symlinkCount"], 2)
        self.assertEqual(result["binDirs"], [str(app / "bin")])
        listed = ola.list_local_apps(self.install_root)["apps"]
        self.assertEqual(listed[0]["binDirs"], [str(app / "bin")])

        def add_links(bundle):
            for name, target in (("bin/tool", "../lib/tool"),):
                info = tarfile.TarInfo(name)
                info.type = tarfile.SYMTYPE
                info.linkname = target
                bundle.addfile(info)

        archive = make_tar_gz(
            {"lib/tool": b"#!/bin/sh\n"}, extra=add_links)
        result = self.install(
            "https://example.test/tool.tar.gz", archive,
            payload_extra={"appId": "tool"},
        )
        tool = self.install_root / "local" / "tool"
        self.assertTrue((tool / "bin" / "tool").is_symlink())
        self.assertEqual(result["symlinkCount"], 1)

    def test_escaping_symlinks_rejected(self):
        for target in (b"../../etc/passwd", b"/etc/passwd",
                       b"..\\..\\evil", b""):
            with self.subTest(target=target):
                archive = make_zip(
                    {"index.html": b"x", "bin/link": target},
                    modes={"bin/link": stat.S_IFLNK | 0o777},
                )
                self.assert_reason(
                    "local-install-archive-unsafe-entry", 400,
                    self.install, "https://example.test/esc.zip", archive,
                )

    def test_local_apps_on_owner_path(self):
        app = self.install_root / "local" / "mytool"
        (app / "bin").mkdir(parents=True)
        exe = app / "bin" / "mytool"
        exe.write_text("#!/bin/sh\necho ok\n")
        exe.chmod(0o755)
        # App without executables and a symlinked app stay off PATH.
        (self.install_root / "local" / "data-only").mkdir(parents=True)
        path = ola.owner_path_with_local_apps("/usr/bin:/bin", self.install_root)
        self.assertEqual(path.split(":")[0], str(app / "bin"))
        self.assertIn("/usr/bin", path)
        # No local apps: PATH untouched, even when empty.
        self.assertEqual(
            ola.owner_path_with_local_apps("", self.root / "none"), "")
        self.assertEqual(
            ola.owner_path_with_local_apps("/usr/bin", self.root / "none"),
            "/usr/bin")

    def test_game_subdir_and_usr_bin_layouts_are_launchable(self):
        # Game payload: binary in a named subfolder beside its assets.
        game = self.install_root / "local" / "meu-jogo" / "MeuJogo"
        game.mkdir(parents=True)
        exe = game / "MeuJogo.x86_64"
        exe.write_text("#!/bin/sh\n")
        exe.chmod(0o755)
        (game / "assets.pak").write_text("x")
        # Distro-style payload: usr/bin.
        usr_bin = self.install_root / "local" / "distro-game" / "usr" / "bin"
        usr_bin.mkdir(parents=True)
        exe = usr_bin / "distro-game"
        exe.write_text("#!/bin/sh\n")
        exe.chmod(0o755)
        listed = {app["appId"]: app["binDirs"]
                  for app in ola.list_local_apps(self.install_root)["apps"]}
        self.assertEqual(listed["meu-jogo"], [str(game)])
        self.assertEqual(listed["distro-game"], [str(usr_bin)])
        path = ola.owner_path_with_local_apps("/usr/bin", self.install_root)
        self.assertIn(str(game), path.split(":"))
        # Canonical bin/ wins alone: lib/ helpers stay off PATH.
        app = self.install_root / "local" / "normal"
        (app / "bin").mkdir(parents=True)
        (app / "lib").mkdir()
        for name in ("bin/normal", "lib/helper"):
            exe = app / name
            exe.write_text("#!/bin/sh\n")
            exe.chmod(0o755)
        self.assertEqual(ola.app_bin_dirs(app), [str(app / "bin")])

    def test_unsupported_and_empty_archives_rejected(self):
        self.assert_reason(
            "local-install-archive-unsupported", 415,
            self.install, "https://example.test/app.zip", b"not an archive",
        )
        self.assert_reason(
            "local-install-archive-empty", 400,
            self.install, "https://example.test/empty.zip", make_zip({}),
        )
        self.assert_reason(
            "local-install-archive-empty", 400,
            self.install, "https://example.test/empty.tar.gz", make_tar_gz({}),
        )

    def test_failed_install_leaves_no_staging_or_partial_app(self):
        archive = make_zip({"../evil.txt": b"evil"})
        with self.assertRaises(ola.OwnerLocalAppError):
            self.install("https://example.test/evil.zip", archive)
        local = self.install_root / "local"
        self.assertEqual(list(local.iterdir()), [])

    def test_shipped_receipt_directory_and_file_destination(self):
        # A directory named like our receipt is source content, not a crash.
        archive = make_zip({
            ".ordax-local-install.json/inner.txt": b"fake",
            "main.txt": b"real",
        })
        result = self.install(
            "https://example.test/app.zip", archive,
            payload_extra={"appId": "app"})
        self.assertEqual(result["state"], "installed")
        # Reinstall over a plain file leaves no .previous leftover.
        app = self.install_root / "local" / "app"
        import shutil
        shutil.rmtree(app)
        app.write_text("old file")
        self.install("https://example.test/app.zip",
                     make_zip({"main.txt": b"new"}),
                     payload_extra={"appId": "app"})
        names = [entry.name for entry in (self.install_root / "local").iterdir()]
        self.assertEqual(names, ["app"])

    def test_https_redirect_downgrade_rejected(self):
        archive = make_zip({"main.txt": b"x"})
        opener = FakeOpener({
            "https://example.test/app.zip": FakeResponse(
                archive, url="http://example.test/app.zip"),
        })
        self.assert_reason(
            "local-install-download-failed", 502,
            self.install, "https://example.test/app.zip", archive,
            opener=opener)

    def test_extracted_directories_are_owner_only_under_permissive_umask(self):
        previous_umask = os.umask(0o022)
        try:
            self.install(
                "https://example.test/app.zip",
                make_zip({"app/sub/tool.txt": b"x", "app/main.txt": b"y"}),
                payload_extra={"appId": "app"})
        finally:
            os.umask(previous_umask)
        sub = self.install_root / "local" / "app" / "sub"
        self.assertEqual(stat.S_IMODE(sub.stat().st_mode), 0o700)

    def test_install_uninstall_serialized_per_app(self):
        self.install("https://example.test/app.zip",
                     make_zip({"main.txt": b"x"}),
                     payload_extra={"appId": "app"})
        lock = ola.local_app_mutation_lock(self.install_root, "app")
        done = threading.Event()
        def remove():
            ola.uninstall_local_app("app", install_root=self.install_root)
            done.set()
        with lock:
            thread = threading.Thread(target=remove)
            thread.start()
            self.assertFalse(done.wait(0.3))
        thread.join(timeout=5)
        self.assertTrue(done.is_set())

    # -- interrupted install recovery ---------------------------------------

    def dead_pid(self) -> int:
        import subprocess
        import sys
        child = subprocess.Popen([sys.executable, "-c", "pass"])
        child.wait()
        return child.pid

    def stranded_previous(self, local: Path, app_id: str, pid: int) -> Path:
        previous = local / f".{app_id}.previous.{pid}.aabbccdd"
        previous.mkdir(parents=True)
        (previous / "tool").write_text("old-binary", encoding="utf-8")
        (previous / ola.RECEIPT_FILENAME).write_text(
            json.dumps({
                "schema": "ordax.store-local-install/1",
                "appId": app_id,
            }) + "\n",
            encoding="utf-8",
        )
        return previous

    def test_interrupted_reinstall_restores_previous_install(self):
        local = self.install_root / "local"
        local.mkdir(parents=True)
        dead = self.dead_pid()
        self.stranded_previous(local, "myapp", dead)
        staging = local / f".myapp.tmp.{dead}.ab12cd34"
        staging.mkdir()
        (staging / "partial").write_text("x", encoding="utf-8")
        download = local / f".myapp.download.{dead}.aabbccdd"
        download.write_bytes(b"PK")

        result = ola.reap_interrupted_installs(self.install_root)

        self.assertEqual(
            result["recovered"],
            [
                {"appId": "myapp", "action": "removed"},
                {"appId": "myapp", "action": "restored"},
                {"appId": "myapp", "action": "removed"},
            ],
        )
        restored = local / "myapp"
        self.assertEqual(
            (restored / "tool").read_text(encoding="utf-8"), "old-binary"
        )
        self.assertFalse(staging.exists())
        self.assertFalse(download.exists())
        listed = ola.list_local_apps(self.install_root)
        self.assertEqual([app["appId"] for app in listed["apps"]], ["myapp"])

    def test_interrupted_install_leftovers_removed_when_swap_committed(self):
        url = "https://example.test/releases/notes.zip"
        self.install(url, make_zip({"index.html": b"<h1>new</h1>"}))
        local = self.install_root / "local"
        dead = self.dead_pid()
        previous = self.stranded_previous(local, "notes", dead)

        result = ola.reap_interrupted_installs(self.install_root)

        self.assertEqual(
            result["recovered"], [{"appId": "notes", "action": "removed"}]
        )
        self.assertFalse(previous.exists())
        self.assertEqual(
            (local / "notes" / "index.html").read_text(encoding="utf-8"),
            "<h1>new</h1>",
        )

    def test_reap_never_touches_live_pid_or_symlinked_destination(self):
        local = self.install_root / "local"
        local.mkdir(parents=True)
        live = os.getpid()
        own_previous = self.stranded_previous(local, "liveapp", live)
        result = ola.reap_interrupted_installs(self.install_root)
        self.assertEqual(result["recovered"], [])
        self.assertTrue(own_previous.exists())

        dead = self.dead_pid()
        guarded = self.stranded_previous(local, "linkapp", dead)
        os.symlink("/nonexistent-target", local / "linkapp")
        result = ola.reap_interrupted_installs(self.install_root)
        self.assertEqual(result["recovered"], [])
        self.assertTrue(guarded.exists())

    def test_next_install_recovers_interrupted_reinstall_first(self):
        local = self.install_root / "local"
        local.mkdir(parents=True)
        dead = self.dead_pid()
        self.stranded_previous(local, "notes", dead)

        url = "https://example.test/releases/notes.zip"
        result = self.install(url, make_zip({"index.html": b"<h1>v2</h1>"}))

        self.assertEqual(result["state"], "installed")
        self.assertEqual(
            (local / "notes" / "index.html").read_text(encoding="utf-8"),
            "<h1>v2</h1>",
        )
        self.assertEqual(
            [entry.name for entry in local.iterdir()], ["notes"]
        )


if __name__ == "__main__":
    unittest.main()

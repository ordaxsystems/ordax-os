"""Local extensions: folder/zip install, honest WebKit load status."""
from pathlib import Path
import importlib.util
import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "browser_extensions",
    ROOT / "system/surface/runtime/browser_extensions.py",
)
ext = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = ext
spec.loader.exec_module(ext)


def write_extension(folder: Path, manifest: dict, files: dict | None = None):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(manifest))
    for name, content in (files or {}).items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    return folder


CONTENT_MANIFEST = {
    "manifest_version": 3,
    "name": "Leitor Limpo",
    "version": "1.2",
    "description": "fake test extension",
    "permissions": ["storage"],
    "content_scripts": [{
        "matches": ["*://*.example.com/*", "file:///etc/*"],
        "js": ["content.js"],
        "css": ["style.css"],
        "run_at": "document_end",
    }],
}


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.registry = ext.BrowserExtensionRegistry(str(self.base / "profile" / "extensions"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_install_folder_list_disable_remove(self):
        source = write_extension(
            self.base / "src", CONTENT_MANIFEST,
            {"content.js": "document.title='x';", "style.css": "body{margin:0}"},
        )
        record = self.registry.install(str(source))
        self.assertFalse(record["verified"])
        self.assertEqual(record["source"], "local-folder")
        self.assertEqual(record["loadStatus"], "content-scripts-active")
        self.assertTrue(record["capabilities"]["contentScripts"])
        self.assertFalse(record["capabilities"]["chromeApis"])
        self.assertIn("unsupported-match-pattern", record["warnings"])
        specs = self.registry.injection_specs()
        self.assertEqual({s["kind"] for s in specs}, {"js", "css"})
        self.assertTrue(all("https://*.example.com/*" in s["allowlist"] for s in specs))
        self.assertTrue(all(not a.startswith("file:") for s in specs for a in s["allowlist"]))

        disabled = self.registry.set_enabled(record["id"], False)
        self.assertEqual(disabled["loadStatus"], "disabled")
        self.assertEqual(self.registry.injection_specs(), [])
        # Reinstall keeps the owner's disabled choice.
        again = self.registry.install(str(source))
        self.assertEqual(again["id"], record["id"])
        self.assertFalse(again["enabled"])
        self.assertEqual(len(self.registry.list_extensions()), 1)

        self.assertEqual(self.registry.remove(record["id"])["removed"], True)
        self.assertEqual(self.registry.list_extensions(), [])
        self.assertFalse((self.base / "profile" / "extensions" / record["id"]).exists())

    def test_install_zip_with_top_folder(self):
        source = write_extension(
            self.base / "pkg" / "minha-ext", CONTENT_MANIFEST,
            {"content.js": "1;", "style.css": "a{}"},
        )
        archive = self.base / "ext.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            for path in source.rglob("*"):
                if path.is_file():
                    zf.write(path, path.relative_to(self.base / "pkg"))
        record = self.registry.install(str(archive))
        self.assertEqual(record["source"], "local-zip")
        self.assertEqual(record["name"], "Leitor Limpo")

    def test_background_only_is_registered_not_loaded_honestly(self):
        source = write_extension(self.base / "bg", {
            "manifest_version": 3, "name": "So Background", "version": "0.1",
            "background": {"service_worker": "bg.js"},
            "action": {"default_popup": "pop.html"},
        }, {"bg.js": "1;", "pop.html": "<p>x</p>"})
        record = self.registry.install(str(source))
        self.assertEqual(record["loadStatus"], "registered-not-loaded")
        self.assertEqual(record["loadError"], "webkitgtk-no-webextension-api")
        self.assertFalse(record["verified"])
        self.assertEqual(self.registry.injection_specs(), [])

    def test_zip_slip_and_symlink_rejected(self):
        evil = self.base / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("../escape.txt", "x")
            zf.writestr("manifest.json", json.dumps(CONTENT_MANIFEST))
        with self.assertRaises(ext.ExtensionError) as ctx:
            self.registry.install(str(evil))
        self.assertEqual(ctx.exception.code, "install-zip-unsafe")
        self.assertFalse((self.base / "escape.txt").exists())
        self.assertEqual(self.registry.list_extensions(), [])

        link_zip = self.base / "link.zip"
        with zipfile.ZipFile(link_zip, "w") as zf:
            info = zipfile.ZipInfo("link")
            info.external_attr = 0o120777 << 16
            zf.writestr(info, "/etc/passwd")
            zf.writestr("manifest.json", json.dumps(CONTENT_MANIFEST))
        with self.assertRaises(ext.ExtensionError):
            self.registry.install(str(link_zip))

    def test_bad_sources_rejected(self):
        for path, code in (
            ("relative/path", "install-path-must-be-absolute"),
            (str(self.base / "nope"), "install-source-missing"),
        ):
            with self.assertRaises(ext.ExtensionError) as ctx:
                self.registry.install(path)
            self.assertEqual(ctx.exception.code, code)
        empty = self.base / "empty"
        empty.mkdir()
        with self.assertRaises(ext.ExtensionError) as ctx:
            self.registry.install(str(empty))
        self.assertEqual(ctx.exception.code, "manifest-missing")
        broken = write_extension(self.base / "broken", {
            "manifest_version": 3, "name": "Quebrada", "version": "1",
            "content_scripts": [{"matches": ["https://example.com/*"], "js": ["gone.js"]}],
        })
        with self.assertRaises(ext.ExtensionError) as ctx:
            self.registry.install(str(broken))
        self.assertEqual(ctx.exception.code, "content-script-missing")
        self.assertEqual(self.registry.list_extensions(), [])

    def test_match_pattern_conversion(self):
        self.assertEqual(
            ext.match_pattern_to_globs("*://*.example.com/*"),
            ["http://*.example.com/*", "https://*.example.com/*"],
        )
        self.assertEqual(
            ext.match_pattern_to_globs("<all_urls>"),
            ["http://*/*", "https://*/*"],
        )
        for bad in ("file:///etc/*", "ftp://example.com/*", "https://", "example.com/*", None,
                    "https://example.com:99999/*", "https://example.com:0/*",
                    "https://a..b/*"):
            self.assertIsNone(ext.match_pattern_to_globs(bad), repr(bad))

    def test_exclude_matches_become_blocklist_not_dropped(self):
        source = write_extension(self.base / "excl", {
            "manifest_version": 3, "name": "Com Exclusao", "version": "1",
            "content_scripts": [{
                "matches": ["https://example.com/*"],
                "exclude_matches": ["https://example.com/private/*"],
                "exclude_globs": ["*://example.com/admin/*"],
                "js": ["a.js"],
            }],
        }, {"a.js": "1;"})
        record = self.registry.install(str(source))
        self.assertEqual(record["loadStatus"], "content-scripts-active")
        specs = self.registry.injection_specs()
        self.assertEqual(len(specs), 1)
        self.assertEqual(specs[0]["allowlist"], ["https://example.com/*"])
        self.assertIn("https://example.com/private/*", specs[0]["blocklist"])
        self.assertIn("https://example.com/admin/*", specs[0]["blocklist"])
        self.assertIn("http://example.com/admin/*", specs[0]["blocklist"])

    def test_include_globs_never_widens_to_matches_alone(self):
        source = write_extension(self.base / "incl", {
            "manifest_version": 3, "name": "So Include", "version": "1",
            "content_scripts": [{
                "matches": ["https://example.com/*"],
                "include_globs": ["*://example.com/only/*"],
                "js": ["a.js"],
            }],
        }, {"a.js": "1;"})
        record = self.registry.install(str(source))
        self.assertEqual(record["loadStatus"], "registered-not-loaded")
        self.assertIn("unsupported-include-globs", record["warnings"])
        self.assertEqual(self.registry.injection_specs(), [])

    def test_unloadable_script_is_not_counted_active(self):
        source = write_extension(self.base / "big", {
            "manifest_version": 3, "name": "Script Grande", "version": "1",
            "content_scripts": [{
                "matches": ["https://example.com/*"], "js": ["big.js"],
            }],
        }, {"big.js": "x" * (ext.MAX_SCRIPT_BYTES + 1)})
        record = self.registry.install(str(source))
        self.assertEqual(record["injectableFiles"], 0)
        self.assertEqual(record["loadStatus"], "registered-not-loaded")
        self.assertIn("content-script-unloadable", record["warnings"])
        self.assertEqual(self.registry.injection_specs(), [])

    def test_remove_and_toggle_unknown_or_bad_id(self):
        for call in (
            lambda: self.registry.remove("../../etc"),
            lambda: self.registry.set_enabled("ext-nope-000000000000", True),
        ):
            with self.assertRaises(ext.ExtensionError):
                call()


if __name__ == "__main__":
    unittest.main()

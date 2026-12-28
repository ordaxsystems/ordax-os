"""Zoom steps, free PDF names and the media buffer folder, without GTK."""
from __future__ import annotations

import ast
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system/surface/runtime"
SOURCE = (RUNTIME / "browser_page_tools.py").read_text(encoding="utf-8")
sys.path.insert(0, str(RUNTIME))

from browser_download_policy import safe_download_name  # noqa: E402

PURE = {"zoomed", "pdf_destination", "prepare_media_folder"}
body = [node for node in ast.parse(SOURCE).body
        if (isinstance(node, ast.FunctionDef) and node.name in PURE)
        or (isinstance(node, ast.Assign) and node.targets[0].id in {"ZOOM_STEPS", "MEDIA_FOLDER"})]
tools: dict = {"os": os, "safe_download_name": safe_download_name}
exec(compile(ast.Module(body=body, type_ignores=[]), "browser_page_tools", "exec"), tools)


class BrowserPageToolsTests(unittest.TestCase):
    def test_zoom_walks_the_steps_and_stops_at_the_ends(self):
        zoomed = tools["zoomed"]
        self.assertEqual(zoomed(1.0, 1), 1.1)
        self.assertEqual(zoomed(1.0, -1), 0.9)
        self.assertEqual(zoomed(1.37, 1), 1.5)
        self.assertEqual(zoomed(3.0, 1), 3.0)
        self.assertEqual(zoomed(0.5, -1), 0.5)
        self.assertEqual(zoomed(2.5, 0), 1.0)

    def test_pdf_never_replaces_a_file(self):
        with tempfile.TemporaryDirectory() as home:
            first = tools["pdf_destination"](home, "Conta de luz: março/2026")
            self.assertEqual(os.path.dirname(first), os.path.join(home, "Downloads"))
            self.assertTrue(first.endswith(".pdf"))
            self.assertNotIn(":", os.path.basename(first))
            Path(first).touch()
            self.assertTrue(tools["pdf_destination"](home, "Conta de luz: março/2026").endswith(" (2).pdf"))
            self.assertTrue(tools["pdf_destination"](home, None).endswith("pagina.pdf"))

    def test_media_folder_appears_once_on_the_owner_disk(self):
        with tempfile.TemporaryDirectory() as home:
            folder = os.path.join(home, "var-tmp")
            tools["prepare_media_folder"](home, folder)
            self.assertEqual(os.path.realpath(folder), os.path.realpath(os.path.join(home, ".cache/media")))
            tools["prepare_media_folder"](home, folder)
            os.unlink(folder)
            os.mkdir(folder)
            tools["prepare_media_folder"](home, folder)
            self.assertFalse(os.path.islink(folder), "a folder the runtime brings is kept")

    def test_every_external_view_gets_the_tools(self):
        for name in ("native_internet_navigation.py", "owner_browser.py"):
            self.assertIn("page_tools.attach(view)", (RUNTIME / name).read_text(encoding="utf-8"))
        host = (RUNTIME / "ordax_browser_host.py").read_text(encoding="utf-8")
        self.assertIn('self.window.connect("key-press-event", self.page_tools.on_key)', host)


if __name__ == "__main__":
    unittest.main()

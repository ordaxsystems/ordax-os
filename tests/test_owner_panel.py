"""The owner tools share the desktop instead of covering the taskbar."""
import importlib.util
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / "system/surface/runtime"
_spec = importlib.util.spec_from_file_location("owner_panel", RUNTIME / "owner_panel.py")
owner_panel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(owner_panel)
AREA = {"type": "owner-panel.place", "x": 208, "y": 0, "width": 1158, "height": 716}


class Widget:
    def __init__(self):
        self.visible, self.area = False, {}

    def set_visible(self, value):
        self.visible = value

    def set_margin_start(self, value):
        self.area["x"] = value

    def set_margin_top(self, value):
        self.area["y"] = value

    def set_size_request(self, width, height):
        self.area.update(width=width, height=height)

    def get_child(self):
        return None


class OwnerPanelTests(unittest.TestCase):
    def test_area_is_strict(self):
        self.assertEqual(owner_panel.checked_area(AREA)["x"], 208)
        for change in ({"x": -1}, {"x": "0"}, {"x": True}, {"width": 10}, {"height": 99999}, {"extra": 1}):
            with self.assertRaises(ValueError):
                owner_panel.checked_area({**AREA, **change})

    def test_one_panel_at_a_time_and_a_popover_only_borrows_the_place(self):
        seen = []
        panels = owner_panel.OwnerPanels(None, None, seen.append)
        browser, files = Widget(), Widget()
        panels.panels = {"browser": browser, "files": files}
        panels.place(owner_panel.checked_area(AREA))
        panels.show("browser")
        panels.show("files")
        self.assertEqual((browser.visible, files.visible), (False, True))
        self.assertEqual(files.area, {"x": 208, "y": 0, "width": 1158, "height": 716})
        panels.suspend(True)
        self.assertFalse(files.visible)
        panels.suspend(False)
        self.assertTrue(files.visible)
        panels.hide()
        panels.suspend(False)
        self.assertFalse(files.visible)
        self.assertEqual(seen, ["browser", "files", None])

    def test_no_owner_tool_opens_a_top_level_window(self):
        for name in ("owner_browser", "owner_files", "owner_remote_access"):
            self.assertNotIn("Gtk.Window(", (RUNTIME / f"{name}.py").read_text())


if __name__ == "__main__":
    unittest.main()

"""The owner tools share the desktop instead of covering the taskbar."""
import importlib.util
import types
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / "system/surface/runtime"
_spec = importlib.util.spec_from_file_location("owner_panel", RUNTIME / "owner_panel.py")
owner_panel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(owner_panel)
_spec = importlib.util.spec_from_file_location("overlay_placement", RUNTIME / "overlay_placement.py")
overlay_placement = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(overlay_placement)
AREA = {"type": "owner-panel.place", "x": 208, "y": 0, "width": 1158, "height": 716}


class Widget:
    def __init__(self):
        self.visible = False

    def set_visible(self, value):
        self.visible = value

    def get_child(self):
        return None


class Placement:
    def __init__(self):
        self.areas = {}

    def put(self, child, area):
        self.areas[child] = area


class Overlay:
    def __init__(self):
        self.children, self.resizes = [], 0

    def connect(self, _signal, handler):
        self.position = handler

    def add_overlay(self, child):
        self.children.append(child)

    def queue_resize(self):
        self.resizes += 1


class Child:
    def connect(self, _signal, handler):
        self.destroyed = handler


class ExactPlacementTests(unittest.TestCase):
    def test_a_long_page_cannot_ask_for_more_than_its_area(self):
        overlay, child = Overlay(), Child()
        placement = overlay_placement.ExactPlacement(overlay)
        placement.add(child)
        for _repeat in range(2):
            placement.put(child, {"visible": True, "x": 398, "y": 106, "width": 968, "height": 610})
        place = types.SimpleNamespace()
        self.assertTrue(overlay.position(overlay, child, place))
        self.assertEqual(vars(place), {"x": 398, "y": 106, "width": 968, "height": 610})
        self.assertEqual((overlay.children, overlay.resizes), ([child], 1))
        self.assertFalse(overlay.position(overlay, Child(), place))
        child.destroyed(child)
        self.assertFalse(overlay.position(overlay, child, place))


class OwnerPanelTests(unittest.TestCase):
    def test_area_is_strict(self):
        self.assertEqual(owner_panel.checked_area(AREA)["x"], 208)
        for change in ({"x": -1}, {"x": "0"}, {"x": True}, {"width": 10}, {"height": 99999}, {"extra": 1}):
            with self.assertRaises(ValueError):
                owner_panel.checked_area({**AREA, **change})

    def test_one_panel_at_a_time_and_a_popover_only_borrows_the_place(self):
        seen = []
        placement = Placement()
        panels = owner_panel.OwnerPanels(placement, None, seen.append)
        browser, files = Widget(), Widget()
        panels.panels = {"browser": browser, "files": files}
        panels.place(owner_panel.checked_area(AREA))
        panels.show("browser")
        panels.show("files")
        self.assertEqual((browser.visible, files.visible), (False, True))
        self.assertEqual(placement.areas[files], {"x": 208, "y": 0, "width": 1158, "height": 716})
        panels.suspend(True)
        self.assertFalse(files.visible)
        panels.suspend(False)
        self.assertTrue(files.visible)
        panels.hide()
        panels.suspend(False)
        self.assertFalse(files.visible)
        self.assertEqual(seen, ["browser", "files", None])

    def test_full_screen_page_covers_the_taskbar_until_it_leaves(self):
        placement, browser = Placement(), Widget()
        window = types.SimpleNamespace(get_size=lambda: (1366, 768))
        panels = owner_panel.OwnerPanels(placement, window, lambda _name: None)
        panels.panels = {"browser": browser}
        panels.place(owner_panel.checked_area(AREA))
        panels.fill_screen(True)
        self.assertEqual(placement.areas[browser], {"x": 0, "y": 0, "width": 1366, "height": 768})
        panels.place({**owner_panel.checked_area(AREA), "height": 700})
        self.assertEqual(placement.areas[browser]["width"], 1366)
        panels.fill_screen(False)
        self.assertEqual(placement.areas[browser], {"x": 208, "y": 0, "width": 1158, "height": 700})

    def test_no_owner_tool_opens_a_top_level_window(self):
        for name in ("owner_browser", "owner_files", "owner_remote_access"):
            self.assertNotIn("Gtk.Window(", (RUNTIME / f"{name}.py").read_text())


if __name__ == "__main__":
    unittest.main()

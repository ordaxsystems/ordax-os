"""The system's keys work whatever program has the keyboard."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from owner_keys import OwnerKeys  # noqa: E402
from owner_panel import OwnerPanels  # noqa: E402


class Panel:
    def __init__(self) -> None:
        self.visible, self.area = False, None

    def put(self, area: dict) -> None:
        self.area = area

    def set_visible(self, visible: bool) -> None:
        self.visible = visible

    def get_child(self) -> None:
        return None


class Window:
    def get_size(self):
        return (1366, 768)


class KeysTests(unittest.TestCase):
    def setUp(self) -> None:
        self.done: list = []
        self.panels = OwnerPanels(None, Window(), lambda name: self.keys.shown(name))
        self.keys = OwnerKeys(self.panels, tell=self.done.append, ask=lambda: self.done.append("ask"),
                              close=lambda name: self.done.append(f"close {name}"), on_machine_key=self.done.append)
        self.panels.place({"x": 60, "y": 0, "width": 1300, "height": 700})
        for name in ("forge", "chrome", "files"):
            self.panels.add(name, Panel())
            self.panels.show(name)

    def press(self, *names: str) -> None:
        for name in names:
            self.keys.press(name)

    def test_alt_tab_goes_back_and_forth_and_further_while_alt_is_held(self):
        self.press("alt-tab", "alt-up")
        self.assertEqual(self.panels.current, "chrome")
        self.press("alt-tab", "alt-up")
        self.assertEqual(self.panels.current, "files")
        self.press("alt-tab", "alt-tab", "alt-up")
        self.assertEqual(self.panels.current, "forge")
        self.press("alt-tab-back", "alt-up")
        self.assertIsNone(self.panels.current, "the desktop is one of the places")
        self.press("alt-tab", "alt-up")
        self.assertEqual(self.panels.current, "forge")

    def test_a_program_that_ended_is_not_offered(self):
        self.panels.forget("chrome")
        self.press("alt-tab", "alt-up")
        self.assertEqual(self.panels.current, "forge")

    def test_f11_takes_and_gives_back_the_whole_screen(self):
        self.press("f11")
        self.assertEqual(self.panels.panels["files"].area["width"], 1366)
        self.press("f11")
        self.assertEqual(self.panels.panels["files"].area["width"], 1300)
        self.press("f11", "super")
        self.assertFalse(self.panels.full)
        self.assertIsNone(self.panels.current)
        self.assertEqual(self.done, ["menu"])
        self.press("f11")
        self.assertFalse(self.panels.full, "nothing in front, nothing to enlarge")

    def test_minimize_puts_the_program_away_and_keeps_it(self):
        self.press("minimize")
        self.assertEqual((self.panels.current, self.done, "forge" in self.panels.panels), (None, [], True))

    def test_alt_f4_ends_only_what_is_in_front(self):
        self.press("alt-f4", "alt-f4")
        self.assertEqual(self.done, ["close files"])

    def test_the_others(self):
        self.press("super-d")
        self.assertIsNone(self.panels.current)
        self.press("super-e", "super-space", "AudioVolumeUp", "super-q", "anything")
        self.assertEqual(self.done, ["files", "ask", "AudioVolumeUp"])

    def test_the_pipe_brings_whole_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            path, watched = f"{folder}/keys", []
            self.keys.listen(path, lambda descriptor, run: watched.append((descriptor, run)))
            descriptor, run = watched[0]
            self.addCleanup(os.close, descriptor)
            run()
            Path(path).open("w").write("super-d\nPrint")
            run()
            self.assertEqual(self.done, [])
            self.assertIsNone(self.panels.current)
            Path(path).open("w").write("Screen\n")
            run()
            self.assertEqual(self.done, ["PrintScreen"])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/services/mcp-agent"))
import forge_screen  # noqa: E402
from forge_screen import EV_ABS, EV_KEY, EV_REL, LEFT, RIGHT, SPAN, WHEEL, ScreenRefused  # noqa: E402

PNG = b"\x89PNG"


class Mouse:
    def __init__(self) -> None:
        self.events: list = []

    def send(self, *events) -> None:
        self.events.extend(events)


class ScreenTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now, self.yes, self.stop, self.ran, self.pictures = 0.0, True, False, [], [PNG + b"a"]
        self.mouse = Mouse()
        self.screen = forge_screen.Screen(
            lambda: self.yes, stopped=lambda: self.stop, run=self.run_program, mouse=lambda: self.mouse,
            encode=lambda raw, quality: (raw[4:] + str(quality).encode(), 1366, 768), sleep=self.sleep,
            clock=lambda: self.now, watched=Path(folder.name) / "watched")
        self.screen._rest = lambda: None

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def run_program(self, command, **options):
        self.ran.append((command, options.get("input")))
        picture = self.pictures[0] if len(self.pictures) == 1 else self.pictures.pop(0)
        return subprocess.CompletedProcess(command, 0, picture, b"")

    def test_a_picture_goes_out_only_when_it_changed(self):
        first = self.screen.look()
        self.assertEqual((first["largura"], first["altura"], first["imagem"]), (1366, 768, "YTUw"))
        self.assertEqual(self.screen.look(first["marca"]), {"marca": first["marca"], "igual": True})
        self.assertGreaterEqual(self.now, forge_screen.WAIT_SECONDS)
        self.pictures = [PNG + b"a", PNG + b"b"]
        self.assertNotEqual(self.screen.look(first["marca"])["marca"], first["marca"])
        self.assertTrue(self.screen.watched.exists())

    def test_no_permission_or_the_stop_button_ends_it_even_while_waiting(self):
        mark = self.screen.look()["marca"]
        self.screen.sleep = lambda _seconds: setattr(self, "stop", True)
        with self.assertRaisesRegex(ScreenRefused, "PARAR"):
            self.screen.look(mark)
        self.stop, self.yes = False, False
        with self.assertRaisesRegex(ScreenRefused, "Libere primeiro"):
            self.screen.touch({"acao": "toque", "x": 0, "y": 0})
        self.assertEqual(self.mouse.events, [])

    def test_a_touch_is_a_click_where_it_was(self):
        self.screen.touch({"acao": "toque", "x": 0.5, "y": 1})
        self.assertEqual(self.mouse.events, [(EV_ABS, 0, round(SPAN / 2)), (EV_ABS, 1, SPAN), (EV_KEY, LEFT, 1), (EV_KEY, LEFT, 0)])
        self.mouse.events.clear()
        self.screen.touch({"acao": "direito", "x": 0, "y": 0})
        self.assertEqual([event[1:] for event in self.mouse.events if event[0] == EV_KEY], [(RIGHT, 1), (RIGHT, 0)])
        self.mouse.events.clear()
        self.screen.touch({"acao": "arrastar", "x": 0, "y": 0, "x2": 1, "y2": 0.5})
        self.assertEqual((self.mouse.events[2], self.mouse.events[-3:]),
                         ((EV_KEY, LEFT, 1), [(EV_ABS, 0, SPAN), (EV_ABS, 1, round(SPAN / 2)), (EV_KEY, LEFT, 0)]))
        self.mouse.events.clear()
        self.screen.touch({"acao": "rolar", "x": 0, "y": 0, "quanto": -3})
        self.assertEqual(self.mouse.events[2:], [(EV_REL, WHEEL, -1)] * 3)

    def test_what_is_typed_is_in_no_command(self):
        self.screen.touch({"acao": "escrever", "texto": "olá; -k"})
        self.assertEqual(self.ran, [(["/usr/bin/wtype", "-"], "olá; -k".encode())])
        self.screen.touch({"acao": "tecla", "tecla": "enter"})
        self.assertEqual(self.ran[-1][0], ["/usr/bin/wtype", "-k", "Return"])

    def test_anything_else_is_refused(self):
        for args in ({}, {"acao": "rodar"}, {"acao": "tecla", "tecla": "-c"}, {"acao": "escrever", "texto": ""}, {"acao": "escrever", "texto": "a\x1b"},
                     {"acao": "escrever", "texto": "a" * 501}, {"acao": "toque", "x": 2, "y": 0}, {"acao": "toque", "x": True, "y": 0},
                     {"acao": "toque", "x": float("nan"), "y": 0}, {"acao": "rolar", "x": 0, "y": 0, "quanto": 99}):
            with self.assertRaises(ScreenRefused, msg=args):
                self.screen.touch(args)
        self.assertEqual((self.ran, self.mouse.events), ([], []))


if __name__ == "__main__":
    unittest.main()

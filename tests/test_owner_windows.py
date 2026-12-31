"""Windows programs from Files: what opens, what is refused and what the room holds."""
from __future__ import annotations

import collections
import hashlib
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
import owner_windows  # noqa: E402
import windows_launch  # noqa: E402

DATA = b"wine" * 1000
Usage = collections.namedtuple("Usage", "total used free")


def program(machine: int = 0x8664, flags: int = 0x0022) -> bytes:
    return b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", machine) + bytes(14) \
        + struct.pack("<HH", 240, flags)


class Answer(io.BytesIO):
    status = 200


class Process:
    def __init__(self, code: int = 0) -> None:
        self.closed = threading.Event()
        self.code = code

    def poll(self):
        return self.code if self.closed.is_set() else None

    def wait(self):
        self.closed.wait(5)
        return self.code

    terminate = lambda self: self.closed.set()  # noqa: E731


class Panels:
    def __init__(self) -> None:
        self.panels: dict[str, object] = {}
        self.current = None

    def add(self, name, panel) -> None:
        self.panels[name] = panel

    def show(self, name) -> None:
        self.current = name

    def forget(self, name) -> None:
        self.panels.pop(name, None)


class OwnerWindowsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.files = self.folder / "home"
        (self.files / "Downloads").mkdir(parents=True)
        self.path = self.files / "Downloads/jogo.exe"
        self.path.write_bytes(program())
        self.told: list[dict] = []
        self.heard = threading.Event()
        self.commands: list[list[str]] = []
        self.process = Process()
        self.panels = Panels()
        self.environ = {"XDG_RUNTIME_DIR": "/run/x", "ORDAX_AREA_FILE": str(self.folder / "area"),
                        "ORDAX_AREA_APP_ID": "forge,ordax-chrome,ordax-windows"}

    def tell(self, state: dict) -> None:
        self.told.append(state)
        self.heard.set()

    def windows(self, free: int = 100 << 30, data: bytes = DATA, engine: bool = True) -> owner_windows.OwnerWindows:
        pin = {"url": owner_windows.URL_START + "x/w.erofs", "bytes": len(DATA), "sha256": hashlib.sha256(DATA).hexdigest()}
        made = owner_windows.Engine(pin, self.folder / "state", lambda _request, timeout: Answer(data)) if engine else None
        usage = mock.patch("shutil.disk_usage", return_value=Usage(free, 0, free))
        usage.start()
        self.addCleanup(usage.stop)
        return owner_windows.OwnerWindows(
            self.panels, str(self.files), tell=self.tell, later=lambda run: run(), engine=made, environ=self.environ,
            spawn=lambda command, **_options: self.commands.append(command) or self.process)

    def ask(self, windows, path: str = "/Downloads/jogo.exe", agreed: bool = False) -> tuple:
        self.heard.clear()
        windows.request(path, agreed)
        return self.told[-1]["text"], self.told[-1]["action"]

    def test_the_content_decides_what_is_a_windows_program(self):
        for machine, bits in ((0x14C, "32"), (0x8664, "64")):
            self.path.write_bytes(program(machine))
            self.assertEqual(owner_windows.check_program(self.path), bits)
        for content, reason in ((b"#!/bin/sh", "não é um programa"), (b"MZ" + bytes(200), "antigo demais"),
                                (program(0xAA64), "outro tipo de processador"), (program(flags=0x2022), "parte de um programa")):
            self.path.write_bytes(content)
            with self.assertRaisesRegex(owner_windows.Refused, reason):
                owner_windows.check_program(self.path)

    def test_a_pin_is_whole_or_refused(self):
        pin = self.folder / "pin.json"
        good = {"$schema": owner_windows.SCHEMA, "url": owner_windows.URL_START + "a/b", "sha256": "a" * 64, "bytes": 5}
        pin.write_text(json.dumps(good))
        self.assertEqual(owner_windows.read_pin(pin), good)
        for change in ({"url": "https://example.com/x"}, {"sha256": None}, {"bytes": 0}, {"extra": 1}):
            pin.write_text(json.dumps({**good, **change}))
            with self.assertRaises(ValueError):
                owner_windows.read_pin(pin)

    def test_without_a_published_engine_nothing_is_fetched_or_started(self):
        with mock.patch.object(owner_windows, "read_pin", return_value=None):
            windows = self.windows(engine=False)
        for agreed in (False, True):
            text, action = self.ask(windows, agreed=agreed)
            self.assertIn("ainda não foi publicado", text)
            self.assertIsNone(action)
        self.assertEqual(self.commands, [])

    def test_a_small_disk_and_an_older_desktop_are_refused_before_any_download(self):
        self.assertRegex(self.ask(self.windows(free=270 << 20), agreed=True)[0], r"Não há espaço.*Libere mais 1,7 GB")
        self.environ["ORDAX_AREA_APP_ID"] = "forge,ordax-chrome"
        self.assertIn("reiniciar", self.ask(self.windows(), agreed=True)[0])
        self.assertFalse((self.folder / "state").exists())

    def test_the_engine_comes_once_and_then_the_program_opens_in_its_place(self):
        windows = self.windows()
        self.assertEqual(self.ask(windows)[1], "Baixar")
        self.ask(windows, agreed=True)
        for _ in range(500):
            if self.told[-1]["action"] == "Abrir":
                break
            threading.Event().wait(0.01)
        self.assertIn("está pronto", self.told[-1]["text"])
        self.assertEqual(self.commands, [])
        text, action = self.ask(windows)
        self.assertIn("não verifica programas", text)
        self.assertEqual(action, "Abrir")
        self.assertIn("Abrindo", self.ask(windows, agreed=True)[0])
        self.assertEqual(self.told[-1]["open"], "jogo")
        self.assertEqual(self.commands[0][-1], "/state/ordax/home/Downloads/jogo.exe")
        self.assertEqual(self.commands[0][-4], "/state/ordax/home/Documentos/Programas do Windows")
        self.assertEqual(self.panels.current, "windows")
        self.assertEqual(self.panels.panels["windows"].app_id, "ordax-windows")
        self.assertIn("“jogo” está aberto", self.ask(windows, agreed=True)[0])
        self.assertEqual(len(self.commands), 1)
        self.heard.clear()
        windows.leave()
        self.assertTrue(self.heard.wait(5))
        self.assertEqual((self.told[-1]["open"], self.panels.panels), (None, {}))

    def test_a_wrong_download_is_never_used(self):
        windows = self.windows(data=DATA[:-1] + b"x")
        self.ask(windows, agreed=True)
        for _ in range(500):
            if self.told[-1]["action"]:
                break
            threading.Event().wait(0.01)
        self.assertIn("não pôde ser baixado", self.told[-1]["text"])
        self.assertFalse(windows.engine.has_engine())

    def test_only_a_real_file_among_the_owners_is_opened(self):
        windows = self.windows()
        outside = self.folder / "fora.exe"
        outside.write_bytes(program())
        (self.files / "Downloads/link.exe").symlink_to(outside)
        for path in ("/Downloads/link.exe", "/../fora.exe", "/Downloads/nada.exe"):
            self.assertIn("nas suas pastas", self.ask(windows, path, True)[0])
        for path in ("/etc/passwd", "Downloads/jogo.exe", None, 3):
            with self.assertRaises(ValueError):
                windows.request(path, True)
        (self.files / "Downloads/a.msi").write_bytes(b"x")
        self.assertIn(".msi", self.ask(windows, "/Downloads/a.msi", True)[0])
        self.assertEqual(self.commands, [])


class LaunchTests(unittest.TestCase):
    def test_a_loose_program_does_not_bring_its_neighbours(self):
        self.assertTrue(windows_launch.is_loose("/state/ordax/home/Downloads/jogo.exe"))
        self.assertFalse(windows_launch.is_loose("/state/ordax/home/Downloads/Jogo/jogo.exe"))

    def test_the_program_can_be_read_and_links_are_not_followed(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch("os.chown") as chown:
            inside = Path(folder, "app")
            inside.mkdir()
            secret, own = Path(folder, "segredo"), inside / "a.dll"
            for path in (secret, own):
                path.write_text("x")
                path.chmod(0o600)
            (inside / "link").symlink_to(secret)
            windows_launch.let_read_all(str(inside))
            self.assertEqual(secret.stat().st_mode & 0o777, 0o600)
            self.assertEqual(own.stat().st_mode & 0o777, 0o640)
            self.assertNotIn(str(inside / "link"), [call.args[0] for call in chown.call_args_list])

    def test_windows_keeps_its_disk_and_says_portuguese(self):
        with mock.patch.dict(os.environ, {"LANG": "C"}):
            values = windows_launch.environment()
        self.assertEqual((values["WINEPREFIX"], values["LANG"]), ("/home/ordax/windows", "pt_BR.UTF-8"))
        self.assertNotIn("FORGE_HOME", values)

    def test_the_first_process_waits_for_its_own_and_collects_the_others(self):
        with mock.patch("os.wait", side_effect=[(7, 0), (9, 256), (5, 0)]):
            self.assertEqual(windows_launch.wait_for(9), 1)


if __name__ == "__main__":
    unittest.main()

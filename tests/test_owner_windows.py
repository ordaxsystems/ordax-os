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
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
import owner_files  # noqa: E402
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


class OwnerWindowsTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = self.folder / "jogo.exe"
        self.path.write_bytes(program())
        self.told: list[str] = []
        self.heard = threading.Event()
        self.commands: list[list[str]] = []
        self.process = Process()

    def tell(self, text: str) -> None:
        self.told.append(text)
        self.heard.set()

    def windows(self, free: int = 100 << 30, data: bytes = DATA) -> owner_windows.OwnerWindows:
        pin = {"url": owner_windows.URL_START + "x/w.erofs", "bytes": len(DATA), "sha256": hashlib.sha256(DATA).hexdigest()}
        engine = owner_windows.Engine(pin, self.folder / "state", lambda _request, timeout: Answer(data))
        usage = mock.patch("shutil.disk_usage", return_value=Usage(free, 0, free))
        usage.start()
        self.addCleanup(usage.stop)
        return owner_windows.OwnerWindows(
            later=lambda run: run(), engine=engine, environ={"XDG_RUNTIME_DIR": "/run/x"},
            spawn=lambda command, **_options: self.commands.append(command) or self.process)

    def test_the_content_decides_and_not_the_name(self):
        self.assertEqual(owner_windows.check_program(self.path), "64")
        self.path.write_bytes(program(0x014C, 0x0102))
        self.assertEqual(owner_windows.check_program(self.path), "32")
        for data, reason in ((b"ola", "não é um programa"), (program(0xAA64), "outro tipo de processador"),
                             (program(flags=0x2022), "uma parte"), (program()[:70], "antigo demais")):
            self.path.write_bytes(data)
            with self.assertRaisesRegex(ValueError, reason):
                owner_windows.check_program(self.path)

    def test_without_a_published_engine_nothing_is_fetched_or_started(self):
        self.assertIsNone(owner_windows.read_pin())
        windows = owner_windows.OwnerWindows(later=lambda run: run())
        with self.assertRaisesRegex(ValueError, "ainda não foi publicado"):
            windows.question(self.path)

    def test_a_pin_is_whole_or_refused(self):
        pin = self.folder / "pin.json"
        good = {"$schema": owner_windows.SCHEMA, "url": owner_windows.URL_START + "a/b", "sha256": "a" * 64, "bytes": 5}
        pin.write_text(json.dumps(good))
        self.assertEqual(owner_windows.read_pin(pin), good)
        for change in ({"url": "https://example.com/x"}, {"sha256": None}, {"bytes": 0}, {"extra": 1}):
            pin.write_text(json.dumps({**good, **change}))
            with self.assertRaises(ValueError):
                owner_windows.read_pin(pin)

    def test_a_small_disk_is_refused_before_any_download(self):
        with self.assertRaisesRegex(ValueError, r"não há espaço.*Libere mais 1,7 GB"):
            self.windows(free=270 << 20).question(self.path)
        self.assertFalse((self.folder / "state").exists())

    def test_the_engine_comes_once_and_then_the_program_opens(self):
        windows = self.windows()
        self.assertIn("baixar o suporte uma única vez", windows.question(self.path))
        windows.accept("Downloads/jogo.exe", self.tell)
        self.assertTrue(self.heard.wait(5))
        self.assertIn("está pronto", self.told[0])
        self.assertEqual(self.commands, [])
        self.assertIn("não verifica programas", windows.question(self.path))
        self.heard.clear()
        windows.accept("Downloads/jogo.exe", self.tell)
        self.assertEqual(self.commands[0][-1], "/state/ordax/home/Downloads/jogo.exe")
        self.assertEqual(self.commands[0][-4], "/state/ordax/home/Documentos/Programas do Windows")
        with self.assertRaisesRegex(ValueError, "já há um programa"):
            windows.question(self.path)
        windows.stop()
        self.assertTrue(self.heard.wait(5))
        self.assertIn("foi fechado", self.told[1])

    def test_a_wrong_download_is_never_used(self):
        windows = self.windows(data=DATA[:-1] + b"x")
        windows.accept("Downloads/jogo.exe", self.tell)
        self.assertTrue(self.heard.wait(5))
        self.assertIn("não pôde ser baixado", self.told[0])
        self.assertFalse(windows.engine.has_engine())


class FilesTests(unittest.TestCase):
    def test_files_hands_over_programs_and_says_why_not(self):
        with tempfile.TemporaryDirectory() as folder:
            window = owner_files.OwnerFilesWindow(folder, types.SimpleNamespace(owner_windows=None))
            window.message = mock.Mock()
            window.shelf.list()
            window.here = "Downloads"
            for name, reason in (("Jogo.EXE", "não abrem nesta edição"), ("a.msi", ".msi do Windows ainda não abrem")):
                (Path(folder) / "Downloads" / name).write_bytes(program())
                window.activate({"name": name, "folder": False, "size": 100})
                self.assertIn(reason, window.message.set_text.call_args[0][0])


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


if __name__ == "__main__":
    unittest.main()

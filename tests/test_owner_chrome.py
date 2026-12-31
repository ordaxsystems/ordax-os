"""Google Chrome beside Forge: where it comes from, where it is kept and whose turn it is."""
from __future__ import annotations

import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import threading
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
import owner_chrome  # noqa: E402
from owner_forge import ForgePanel, read_message  # noqa: E402
from owner_panel import OwnerPanels  # noqa: E402


def package(files: dict[str, bytes]) -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        for name, content in files.items():
            item = tarfile.TarInfo(name)
            item.size = len(content)
            item.mode = 0o4755 if name.endswith(("chrome", "sandbox")) else 0o644
            archive.addfile(item, io.BytesIO(content))
    out = b"!<arch>\n"
    for name, content in (("debian-binary", b"2.0\n"), ("control.tar.xz", b"odd"), ("data.tar.xz", lzma.compress(data.getvalue()))):
        out += f"{name:<16}{0:<12}{0:<6}{0:<6}{'100644':<8}{len(content):<10}`\n".encode() + content + b"\n" * (len(content) % 2)
    return out


DEB = package({"./opt/google/chrome/chrome": b"program", "./opt/google/chrome/locales/pt-BR.pak": b"words",
               "./etc/cron.daily/google-chrome": b"never"})
ESCAPES = package({"./opt/google/chrome/chrome": b"program", "./opt/google/chrome/../../../escaped": b"never"})


def index(version: str = "159.0.1.2-1", data: bytes = DEB, place: str = "pool/main/g/google-chrome-stable/a.deb") -> bytes:
    return (f"Package: google-chrome-beta\nVersion: 1\n\nPackage: google-chrome-stable\nVersion: {version}\nFilename: {place}\n"
            f"Size: {len(data)}\nSHA256: {hashlib.sha256(data).hexdigest()}\nDescription: x\n more: words\n").encode()


class Google:
    def __init__(self, packages: bytes | None = None, deb: bytes = DEB) -> None:
        self.packages, self.deb, self.asked = packages or index(), deb, []

    def __call__(self, url: str, timeout: int):
        self.asked.append(url)
        return io.BytesIO(self.packages if url == owner_chrome.INDEX else self.deb)


class Base(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.google = Google()

    def chrome(self, free: int = 10 << 30, available: int = 8 << 30) -> owner_chrome.Chrome:
        return owner_chrome.Chrome(
            self.root / "state", self.root / "memory", self.google, free=lambda _path: free, available=lambda: available,
            unpack=lambda source, target: owner_chrome.unpack(source, target, shutil.which("xz")))


class ProgramTests(Base):
    def test_only_the_folder_of_chrome_leaves_the_package(self):
        chrome = self.chrome()
        self.assertTrue(chrome.update())
        self.assertEqual(chrome.version(), "159.0.1.2-1")
        folder = self.root / "state/app-159.0.1.2-1"
        found = sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())
        self.assertEqual(found, ["chrome", "locales/pt-BR.pak"])
        self.assertEqual(sorted(p.name for p in (self.root / "state").iterdir()), ["app", "app-159.0.1.2-1"])
        self.assertEqual((chrome.folder / "chrome").stat().st_mode & 0o7777, 0o755)

    def test_another_user_reaches_it_even_from_a_desktop_that_keeps_its_files_closed(self):
        self.addCleanup(os.umask, os.umask(0o077))
        chrome = self.chrome()
        chrome.update()
        for path in (chrome.folder.resolve(), *chrome.folder.resolve().rglob("*")):
            self.assertEqual(path.stat().st_mode & 0o055, 0o055 if path.is_dir() or path.name == "chrome" else 0o044, path)

    def test_the_same_version_is_not_fetched_again_and_a_new_one_replaces_it(self):
        chrome = self.chrome()
        chrome.update()
        self.google.asked.clear()
        self.assertFalse(chrome.update())
        self.assertEqual(self.google.asked, [owner_chrome.INDEX])
        self.google.packages = index("160.0.0.1-1")
        self.assertTrue(chrome.update())
        self.assertEqual(chrome.version(), "160.0.0.1-1")
        chrome.drop_old()
        self.assertEqual([p.name for p in (self.root / "state").glob("app-*")], ["app-160.0.0.1-1"])

    def test_a_small_disk_keeps_it_in_memory_and_a_small_computer_refuses(self):
        chrome = self.chrome(free=200 << 20)
        chrome.update()
        self.assertEqual(chrome.folder.parent, self.root / "memory")
        with self.assertRaises(OSError):
            self.chrome(free=200 << 20, available=1 << 30).place()

    def test_a_damaged_package_leaves_nothing(self):
        for deb, packages in ((DEB[:-1] + b"?", index()), (ESCAPES, index(data=ESCAPES))):
            self.google.deb, self.google.packages = deb, packages
            chrome = self.chrome()
            with self.assertRaises((ValueError, tarfile.TarError)):
                chrome.update()
            self.assertIsNone(chrome.folder)
            self.assertEqual(list((self.root / "state").iterdir()), [])

    def test_the_index_cannot_send_it_elsewhere(self):
        for bad in (index(place="../../x.deb"), index(place="pool/main/g/google-chrome-stable/../x.deb"), index(version="a/b"), b""):
            with self.assertRaises(ValueError):
                owner_chrome.newest(bad.decode())


class Process:
    def __init__(self) -> None:
        self.code = None
        self.signals = []
        self.ended = threading.Event()

    def poll(self):
        return self.code

    def wait(self, timeout=5):
        self.ended.wait(timeout)
        return self.code

    def end(self) -> None:
        self.code = 0
        self.ended.set()

    def terminate(self) -> None:
        self.signals.append("terminate")
        self.end()


class Window:
    def get_size(self):
        return (1366, 768)


class WindowTests(Base):
    def setUp(self) -> None:
        super().setUp()
        self.area = self.root / "area"
        self.told, self.commands = [], []
        self.panels = OwnerPanels(None, Window(), lambda _name: None)
        self.engine = types.SimpleNamespace(pin={"sha256": "e" * 64}, has_engine=lambda: True)
        self.environ = {"ORDAX_AREA_FILE": str(self.area), "ORDAX_AREA_APP_ID": "forge,ordax-chrome", "XDG_RUNTIME_DIR": "/r"}
        self.program = self.chrome()
        self.owner = self.make()

    def make(self) -> owner_chrome.OwnerChrome:
        def spawn(command, **_options):
            self.commands.append(command)
            return Process()
        return owner_chrome.OwnerChrome(self.panels, self.engine, tell=self.told.append, later=lambda run: run(),
                                        chrome=self.program, spawn=spawn, environ=self.environ, compositor=lambda: False)

    def test_without_the_compositor_that_takes_turns_there_is_no_chrome(self):
        self.environ["ORDAX_AREA_APP_ID"] = "forge"
        owner = self.make()
        owner.announce()
        self.assertFalse(self.told[-1]["available"])
        with self.assertRaises(RuntimeError):
            owner.open()

    def test_nothing_is_fetched_before_the_owner_asks(self):
        self.assertEqual(self.owner.keep_once(), owner_chrome.CHECK_SECONDS)
        self.assertEqual(self.google.asked, [])
        self.assertEqual((self.told[-1]["available"], self.told[-1]["ready"]), (True, False))

    def test_asked_for_it_arrives_and_opens_the_page(self):
        self.panels.place({"x": 60, "y": 0, "width": 1000, "height": 700})
        self.owner._fetch("https://www.youtube.com/")
        self.assertTrue(self.told[-1]["ready"])
        command = self.commands[-1]
        self.assertEqual(command[-1], "https://www.youtube.com/")
        self.assertIn("--class=ordax-chrome", command)
        self.assertFalse([part for part in command if "sandbox" in part or "automation" in part or "debugging" in part])
        self.assertEqual(self.area.read_text(), "60 0 1000 700 ordax-chrome\n")

    def test_a_second_page_goes_to_the_open_chrome(self):
        self.program.update()
        self.owner.open()
        first = self.owner.process
        self.owner.open()
        self.assertEqual(len(self.commands), 1)
        self.owner.open("https://studio.youtube.com/")
        self.assertEqual(len(self.commands), 2)
        self.assertIs(self.owner.process, first)

    def test_forge_and_chrome_take_turns(self):
        self.program.update()
        self.panels.place({"x": 0, "y": 0, "width": 900, "height": 600})
        self.panels.add("forge", ForgePanel(str(self.area)))
        self.owner.open()
        self.assertEqual(self.area.read_text().split()[4:], ["ordax-chrome"])
        self.panels.show("forge")
        self.assertEqual(self.area.read_text(), "0 0 900 600\n")
        process = self.owner.process
        process.end()
        self.owner.closed(process)
        self.assertEqual(self.area.read_text(), "0 0 900 600\n", "the end of Chrome does not hide Forge")
        self.panels.hide()
        self.assertFalse(self.area.exists())

    def test_it_is_asked_to_leave_so_it_saves_its_tabs(self):
        self.program.update()
        self.owner.open()
        process = self.owner.process
        self.owner.stop()
        self.assertEqual(process.signals, ["terminate"])

    def test_forge_may_send_a_page_to_chrome(self):
        self.assertEqual(read_message('{"chrome": "https://accounts.google.com/"}'), {"chrome": "https://accounts.google.com/"})
        self.assertEqual(read_message('{"chrome": 1}'), {})


class CompositorTests(Base):
    def test_only_the_pinned_one_is_kept(self):
        data = b"compositor"
        pin = self.root / "pin.json"
        pin.write_text(json.dumps({"url": "https://x/", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}))
        target = self.root / "forge-app/compositor"
        fetch = lambda _url, timeout: io.BytesIO(data)  # noqa: E731
        self.assertFalse(owner_chrome.fetch_compositor(pin, target, fetch), "a computer without Forge does not need it")
        target.parent.mkdir()
        self.assertTrue(owner_chrome.fetch_compositor(pin, target, fetch))
        self.assertFalse(owner_chrome.fetch_compositor(pin, target, fetch))
        target.write_bytes(b"other")
        with self.assertRaises(ValueError):
            owner_chrome.fetch_compositor(pin, target, lambda _url, timeout: io.BytesIO(b"wrong"))
        self.assertEqual(target.read_bytes(), b"other")


if __name__ == "__main__":
    unittest.main()

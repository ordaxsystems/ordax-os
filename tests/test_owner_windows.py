"""Windows programs from Files: what opens, what is refused and what the room holds."""
from __future__ import annotations

import collections
import hashlib
import io
import json
import os
import queue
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
import windows_programs  # noqa: E402

DATA = b"wine" * 1000
OLE = bytes.fromhex("d0cf11e0a1b11ae1")
Usage = collections.namedtuple("Usage", "total used free")


def program(machine: int = 0x8664, flags: int = 0x0022) -> bytes:
    return b"MZ".ljust(60, b"\0") + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", machine) + bytes(14) \
        + struct.pack("<HH", 240, flags)


def shortcut(target: str, arguments: str | None = None, wide: bool = False, ids: bytes = b"") -> bytes:
    """As Wine writes it (paths in ANSI, texts in UTF-16), or with the wide paths Windows adds."""
    flags = 0x82 | (1 if ids else 0) | 0x14 | (0x20 if arguments is not None else 0)
    start = windows_programs.LINK_START + struct.pack("<I", flags)
    path = target.encode("cp1252", "replace") + b"\0"
    if wide:
        unicode = target.encode("utf-16-le") + b"\0\0"
        at = 0x24 + len(path) + 1
        info = struct.pack("<8I", 0x24, 1, 0, 0x24, 0, 0x24 + len(path), at, at + len(unicode) - 2) + path + b"\0" + unicode
    else:
        info = struct.pack("<6I", 0x1C, 1, 0, 0x1C, 0, 0x1C + len(path) - 1) + path
    texts = [text for text in ("Descrição", "C:\\Pasta", arguments) if text is not None]
    return start.ljust(76, b"\0") + (struct.pack("<H", len(ids)) + ids if ids else b"") \
        + struct.pack("<I", len(info) + 4) + info \
        + b"".join(struct.pack("<H", len(text)) + text.encode("utf-16-le") for text in texts) + bytes(4)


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
        self.waiting: queue.Queue = queue.Queue()
        self.commands: list[list[str]] = []
        self.process = Process()
        self.panels = Panels()
        self.environ = {"XDG_RUNTIME_DIR": "/run/x", "ORDAX_AREA_FILE": str(self.folder / "area"),
                        "ORDAX_AREA_APP_ID": "forge,ordax-chrome,ordax-windows"}

    def turn(self) -> None:
        """The desktop's own thread gets to what another thread left for it."""
        self.waiting.get(timeout=10)()

    def windows(self, free: int = 100 << 30, data: bytes = DATA, engine: bool = True) -> owner_windows.OwnerWindows:
        pin = {"url": owner_windows.URL_START + "x/w.erofs", "bytes": len(DATA), "sha256": hashlib.sha256(DATA).hexdigest()}
        made = owner_windows.Engine(pin, self.folder / "state", lambda _request, timeout: Answer(data)) if engine else None
        usage = mock.patch("shutil.disk_usage", return_value=Usage(free, 0, free))
        usage.start()
        self.addCleanup(usage.stop)
        return owner_windows.OwnerWindows(
            self.panels, str(self.files), tell=self.told.append, later=self.waiting.put, engine=made, environ=self.environ,
            spawn=lambda command, **_options: self.commands.append(command) or self.process)

    def ask(self, windows, path: str = "/Downloads/jogo.exe", agreed: bool = False) -> tuple:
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

    def test_a_name_that_changed_after_it_was_found_is_never_followed_or_waited_for(self):
        self.path.unlink()
        os.mkfifo(self.path)
        for check in (owner_windows.check_program, owner_windows.check_installer):
            with self.assertRaisesRegex(owner_windows.Refused, "mudou"):
                check(self.path)
        self.path.unlink()
        (self.folder / "outside").write_bytes(program())
        self.path.symlink_to(self.folder / "outside")
        with self.assertRaises(OSError):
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
        self.assertIn("ainda está sendo preparado", self.ask(windows, agreed=True)[0])
        self.process.closed.set()  # C: is ready
        self.turn()
        self.assertIn("está pronto", self.told[-1]["text"])
        self.assertEqual([command[-1] for command in self.commands], [""])
        self.commands.clear()
        self.process.closed.clear()
        text, action = self.ask(windows)  # one "Abrir" is enough
        self.assertRegex(text, "Abrindo.*não verifica programas")
        self.assertIsNone(action)
        self.assertEqual(self.told[-1]["open"], "jogo")
        self.assertEqual(self.commands[0][-1], "/state/ordax/home/Downloads/jogo.exe")
        self.assertEqual(self.commands[0][-4], "/state/ordax/home/Documentos/Programas do Windows")
        self.assertEqual(self.panels.current, "windows")
        self.assertEqual(self.panels.panels["windows"].app_id, "ordax-windows")
        self.assertIn("“jogo” está aberto", self.ask(windows, agreed=True)[0])
        self.assertEqual(len(self.commands), 1)
        windows.leave()
        self.turn()
        self.assertEqual((self.told[-1]["open"], self.panels.panels), (None, {}))

    def test_a_wrong_download_is_never_used(self):
        windows = self.windows(data=DATA[:-1] + b"x")
        self.ask(windows, agreed=True)
        self.turn()
        self.assertIn("não pôde ser baixado", self.told[-1]["text"])
        self.assertFalse(windows.engine.has_engine())

    def test_only_a_real_file_among_the_owners_is_opened(self):
        windows = self.windows()
        outside = self.folder / "fora.exe"
        outside.write_bytes(program())
        (self.files / "Downloads/link.exe").symlink_to(outside)
        for path in ("/Downloads/link.exe", "/../fora.exe", "/Downloads/nada.exe"):
            self.assertIn("as suas pastas", self.ask(windows, path, True)[0])
        for path in ("/etc/passwd", "Downloads/jogo.exe", None, 3):
            with self.assertRaises(ValueError):
                windows.request(path, True)
        self.assertEqual(self.commands, [])

    def ready(self) -> owner_windows.OwnerWindows:
        windows = self.windows()
        windows.engine.state.mkdir()
        windows.engine.engine.write_bytes(DATA)
        return windows

    def test_only_an_end_the_owner_did_not_ask_for_is_told_as_an_error(self):
        windows = self.ready()
        for owner_closes in (True, False, True):
            self.process = Process(143)
            self.ask(windows, agreed=True)
            (windows.leave if owner_closes else self.process.closed.set)()
            while windows.is_open() or not self.told[-1]["text"].startswith("O programa"):
                self.turn()
            self.assertEqual("com um erro" in self.told[-1]["text"], not owner_closes)

    def test_an_msi_opens_the_same_way_when_it_is_one(self):
        windows = self.ready()
        package = self.files / "Downloads/Meu app.MSI"
        package.write_bytes(program())
        self.assertIn("não é um instalador", self.ask(windows, "/Downloads/Meu app.MSI", True)[0])
        package.write_bytes(OLE + bytes(504))
        self.assertIn("Abrindo", self.ask(windows, "/Downloads/Meu app.MSI")[0])
        self.assertEqual(self.commands[0][-1], "/state/ordax/home/Downloads/Meu app.MSI")
        self.assertEqual(self.told[-1]["open"], "Meu app")

    def test_an_installed_program_shows_up_and_opens_without_a_question(self):
        windows = self.ready()
        self.ask(windows, agreed=True)
        self.assertEqual(self.told[-1]["programs"], [])
        Disk(self.folder / "state/home").install("Prova", arguments='--abrir "um dois"; $(ls)')
        windows.leave()
        self.turn()
        self.turn()
        self.assertEqual([(one["name"], one["removes"]) for one in self.told[-1]["programs"]], [("Prova", False)])
        chosen = self.told[-1]["programs"][0]["id"]
        self.process = Process()
        windows.open_installed(chosen)
        self.assertEqual(self.commands[-1][-4:], ["C:\\Program Files\\Prova\\prova.exe", "--abrir", "um dois;", "$(ls)"])
        self.assertEqual((self.told[-1]["open"], self.told[-1]["path"], self.told[-1]["text"]), ("Prova", None, ""))
        windows.open_installed(chosen)
        self.assertIn("“Prova” está aberto", self.told[-1]["text"])
        windows.leave()
        self.turn()
        self.assertEqual((self.told[-1]["open"], self.told[-1]["text"]), (None, ""))
        self.assertEqual(len(self.commands), 2)

    def test_a_file_opens_in_the_program_that_says_it_does(self):
        Disk(self.folder / "state/home").install("Prova")
        (self.folder / "state/home/windows/system.reg").write_text(REGISTRY, encoding="ascii")
        (self.files / "Downloads/obra.PECA").write_text("x")
        windows = self.windows()
        windows.engine.engine.write_bytes(DATA)
        with self.assertRaises(ValueError):
            windows.find("/Downloads/obra.PECA")
        windows._look()
        self.turn()
        self.assertEqual(self.told[-1]["opens"], [".outra", ".peca"])
        self.assertIn("Abrindo no Prova", self.ask(windows, "/Downloads/obra.PECA")[0])
        self.assertEqual(self.commands[0][-3:], ["C:\\Program Files\\Prova\\prova.exe",
                                                 "--document=/state/ordax/home/Downloads/obra.PECA", "%1"])
        self.assertEqual(self.told[-1]["open"], "Prova")

    def test_web_addresses_leave_the_room_slowly_and_whole(self):
        opened: list[str] = []
        given: dict = {}

        def spawn(_command, **options):
            given.update(options, room=os.open(self.folder / "state/links", os.O_WRONLY))
            return self.process
        windows = self.ready()
        others = threading.enumerate()
        windows.on_link, windows.spawn = opened.append, spawn
        with mock.patch.object(owner_windows, "LINK_PAUSE", 0), mock.patch.object(owner_windows, "MOST_LINKS", 3):
            windows.accept(self.path, "/Downloads/jogo.exe")
            self.assertEqual(given["env"], {**self.environ, "ORDAX_WINDOWS_LINKS": "/state/ordax/windows-apps/links"})
            readers = [thread for thread in threading.enumerate() if thread.name == "ordax-windows-links" and thread not in others]
            self.assertEqual(len(readers), 1)
            os.write(given["room"], b"https://a.example/\n" + b"x" * 5000 + b"\n\xff\nhttps://b.example/\n"
                     + b"https://c.example/\nhttps://d.example/\n")
            os.close(given["room"])
            self.process.closed.set()
            for reader in readers:
                reader.join(10)
                self.assertFalse(reader.is_alive())
        while len(opened) < 3:
            self.turn()
        while not self.waiting.empty():
            self.turn()
        self.assertEqual(opened, ["https://a.example/", "https://b.example/", "https://c.example/"])

    def test_what_is_not_on_the_list_never_starts(self):
        windows = self.ready()
        for chosen in ("C:\\windows\\system32\\cmd.exe", None, {"a": 1}):
            windows.open_installed(chosen)
            self.assertIn("não está mais instalado", self.told[-1]["text"])
        self.assertEqual(self.commands, [])

    def test_the_list_is_there_from_the_start_and_a_newer_engine_is_fetched(self):
        Disk(self.folder / "state/home").install("Prova")
        windows = self.windows()
        windows.start()
        self.turn()
        self.assertEqual([one["name"] for one in self.told[-1]["programs"]], ["Prova"])
        windows.open_installed(self.told[-1]["programs"][0]["id"])
        self.assertIn("Baixando", self.told[-1]["text"])
        self.process.closed.set()
        self.turn()
        self.assertIn("está pronto", self.told[-1]["text"])
        self.assertEqual([command[-1] for command in self.commands], [""])

    def test_the_disk_is_made_ready_before_anyone_asks_and_never_beside_a_program(self):
        windows = self.ready()
        with mock.patch.object(owner_windows, "SETTLED", 0):
            windows.start()
            self.turn(), self.turn()
            self.assertIn("sendo preparado", self.ask(windows, agreed=True)[0])
            self.process.closed.set()
            self.turn()
            self.assertEqual([command[-1] for command in self.commands], [""])
            self.process.closed.clear()
            self.assertIn("Abrindo", self.ask(windows, agreed=True)[0])
            windows.start()
            self.turn(), self.turn()
            self.assertEqual(len(self.commands), 2)


class Disk:
    """The Windows disk as an installer leaves it."""

    MENU = "ProgramData/Microsoft/Windows/Start Menu/Programs"

    def __init__(self, home: Path) -> None:
        self.root = home / "windows/drive_c"
        (self.root / "users/ordax").mkdir(parents=True, exist_ok=True)

    def file(self, path: str, data: bytes) -> Path:
        place = self.root / path
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(data)
        return place

    def install(self, name: str, menu: str = MENU, **options) -> None:
        self.file("Program Files/Prova/prova.exe", program())
        self.file(f"{menu}/{name}.lnk", shortcut("C:\\Program Files\\Prova\\prova.exe", **options))


class InstalledTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.shared = self.folder / "shared"
        self.shared.mkdir()
        self.disk = Disk(self.folder / "home")

    def found(self) -> dict:
        home = self.folder / "home"
        return {ending: program.arguments for ending, program in
                windows_programs.opens(home, windows_programs.installed(home, self.shared)).items()}

    def test_what_an_installed_program_says_it_opens(self):
        self.assertEqual(self.found(), {})
        self.disk.install("Prova")
        self.assertEqual(self.found(), {})
        registry = self.folder / "home/windows/system.reg"
        registry.write_text(REGISTRY, encoding="ascii")
        self.assertEqual(self.found(), {".peca": ("%1",), ".outra": ("-abre", "%1")})
        (self.folder / "home/windows/user.reg").write_text(REGISTRY.replace('\\.outra] 1798755948\n@="outra.file"', '\\.outra] 1\n@="txtfile"'))
        self.assertEqual(self.found(), {".peca": ("%1",)})
        registry.unlink()
        os.mkfifo(registry)  # never waited for
        self.assertEqual(self.found(), {".peca": ("%1",)})

    def test_an_offer_to_open_an_ending_counts_unless_another_took_it(self):
        self.disk.install("Prova")
        (self.folder / "home/windows/system.reg").write_text(REGISTRY + r'''
[Software\\Prova\\Capabilities\\FileAssociations] 1798755948
#time=1dd9975e3008bde
".torrent"="Prova.File"
".outra"="Prova.File"
".txt"="Prova.File"
".exe"="Prova.File"

[Software\\Classes\\.torrent] 1798755948
"Content Type"="application/x-bittorrent"

[Software\\Classes\\Prova.File\\shell\\open\\command] 1798755948
@="\"C:\\Program Files\\Prova\\prova.exe\" \"-t\" \"%1\""
''', encoding="ascii")
        self.assertEqual(self.found(), {".peca": ("%1",), ".outra": ("-abre", "%1"), ".torrent": ("-t", "%1"), ".txt": ("-t", "%1")})

    def names(self) -> list[str]:
        return [one.name for one in windows_programs.installed(self.folder / "home", self.shared)]

    def test_nothing_installed_is_an_empty_list(self):
        self.assertEqual(windows_programs.installed(self.folder / "nada", self.folder / "nada"), [])
        self.assertEqual(self.names(), [])

    def test_the_menus_and_the_desktops_are_read_and_each_program_shows_once(self):
        self.disk.install("Zeta", f"{Disk.MENU}/Empresa/Mais")
        self.disk.install("Repetido", "users/Public/Desktop")
        self.disk.install("Alfa", "users/ordax/AppData/Roaming/Microsoft/Windows/Start Menu/Programs", arguments="-a")
        self.disk.install("Sozinho", f"{Disk.MENU}/StartUp", arguments="-s")
        self.disk.install("Mesa", "users/Public/Desktop", arguments="-m")
        # In the room the owner's Desktop leads to the shared folder.
        (self.disk.root / "users/ordax/Desktop").symlink_to("/home/ordax/Downloads")
        (self.shared / "Compartilhado.lnk").write_bytes(shortcut("C:\\Program Files\\Prova\\prova.exe", "-c"))
        self.assertEqual(self.names(), ["Alfa", "Compartilhado", "Mesa", "Zeta"])

    def test_windows_does_not_tell_capitals_apart_and_the_disk_does(self):
        self.disk.file("Program Files/Ação/Jogo.EXE", program(0x14C))
        for wide in (False, True):
            self.disk.file(f"{Disk.MENU}/Jogo.LNK", shortcut("c:\\PROGRAM FILES\\AÇÃO\\jogo.exe", wide=wide, ids=b"abc"))
            found = windows_programs.installed(self.folder / "home", self.shared)
            self.assertEqual([one.target for one in found], ["C:\\Program Files\\Ação\\Jogo.EXE"])

    def test_only_programs_are_listed_and_what_removes_them_is_marked(self):
        self.disk.install("Prova")
        self.disk.install("Desinstalar Prova", arguments="/x")
        self.disk.file("Program Files/Prova/unins000.exe", program())
        self.disk.file("Program Files/Prova/leia.txt", b"x")
        self.disk.file("Program Files/Prova/falso.exe", b"x")
        self.disk.file("windows/system32/msiexec.exe", program())
        for name, target in (("Tirar", "Program Files\\Prova\\unins000.exe"), ("Leia", "Program Files\\Prova\\leia.txt"),
                             ("Falso", "Program Files\\Prova\\falso.exe"), ("Sistema", "windows\\system32\\msiexec.exe"),
                             ("Pasta", "Program Files\\Prova"), ("Sumiu", "Program Files\\Prova\\sumiu.exe")):
            self.disk.file(f"{Disk.MENU}/{name}.lnk", shortcut(f"C:\\{target}"))
        found = windows_programs.installed(self.folder / "home", self.shared)
        self.assertEqual([(one.name, one.removes) for one in found],
                         [("Desinstalar Prova", True), ("Prova", False), ("Tirar", True)])

    def test_nothing_outside_the_disk_is_reached(self):
        outside = self.folder / "fora"
        outside.mkdir()
        (outside / "fora.exe").write_bytes(program())
        (outside / "Fora.lnk").write_bytes(shortcut("C:\\fora.exe"))
        self.disk.file("fora.exe", program())
        menu = self.disk.root / Disk.MENU
        menu.mkdir(parents=True)
        (menu / "pasta").symlink_to(outside)
        (menu / "Fora.lnk").symlink_to(outside / "Fora.lnk")
        os.mkfifo(menu / "Cano.lnk")
        (self.disk.root / "link").symlink_to(outside)
        (self.disk.root / "link.exe").symlink_to(outside / "fora.exe")
        for number, target in enumerate(("C:\\link\\fora.exe", "C:\\link.exe", "C:\\..\\..\\..\\fora\\fora.exe", "Z:\\fora.exe",
                                         "\\\\pc\\fora.exe", "C:fora.exe", "fora.exe", "C:\\", "")):
            (menu / f"{number}.lnk").write_bytes(shortcut(target))
        self.assertEqual(self.names(), [])
        (self.disk.root).rename(self.folder / "outro")
        self.disk.root.symlink_to(self.folder / "outro")
        self.disk.install("Prova")
        self.assertEqual(self.names(), [])

    def test_a_broken_shortcut_is_left_out_and_the_others_stay(self):
        self.disk.install("Prova")
        good = shortcut("C:\\Program Files\\Prova\\prova.exe", "-x", ids=b"abc")
        self.assertEqual(windows_programs.read_shortcut(good), ("C:\\Program Files\\Prova\\prova.exe", "-x"))
        whole = len(good) - 4  # what comes after the texts is not read
        far = good[:81] + struct.pack("<I", 0xFFFFFFFF) + good[85:]
        for data in (*(good[:size] for size in range(whole)), far, b"MZ" + good[2:]):
            with self.assertRaises(ValueError):
                windows_programs.read_shortcut(data)
        self.disk.file(f"{Disk.MENU}/Cortado.lnk", good[:90])
        self.disk.file(f"{Disk.MENU}/Grande.lnk", good + bytes(windows_programs.MOST_BYTES))
        self.assertEqual(self.names(), ["Prova"])

    def test_the_arguments_are_split_as_windows_does(self):
        for line, expected in (("", ()), ("  -a   b ", ("-a", "b")), ('/d="C:\\Meus dados" x', ("/d=C:\\Meus dados", "x")),
                               ('"" a\\b\\', ("", "a\\b\\")), ('"a\\\\" \\"b\\"', ("a\\", '"b"')), ("a; $(b) `c`", ("a;", "$(b)", "`c`"))):
            self.assertEqual(windows_programs.split_arguments(line), expected)


REGISTRY = r'''WINE REGISTRY Version 2
;; All keys relative to \\Machine

[Software\\Classes\\.peca] 1798755948
#time=1dd9975e3008bde
@="peca.file"

[Software\\Classes\\.bat] 1798755948
@="peca.file"

[Software\\Classes\\.txt] 1798755948
@="txtfile"

[Software\\Classes\\.outra] 1798755948
@="outra.file"

[Software\\Classes\\outra.file\\shell\\open\\command] 1798755948
@="\"C:\\Program Files\\Prova\\prova.exe\" -abre"

[Software\\Classes\\peca.file\\shell\\open\\command] 1798755948
@="\"c:\\program files\\prova\\PROVA.exe\" \"%1\""

[Software\\Classes\\txtfile\\shell\\open\\command] 1798755948
@="C:\\windows\\system32\\notepad.exe %1"
'''


class LaunchTests(unittest.TestCase):
    def test_a_document_has_its_place_in_the_room(self):
        shared = "/state/ordax/home/Documentos/Programas do Windows"
        for path, place in (("/state/ordax/home/Downloads/Peça 1.stl", "Z:\\app\\Peça 1.stl"),
                            (f"{shared}/obra/a.stl", "Z:\\home\\ordax\\Downloads\\obra\\a.stl")):
            self.assertEqual(windows_launch.place_of(path, shared), place)

    def test_a_loose_program_does_not_bring_its_neighbours(self):
        self.assertTrue(windows_launch.is_loose("/state/ordax/home/Downloads/jogo.exe"))
        self.assertFalse(windows_launch.is_loose("/state/ordax/home/Downloads/Jogo/jogo.exe"))

    def test_a_loose_program_brings_its_own_data_and_no_document(self):
        beside = ["BayGame.exe", "BayGame.pck", "baygame.INI", "BayGame_Data", "BayGame.pdf", "BayGame.docx", "BayGame.txt",
                  "BayGame.zip", "BayGame 2.pck", "Outro.pck", "BayGame", ".pck"]
        self.assertEqual(windows_launch.its_data("BayGame.exe", beside), ["BayGame.pck", "BayGame_Data", "baygame.INI"])

    def test_each_kind_of_program_has_its_command_and_its_folder(self):
        wine = windows_launch.WINE
        installed = "C:\\Program Files\\Prova\\prova.exe"
        self.assertEqual(windows_launch.wine_command(installed, ["-a", "b c"]), [wine, installed, "-a", "b c"])
        self.assertEqual(windows_launch.folder_of(installed), "/home/ordax/windows/drive_c/Program Files/Prova")
        for name, command in (("jogo.exe", [wine, "Z:\\app\\jogo.exe"]), ("Um app.MSI", [wine, "msiexec", "/i", "Z:\\app\\Um app.MSI"])):
            self.assertEqual(windows_launch.wine_command(f"/state/ordax/home/Downloads/{name}", []), command)
            self.assertEqual(windows_launch.folder_of(f"/state/ordax/home/Downloads/{name}"), "/app")

    def test_an_installer_that_was_given_up_or_wants_a_restart_is_no_error(self):
        for code, fine, expected in ((3010, windows_launch.MSI_FINE, 0), (1602, windows_launch.MSI_FINE, 0),
                                     (1603, windows_launch.MSI_FINE, 67), (3010, set(), 125)):
            with mock.patch.object(windows_launch, "run"), mock.patch("signal.signal"), \
                    mock.patch.object(windows_launch, "direct3d", return_value=""), \
                    mock.patch.object(windows_launch, "wait_for", return_value=code & 0xFF), \
                    mock.patch.object(windows_launch, "prepare", return_value=0):
                self.assertEqual(windows_launch.live(["wine"], fine), expected)

    def test_the_program_can_be_read_and_what_leads_elsewhere_stays_closed(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch("os.fchown"):
            inside = Path(folder, "app")
            (inside / "dados").mkdir(parents=True)
            secret, other, own, deep = Path(folder, "segredo"), Path(folder, "outro"), inside / "a.dll", inside / "dados/b"
            for path in (secret, other, own, deep):
                path.write_text("x")
                path.chmod(0o600)
            (inside / "link").symlink_to(secret)
            (inside / "dados/link").symlink_to(folder)
            (inside / "second").hardlink_to(other)
            os.mkfifo(inside / "pipe", 0o600)
            with windows_launch.room.reach(str(inside)) as place:
                windows_launch.let_read_all(place)
            modes = [path.stat().st_mode & 0o777 for path in (secret, other, inside / "pipe", own, deep)]
            self.assertEqual(modes, [0o600, 0o600, 0o600, 0o640, 0o640])

    def test_what_already_belongs_to_someone_else_is_not_touched(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch("os.fchown") as chown, \
                mock.patch("os.geteuid", return_value=os.geteuid() + 1), windows_launch.room.reach(folder) as place:
            windows_launch.let_read(place)
            chown.assert_not_called()

    def test_windows_keeps_its_disk_and_says_portuguese(self):
        with mock.patch.dict(os.environ, {"LANG": "C"}):
            values = windows_launch.environment()
        self.assertEqual((values["WINEPREFIX"], values["LANG"]), ("/home/ordax/windows", "pt_BR.UTF-8"))
        self.assertNotIn("FORGE_HOME", values)

    def test_the_disk_is_prepared_once_for_each_engine(self):
        with tempfile.TemporaryDirectory() as folder:
            inf = Path(folder, "wine.inf")
            inf.touch()
            os.utime(inf, (3, 3))
            ran: list[tuple] = []
            codes = [1, 0, 0, 0]

            def run(command: list[str], values: dict[str, str]) -> int:
                ran.append(command[-1])
                Path(folder, ".update-timestamp").write_text("3\r\n")  # Wine writes it when it begins
                return len(ran)

            with mock.patch.multiple(windows_launch, PREFIX=folder, WINE_INF=str(inf), run=run,
                                     wait_for=lambda _child: codes.pop(0) if codes else 0):
                self.assertEqual(windows_launch.prepare({}), 1)
                self.assertEqual(windows_launch.prepare({}), 0)
                self.assertEqual(windows_launch.prepare({}), 0)
                self.assertEqual(ran, ["--init", "-w", "-u", "-w"])
                os.utime(inf, (4, 4))
                windows_launch.prepare({})
                self.assertEqual(ran[4], "--init")
                os.unlink(f"{folder}/.ordax-ready")
                os.mkfifo(f"{folder}/.ordax-ready")
                self.assertEqual(windows_launch.note(".ordax-ready"), "")

    def test_each_start_asks_which_direct3d_this_card_can_run(self):
        for card, code, asked, expected in (("", 0, [], "vulkan"), ("", 1, [], "opengl"), ("", -11, [], "opengl"),
                                            ("any", 0, ["any"], "vulkan"), ("other", 1, [], "opengl")):
            with mock.patch.object(windows_launch, "run") as run, mock.patch.object(windows_launch, "wait_for", return_value=code):
                self.assertEqual(windows_launch.direct3d({}, card), f"/opt/direct3d/{expected}")
                run.assert_called_once_with(["/opt/direct3d/has-vulkan", *asked], {})

    def test_the_first_process_waits_for_its_own_and_collects_the_others(self):
        with mock.patch("os.wait", side_effect=[(7, 0), (9, 256), (5, 0)]):
            self.assertEqual(windows_launch.wait_for(9), 1)


if __name__ == "__main__":
    unittest.main()

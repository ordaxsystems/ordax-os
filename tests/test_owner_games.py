"""Games made with Godot from Files: what opens, what is fetched and how it starts."""
from __future__ import annotations

import hashlib
import io
import json
import lzma
import os
from pathlib import Path
import queue
import shutil
import struct
import sys
import tarfile
import tempfile
import threading
import types
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
import godot_launch  # noqa: E402
import owner_games  # noqa: E402

PLAYER = b"godot" * 5000
CURSOR = b"cursor" * 10


def package(major: int = 4, minor: int = 8) -> bytes:
    return b"GDPC" + struct.pack("<4I", 4, major, minor, 0) + bytes(80)


def debian(name: str = "./usr/lib/x86_64-linux-gnu/libwayland-cursor.so.0.23.1") -> bytes:
    inside = io.BytesIO()
    with tarfile.open(fileobj=inside, mode="w") as archive:
        item = tarfile.TarInfo(name)
        item.size = len(CURSOR)
        archive.addfile(item, io.BytesIO(CURSOR))
    data = lzma.compress(inside.getvalue())
    return b"!<arch>\n" + f"{'data.tar.xz':<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(data):<10}`\n".encode() + data


def deflated(data: bytes) -> bytes:
    maker = zlib.compressobj(wbits=-15)
    return maker.compress(data) + maker.flush()


class Answer(io.BytesIO):
    def __init__(self, data: bytes, status: int = 200) -> None:
        super().__init__(data)
        self.status = status


class Process:
    def __init__(self) -> None:
        self.closed, self.code = threading.Event(), 0

    def poll(self):
        return self.code if self.closed.is_set() else None

    def wait(self):
        self.closed.wait(5)
        return self.code

    def terminate(self) -> None:
        self.code = 143
        self.closed.set()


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


class OwnerGamesTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.state = self.folder / "games"
        self.files = self.folder / "home"
        (self.files / "Downloads").mkdir(parents=True)
        self.path = self.files / "Downloads/Jogo.pck"
        self.path.write_bytes(package())
        self.told: list[dict] = []
        self.waiting: queue.Queue = queue.Queue()
        self.commands: list[list[str]] = []
        self.asked: list[object] = []
        self.process = Process()
        self.panels = Panels()
        self.archive, self.library = b"zip" * 7 + deflated(PLAYER) + b"rest", debian()
        self.here = {"engine": False}
        self.engine = types.SimpleNamespace(
            state=self.folder / "engine", pin={"bytes": 300 << 20, "sha256": "a" * 64}, missing_room=lambda: 0,
            has_engine=lambda: self.here["engine"], fetch_engine=lambda: self.here.update(engine=True))
        self.windows = types.SimpleNamespace(engine=self.engine, files=self.files, fetching=False)
        self.pin = {"godot": "4.8",
                    "player": {"url": "https://p/", "offset": 21, "bytes": len(self.archive) - 25, "openBytes": len(PLAYER),
                               "sha256": hashlib.sha256(PLAYER).hexdigest()},
                    "cursor": {"url": "https://c/", "bytes": len(self.library), "sha256": hashlib.sha256(self.library).hexdigest()}}
        self.environ = {"ORDAX_AREA_FILE": str(self.folder / "area"), "ORDAX_AREA_APP_ID": "forge,ordax-windows,ordax-games"}

    def fetch(self, request, timeout):
        self.asked.append(request)
        if request.full_url == "https://c/":
            return Answer(self.library)
        first, last = map(int, request.headers["Range"].removeprefix("bytes=").split("-"))
        return Answer(self.archive[first:last + 1], 206)

    def player(self) -> owner_games.Player:
        return owner_games.Player(self.pin, self.state, self.fetch)

    def games(self, ready: bool = True) -> owner_games.OwnerGames:
        if ready:
            self.here["engine"] = True
            self.player().bring()
        return owner_games.OwnerGames(
            self.panels, self.windows, tell=self.told.append, later=self.waiting.put, player=self.player(),
            state=self.state, environ=self.environ,
            spawn=lambda command, **_options: self.commands.append(command) or self.process)

    def ask(self, games, path: str = "/Downloads/Jogo.pck", agreed: bool = False) -> tuple:
        games.request(path, agreed)
        return self.told[-1]["text"], self.told[-1]["action"]

    def turn(self) -> None:
        self.waiting.get(timeout=10)()

    def test_the_pin_is_godots_own_file_and_debians(self):
        pin = owner_games.read_pin()
        self.assertEqual(pin["godot"], "4.8")
        place = self.folder / "pin.json"
        for part, change in (("player", {"url": "https://example.com/x"}), ("player", {"sha256": "x"}), ("cursor", {"bytes": 0}),
                             ("cursor", {"url": "http://snapshot.debian.org/archive/debian/x"})):
            place.write_text(json.dumps({**pin, part: {**pin[part], **change}}))
            with self.assertRaises(ValueError):
                owner_games.read_pin(place)

    def test_only_the_bytes_of_the_player_are_asked_for_and_all_of_it_is_checked(self):
        player = self.player()
        self.assertFalse(player.is_here())
        player.bring()
        self.assertTrue(player.is_here())
        self.assertEqual(self.asked[0].headers["Range"], f"bytes=21-{len(self.archive) - 5}")
        self.assertEqual((player.folder / "godot").read_bytes(), PLAYER)
        self.assertEqual((player.folder / "libwayland-cursor.so.0").read_bytes(), CURSOR)
        self.assertEqual(sorted(os.listdir(self.state)), [player.folder.name])
        kept = player.folder.name
        self.pin["player"]["sha256"] = "b" * 64
        with self.assertRaises(ValueError):
            self.player().bring()
        self.assertEqual(sorted(os.listdir(self.state)), [kept])

    def test_a_server_that_ignores_the_range_never_sends_the_whole_archive(self):
        player = owner_games.Player(self.pin, self.state, lambda _request, timeout: Answer(self.archive))
        with self.assertRaises(OSError):
            player.bring()
        self.assertFalse(player.is_here())

    def test_the_content_decides_and_another_godot_is_refused(self):
        games = self.games()
        self.path.write_bytes(b"not a package at all")
        self.assertIn("não é o pacote", self.ask(games)[0])
        self.path.write_bytes(package(4, 9))
        self.assertIn("Godot 4.9", self.ask(games)[0])
        self.assertEqual(self.commands, [])
        self.path.unlink()
        self.path.symlink_to("/etc/passwd")
        self.assertIn("das suas pastas", self.ask(games)[0])
        with self.assertRaises(ValueError):
            games.request("/Downloads/Jogo.exe", True)

    def test_nothing_is_fetched_before_the_owner_agrees(self):
        games = self.games(ready=False)
        text, action = self.ask(games)
        self.assertEqual(((("300 MB" in text), action), self.asked), ((True, "Baixar"), []))
        self.assertIn("Baixando", self.ask(games, agreed=True)[0])
        self.assertTrue(self.windows.fetching)
        self.turn()
        self.assertEqual((self.told[-1]["action"], self.windows.fetching), ("Abrir", False))
        self.assertIn("Abrindo", self.ask(games)[0])

    def test_one_download_at_a_time_and_only_with_a_desktop_that_knows_games(self):
        self.windows.fetching = True
        self.assertIn("sendo preparado", self.ask(self.games(ready=False), agreed=True)[0])
        self.windows.fetching = False
        self.environ["ORDAX_AREA_APP_ID"] = "forge,ordax-windows"
        self.assertIn("reiniciar", self.ask(self.games())[0])

    def test_a_game_opens_in_its_place_and_keeps_what_it_saves_by_name(self):
        games = self.games()
        self.ask(games)
        command = self.commands[0]
        home = f"{owner_games.HOST_STATE}/home-{hashlib.sha256(b'jogo').hexdigest()[:16]}"
        self.assertEqual(command[3:6], [f"/state/ordax/windows-apps/engine-{'a' * 16}.erofs",
                                        f"{owner_games.HOST_STATE}/{self.player().folder.name}", home])
        self.assertEqual(command[8:], ["/state/ordax/home/Downloads/Jogo.pck"])
        self.assertEqual((self.panels.current, self.told[-1]["open"]), ("games", "Jogo"))
        self.assertIn("está aberto", self.ask(games)[0])
        games.leave()
        self.turn()
        self.assertEqual((self.told[-1]["text"], self.told[-1]["open"], self.panels.panels), ("O jogo foi fechado.", None, {}))

    def ends_badly(self, games, log: bytes) -> str:
        self.process = Process()
        self.ask(games)
        (self.state / "game.log").write_bytes(log)
        self.process.code = 11
        self.process.closed.set()
        self.turn()
        return self.told[-1]["text"]

    def test_after_a_failure_with_vulkan_the_same_package_opens_on_opengl(self):
        games = self.games()
        self.assertNotIn("compatível", self.ends_badly(games, b"Godot\nOpenGL API 4.6\n"))
        self.assertIn("compatível", self.ends_badly(games, b"Godot\nVulkan 1.4 - Forward+\n"))
        self.assertNotIn("opengl", self.commands[-1])
        self.ends_badly(games, b"")
        self.assertEqual(self.commands[-1][-1], "opengl")
        self.path.write_bytes(package() + b"newer")
        self.ends_badly(games, b"")
        self.assertNotIn("opengl", self.commands[-1])


class LauncherTests(unittest.TestCase):
    def test_only_controllers_reach_the_game(self):
        inputs = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, inputs)
        for name, keys in (("event0", b"402000000 3803078f800d001 feffffdfffefffff fffffffffffffffe\n"),  # a keyboard
                           ("event1", b"1f0000 0 0 0 0\n"),  # a mouse
                           ("event2", b"7cdb000000000000 0 0 0 0\n"), ("event3", b"fff00000000 0 0 0 0\n")):
            (inputs / name / "device/capabilities").mkdir(parents=True)
            (inputs / name / "device/capabilities/key").write_bytes(keys)
        (inputs / "mouse0").mkdir()
        self.assertEqual(godot_launch.gamepads(str(inputs)), ["event2", "event3"])
        self.assertEqual(godot_launch.gamepads("/nowhere"), [])

    def test_the_window_has_the_name_the_desktop_knows_whatever_the_owner_chose(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        (folder / "jogo.cfg").write_bytes(b'[application]\nconfig/name="outro"')
        at = os.open(folder, os.O_RDONLY)
        self.addCleanup(os.close, at)
        text = godot_launch.choices(at, "jogo.cfg").decode()
        self.assertLess(text.index("outro"), text.index('config/name="ordax-games"'))
        self.assertEqual(godot_launch.choices(at, "none.cfg"), godot_launch.OURS)
        (folder / "link.cfg").symlink_to("/etc/passwd")
        self.assertEqual(godot_launch.choices(at, "link.cfg"), godot_launch.OURS)
        surface = (ROOT / "system/surface/bin/ordax-surface").read_text(encoding="utf-8")
        self.assertIn("forge,ordax-chrome,ordax-windows,ordax-games", surface)


if __name__ == "__main__":
    unittest.main()

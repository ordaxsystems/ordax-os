#!/usr/bin/env python3
"""Games made with Godot on the Owner Development USB: their package (.pck) opens
from Files.

A package is the same for every system; what differs is the program that plays it.
Godot publishes that program for Linux, without the editor, and it asks for glibc:
it runs in the image the Windows programs already use, which also has the newer
graphics drivers (godot_launch.py). godot-player.json pins it, as Godot made it,
and the one library that image lacks. Nothing is fetched before the owner agrees.

No game is part of OrdaX, and none leaves the owner's disk.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import threading
import urllib.request
import zlib

from godot_launch import APP_ID, CURSOR, PLAYER
from owner_chrome import find_data
from owner_forge import RUNTIME_ROOT, ForgePanel, engine_name
from owner_windows import HOST_FILES, HOST_STATE as HOST_ENGINE
from windows_programs import Refused, _open_file

PIN = Path(__file__).with_name("godot-player.json")
LAUNCHER = Path(__file__).with_name("godot_launch.py")
STATE = Path("/ordax/state/ordax/games")
HOST_STATE = "/state/ordax/games"  # the same place as PID 1 sees it
SCHEMA = "ordax.godot-player/1"
ENDING = ".pck"
LIBRARY = "usr/lib/x86_64-linux-gnu/libwayland-cursor.so.0."
MAX_LIBRARY = 1 << 20
SAID = 1 << 16  # how much of the log tells which graphics a game opened with
_SHA = re.compile(r"[0-9a-f]{64}")


def read_pin(path: Path = PIN) -> dict:
    pin = json.loads(path.read_text(encoding="utf-8"))
    player, cursor = pin["player"], pin["cursor"]
    if (pin["$schema"] != SCHEMA or not re.fullmatch(r"[0-9]+\.[0-9]+", pin["godot"])
            or not player["url"].startswith("https://github.com/godotengine/godot/releases/download/")
            or not cursor["url"].startswith("https://snapshot.debian.org/archive/debian/")
            or any(not _SHA.fullmatch(part["sha256"]) for part in (player, cursor))
            or any(type(size) is not int or size <= 0 for size in
                   (player["offset"], player["bytes"], player["openBytes"], cursor["bytes"]))):
        raise ValueError("the Godot player pin is invalid")
    return pin


def check_pack(path: Path) -> str:
    """The Godot it was made with, as "4.8"; the content decides, never the name."""
    with open(path, "rb", opener=_open_file) as handle:
        start = handle.read(16)
    if len(start) < 16 or start[:4] != b"GDPC":
        raise Refused("Este arquivo não é o pacote de um jogo feito no Godot, apesar do nome.")
    return "{}.{}".format(*struct.unpack_from("<2I", start, 8))


def take_library(package: Path, xz: str = "/usr/bin/xz") -> bytes:
    with open(package, "rb") as source:
        find_data(source)
        os.lseek(source.fileno(), source.tell(), os.SEEK_SET)
        data = subprocess.run([xz, "-dc", "--single-stream"], stdin=source, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, check=False).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for item in archive:
            if item.name.removeprefix("./").startswith(LIBRARY) and item.isfile() and item.size <= MAX_LIBRARY:
                return archive.extractfile(item).read()
    raise ValueError("the library is not in its package")


class Player:
    """Godot's own program and the library, in one folder named after both."""

    def __init__(self, pin: dict, state: Path = STATE, fetch=urllib.request.urlopen) -> None:
        self.pin, self.state, self.fetch = pin, state, fetch

    @property
    def folder(self) -> Path:
        both = self.pin["player"]["sha256"] + self.pin["cursor"]["sha256"]
        return self.state / f"player-{hashlib.sha256(both.encode('ascii')).hexdigest()[:16]}"

    def is_here(self) -> bool:
        """The folder only gets its name when it is whole."""
        return self.folder.is_dir()

    def bring(self) -> None:
        part = self.state / "player.part"
        shutil.rmtree(part, ignore_errors=True)
        part.mkdir(mode=0o755, parents=True)
        try:
            self._player(part / PLAYER)
            self._cursor(part)
            os.replace(part, self.folder)
        finally:
            shutil.rmtree(part, ignore_errors=True)
        for old in self.state.glob("player-*"):
            if old != self.folder:
                shutil.rmtree(old, ignore_errors=True)

    def _player(self, target: Path) -> None:
        """One file of Godot's archive of 1.3 GB: only its own bytes are asked for."""
        pin = self.pin["player"]
        last = pin["offset"] + pin["bytes"] - 1
        request = urllib.request.Request(pin["url"], headers={"Range": f"bytes={pin['offset']}-{last}"})
        reader, digest, left, size = zlib.decompressobj(wbits=-15), hashlib.sha256(), pin["bytes"], 0
        with self.fetch(request, timeout=60) as answer, open(target, "xb") as out:
            if answer.status != 206:
                raise OSError("the server sends the archive only whole")
            while left and (chunk := answer.read(min(left, 1 << 20))):
                left -= len(chunk)
                while chunk:
                    data = reader.decompress(chunk, 1 << 20)
                    chunk = reader.unconsumed_tail
                    size += len(data)
                    if size > pin["openBytes"]:
                        raise ValueError("the Godot player is not the pinned one")
                    digest.update(data)
                    out.write(data)
        if digest.hexdigest() != pin["sha256"]:
            raise ValueError("the Godot player did not arrive whole")
        target.chmod(0o755)

    def _cursor(self, part: Path) -> None:
        pin = self.pin["cursor"]
        with self.fetch(urllib.request.Request(pin["url"]), timeout=60) as answer:
            data = answer.read(pin["bytes"] + 1)
        if hashlib.sha256(data).hexdigest() != pin["sha256"]:
            raise ValueError("the library did not arrive whole")
        package = part / "package.deb"
        package.write_bytes(data)
        (part / CURSOR).write_bytes(take_library(package))
        (part / CURSOR).chmod(0o644)
        package.unlink()


class OwnerGames:
    NAME = "games"

    def __init__(self, panels: object, windows: object, *, tell, later, player: Player | None = None,
                 state: Path = STATE, spawn=subprocess.Popen, environ=os.environ) -> None:
        self.panels = panels
        self.windows = windows  # the same image, the same folders of the owner's
        self.tell = tell
        self.later = later  # runs a function on the desktop's own thread
        self.player = player or Player(read_pin(), state)
        self.state = state
        self.spawn = spawn
        self.environ = environ
        self.area_file = environ.get("ORDAX_AREA_FILE", "")
        self.takes_turns = APP_ID in environ.get("ORDAX_AREA_APP_ID", "").split(",")
        self.process = None
        self.title = ""
        self.leaving = False  # the owner closed it: how it ends is no failure

    def announce(self, path: str | None = None, text: str = "", action: str | None = None) -> None:
        self.tell({"open": self.title if self.is_open() else None, "path": path, "text": text, "action": action})

    def is_open(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def find(self, path: object) -> Path:
        """A real file among the owner's; never through a link."""
        if not isinstance(path, str) or not path.startswith("/") or "\0" in path or not path.lower().endswith(ENDING):
            raise ValueError("the path of the game is invalid")
        files = self.windows.files
        place = files / path[1:]
        if place.resolve() != place or not place.is_relative_to(files) or not place.is_file():
            raise Refused("Jogos só abrem das suas pastas. Copie este arquivo para Downloads e abra de lá.")
        return place

    def request(self, path: object, agreed: bool) -> None:
        """"Abrir" in Files is the owner's word: only a download is asked about."""
        try:
            place = self.find(path)
            made_with = check_pack(place)
            if made_with != self.player.pin["godot"]:
                raise Refused(f"Este jogo foi feito no Godot {made_with}. Por enquanto o OrdaX abre os do Godot {self.player.pin['godot']}.")
            missing = self.missing()
            if missing and not agreed:
                text, action = ("Para abrir jogos feitos no Godot, o OrdaX precisa baixar o suporte uma única vez "
                                f"({missing / 1024 ** 2:.0f} MB).", "Baixar")
            elif missing:
                text, action = self.fetch(path), None
            else:
                text, action = self.launch(place, path), None
        except Refused as reason:
            text, action = str(reason), None
        except OSError as error:
            print(f"ordax-games: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            text, action = "Não consegui abrir este jogo.", None
        self.announce(path, text, action)

    def missing(self) -> int:
        """Bytes to download, 0 when all is here; refuses with the reason when no game can open."""
        engine = self.windows.engine
        if engine is None:
            raise Refused("O suporte a jogos ainda não foi publicado para o OrdaX.")
        if not self.area_file or not self.takes_turns:
            raise Refused("Os jogos ficam disponíveis depois que o OrdaX reiniciar.")
        if self.is_open():
            raise Refused(f"“{self.title}” está aberto. Feche-o antes de abrir outro jogo.")
        if self.windows.fetching and not engine.has_engine():
            raise Refused("O suporte ainda está sendo preparado. Tente de novo em alguns minutos.")
        size = (0 if engine.has_engine() else engine.pin["bytes"]) + (0 if self.player.is_here() else self.player.pin["player"]["bytes"])
        if size and engine.missing_room():
            raise Refused("Não há espaço neste disco para o suporte a jogos.")
        return size

    def fetch(self, path: str) -> str:
        if self.windows.fetching:
            raise Refused("O suporte ainda está sendo preparado. Tente de novo em alguns minutos.")
        self.windows.fetching = True  # one download of the image at a time, whoever asked
        threading.Thread(target=self._fetch, args=(path,), name="ordax-games-player", daemon=True).start()
        return "Baixando o suporte a jogos. Você pode continuar usando o OrdaX."

    def _fetch(self, path: str) -> None:
        engine = self.windows.engine
        try:
            if not engine.has_engine():
                engine.state.mkdir(mode=0o700, parents=True, exist_ok=True)
                engine.fetch_engine()
            if not self.player.is_here():
                self.player.bring()
            text, action = "O suporte a jogos está pronto.", "Abrir"
        except (OSError, ValueError, zlib.error, tarfile.TarError) as error:
            print(f"ordax-games: not ready ({type(error).__name__}: {error})", file=sys.stderr, flush=True)
            text, action = "O suporte a jogos não pôde ser baixado. Confira a internet.", "Tentar de novo"

        def finish() -> None:
            self.windows.fetching = False
            self.announce(path, text, action)
        self.later(finish)

    def launch(self, place: Path, path: str) -> str:
        """What a game saves is kept under its name: a newer package finds it again."""
        key = hashlib.sha256(place.stem.lower().encode("utf-8", "surrogateescape")).hexdigest()[:16]
        about = place.stat()
        version, note = f"{about.st_size} {about.st_mtime_ns}", self.state / f"{key}.opengl"
        opengl = note.is_file() and note.read_text(encoding="ascii") == version  # Vulkan failed with this very package
        runtime = self.environ.get("XDG_RUNTIME_DIR", "/run/ordax-surface")
        command = [sys.executable, "-I", str(LAUNCHER), f"{HOST_ENGINE}/{engine_name(self.windows.engine.pin)}",
                   f"{HOST_STATE}/{self.player.folder.name}", f"{HOST_STATE}/home-{key}", runtime,
                   f"{RUNTIME_ROOT}/usr/share/fonts", f"{HOST_FILES}/{place.relative_to(self.windows.files)}",
                   *(["opengl"] if opengl else [])]
        with open(self.state / "game.log", "wb") as log:
            process = self.spawn(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        self.process, self.title, self.leaving = process, place.stem, False
        self.panels.add(self.NAME, ForgePanel(self.area_file, APP_ID))
        self.panels.show(self.NAME)

        def watch() -> None:
            code = process.wait()
            self.later(lambda: self.closed(process, path, code, note, version))
        threading.Thread(target=watch, name="ordax-games", daemon=True).start()
        return "Abrindo… Jogos grandes demoram um pouco na primeira vez."

    def used_vulkan(self) -> bool:
        with contextlib.suppress(OSError), open(self.state / "game.log", "rb") as log:
            return b"\nVulkan " in log.read(SAID)
        return False

    def closed(self, process: object, path: str, code: int, note: Path, version: str) -> None:
        if self.process is not process:
            return
        self.process = None
        panel = self.panels.panels.get(self.NAME)
        if panel is not None:
            panel.set_visible(False)
        self.panels.forget(self.NAME)
        text = "O jogo foi fechado."
        if code and not self.leaving:
            text = "O jogo fechou com um erro."
            if self.used_vulkan():
                with contextlib.suppress(OSError):
                    note.write_text(version, encoding="ascii")
                text += " Na próxima vez ele abre no modo gráfico mais compatível."
        self.announce(path, text)

    def show(self) -> None:
        if self.is_open():
            self.panels.show(self.NAME)

    def leave(self) -> None:
        if self.is_open():
            self.leaving = True
            self.process.terminate()

    stop = leave

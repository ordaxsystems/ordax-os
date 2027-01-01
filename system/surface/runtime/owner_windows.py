#!/usr/bin/env python3
"""Windows programs (.exe, .msi) on the Owner Development USB: opened from Files,
and from the launcher once installed.

The engine (Wine and the libraries it needs) is optional: a public image that
is fetched only when the owner asks, kept on the owner's disk and never part of
the base. windows-engine.json pins it by its checksum. Without a pin nothing is
downloaded or started: publishing the engine is a decision of its own
(docs/WINDOWS-COMPAT-RUNTIME.md).

The program's windows take turns with Forge's and Chrome's in the free area of
the desktop (bootstrap/desktop-compositor).
"""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading

from owner_forge import RUNTIME_ROOT, URL_START, ForgePanel, Parts, engine_name
from windows_programs import Program, Refused, check_installer, check_program, installed, opens

PIN = Path(__file__).with_name("windows-engine.json")
LAUNCHER = Path(__file__).with_name("windows_launch.py")
STATE = Path("/ordax/state/ordax/windows-apps")
# The same places as PID 1 sees them, for the launcher.
HOST_STATE = "/state/ordax/windows-apps"
HOST_FILES = "/state/ordax/home"
SHARED = "Documentos/Programas do Windows"
SCHEMA = "ordax.windows-engine/1"
# Every window of every program: the engine is built to say this name.
APP_ID = "ordax-windows"
# Beyond the download: the Windows disk C: of a first start, and room to work.
ROOM_BYTES = 2 << 30
# Web addresses a program opens: one a second at most, and not for ever, or it
# could keep the browser in front of everything.
LINKS = "links"
LINK_BYTES = 2048
LINK_PAUSE = 1
MOST_LINKS = 20
SETTLED = 60  # seconds after the desktop opened, when its own reads are over
_SHA = re.compile(r"[0-9a-f]{64}")


def read_pin(path: Path = PIN) -> dict | None:
    """None while no engine is published."""
    pin = json.loads(path.read_text(encoding="utf-8"))
    if set(pin) != {"$schema", "url", "sha256", "bytes"} or pin["$schema"] != SCHEMA:
        raise ValueError("the Windows engine pin is invalid")
    if pin["url"] is pin["sha256"] is pin["bytes"] is None:
        return None
    if not str(pin["url"]).startswith(URL_START) or not _SHA.fullmatch(str(pin["sha256"])) \
            or type(pin["bytes"]) is not int or pin["bytes"] <= 0:
        raise ValueError("the Windows engine pin is invalid")
    return pin


def gigabytes(size: int) -> str:
    return f"{size / 1024 ** 3:.1f} GB".replace(".", ",")


class Engine(Parts):
    """Fetched and checked like the Forge engine; there is no compositor in it."""

    def take_cage(self, _image: Path) -> None:
        return None

    def missing_room(self) -> int:
        """Bytes to free before the download; 0 when it fits."""
        folder = self.state if self.state.exists() else next(p for p in self.state.parents if p.exists())
        return max(0, self.pin["bytes"] + ROOM_BYTES - shutil.disk_usage(folder).free)


class OwnerWindows:
    NAME = "windows"

    def __init__(self, panels: object, files: str, *, tell, later, on_link=lambda _address: None, engine: Engine | None = None,
                 spawn=subprocess.Popen, environ=os.environ) -> None:
        pin = read_pin() if engine is None else None
        self.panels = panels
        self.files = Path(files).resolve()
        self.tell = tell
        self.later = later  # runs a function on the desktop's own thread
        self.on_link = on_link  # opens a web address, when it is a public one
        self.engine = engine or (Engine(pin, STATE) if pin else None)
        self.spawn = spawn
        self.environ = environ
        self.area_file = environ.get("ORDAX_AREA_FILE", "")
        self.takes_turns = APP_ID in environ.get("ORDAX_AREA_APP_ID", "").split(",")
        self.process = None
        self.title = ""
        self.leaving = False  # the owner closed it: how it ends is no failure
        self.fetching = False
        self.preparing = None  # C: being made ready for the engine
        self.stopped = threading.Event()
        self.programs: list[Program] = []
        self.opens: dict[str, Program] = {}  # by the ending of the file

    def start(self) -> None:
        if self.engine is not None:
            threading.Thread(target=self._look, name="ordax-windows-programs", daemon=True).start()
            if self.engine.has_engine():
                threading.Thread(target=self._settled, name="ordax-windows-disk", daemon=True).start()

    def _settled(self) -> None:
        """The disk of an engine that came before this, or that was cut short."""
        def begin() -> None:
            if not self.is_open() and not self.fetching:
                self.fetching = True
                threading.Thread(target=self._prepare_only, name="ordax-windows-disk", daemon=True).start()
        if not self.stopped.wait(SETTLED):
            self.later(begin)

    def _prepare_only(self) -> None:
        self._prepare()
        self.later(lambda: setattr(self, "fetching", False))

    def _prepare(self) -> None:
        """Before the owner opens a program, so that nobody waits looking at Wine.
        When it fails, the launcher tries again with the next program."""
        if self.stopped.is_set():
            return
        self.preparing = self._run("prepare.log", "")
        code = self.preparing.wait()
        self.preparing = None
        if code:
            print(f"ordax-windows: the Windows disk was not prepared ({code})", file=sys.stderr, flush=True)

    def _look(self) -> None:
        """What is installed; read from the disk away from the desktop's own thread."""
        home = self.engine.state / "home"
        programs = installed(home, self.files / SHARED)
        openers = opens(home, programs)

        def finish() -> None:
            self.programs, self.opens = programs, openers
            self.announce()
        self.later(finish)

    def announce(self, path: str | None = None, text: str = "", action: str | None = None) -> None:
        """What is open, for the taskbar; what is installed, for the launcher; and
        the answer about one file, for Files, or about an installed program (no path)."""
        self.tell({"open": self.title if self.is_open() else None, "path": path, "text": text, "action": action,
                   "programs": [{"id": program.id, "name": program.name, "removes": program.removes}
                                for program in self.programs], "opens": sorted(self.opens)})

    def is_open(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def find(self, path: object) -> Path:
        """A real file among the owner's; never through a link."""
        if not isinstance(path, str) or not path.startswith("/") or "\0" in path \
                or not path.lower().endswith((".exe", ".msi", *self.opens)):
            raise ValueError("the path of the Windows program is invalid")
        place = self.files / path[1:]
        if place.resolve() != place or not place.is_relative_to(self.files) or not place.is_file():
            raise Refused("Os programas do Windows só alcançam as suas pastas. Copie este arquivo para Downloads e abra de lá.")
        return place

    def request(self, path: object, agreed: bool) -> None:
        """A file of the owner's, from Files. "Abrir" there is the owner's word: only
        a download is asked about."""
        def answer() -> tuple[str, str | None]:
            place = self.find(path)
            if place.suffix.lower() not in self.opens:
                (check_installer if place.suffix.lower() == ".msi" else check_program)(place)
            question = self.offer()
            return question if question and not agreed else (self.accept(place, path), None)
        self.answer(path, answer)

    def open_installed(self, chosen: object) -> None:
        """From the launcher: the owner agreed when it was installed."""
        def answer() -> tuple[str, None]:
            program = next((program for program in self.programs if program.id == chosen), None)
            if program is None:
                raise Refused("Este programa do Windows não está mais instalado.")
            self.offer()
            if not self.engine.has_engine():
                return self.fetch(None), None  # OrdaX moved on to a newer engine
            self._launch(program.name, None, program.target, *program.arguments)
            return "", None
        self.answer(None, answer)

    def answer(self, path: str | None, run) -> None:
        try:
            text, action = run()
        except Refused as reason:
            text, action = str(reason), None
        except OSError as error:
            print(f"ordax-windows: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            text, action = "Não consegui abrir este programa.", None
        self.announce(path, text, action)

    def offer(self) -> tuple[str, str] | None:
        """What the owner has to agree to first, on this computer and now; refuses
        with the reason when no program can open."""
        if self.engine is None:
            raise Refused("O suporte a programas do Windows ainda não foi publicado para o OrdaX.")
        if not self.area_file or not self.takes_turns:
            raise Refused("Os programas do Windows ficam disponíveis depois que o OrdaX reiniciar.")
        if self.fetching:
            raise Refused("O suporte a programas do Windows ainda está sendo preparado. Tente de novo em alguns minutos.")
        if self.is_open():
            raise Refused(f"“{self.title}” está aberto. Feche-o antes de abrir outro programa do Windows.")
        if self.engine.has_engine():
            return None
        missing = self.engine.missing_room()
        if missing:
            raise Refused("Não há espaço neste disco para o suporte a programas do Windows. "
                          f"Libere mais {gigabytes(missing)} ou use o OrdaX instalado em um disco maior.")
        return ("Para abrir programas do Windows, o OrdaX precisa baixar o suporte uma única vez "
                f"({self.engine.pin['bytes'] / 1024 ** 2:.0f} MB). Nem todo programa funciona.", "Baixar")

    def accept(self, place: Path, path: str) -> str:
        """After the owner agreed: fetches what is missing or starts the program."""
        if not self.engine.has_engine():
            return self.fetch(path)
        seen = f"{HOST_FILES}/{place.relative_to(self.files)}"
        program = self.opens.get(place.suffix.lower())
        if program is not None:
            self._launch(program.name, path, program.target, f"--document={seen}", *program.arguments)
            return f"Abrindo no {program.name}… Ele só lê este arquivo; o que você salvar fica em “{SHARED}”."
        self._launch(place.stem, path, seen)
        return ("Abrindo… O OrdaX não verifica programas do Windows: se você não confia em quem fez este, feche-o. "
                f"Ele pode usar a internet e só grava em “{SHARED}”.")

    def fetch(self, path: str | None) -> str:
        self.fetching = True
        threading.Thread(target=self._fetch, args=(path,), name="ordax-windows-engine", daemon=True).start()
        return "Baixando o suporte a programas do Windows. Você pode continuar usando o OrdaX."

    def _fetch(self, path: str | None) -> None:
        try:
            self.engine.state.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.engine.fetch_engine()
            self._prepare()
            text, action = "O suporte a programas do Windows está pronto.", "Abrir"
        except (OSError, ValueError) as error:
            print(f"ordax-windows: not ready ({type(error).__name__}: {error})", file=sys.stderr, flush=True)
            text, action = "O suporte a programas do Windows não pôde ser baixado. Confira a internet.", "Tentar de novo"

        def finish() -> None:
            self.fetching = False
            self.announce(path, text, action)
        self.later(finish)

    def _run(self, log_name: str, *program: str, **extra: str) -> object:
        runtime = self.environ.get("XDG_RUNTIME_DIR", "/run/ordax-surface")
        command = [sys.executable, "-I", str(LAUNCHER), f"{HOST_STATE}/{engine_name(self.engine.pin)}",
                   f"{HOST_STATE}/home", f"{HOST_FILES}/{SHARED}", runtime, f"{RUNTIME_ROOT}/usr/share/fonts", *program]
        with open(self.engine.state / log_name, "wb") as log:
            return self.spawn(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                              env={**self.environ, **extra})

    def _launch(self, title: str, path: str | None, *program: str) -> None:
        name = self.engine.state / LINKS
        name.unlink(missing_ok=True)
        os.mkfifo(name, 0o600)
        reading = os.open(name, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        writing = os.open(name, os.O_WRONLY | os.O_CLOEXEC)
        os.set_blocking(reading, True)
        threading.Thread(target=self._links, args=(reading,), name="ordax-windows-links", daemon=True).start()
        try:
            process = self._run("windows.log", *program, ORDAX_WINDOWS_LINKS=f"{HOST_STATE}/{LINKS}")
        except OSError:
            os.close(writing)
            raise
        self.process, self.title, self.leaving = process, title, False
        self.panels.add(self.NAME, ForgePanel(self.area_file, APP_ID))
        self.panels.show(self.NAME)
        threading.Thread(target=self._watch, args=(process, path, writing), name="ordax-windows", daemon=True).start()

    def _links(self, reading: int) -> None:
        """Written by anything in the room: read slowly, so that a flood waits there."""
        opened, whole = 0, True
        with open(reading, "rb") as file:
            while line := file.readline(LINK_BYTES):
                began, whole = whole, line.endswith(b"\n")
                if began and whole and opened < MOST_LINKS:  # never a piece of a longer one
                    with contextlib.suppress(UnicodeDecodeError):
                        address = line[:-1].decode("utf-8")
                        opened += 1
                        self.later(lambda address=address: self.on_link(address))
                if self.stopped.wait(LINK_PAUSE):
                    return

    def _watch(self, process: object, path: str | None, writing: int) -> None:
        code = process.wait()
        os.close(writing)  # nobody writes any more: the reader ends
        self.later(lambda: self.closed(process, path, code))
        self._look()  # it may have installed or removed something

    def closed(self, process: object, path: str | None, code: int) -> None:
        if self.process is not process:
            return
        self.process = None
        panel = self.panels.panels.get(self.NAME)
        if panel is not None:
            panel.set_visible(False)
        self.panels.forget(self.NAME)
        done = "O programa do Windows foi fechado." if path else ""
        self.announce(path, done if code == 0 or self.leaving else "O programa do Windows fechou com um erro. Nem todo programa funciona no OrdaX.")

    def show(self) -> None:
        if self.is_open():
            self.panels.show(self.NAME)

    def leave(self) -> None:
        if self.is_open():
            self.leaving = True
            self.process.terminate()  # the launcher ends every Windows program with it

    def stop(self) -> None:
        self.stopped.set()
        preparing = self.preparing
        if preparing is not None:
            preparing.terminate()
        self.leave()

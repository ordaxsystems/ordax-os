#!/usr/bin/env python3
"""Windows programs (.exe) on the Owner Development USB, opened from Files.

The engine (Wine and the libraries it needs) is optional: a public image that
is fetched only when the owner asks, kept on the owner's disk and never part of
the base. windows-engine.json pins it by its checksum. Without a pin nothing is
downloaded or started: publishing the engine is a decision of its own
(docs/WINDOWS-COMPAT-RUNTIME.md).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import threading

from owner_forge import RUNTIME_ROOT, URL_START, Parts, engine_name

PIN = Path(__file__).with_name("windows-engine.json")
LAUNCHER = Path(__file__).with_name("windows_launch.py")
STATE = Path("/ordax/state/ordax/windows-apps")
# The same places as PID 1 sees them, for the launcher.
HOST_STATE = "/state/ordax/windows-apps"
HOST_FILES = "/state/ordax/home"
SHARED = "Documentos/Programas do Windows"
SCHEMA = "ordax.windows-engine/1"
# Beyond the download: the Windows disk C: of a first start, and room to work.
ROOM_BYTES = 2 << 30
_SHA = re.compile(r"[0-9a-f]{64}")
_MACHINES = {0x014C: "32", 0x8664: "64"}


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


def check_program(path: Path) -> str:
    """ "32" or "64"; the content decides, never the name."""
    with open(path, "rb") as handle:
        start = handle.read(64)
        if len(start) < 64 or start[:2] != b"MZ":
            raise ValueError("este arquivo não é um programa do Windows, apesar do nome.")
        handle.seek(struct.unpack_from("<I", start, 60)[0])
        header = handle.read(24)
    if len(header) < 24 or header[:4] != b"PE\0\0":
        raise ValueError("este programa é antigo demais (MS-DOS ou Windows 3) ou está incompleto.")
    machine, flags = struct.unpack_from("<H", header, 4)[0], struct.unpack_from("<H", header, 22)[0]
    if machine not in _MACHINES:
        raise ValueError("este programa foi feito para outro tipo de processador.")
    if flags & 0x2000 or not flags & 0x0002:
        raise ValueError("este arquivo é uma parte de um programa, não o programa.")
    return _MACHINES[machine]


class Engine(Parts):
    """Fetched and checked like the Forge engine; there is no compositor in it."""

    def take_cage(self, _image: Path) -> None:
        return None

    def missing_room(self) -> int:
        """Bytes to free before the download; 0 when it fits."""
        folder = self.state if self.state.exists() else next(p for p in self.state.parents if p.exists())
        return max(0, self.pin["bytes"] + ROOM_BYTES - shutil.disk_usage(folder).free)


class OwnerWindows:
    def __init__(self, *, later, engine: Engine | None = None, spawn=subprocess.Popen, environ=os.environ) -> None:
        pin = read_pin() if engine is None else None
        self.engine = engine or (Engine(pin, STATE) if pin else None)
        self.later = later  # runs a function on the desktop's own thread
        self.spawn = spawn
        self.environ = environ
        self.process = None
        self.fetching = False

    def question(self, path: Path) -> str:
        """What the owner agrees to; raises with the reason when it cannot open."""
        check_program(path)
        if self.engine is None:
            raise ValueError("o suporte a programas do Windows ainda não foi publicado para o OrdaX.")
        if self.fetching:
            raise ValueError("o suporte a programas do Windows ainda está baixando. Tente de novo em alguns minutos.")
        if self.process is not None and self.process.poll() is None:
            raise ValueError("já há um programa do Windows aberto. Feche-o antes de abrir outro.")
        if self.engine.has_engine():
            return ("O OrdaX não verifica programas do Windows. Abra só se você confia em quem fez este. "
                    f"Ele pode usar a internet e só grava em “{SHARED}”.")
        missing = self.engine.missing_room()
        if missing:
            raise ValueError("não há espaço neste disco para o suporte a programas do Windows. "
                             f"Libere mais {gigabytes(missing)} ou use o OrdaX instalado em um disco maior.")
        return ("Para abrir programas do Windows, o OrdaX precisa baixar o suporte uma única vez "
                f"({self.engine.pin['bytes'] / 1024 ** 2:.0f} MB). Nem todo programa funciona.")

    def accept(self, relative: str, tell) -> str:
        """After the owner agreed: fetches what is missing or starts the program."""
        if not self.engine.has_engine():
            self.fetching = True
            threading.Thread(target=self._fetch, args=(tell,), name="ordax-windows-engine", daemon=True).start()
            return "Baixando o suporte a programas do Windows. Você pode continuar usando o OrdaX."
        self._launch(relative, tell)
        return "Abrindo… a primeira vez pode levar um minuto."

    def _fetch(self, tell) -> None:
        try:
            self.engine.state.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.engine.fetch_engine()
            text = "O suporte a programas do Windows está pronto. Abra o programa de novo."
        except (OSError, ValueError) as error:
            print(f"ordax-windows: not ready ({type(error).__name__}: {error})", file=sys.stderr, flush=True)
            text = "O suporte a programas do Windows não pôde ser baixado. Confira a internet e abra o programa de novo."

        def finish() -> None:
            self.fetching = False
            tell(text)
        self.later(finish)

    def _launch(self, relative: str, tell) -> None:
        runtime = self.environ.get("XDG_RUNTIME_DIR", "/run/ordax-surface")
        command = [sys.executable, "-I", str(LAUNCHER), f"{HOST_STATE}/{engine_name(self.engine.pin)}",
                   f"{HOST_STATE}/home", f"{HOST_FILES}/{SHARED}", runtime, f"{RUNTIME_ROOT}/usr/share/fonts",
                   f"{HOST_FILES}/{relative}"]
        with open(self.engine.state / "windows.log", "wb") as log:
            self.process = self.spawn(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        threading.Thread(target=self._watch, args=(self.process, tell), name="ordax-windows", daemon=True).start()

    def _watch(self, process: object, tell) -> None:
        code = process.wait()
        self.later(lambda: tell("O programa do Windows foi fechado." if code == 0 else
                                "O programa do Windows parou com um erro. Ele pode não funcionar no OrdaX."))

    def stop(self) -> None:
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()

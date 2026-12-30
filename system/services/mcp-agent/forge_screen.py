"""The owner sees this screen on their phone and points at it from there.

Off until the owner allows it on this computer (Acesso remoto). The link only
hands over calls the server marks as the owner's own, never an AI's; the stop
button ends it like everything else. Pictures go out when asked for and are not
kept, and what is typed goes to the keyboard and nowhere else.

The picture comes from grim, letters from wtype, and the pointer is a small
absolute mouse made with uinput, so any program sees an ordinary mouse.
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import threading
import time

WATCHED = Path("/run/ordax-forge-screen")
SCREEN = {"XDG_RUNTIME_DIR": "/run/ordax-surface", "WAYLAND_DISPLAY": "wayland-0", "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}
WAIT_SECONDS = 8
LOOK_SECONDS = 0.35
IDLE_SECONDS = 60
MAX_TEXT = 500
KEYS = {"enter": ["-k", "Return"], "apagar": ["-k", "BackSpace"], "esc": ["-k", "Escape"], "tab": ["-k", "Tab"],
        "cima": ["-k", "Up"], "baixo": ["-k", "Down"], "esquerda": ["-k", "Left"], "direita": ["-k", "Right"],
        "voltar": ["-M", "alt", "-k", "Left", "-m", "alt"], "copiar": ["-M", "ctrl", "-k", "c", "-m", "ctrl"],
        "colar": ["-M", "ctrl", "-k", "v", "-m", "ctrl"], "tudo": ["-M", "ctrl", "-k", "a", "-m", "ctrl"]}
SPAN = 65535
EV_SYN, EV_KEY, EV_REL, EV_ABS = range(4)
LEFT, RIGHT, WHEEL = 0x110, 0x111, 8


class ScreenRefused(Exception):
    pass


def _part(value: object) -> float:
    """A place on the screen, from 0 to 1."""
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ScreenRefused("Lugar da tela inválido.")
    return float(value)


class Mouse:
    """struct uinput_user_dev, then plain input events."""

    def __init__(self, path: str = "/dev/uinput", settle: float = 0.6) -> None:
        self.file = os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            for request, values in ((0x40045564, (EV_KEY, EV_REL, EV_ABS)), (0x40045565, (LEFT, RIGHT)),
                                    (0x40045566, (WHEEL,)), (0x40045567, (0, 1))):
                for value in values:
                    fcntl.ioctl(self.file, request, value)
            limits = [0] * 64
            limits[0] = limits[1] = SPAN
            os.write(self.file, struct.pack("80sHHHHI", b"OrdaX pelo celular", 3, 0x4F58, 1, 1, 0)
                     + struct.pack("256i", *limits, *([0] * 192)))
            fcntl.ioctl(self.file, 0x5501)
        except OSError:
            os.close(self.file)
            raise
        time.sleep(settle)  # the desktop has to notice the new mouse first

    def send(self, *events: tuple[int, int, int]) -> None:
        for kind, code, value in (*events, (EV_SYN, 0, 0)):
            os.write(self.file, struct.pack("llHHi", 0, 0, kind, code, value))

    def close(self) -> None:
        try:
            fcntl.ioctl(self.file, 0x5502)
        finally:
            os.close(self.file)


def jpeg(picture: bytes, quality: int) -> tuple[bytes, int, int]:
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    loader = GdkPixbuf.PixbufLoader()
    loader.write(picture)
    loader.close()
    image = loader.get_pixbuf()
    done, data = image.save_to_bufferv("jpeg", ["quality"], [str(quality)])
    if not done:
        raise ScreenRefused("Não consegui fotografar a tela.")
    return bytes(data), image.get_width(), image.get_height()


class Screen:
    def __init__(self, allowed, *, stopped=lambda: False, run=subprocess.run, mouse=Mouse, encode=jpeg, sleep=time.sleep,
                 clock=time.monotonic, watched: Path = WATCHED) -> None:
        self.allowed, self.stopped, self.run, self.new_mouse, self.encode = allowed, stopped, run, mouse, encode
        self.sleep, self.clock, self.watched = sleep, clock, watched
        self.mouse = None
        self.used = 0.0
        self.hands = threading.Lock()

    def check(self) -> None:
        if self.stopped():
            raise ScreenRefused("O PARAR está ligado neste computador.")
        if not self.allowed():
            raise ScreenRefused("Libere primeiro neste computador: Acesso remoto, “Ver e mexer nesta tela pelo celular”.")

    def picture(self) -> bytes:
        taken = self.run(["/usr/bin/grim", "-l", "0", "-"], capture_output=True, timeout=10, env=SCREEN)
        if taken.returncode or not taken.stdout.startswith(b"\x89PNG"):
            raise ScreenRefused("A tela não está pronta agora.")
        return taken.stdout

    def look(self, have: object = None, quality: object = 50) -> dict:
        """The next picture that differs from the one the phone has, or none in a few seconds."""
        self.check()
        self.watched.touch()
        end = self.clock() + WAIT_SECONDS
        while True:
            raw = self.picture()
            mark = hashlib.sha256(raw).hexdigest()[:16]
            if mark != have:
                data, width, height = self.encode(raw, max(20, min(quality if type(quality) is int else 50, 80)))
                return {"marca": mark, "largura": width, "altura": height, "imagem": base64.b64encode(data).decode("ascii")}
            if self.clock() >= end:
                return {"marca": mark, "igual": True}
            self.sleep(LOOK_SECONDS)
            self.check()

    def pointer(self):
        if self.mouse is None:
            self.mouse = self.new_mouse()
            threading.Thread(target=self._rest, name="ordax-screen-mouse", daemon=True).start()
        self.used = self.clock()
        return self.mouse

    def _rest(self) -> None:
        """Nobody touching for a while: the extra mouse goes away."""
        while True:
            self.sleep(IDLE_SECONDS)
            with self.hands:
                if self.clock() - self.used >= IDLE_SECONDS:
                    self.mouse.close()
                    self.mouse = None
                    return

    @staticmethod
    def at(args: dict, x: str = "x", y: str = "y") -> tuple:
        return (EV_ABS, 0, round(_part(args.get(x)) * SPAN)), (EV_ABS, 1, round(_part(args.get(y)) * SPAN))

    def touch(self, args: dict) -> dict:
        self.check()
        action = args.get("acao")
        with self.hands:
            if action == "escrever":
                text = args.get("texto")
                if not isinstance(text, str) or not text or len(text) > MAX_TEXT or not text.replace("\n", "").isprintable():
                    raise ScreenRefused("Texto inválido.")
                self.type(["-"], text.encode("utf-8"))  # by the pipe: no list of programs shows it
            elif action == "tecla":
                if args.get("tecla") not in KEYS:
                    raise ScreenRefused("Tecla inválida.")
                self.type(KEYS[args["tecla"]])
            elif action in ("toque", "duplo", "direito"):
                place = self.at(args)
                button = RIGHT if action == "direito" else LEFT
                mouse = self.pointer()
                mouse.send(*place)
                for _ in range(2 if action == "duplo" else 1):
                    self.sleep(0.04)
                    mouse.send((EV_KEY, button, 1))
                    self.sleep(0.04)
                    mouse.send((EV_KEY, button, 0))
            elif action == "arrastar":
                start, end = self.at(args), self.at(args, "x2", "y2")
                mouse = self.pointer()
                mouse.send(*start)
                self.sleep(0.04)
                mouse.send((EV_KEY, LEFT, 1))
                try:
                    for step in range(1, 13):
                        self.sleep(0.02)
                        mouse.send(*((EV_ABS, one[1], round(one[2] + (two[2] - one[2]) * step / 12)) for one, two in zip(start, end)))
                finally:
                    mouse.send((EV_KEY, LEFT, 0))
            elif action == "rolar":
                amount = args.get("quanto")
                if type(amount) is not int or not 1 <= abs(amount) <= 10:
                    raise ScreenRefused("Rolagem inválida.")
                place = self.at(args)
                mouse = self.pointer()
                mouse.send(*place)
                for _ in range(abs(amount)):
                    self.sleep(0.015)
                    mouse.send((EV_REL, WHEEL, 1 if amount > 0 else -1))
            else:
                raise ScreenRefused("Ação inválida.")
        return {"feito": True}

    def type(self, arguments: list[str], text: bytes = b"") -> None:
        if self.run(["/usr/bin/wtype", *arguments], input=text, capture_output=True, timeout=15, env=SCREEN).returncode:
            raise ScreenRefused("O teclado não respondeu.")

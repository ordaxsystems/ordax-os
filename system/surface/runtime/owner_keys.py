#!/usr/bin/env python3
"""The keys that belong to the system, whatever program has the keyboard.

The compositor writes them to a pipe, one name per line
(bootstrap/desktop-compositor): Super, Alt+Tab, Alt+F4, F11, volume,
brightness and PrintScreen. The same names come from the X it shows over a
program on the whole screen, and "minimize" from the button of its window.
"""
from __future__ import annotations

import os

VARIABLE = "ORDAX_AREA_KEYS"
MACHINE = ("AudioVolumeUp", "AudioVolumeDown", "AudioVolumeMute", "MonBrightnessUp", "MonBrightnessDown", "PrintScreen")


class OwnerKeys:
    """tell(name) reaches the Surface; close(name) ends the program of a panel."""

    def __init__(self, panels: object, *, tell, ask, close, on_machine_key) -> None:
        self.panels = panels
        self.tell = tell
        self.ask = ask
        self.close = close
        self.on_machine_key = on_machine_key
        self.recent: list[str | None] = [None]  # None is the desktop itself
        self.turn: list[str | None] | None = None
        self.at = 0
        self.rest = b""

    def listen(self, path: str, watch) -> None:
        """watch(descriptor, callback) calls back when there is something to read."""
        if not path:
            return
        if not os.path.exists(path):
            os.mkfifo(path, 0o600)
        # Open for writing too: the pipe never ends between two keys.
        descriptor = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        watch(descriptor, lambda: self.read(descriptor))

    def read(self, descriptor: int) -> None:
        try:
            self.rest += os.read(descriptor, 4096)
        except BlockingIOError:
            return
        *lines, self.rest = self.rest[-4096:].split(b"\n")
        for line in lines:
            self.press(line.decode("ascii", "replace"))

    def shown(self, name: str | None) -> None:
        """What came to the front, by any way; choosing with Alt+Tab counts when it ends."""
        if self.turn is None and self.recent[0] != name:
            self.recent = [name, *(other for other in self.recent if other != name)]

    def press(self, key: str) -> None:
        if key in MACHINE:
            self.on_machine_key(key)
        elif key in ("alt-tab", "alt-tab-back"):
            self.switch(-1 if key.endswith("back") else 1)
        elif key == "alt-up":
            self.turn = None
            self.shown(self.panels.current)
        elif key == "alt-f4":
            if self.panels.current is not None:
                name = self.panels.current
                self.leave()
                self.close(name)
        elif key == "minimize":  # the program's own button
            self.leave()
        elif key == "f11":
            if self.panels.current is not None:
                self.panels.fill_screen(not self.panels.full)
        elif key == "super":
            self.leave()
            self.tell("menu")
        elif key == "super-d":
            self.leave()
        elif key == "super-e":
            self.leave()
            self.tell("files")
        elif key == "super-space":
            self.leave()
            self.ask()

    def leave(self) -> None:
        self.panels.fill_screen(False)
        self.panels.hide()

    def switch(self, step: int) -> None:
        if self.turn is None:
            known = [name for name in self.recent if name is None or name in self.panels.panels]
            self.turn = known + [name for name in (*self.panels.panels, None) if name not in known]
            self.at = 0
        self.turn = [name for name in self.turn if name is None or name in self.panels.panels]
        self.at = (self.at + step) % len(self.turn)
        self.panels.fill_screen(False)
        name = self.turn[self.at]
        if name is None:
            self.panels.hide()
        else:
            self.panels.show(name)

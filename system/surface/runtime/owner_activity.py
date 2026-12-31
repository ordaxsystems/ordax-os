#!/usr/bin/env python3
"""Tells the Supervisor whether a restart would interrupt the owner.

One word in tmpfs: seconds since the last key, click or touch, or "playing"
while there is sound, a download or a copy to a disk. It never records what was typed or where.
"""
from __future__ import annotations

import os
import time
from typing import Callable

ACTIVITY_FILE = "/run/ordax-update/owner-activity"
PUBLISH_SECONDS = 15
# Touched by a running disk copy, in another process; an old one is a leftover.
COPYING_FILE = "/run/ordax-update/owner-copying"
COPYING_SECONDS = 120
# Passive hooks: GTK still delivers every event exactly as before.
INPUT_SIGNALS = ("key-press-event", "button-press-event", "motion-notify-event",
                 "scroll-event", "touch-event")


def copy_running(path: str = COPYING_FILE) -> bool:
    try:
        return time.time() - os.stat(path).st_mtime < COPYING_SECONDS
    except OSError:
        return False


def mark_copy(path: str = COPYING_FILE) -> None:
    try:
        with open(path, "wb"):
            os.utime(path)
    except OSError:
        # Without the mark an update may cut the copy, as before.
        pass


def forget_copy(path: str = COPYING_FILE) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


class OwnerActivity:
    def __init__(self, playing: Callable[[], bool], path: str = ACTIVITY_FILE,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.playing = playing
        self.path = path
        self.clock = clock
        self.last_input: float | None = None
        self.used = False

    def start(self) -> None:
        from gi.repository import GLib, GObject, Gtk

        for signal in INPUT_SIGNALS:
            GObject.add_emission_hook(Gtk.Widget, signal, self.on_input)
        self.publish()
        GLib.timeout_add_seconds(PUBLISH_SECONDS, self.publish)

    def on_input(self, *_args: object) -> bool:
        self.used = True
        return True

    def report(self) -> str:
        now = self.clock()
        if self.used:
            self.used = False
            self.last_input = now
        if self.playing() or copy_running():
            # An ad or a stalled stream is silent for a moment: the pause
            # starts counting when the sound ends, not at the last click.
            self.last_input = now
            return "playing"
        # Untouched since it opened: a pending update may enter right away.
        return "86400" if self.last_input is None else str(int(now - self.last_input))

    def idle_seconds(self) -> float:
        if self.used:
            return 0.0
        return 86400.0 if self.last_input is None else self.clock() - self.last_input

    def publish(self) -> bool:
        temporary = f"{self.path}.tmp"
        try:
            with open(temporary, "w", encoding="ascii") as handle:
                handle.write(self.report() + "\n")
            os.replace(temporary, self.path)
        except OSError:
            # Without a report the Supervisor applies updates as it always did.
            pass
        return True

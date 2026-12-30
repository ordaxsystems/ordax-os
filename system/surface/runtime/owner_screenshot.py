#!/usr/bin/env python3
"""PrintScreen saves what is on the screen as a picture in Imagens."""
from __future__ import annotations

import os
import subprocess
import sys
import threading
from typing import Callable


def save(folder: str, run=subprocess.run) -> str:
    """Numbered, because the stick may start with a wrong clock."""
    picture = run(["/usr/bin/grim", "-"], capture_output=True, timeout=20, check=True).stdout
    if not picture.startswith(b"\x89PNG"):
        raise OSError("the screen gave no picture")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    number = 1
    while True:
        name = f"Captura {number}.png"
        try:
            descriptor = os.open(os.path.join(folder, name),
                                 os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        except FileExistsError:
            number += 1
            continue
        with open(descriptor, "wb") as handle:
            handle.write(picture)
        return name


class OwnerScreenshot:
    def __init__(self, folder: str, tell: Callable[[str | None], None], take=save) -> None:
        self.folder = folder
        self.tell = tell
        self.take = take
        self.busy = threading.Lock()

    def on_key(self, _window: object, event: object) -> bool:
        from gi.repository import Gdk
        if Gdk.keyval_name(event.keyval) not in ("Print", "Sys_Req"):
            return False
        self.start()
        return True

    def start(self) -> None:
        """A key held down takes one picture at a time."""
        if self.busy.acquire(blocking=False):
            threading.Thread(target=self._work, name="ordax-screenshot", daemon=True).start()

    def _work(self) -> None:
        name = None
        try:
            name = self.take(self.folder)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"ordax-screenshot: not saved ({type(error).__name__})", file=sys.stderr, flush=True)
        finally:
            self.busy.release()
        self.tell(name)

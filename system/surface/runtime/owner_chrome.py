#!/usr/bin/env python3
"""Google Chrome beside Forge on the Owner Development USB.

Google refuses its login inside a browser that lives in another program, as
Forge and the Internet app do. Chrome is the way it accepts. It is fetched from
Google only when the owner asks, unchanged, and runs in the room Forge's engine
already provides (forge_launch.py): the same libraries, an ordinary user, no
other file of the desktop. Its window takes turns with Forge's in the free area
(bootstrap/desktop-compositor).

A computer without room on its disk keeps Chrome in memory and fetches it again
after a restart; the logins and the bookmarks always stay on the disk.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import urllib.request

from owner_forge import HOST_DOWNLOADS, HOST_STATE as FORGE_STATE, LAUNCHER, RUNTIME_ROOT, ForgePanel, engine_name

STATE = Path("/ordax/state/ordax/chrome")
HOST_STATE = "/state/ordax/chrome"
MEMORY = Path("/run/ordax-chrome")  # the same place for the launcher
APP_ID = "ordax-chrome"
REPOSITORY = "https://dl.google.com/linux/chrome/deb/"
INDEX = REPOSITORY + "dists/stable/main/binary-amd64/Packages"
FOLDER = "opt/google/chrome/"
MAX_INDEX = 1 << 20
MAX_PACKAGE = 400 << 20
DISK_ROOM = 2 << 30
MEMORY_ROOM = 3 << 30
CHECK_SECONDS = 24 * 3600
PIN = Path(__file__).with_name("compositor.json")
COMPOSITOR = Path("/ordax/state/ordax/forge-app/compositor")
FLAGS = (f"--class={APP_ID}", "--no-first-run", "--no-default-browser-check", "--password-store=basic",
         "--disk-cache-dir=/tmp/cache", "--disk-cache-size=268435456",
         "--disable-features=OptimizationGuideModelDownloading,OptimizationGuideOnDeviceModel",
         "--enable-features=AcceleratedVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxZeroCopyGL")
_VERSION = re.compile(r"[0-9][0-9.]{3,40}(-[0-9]+)?")
_SHA = re.compile(r"[0-9a-f]{64}")
_PLACE = re.compile(r"pool/main/g/google-chrome-stable/[A-Za-z0-9._-]+\.deb")


def newest(index: str) -> dict:
    """What Google's own index says about the stable Chrome."""
    for part in index.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in part.splitlines() if ": " in line and line[0] != " ")
        if fields.get("Package") != "google-chrome-stable":
            continue
        found = {"version": fields.get("Version", ""), "sha256": fields.get("SHA256", ""),
                 "place": fields.get("Filename", ""), "bytes": int(fields.get("Size", "0"))}
        if (_VERSION.fullmatch(found["version"]) and _SHA.fullmatch(found["sha256"]) and _PLACE.fullmatch(found["place"])
                and ".." not in found["place"] and 0 < found["bytes"] <= MAX_PACKAGE):
            return found
    raise ValueError("Google's index has no usable Chrome")


def find_data(package: object) -> int:
    """Moves to the program inside a .deb and returns its size."""
    if package.read(8) != b"!<arch>\n":
        raise ValueError("the Chrome package is not a .deb")
    while len(header := package.read(60)) == 60:
        name, size = header[:16].strip().rstrip(b"/"), int(header[48:58])
        if name == b"data.tar.xz":
            return size
        package.seek(size + size % 2, os.SEEK_CUR)
    raise ValueError("the Chrome package has no program")


def unpack(package: Path, target: Path, xz: str = "/usr/bin/xz") -> None:
    """Only Chrome's own folder: nothing a package could install or run."""
    with open(package, "rb") as source:
        find_data(source)
        os.lseek(source.fileno(), source.tell(), os.SEEK_SET)  # xz reads from here; the .deb ends with this part
        with subprocess.Popen([xz, "-dc", "--single-stream"], stdin=source, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL) as reader:
            with tarfile.open(fileobj=reader.stdout, mode="r|") as archive:
                for item in archive:
                    name = item.name.removeprefix("./")
                    if not name.startswith(FOLDER) or not (item.isfile() or item.isdir()):
                        continue
                    item.name = name.removeprefix(FOLDER)
                    item.mode = 0o755 if item.isdir() or item.mode & 0o100 else 0o644
                    if item.name:
                        archive.extract(item, target, filter="data")
            reader.stdout.read()
    if not (target / "chrome").is_file():
        raise ValueError("the Chrome package has no program")
    # The desktop keeps what it writes to itself; Chrome runs as another user.
    for folder, _folders, _files in os.walk(target):
        os.chmod(folder, 0o755)


def memory_available() -> int:
    with open("/proc/meminfo", encoding="ascii") as handle:
        for line in handle:
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) * 1024
    return 0


class Chrome:
    """The program: on the disk when there is room, in memory otherwise."""

    def __init__(self, state: Path = STATE, memory: Path = MEMORY, fetch=urllib.request.urlopen, *,
                 free=lambda path: shutil.disk_usage(path).free, available=memory_available, unpack=unpack) -> None:
        self.state, self.memory, self.fetch = state, memory, fetch
        self.free, self.available, self.unpack = free, available, unpack

    @property
    def folder(self) -> Path | None:
        for place in (self.state, self.memory):
            app = place / "app"
            if app.is_symlink() and (app / "chrome").is_file():
                return app
        return None

    def version(self) -> str:
        return os.readlink(self.folder).removeprefix("app-") if self.folder else ""

    def place(self) -> Path:
        if self.free(next(p for p in (self.state, *self.state.parents) if p.exists())) >= DISK_ROOM:
            return self.state
        if self.available() >= MEMORY_ROOM:
            return self.memory
        raise OSError("no room for Chrome on this disk or in this memory")

    def update(self, told=lambda _percent: None) -> bool:
        """Fetches the stable version when this one is not it; True when it changed."""
        with self.fetch(INDEX, timeout=30) as answer:
            found = newest(answer.read(MAX_INDEX).decode("utf-8"))
        if self.version() == found["version"]:
            return False
        place = self.place()
        place.mkdir(mode=0o755, parents=True, exist_ok=True)
        package, target = place / "chrome.part", place / f"app-{found['version']}"
        try:
            self._fetch(found, package, told)
            shutil.rmtree(target, ignore_errors=True)
            target.mkdir(mode=0o755)
            self.unpack(package, target)
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
        finally:
            package.unlink(missing_ok=True)
        link = place / "app.new"
        link.unlink(missing_ok=True)
        link.symlink_to(target.name)
        os.replace(link, place / "app")
        return True

    def _fetch(self, found: dict, package: Path, told) -> None:
        digest, size = hashlib.sha256(), 0
        with self.fetch(REPOSITORY + found["place"], timeout=60) as answer, open(package, "wb") as out:
            while chunk := answer.read(1 << 20):
                size += len(chunk)
                if size > found["bytes"]:
                    break
                out.write(chunk)
                digest.update(chunk)
                told(size * 100 // found["bytes"])
        if digest.hexdigest() != found["sha256"]:
            raise ValueError("Chrome did not arrive whole")

    def drop_old(self) -> None:
        """Only while Chrome is closed."""
        for place in (self.state, self.memory):
            current = os.readlink(place / "app") if (place / "app").is_symlink() else ""
            for old in place.glob("app-*"):
                if old.name != current:
                    shutil.rmtree(old, ignore_errors=True)


def fetch_compositor(pin_file: Path = PIN, target: Path = COMPOSITOR, fetch=urllib.request.urlopen) -> bool:
    """Used from the next start of the desktop, which checks it again (ordax-surface)."""
    pin = json.loads(pin_file.read_text(encoding="utf-8"))
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == pin["sha256"]:
        return False
    if not target.parent.is_dir():
        return False
    with fetch(pin["url"], timeout=60) as answer:
        data = answer.read(pin["bytes"] + 1)
    if hashlib.sha256(data).hexdigest() != pin["sha256"]:
        raise ValueError("the compositor did not arrive whole")
    part = target.with_name("compositor.part")
    part.write_bytes(data)
    part.chmod(0o755)
    os.replace(part, target)
    return True


class OwnerChrome:
    NAME = "chrome"

    def __init__(self, panels: object, forge_parts: object, *, tell, later, chrome: Chrome | None = None,
                 spawn=subprocess.Popen, environ=os.environ, compositor=fetch_compositor) -> None:
        self.panels = panels
        self.forge_parts = forge_parts
        self.tell = tell
        self.later = later
        self.chrome = chrome or Chrome()
        self.spawn = spawn
        self.environ = environ
        self.compositor = compositor
        self.area_file = environ.get("ORDAX_AREA_FILE", "")
        self.takes_turns = APP_ID in environ.get("ORDAX_AREA_APP_ID", "").split(",")
        self.process = None
        self.fetching = False
        self.wait = threading.Event().wait

    def start(self) -> None:
        self.announce()
        threading.Thread(target=self._keep, name="ordax-chrome-parts", daemon=True).start()

    def can_run(self) -> bool:
        """With the older compositor Chrome would cover the whole desktop."""
        return bool(self.area_file) and self.takes_turns and self.forge_parts.has_engine()

    def announce(self, percent: int | None = None, failed: bool = False) -> None:
        self.tell({"available": self.can_run(), "ready": self.can_run() and self.chrome.folder is not None,
                   "percent": percent, "failed": failed})

    def _keep(self) -> None:
        while True:
            self.wait(self.keep_once())

    def keep_once(self) -> float:
        """A Chrome the owner never asked for is never fetched; the compositor is."""
        try:
            self.compositor()
            if self.is_closed():
                self.chrome.drop_old()
            if self.chrome.folder is not None and self.can_run() and not self.fetching:
                self.chrome.update()
        except (OSError, ValueError, KeyError, tarfile.TarError) as error:
            print(f"ordax-chrome: not updated ({type(error).__name__}: {error})", file=sys.stderr, flush=True)
            return 1800
        finally:
            self.later(self.announce)
        return CHECK_SECONDS

    def is_closed(self) -> bool:
        return self.process is None or self.process.poll() is not None

    def open(self, url: str | None = None) -> None:
        if not self.can_run():
            raise RuntimeError("Chrome is not available on this computer yet")
        if self.chrome.folder is None:
            if not self.fetching:
                self.fetching = True
                self.announce(0)
                threading.Thread(target=self._fetch, args=(url,), name="ordax-chrome", daemon=True).start()
            return
        self._launch(url)
        self.panels.show(self.NAME)

    def _fetch(self, url: str | None) -> None:
        last = 0

        def told(percent: int) -> None:
            nonlocal last
            if percent >= last + 5:
                last = percent
                self.later(lambda: self.announce(percent))
        failed = False
        try:
            self.chrome.update(told)
        except (OSError, ValueError, KeyError, tarfile.TarError) as error:
            print(f"ordax-chrome: not ready ({type(error).__name__}: {error})", file=sys.stderr, flush=True)
            failed = True

        def finish() -> None:
            self.fetching = False
            self.announce(failed=failed)
            if not failed:
                self.open(url)
        self.later(finish)

    def _launch(self, url: str | None) -> None:
        """A second start only hands the page to the Chrome that is already open."""
        first = self.is_closed()
        if not first and url is None:
            return
        host = {self.chrome.state: HOST_STATE, self.chrome.memory: str(MEMORY)}[self.chrome.folder.parent]
        command = [sys.executable, "-I", str(LAUNCHER), f"{FORGE_STATE}/{engine_name(self.forge_parts.pin)}",
                   f"{host}/app", f"{HOST_STATE}/home", HOST_DOWNLOADS,
                   self.environ.get("XDG_RUNTIME_DIR", "/run/ordax-surface"), f"{RUNTIME_ROOT}/usr/share/fonts", *FLAGS]
        if url is not None:
            command.append(url)
        self.chrome.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        with open(self.chrome.state / "chrome.log", "wb" if first else "ab") as log:
            process = self.spawn(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
        if first:
            self.process = process
            self.panels.add(self.NAME, ForgePanel(self.area_file, APP_ID))
        threading.Thread(target=self._watch, args=(process,), name="ordax-chrome-end", daemon=True).start()

    def _watch(self, process: object) -> None:
        process.wait()
        self.later(lambda: self.closed(process))

    def closed(self, process: object) -> None:
        if self.process is not process:
            return
        self.process = None
        panel = self.panels.panels.get(self.NAME)
        if panel is not None:
            panel.set_visible(False)
        self.panels.forget(self.NAME)

    def leave(self) -> None:
        if not self.is_closed():
            self.process.terminate()  # Chrome saves its tabs and its logins on this signal

    def stop(self) -> None:
        if self.is_closed():
            return
        self.leave()
        try:
            self.process.wait(4)
        except subprocess.TimeoutExpired:
            self.process.kill()

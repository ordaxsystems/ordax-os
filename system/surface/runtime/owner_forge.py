#!/usr/bin/env python3
"""Forge as the browser of the Owner Development USB, inside the desktop.

Forge is a program of its own (Electron, glibc) with a window of its own. The
compositor keeps that window in the area this module writes to AREA_FILE and
hides it while the file is absent (bootstrap/browser-engine). Two parts live on
the owner's disk, never in this repository: the engine, a public image pinned
by its checksum in forge-engine.json, and the program, which belongs to the
owner's Forge account and comes from it, with this computer's own key.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zlib

PIN = Path(__file__).with_name("forge-engine.json")
LAUNCHER = Path(__file__).with_name("forge_launch.py")
STATE = Path("/ordax/state/ordax/forge-app")
# The same places as PID 1 sees them, for the launcher.
HOST_STATE = "/state/ordax/forge-app"
HOST_DOWNLOADS = "/state/ordax/home/Downloads"
RUNTIME_ROOT = "/run/ordax/runtime/native-surface/rootfs"
AREA_VARIABLE = "ORDAX_AREA_FILE"
SCHEMA = "ordax.forge-engine/1"
URL_START = "https://github.com/ordaxsystems/ordax-os/releases/download/"
RETRY_SECONDS = (60, 300, 1800)
CHECK_SECONDS = 3600  # a small question when nothing changed (If-None-Match)
DEVICE_FILE = Path("/ordax/state/ordax/forge/device.json")
# A new version enters by itself while nobody is using the computer.
RENEW_BEHIND_SECONDS = 300
RENEW_FRONT_SECONDS = 1800
MAX_APP_BYTES = 8 << 20
MAX_APP_OPEN_BYTES = 64 << 20
MAX_LINE = 4096
# Keys that belong to the machine, not to the page that has the focus.
SYSTEM_KEYS = ("AudioVolumeUp", "AudioVolumeDown", "AudioVolumeMute", "MonBrightnessUp", "MonBrightnessDown",
               "BrightnessUp", "BrightnessDown", "PrintScreen")
FLAGS = ("--enable-features=AcceleratedVideoDecodeLinuxGL,AcceleratedVideoDecodeLinuxZeroCopyGL",)
_SHA = re.compile(r"[0-9a-f]{64}")


def read_pin(path: Path = PIN) -> dict:
    pin = json.loads(path.read_text(encoding="utf-8"))
    if (set(pin) != {"$schema", "url", "sha256", "bytes", "cageSha256"} or pin["$schema"] != SCHEMA
            or not str(pin["url"]).startswith(URL_START) or type(pin["bytes"]) is not int or pin["bytes"] <= 0
            or any(not _SHA.fullmatch(str(pin[key])) for key in ("sha256", "cageSha256"))):
        raise ValueError("the Forge engine pin is invalid")
    return pin


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The key of this computer goes to the account's server and nowhere else."""

    def redirect_request(self, *_arguments: object) -> None:
        return None


def app_files(package: bytes, version: str) -> dict[str, bytes]:
    """The program as { path: content }, whole or not at all."""
    reader = zlib.decompressobj(wbits=31)
    data = reader.decompress(package, MAX_APP_OPEN_BYTES)
    if not reader.eof or hashlib.sha256(data).hexdigest() != version:
        raise ValueError("the Forge program did not arrive whole")
    files = {}
    for name, content in json.loads(data).items():
        parts = name.split("/")
        if not name or "\\" in name or "\0" in name or any(part in ("", ".", "..") for part in parts):
            raise ValueError("the Forge program has an invalid path")
        files[name] = content["texto"].encode("utf-8") if "texto" in content else base64.b64decode(content["base64"], validate=True)
    if "apps/desktop/package.json" not in files:
        raise ValueError("the Forge package is not the desktop program")
    return files


def engine_name(pin: dict) -> str:
    return f"engine-{pin['sha256'][:16]}.erofs"


class Parts:
    """What Forge needs on the disk, and fetching the public half of it."""

    def __init__(self, pin: dict, state: Path = STATE, fetch=urllib.request.urlopen, *, device_file: Path = DEVICE_FILE,
                 fetch_private=None) -> None:
        self.pin = pin
        self.state = state
        self.fetch = fetch
        self.device_file = device_file
        self.fetch_private = fetch_private or urllib.request.build_opener(_NoRedirect).open

    @property
    def engine(self) -> Path:
        return self.state / engine_name(self.pin)

    @property
    def app(self) -> Path:
        return self.state / "app"

    def version(self) -> str:
        return os.readlink(self.app) if self.app.is_symlink() else ""

    def has_app(self) -> bool:
        return (self.app / "apps/desktop/package.json").is_file()

    def is_paired(self) -> bool:
        return self.device_file.is_file()

    def account(self) -> dict | None:
        """This computer's link to the owner's account. It goes through a private
        pipe and stays in Forge's memory: no file of the browser holds it."""
        try:
            device = json.loads(self.device_file.read_text(encoding="utf-8"))
            link = {"endereco": device["relayUrl"], "chave": device["key"], "nome": device["name"]}
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return link if all(isinstance(value, str) for value in link.values()) and link["endereco"].startswith("https://") else None

    def fetch_app(self) -> bool:
        """True when a new version arrived. It is used the next time Forge opens."""
        device = json.loads(self.device_file.read_text(encoding="utf-8"))
        if not str(device["relayUrl"]).startswith("https://"):
            raise ValueError("the Forge server must be https")
        have = os.readlink(self.app) if self.app.is_symlink() and self.has_app() else ""
        # The server's front door refuses Python's own name.
        headers = {"Authorization": f"Bearer {device['key']}", "User-Agent": "ordax-forge/1"}
        if have:
            headers["If-None-Match"] = f'"{have.removeprefix("app-")}"'
        request = urllib.request.Request(device["relayUrl"].rstrip("/") + "/v1/navegador", headers=headers)
        try:
            with self.fetch_private(request, timeout=60) as answer:
                version = str(answer.headers.get("ETag", "")).strip('"')
                package = answer.read(MAX_APP_BYTES + 1)
        except urllib.error.HTTPError as error:
            if error.code == 304:
                return False
            raise
        if not _SHA.fullmatch(version) or len(package) > MAX_APP_BYTES:
            raise ValueError("the Forge program is not what the server says")
        files = app_files(package, version)
        folder = self.state / f"app-{version}"
        shutil.rmtree(folder, ignore_errors=True)
        for name, content in files.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        # The browser is an ordinary user: it reads, only root writes.
        for path in (folder, *folder.rglob("*")):
            path.chmod(0o755 if path.is_dir() else 0o644)
        link = self.state / "app.new"
        link.unlink(missing_ok=True)
        link.symlink_to(folder.name)
        os.replace(link, self.app)
        return True

    def drop_old_apps(self) -> None:
        """Only while Forge is closed: an open one still reads its own version."""
        current = os.readlink(self.app) if self.app.is_symlink() else ""
        for folder in self.state.glob("app-*"):
            if folder.name != current:
                shutil.rmtree(folder, ignore_errors=True)

    def has_engine(self) -> bool:
        """Checked when it arrived; from then on only root can replace it."""
        try:
            return self.engine.stat().st_size == self.pin["bytes"]
        except OSError:
            return False

    def fetch_engine(self) -> None:
        """Goes on from where a cut download stopped; a wrong file never gets the name."""
        part = self.state / "engine.part"
        size = part.stat().st_size if part.exists() else 0
        if size > self.pin["bytes"]:
            part.unlink()
            size = 0
        if shutil.disk_usage(self.state).free < self.pin["bytes"] - size + 1024 ** 3:
            raise OSError("no room for the Forge engine")
        if size < self.pin["bytes"]:
            request = urllib.request.Request(self.pin["url"], headers={"Range": f"bytes={size}-"} if size else {})
            with self.fetch(request, timeout=60) as answer:
                with open(part, "ab" if size and answer.status == 206 else "wb") as out:
                    while chunk := answer.read(1 << 20):
                        out.write(chunk)
                        if out.tell() > self.pin["bytes"]:
                            break
        digest = hashlib.sha256()
        with open(part, "rb") as handle:
            while chunk := handle.read(1 << 20):
                digest.update(chunk)
        if digest.hexdigest() != self.pin["sha256"]:
            if part.stat().st_size >= self.pin["bytes"]:
                part.unlink()
            raise ValueError("the Forge engine did not arrive whole")
        self.take_cage(part)
        os.replace(part, self.engine)
        for old in self.state.glob("engine-*.erofs"):
            if old != self.engine:
                old.unlink()


    def take_cage(self, image: Path, run=subprocess.run) -> None:
        """The compositor starts before anything can mount the engine: it keeps a copy."""
        room = "/run/ordax-forge/engine"
        os.makedirs(room, exist_ok=True)
        run(["/bin/busybox", "mount", "-t", "erofs", "-o", "ro,loop", str(image), room], check=True)
        try:
            data = Path(room, "opt/ordax/cage").read_bytes()
        finally:
            run(["/bin/busybox", "umount", room], check=False)
        if hashlib.sha256(data).hexdigest() != self.pin["cageSha256"]:
            raise ValueError("the compositor in the engine is not the pinned one")
        part = self.state / "cage.part"
        part.write_bytes(data)
        part.chmod(0o755)
        os.replace(part, self.state / "cage")


def write_area(path: str, area: dict | None, app_id: str | None = None) -> None:
    """Without a name the compositor means Forge. Whoever leaves takes away only its own turn."""
    if area is None:
        try:
            with open(path, encoding="ascii") as handle:
                turn = handle.read().split()[4:]
            if turn == ([app_id] if app_id else []):
                os.unlink(path)
        except FileNotFoundError:
            pass
        return
    with open(f"{path}.new", "w", encoding="ascii") as handle:
        handle.write(" ".join([*(str(area[key]) for key in ("x", "y", "width", "height")), *([app_id] if app_id else [])]) + "\n")
    os.replace(f"{path}.new", path)


class ForgePanel:
    """An owner panel whose window belongs to another process."""

    def __init__(self, path: str, app_id: str | None = None) -> None:
        self.path = path
        self.app_id = app_id
        self.area: dict | None = None
        self.visible = False
        write_area(path, None, app_id)

    def put(self, area: dict) -> None:
        self.area = dict(area)
        self.sync()

    def set_visible(self, visible: bool) -> None:
        self.visible = visible
        self.sync()

    def sync(self) -> None:
        write_area(self.path, self.area if self.visible else None, self.app_id)

    def get_child(self) -> None:
        return None  # the compositor hands the keyboard over


def _one_line(value: object, limit: int) -> str:
    """Words for a notice, within the bounds of the notification center."""
    if not isinstance(value, str):
        return ""
    return " ".join("".join(char if char.isprintable() else " " for char in value).split())[:limit].strip()


def read_message(line: str) -> dict:
    """One line from Forge. It asks; nothing here trusts it with more than these."""
    try:
        message = json.loads(line) if len(line) <= MAX_LINE else None
    except ValueError:
        message = None
    if not isinstance(message, dict):
        return {}
    read = {key: True for key in ("mostrar", "esconder", "uso", "renovou") if message.get(key) is True}
    if type(message.get("tocando")) is bool:
        read["tocando"] = message["tocando"]
    if type(message.get("iniciar")) is bool:
        read["iniciar"] = message["iniciar"]
    if message.get("tecla") in SYSTEM_KEYS:
        read["tecla"] = message["tecla"]
    if type(message.get("chrome")) is str:
        read["chrome"] = message["chrome"]  # a page Google only lets in there; the desktop checks the address
    if message.get("chama") is False:
        read["chama"] = None  # nobody is waiting for the owner any more
    elif isinstance(message.get("chama"), dict):
        title, text = (_one_line(message["chama"].get(key), limit) for key, limit in (("titulo", 96), ("texto", 360)))
        if title and text:
            read["chama"] = {"title": title, "message": text}
    return read


class OwnerForge:
    NAME = "forge"

    def __init__(self, panels: object, *, tell, on_key, on_use, later, on_chrome=lambda _url: None, on_call=lambda _call: None, idle=lambda: 0.0, parts: Parts | None = None,
                 spawn=subprocess.Popen, environ=os.environ) -> None:
        self.panels = panels
        self.tell = tell
        self.on_key = on_key
        self.on_use = on_use
        self.on_chrome = on_chrome
        self.on_call = on_call  # an AI stopped and waits for the owner; None when it is over
        self.idle = idle  # seconds since the owner last touched the computer
        self.later = later  # runs a function on the desktop's own thread
        self.parts = parts or Parts(read_pin())
        self.spawn = spawn
        self.environ = environ
        self.area_file = environ.get(AREA_VARIABLE, "")
        self.process = None
        self.playing = False
        self.running_version = ""
        self.renewing = False
        self.failures = 0
        self.wait = threading.Event().wait

    def start(self) -> None:
        self.tell(self.is_ready())
        threading.Thread(target=self._keep, name="ordax-forge-parts", daemon=True).start()

    def is_ready(self) -> bool:
        """Without the compositor's area Forge would cover the whole desktop."""
        return bool(self.area_file) and self.parts.has_app() and self.parts.has_engine()

    def desktop_works(self) -> None:
        """The compositor with an area reached a working desktop (ordax-surface asks)."""
        if self.area_file:
            (self.parts.state / "cage.trying").unlink(missing_ok=True)

    def _keep(self) -> None:
        failures = 0
        while True:
            self.wait(self.keep_once(failures))
            failures = self.failures

    def keep_once(self, failures: int = 0) -> float:
        """Brings what is missing or new; returns the seconds until the next look."""
        self.failures = 0
        try:
            if self.process is None:
                self.parts.drop_old_apps()
            if self.parts.is_paired():
                self.parts.fetch_app()
            if self.parts.has_app() and not self.parts.has_engine():
                self.parts.state.mkdir(mode=0o700, parents=True, exist_ok=True)
                self.parts.fetch_engine()
        except (OSError, ValueError, KeyError, TypeError, zlib.error) as error:
            print(f"ordax-forge: not ready ({type(error).__name__}: {error})", file=sys.stderr, flush=True)
            self.failures = failures + 1
        self.later(lambda: self.tell(self.is_ready()))
        if self.failures:
            return RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)]
        return CHECK_SECONDS if self.parts.has_app() else RETRY_SECONDS[0]

    @property
    def stay_closed(self) -> Path:
        return self.parts.state / "no-start"

    def start_with_desktop(self) -> bool:
        """Behind the desktop: the AIs work and the first click finds it open."""
        if not self.is_ready() or self.stay_closed.exists() or (self.process is not None and self.process.poll() is None):
            return False
        self._launch()
        return True

    def open(self, url: str | None = None) -> None:
        if not self.is_ready():
            raise RuntimeError("Forge is not ready on this computer")
        if self.process is None or self.process.poll() is not None:
            self._launch()
        if url is not None:
            self._send({"abrir": url})
        self.panels.show(self.NAME)

    def renew(self) -> bool:
        """Asks an open Forge to come back in the version that arrived. It says no
        by silence (an AI is being answered) and is asked again a minute later."""
        if self.process is None or self.process.poll() is not None or self.running_version == self.parts.version():
            return True
        wait = RENEW_FRONT_SECONDS if self.panels.current == self.NAME else RENEW_BEHIND_SECONDS
        if not self.playing and self.idle() >= wait:
            self._send({"renovar": True})
        return True

    def _launch(self) -> None:
        self.running_version = self.parts.version()
        self.panels.add(self.NAME, ForgePanel(self.area_file))
        runtime = self.environ.get("XDG_RUNTIME_DIR", "/run/ordax-surface")
        command = [sys.executable, "-I", str(LAUNCHER), f"{HOST_STATE}/{engine_name(self.parts.pin)}", f"{HOST_STATE}/app",
                   f"{HOST_STATE}/home", HOST_DOWNLOADS, runtime, f"{RUNTIME_ROOT}/usr/share/fonts", *FLAGS]
        log = open(self.parts.state / "forge.log", "wb")
        with log:
            self.process = self.spawn(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                      start_new_session=True)
        threading.Thread(target=self._listen, args=(self.process,), name="ordax-forge", daemon=True).start()
        account = self.parts.account()
        if account:
            self._send({"conta": account})

    def _send(self, message: dict) -> None:
        try:
            self.process.stdin.write(json.dumps(message).encode("ascii") + b"\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            pass  # it is closing; the listener tells the desktop

    def _listen(self, process: object) -> None:
        for line in iter(lambda: process.stdout.readline(MAX_LINE + 1), b""):
            message = read_message(line.decode("utf-8", "replace"))
            if message:
                self.later(lambda message=message: self.handle(message))
        process.wait()
        self.later(lambda: self.closed(process))

    def handle(self, message: dict) -> None:
        if "tocando" in message:
            self.playing = message["tocando"]
        if "renovou" in message:
            self.renewing = True
        if "uso" in message:
            self.on_use()
        if "iniciar" in message:
            try:
                self.stay_closed.unlink(missing_ok=True) if message["iniciar"] else self.stay_closed.touch(mode=0o600)
            except OSError as error:
                print(f"ordax-forge: start choice not kept ({error})", file=sys.stderr, flush=True)
        if "tecla" in message:
            self.on_key(message["tecla"])
        if "chrome" in message:
            self.on_chrome(message["chrome"])
        if "chama" in message:
            self.on_call(message["chama"])
        if "mostrar" in message:
            self.panels.show(self.NAME)
        elif "esconder" in message and self.panels.current == self.NAME:
            self.panels.hide()

    def closed(self, process: object) -> None:
        if self.process is not process:
            return
        self.process = None
        self.playing = False
        self.on_call(None)
        again, front = self.renewing, self.panels.current == self.NAME
        self.renewing = False
        write_area(self.area_file, None)
        self.panels.forget(self.NAME)
        if again:
            self.open() if front else self.start_with_desktop()

    def leave(self) -> None:
        self._send({"sair": True})

    def stop(self) -> None:
        """Its tabs are saved before the desktop goes."""
        if self.process is None or self.process.poll() is not None:
            return
        self._send({"sair": True})
        try:
            self.process.wait(4)
        except subprocess.TimeoutExpired:
            self.process.terminate()

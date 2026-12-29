#!/usr/bin/env python3
"""First-party apps from an exact ordax-apps commit, on the Owner USB only.

The signed component slots are not in service yet. The owner allowed their own
development stick to skip the signature, so the apps come straight from git:
the pinned commit id is also the checksum of every file in it. Nothing is
copied into this repository and Stable images never reach this code.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from pathlib import Path

PREFIX = "/__ordax/native/dev-app/"
INDEX_PATH = "/__ordax/native/dev-apps"
FILE_PATH = "/__ordax/native/dev-file"
DATA_PATH = "/__ordax/native/dev-app-data/"
# Kept apart from the signed apps' data, which only a verified install may open.
DATA_ROOT = "/var/lib/ordax/dev-app-data"
DATA_APPS = ("notes",)
DATA_QUOTA = (64 * 1024 * 1024, 2048)
# What the viewers open straight from the disk, in pieces, without a size cap.
FILE_TYPES = {
    ".avif": "image/avif", ".bmp": "image/bmp", ".gif": "image/gif", ".jpeg": "image/jpeg",
    ".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".pdf": "application/pdf",
    ".aac": "audio/aac", ".flac": "audio/flac", ".m4a": "audio/mp4", ".mp3": "audio/mpeg",
    ".oga": "audio/ogg", ".ogg": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav",
    ".m4v": "video/mp4", ".mp4": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo", ".ogv": "video/ogg", ".webm": "video/webm",
}
SCHEMA = "ordax.owner-dev-apps/1"
REPOSITORY = "https://github.com/ordaxsystems/ordax-apps"
MIME = {".mjs": "text/javascript; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2"}
MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
MAX_FILE_BYTES = 4 * 1024 * 1024
RETRY_SECONDS = (15, 30, 60, 120, 300)
# A live update swaps the pin under a running host.
PIN_SECONDS = 15
_COMMIT = re.compile(r"[0-9a-f]{40}")
_APP = re.compile(r"[a-z][a-z0-9-]{0,63}")
_PART = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")


def sound_span(descriptor: int, size: int) -> tuple[int, int]:
    """Where the sound starts in an MP3, and its length.

    The media engine on the stick has no reader for ID3 labels (title, cover)
    and refuses a song that carries one, which is nearly all of them.
    """
    head = os.pread(descriptor, 10, 0)
    skip = 0
    if len(head) == 10 and head[:3] == b"ID3" and max(head[6:]) < 0x80:
        length = head[6] << 21 | head[7] << 14 | head[8] << 7 | head[9]
        skip = 10 + length + (10 if head[5] & 0x10 else 0)
    end = size - 128 if size > 128 and os.pread(descriptor, 3, size - 128) == b"TAG" else size
    return (skip, end - skip) if skip < end else (0, size)


def read_pin(path: str | os.PathLike) -> tuple[str, tuple[str, ...]]:
    pin = json.loads(Path(path).read_text(encoding="utf-8"))
    commit, apps = pin.get("commit"), pin.get("apps")
    if (pin.get("$schema") != SCHEMA or pin.get("repository") != REPOSITORY
            or not isinstance(commit, str) or not _COMMIT.fullmatch(commit)
            or not isinstance(apps, list) or not apps
            or any(not isinstance(app, str) or not _APP.fullmatch(app) for app in apps)):
        raise ValueError("owner development app pin is invalid")
    return commit, tuple(apps)


class OwnerDevApps:
    def __init__(self, pin: str | os.PathLike, store: str | os.PathLike, *, run=subprocess.run) -> None:
        self.pin = pin
        self.commit, self.apps = self.wanted = read_pin(pin)
        self.previous: str | None = None
        self.store = Path(store)
        self.run = run
        self.stop = threading.Event()
        if not self.root.is_dir():
            # The apps already here keep working until the pinned ones arrive.
            here = [path.name for path in self.store.glob("*") if _COMMIT.fullmatch(path.name)]
            self.commit = here[0] if here else self.commit

    @property
    def root(self) -> Path:
        return self.store / self.commit

    def ready(self) -> bool:
        return (self.commit, self.apps) == self.wanted and all((self.root / app / "app.json").is_file() for app in self.apps)

    def fetch(self) -> None:
        commit, apps = self.wanted
        target = self.store / commit
        self.store.mkdir(mode=0o700, parents=True, exist_ok=True)
        # The clone lives in memory; only the finished files reach the stick.
        with tempfile.TemporaryDirectory(prefix="ordax-dev-apps-") as directory:
            def git(*arguments: str) -> bytes:
                return self.run(
                    ["git", "-C", directory, *arguments], check=True, timeout=180,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).stdout
            git("init", "-q", ".")
            git("fetch", "-q", "--depth", "1", REPOSITORY, commit)
            if git("rev-parse", "FETCH_HEAD").decode("ascii").strip() != commit:
                raise ValueError("ordax-apps answered with another commit")
            archive = git("archive", commit, *(f"apps/{app}" for app in apps))
        if len(archive) > MAX_ARCHIVE_BYTES:
            raise ValueError("ordax-apps archive is too large")
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=self.store))
        try:
            with tarfile.open(fileobj=io.BytesIO(archive)) as bundle:
                bundle.extractall(staging, filter="data")
            for app in apps:
                if json.loads((staging / "apps" / app / "app.json").read_text())["id"] != app:
                    raise ValueError(f"unexpected app identity: {app}")
            if target.exists():
                shutil.rmtree(target)
            os.replace(staging / "apps", target)
        finally:
            shutil.rmtree(staging, ignore_errors=True)
        # An open screen still reads its own commit until it is loaded again.
        if self.commit != commit:
            self.previous = self.commit
        self.commit, self.apps = commit, apps
        for old in self.store.iterdir():
            if old.name not in (self.commit, self.previous):
                shutil.rmtree(old, ignore_errors=True)

    def keep_trying(self) -> None:
        attempt = 0
        while not self.stop.is_set():
            try:
                wanted = read_pin(self.pin)
                if wanted != self.wanted:
                    self.wanted, attempt = wanted, 0
                if self.ready():
                    self.stop.wait(PIN_SECONDS)
                    continue
                self.fetch()
                print(f"ordax-dev-apps: ready at {self.commit[:8]}", file=sys.stderr, flush=True)
            except (OSError, ValueError, KeyError, tarfile.TarError, subprocess.SubprocessError) as error:
                print(f"ordax-dev-apps: not available yet ({type(error).__name__})", file=sys.stderr, flush=True)
                self.stop.wait(RETRY_SECONDS[min(attempt, len(RETRY_SECONDS) - 1)])
                attempt += 1

    def start(self) -> None:
        threading.Thread(target=self.keep_trying, name="ordax-dev-apps", daemon=True).start()

    def index(self) -> dict:
        """What is already on the stick; "ready" once nothing is missing."""
        def entry(app: str) -> dict:
            def read(name: str) -> dict:
                return json.loads((self.root / app / name).read_text(encoding="utf-8"))
            opens = "associations/manifest.json"
            return {
                "id": app,
                "base": f"{PREFIX}{app}/{self.commit}/",
                "component": read("app.json"),
                "presentation": read("presentation/manifest.json"),
                "associations": read(opens) if (self.root / app / opens).is_file() else None,
                "texts": (self.root / app / "src/i18n/messages.mjs").is_file(),
            }
        return {"schema": SCHEMA, "commit": self.commit, "ready": self.ready(),
                "apps": [entry(app) for app in self.apps if (self.root / app / "app.json").is_file()]}

    def data(self, app: str, body: bytes, root: str | None = None) -> dict:
        """The notes themselves, in the same store format the signed app uses."""
        if app not in DATA_APPS or app not in self.apps:
            raise PermissionError("this app keeps no data here")
        from native_app_data_endpoint import handle_app_data_request
        return handle_app_data_request(
            body, identity={"publisherId": "ordax-official", "appId": app, "ownerScope": "device"},
            root=root or DATA_ROOT, quota_bytes=DATA_QUOTA[0], max_keys=DATA_QUOTA[1])

    def file(self, request_path: str) -> tuple[str, bytes] | None:
        parts = request_path.removeprefix(PREFIX).split("/")
        if (not request_path.startswith(PREFIX) or len(parts) < 3 or parts[0] not in self.apps
                or parts[1] not in (self.commit, self.previous) or any(not _PART.fullmatch(part) for part in parts[2:])):
            return None
        root = self.store / parts[1]
        target = root.joinpath(parts[0], *parts[2:])
        kind = MIME.get(target.suffix)
        if kind is None or target.is_symlink() or not target.is_file() \
                or not target.resolve().is_relative_to(root.resolve()) \
                or target.stat().st_size > MAX_FILE_BYTES:
            return None
        return kind, target.read_bytes()


def create(distribution_profile: str, system_root: str, store: str = "/var/lib/ordax/dev-apps") -> OwnerDevApps | None:
    if distribution_profile != "owner-development":
        return None
    try:
        return OwnerDevApps(Path(system_root) / "services/apps/owner-dev-apps.json", store)
    except (OSError, ValueError) as error:
        print(f"ordax-dev-apps: disabled ({error})", file=sys.stderr, flush=True)
        return None

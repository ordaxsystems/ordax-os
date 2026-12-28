#!/usr/bin/env python3
"""Copies a file or a whole folder between the owner's space and a USB disk.

The Files app copies one file of up to 64 MiB. This has no size limit, runs in
the background and says how far it is. Nothing is ever replaced, links are not
followed, and a file only gets its name once all of it is on the disk.
"""
from __future__ import annotations

import errno
import os
import stat
import threading

import owner_activity
import owner_external_disks

TEMPORARY = ".ordax-copiando"
STEP = 1024 * 1024
FLUSH_EVERY = 32
# The system runs from the owner's side: it never gets filled to the last byte.
KEEP_FREE = 512 * STEP
ENDS_THE_COPY = (errno.ENOSPC, errno.EIO, errno.EROFS, errno.ENODEV, errno.ENXIO)
_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class Stopped(Exception):
    pass


class DiskCopy:
    def __init__(self, user_root: str) -> None:
        self.user_root = user_root
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.state: dict | None = None

    def start(self, path: object, folder: str) -> None:
        """An item of that disk goes to Downloads; any other goes to the disk."""
        from native_host_server import open_user_directory, valid_logical_file_path
        if not valid_logical_file_path(path) or path in ("/", f"/{folder}"):
            raise ValueError("invalid copy source")
        parent, _slash, name = path.rpartition("/")
        target = "/Downloads" if path.startswith(f"/{folder}/") else f"/{folder}"
        with self.lock:
            if self.state and self.state["state"] == "running":
                raise owner_external_disks.ExternalDiskError("copying")
            source = open_user_directory(self.user_root, parent or "/")
            try:
                place = open_user_directory(self.user_root, target)
            except OSError:
                os.close(source)
                raise
            self.stop.clear()
            self.state = {"name": name, "to": target, "bytes": 0, "skipped": 0, "state": "running"}
            threading.Thread(target=self._run, args=(source, name, place), name="ordax-disk-copy", daemon=True).start()

    def _run(self, source: int, name: str, place: int) -> None:
        outcome = "failed"
        owner_activity.mark_copy()
        try:
            self._item(source, name, place, self._free_name(place, name))
            os.fsync(place)
            outcome = "done"
        except Stopped:
            outcome = "stopped"
        except OSError as error:
            outcome = {errno.ENOSPC: "full", errno.EFBIG: "too-big"}.get(error.errno, "failed")
        finally:
            os.close(source)
            os.close(place)
            owner_activity.forget_copy()
            self.state = {**self.state, "state": outcome}

    @staticmethod
    def _free_name(place: int, name: str) -> str:
        stem, dot, ending = name.rpartition(".")
        if not stem:
            stem, dot, ending = name, "", ""
        taken, number, candidate = {entry.lower() for entry in os.listdir(place)}, 1, name
        while candidate.lower() in taken:
            number += 1
            candidate = f"{stem} ({number}){dot}{ending}"
        return candidate

    def _item(self, source: int, name: str, place: int, new_name: str) -> None:
        kind = os.stat(name, dir_fd=source, follow_symlinks=False).st_mode
        if stat.S_ISREG(kind):
            self._file(source, name, place, new_name)
        elif stat.S_ISDIR(kind):
            inside = os.open(name, _FOLDER, dir_fd=source)
            try:
                os.mkdir(new_name, 0o700, dir_fd=place)
                there = os.open(new_name, _FOLDER, dir_fd=place)
                try:
                    for entry in sorted(os.listdir(inside)):
                        try:
                            self._item(inside, entry, there, entry)
                        except OSError as error:
                            # One bad name or file does not lose the rest.
                            if error.errno in ENDS_THE_COPY:
                                raise
                            self.state["skipped"] += 1
                    os.fsync(there)
                finally:
                    os.close(there)
            finally:
                os.close(inside)
        else:
            self.state["skipped"] += 1

    def _file(self, source: int, name: str, place: int, new_name: str) -> None:
        from native_host_server import _renameat2_noreplace
        reading = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=source)
        try:
            writing = os.open(TEMPORARY, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC,
                              0o600, dir_fd=place)
            try:
                try:
                    steps = 0
                    while chunk := os.read(reading, STEP):
                        if self.stop.is_set():
                            raise Stopped
                        room = os.fstatvfs(writing)
                        if self.state["to"] == "/Downloads" and room.f_bavail * room.f_frsize < KEEP_FREE:
                            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
                        view = memoryview(chunk)
                        while view:
                            view = view[os.write(writing, view):]
                        self.state["bytes"] += len(chunk)
                        steps += 1
                        if steps % FLUSH_EVERY == 0:
                            # Keeps the memory free and the progress honest.
                            os.fdatasync(writing)
                            owner_activity.mark_copy()
                    os.fsync(writing)
                finally:
                    os.close(writing)
                _renameat2_noreplace(place, TEMPORARY, new_name)
            except BaseException:
                os.unlink(TEMPORARY, dir_fd=place)
                raise
        finally:
            os.close(reading)

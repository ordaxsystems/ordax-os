#!/usr/bin/env python3
"""Copies a file or a whole folder from one folder of the owner to another.

Both sides may be the owner's space or an open disk. Moving is the same copy
with the original erased at the end, and only if nothing was left behind.

The Files app copies one file of up to 64 MiB. This has no size limit, runs in
the background and says how far it is. Nothing is ever replaced, links are not
followed, and a file only gets its name once all of it is on the disk.
"""
from __future__ import annotations

import errno
import os
import stat
import threading
import time
import zipfile
import zlib

import owner_activity
import owner_ask_notes
import owner_dev_apps
import owner_documents
import owner_external_disks

TEMPORARY = ".ordax-copiando"
# The browser's own data, cookies included, and the sound's: not the owner's files.
NOT_MINE = ("audio-state", "browser")
STEP = 1024 * 1024
FLUSH_EVERY = 32
# The system runs from the owner's side: it never gets filled to the last byte.
KEEP_FREE = 512 * STEP
ENDS_THE_COPY = (errno.ENOSPC, errno.EIO, errno.EROFS, errno.ENODEV, errno.ENXIO)
# A worn disk has spots that no longer read. Each costs one file, not the copy;
# this many in a row mean the disk itself is gone.
UNREADABLE = 25
MAX_ENTRIES = 50000
_FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


class Stopped(Exception):
    pass


class Kept(Exception):
    """Something did not get across, so the original stays where it was."""


class DiskCopy:
    def __init__(self, user_root: str) -> None:
        self.user_root = user_root
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.at_home = True
        self.state: dict | None = None
        self.unreadable = 0
        self.notes_root = owner_dev_apps.DATA_ROOT

    def paste(self, path: object, target: object, move: object) -> None:
        """Copies or moves a file or a whole folder to another folder, of any size."""
        from native_host_server import valid_logical_file_path
        if not valid_logical_file_path(path) or not valid_logical_file_path(target) or path == "/" or type(move) is not bool:
            raise ValueError("invalid paste")
        if target == path or target.startswith(f"{path}/"):
            raise ValueError("a folder cannot go into itself")
        parent, _slash, name = path.rpartition("/")
        if move and (parent or "/") == target:
            return
        self._begin(parent or "/", name, target, self._moved if move else self._one)

    def _moved(self, source: int, name: str, place: int) -> None:
        """The original leaves only after every byte of it is on the other side."""
        from native_host_server import _renameat2_noreplace_between
        new_name = self._free_name(place, name)
        try:
            _renameat2_noreplace_between(source, name, place, new_name)
            os.fsync(source)
            return
        except OSError as error:
            if error.errno not in (errno.EXDEV, errno.EINVAL, errno.ENOSYS):
                raise
        self._item(source, name, place, new_name)
        os.fsync(place)
        if self.state["skipped"]:
            raise Kept
        self._erase(source, name)
        os.fsync(source)

    def _erase(self, parent: int, name: str) -> None:
        if stat.S_ISDIR(os.stat(name, dir_fd=parent, follow_symlinks=False).st_mode):
            inside = os.open(name, _FOLDER, dir_fd=parent)
            try:
                for entry in os.listdir(inside):
                    self._erase(inside, entry)
            finally:
                os.close(inside)
            os.rmdir(name, dir_fd=parent)
        else:
            os.unlink(name, dir_fd=parent)

    def unpack(self, path: object) -> None:
        """Opens a .zip into a new folder beside it. The .zip stays as it was."""
        from native_host_server import valid_logical_file_path
        if not valid_logical_file_path(path) or not path.lower().endswith(".zip"):
            raise ValueError("invalid archive")
        parent, _slash, name = path.rpartition("/")
        self._begin(parent or "/", name, parent or "/", self._unpacked, unpack=True)

    def save_mine(self, folder: str) -> None:
        """The owner's folders and notes, whole, into a new folder of that disk."""
        self._begin("/", f"Cópia do OrdaX {time.strftime('%Y-%m-%d')}", f"/{folder}", self._mine)

    def _begin(self, parent: str, name: str, target: str, work, **more) -> None:
        from native_host_server import open_user_directory
        with self.lock:
            if self.state and self.state["state"] == "running":
                raise owner_external_disks.ExternalDiskError("copying")
            source = open_user_directory(self.user_root, parent)
            try:
                place = open_user_directory(self.user_root, target)
            except OSError:
                os.close(source)
                raise
            self.stop.clear()
            self.unreadable = 0
            self.at_home = owner_external_disks.folder(target.split("/")[1]) is None
            self.state = {"name": name, "to": target, "bytes": 0, "skipped": 0, "state": "running", **more}
            threading.Thread(target=self._run, args=(work, source, name, place), name="ordax-disk-copy", daemon=True).start()

    def _run(self, work, source: int, name: str, place: int) -> None:
        outcome = "failed"
        owner_activity.mark_copy()
        try:
            work(source, name, place)
            os.fsync(place)
            outcome = "done"
        except Stopped:
            outcome = "stopped"
        except Kept:
            outcome = "kept"
        except owner_documents.Unreadable as error:
            outcome = str(error)
        except OSError as error:
            outcome = {errno.ENOSPC: "full", errno.EFBIG: "too-big"}.get(error.errno, "failed")
        finally:
            os.close(source)
            os.close(place)
            owner_activity.forget_copy()
            self.state = {**self.state, "state": outcome}

    def _one(self, source: int, name: str, place: int) -> None:
        self._item(source, name, place, self._free_name(place, name))

    def _mine(self, source: int, name: str, place: int) -> None:
        name = self._free_name(place, name)
        os.mkdir(name, 0o700, dir_fd=place)
        there = os.open(name, _FOLDER, dir_fd=place)
        try:
            self._items(source, there, [entry for entry in os.listdir(source) if not entry.startswith(".") and entry not in NOT_MINE])
            self._notes(there)
            os.fsync(there)
        finally:
            os.close(there)

    def _notes(self, place: int) -> None:
        """Plain text, so any computer opens them."""
        try:
            notes = owner_ask_notes.Notes(self.notes_root).named(lambda _title: True)
        except Exception:  # noqa: BLE001 - unreadable notes must not lose the files
            self.state["skipped"] += 1
            return
        if not notes:
            return
        os.mkdir("Notas", 0o700, dir_fd=place)
        there = os.open("Notas", _FOLDER, dir_fd=place)
        try:
            for note in notes:
                title = owner_external_disks.clean_name("".join(" " if letter in '<>:"|?*' else letter for letter in note["title"]))
                new = os.open(self._free_name(there, f"{title or 'Nota'}.txt"),
                              os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=there)
                with open(new, "w", encoding="utf-8") as handle:
                    handle.write(note["body"])
                    handle.flush()
                    os.fsync(handle.fileno())
            os.fsync(there)
        finally:
            os.close(there)

    def _unpacked(self, source: int, name: str, place: int) -> None:
        from native_host_server import valid_file_name
        with open(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=source), "rb") as handle, \
                owner_documents.open_zip(handle) as bundle:
            entries = bundle.infolist()
            if len(entries) > MAX_ENTRIES:
                raise owner_documents.Unreadable("big")
            if any(entry.flag_bits & 1 for entry in entries):
                raise owner_documents.Unreadable("locked")
            room = os.fstatvfs(place)
            if sum(entry.file_size for entry in entries) > room.f_bavail * room.f_frsize - (KEEP_FREE if self.at_home else 0):
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            folder = self._free_name(place, name[:-4].strip(" .") or "Arquivos")
            os.mkdir(folder, 0o700, dir_fd=place)
            top = os.open(folder, _FOLDER, dir_fd=place)
            try:
                for entry in entries:
                    written = owner_documents.entry_name(entry)
                    parts = [part for part in written.split("/") if part not in ("", ".")]
                    # A name may try to land outside the new folder: it is left out.
                    if not parts or written.startswith("/") or owner_documents.is_link(entry) \
                            or not all(valid_file_name(part) for part in parts):
                        self.state["skipped"] += bool(parts)
                        continue
                    try:
                        self._entry(bundle, entry, top, parts, written.endswith("/"))
                    except OSError as error:
                        if error.errno in ENDS_THE_COPY:
                            raise
                        self.state["skipped"] += 1
                os.fsync(top)
            finally:
                os.close(top)

    def _entry(self, bundle: zipfile.ZipFile, entry: zipfile.ZipInfo, top: int, parts: list[str], folder: bool) -> None:
        if self.stop.is_set():
            raise Stopped
        here = os.dup(top)
        try:
            for part in parts if folder else parts[:-1]:
                try:
                    os.mkdir(part, 0o700, dir_fd=here)
                except FileExistsError:
                    pass
                inside = os.open(part, _FOLDER, dir_fd=here)
                os.close(here)
                here = inside
            if folder:
                return
            try:
                with bundle.open(entry) as packed:
                    self._store(lambda: packed.read(STEP), here, parts[-1])
            except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as error:
                raise OSError(errno.EBADMSG, "damaged entry") from error
        finally:
            os.close(here)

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

    def _items(self, source: int, place: int, names: list[str]) -> None:
        for name in sorted(names):
            try:
                self._item(source, name, place, name)
            except OSError as error:
                # One bad name or file does not lose the rest.
                if error.errno in ENDS_THE_COPY:
                    raise
                self.state["skipped"] += 1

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
                    self._items(inside, there, os.listdir(inside))
                    os.fsync(there)
                finally:
                    os.close(there)
            finally:
                os.close(inside)
        else:
            self.state["skipped"] += 1

    def _read(self, reading: int) -> bytes:
        try:
            chunk = os.read(reading, STEP)
        except OSError as error:
            self.unreadable += 1
            if error.errno == errno.EIO and self.unreadable < UNREADABLE:
                raise OSError(errno.EBADMSG, "unreadable spot") from error
            raise
        self.unreadable = 0
        return chunk

    def _file(self, source: int, name: str, place: int, new_name: str) -> None:
        reading = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=source)
        try:
            self._store(lambda: self._read(reading), place, new_name)
        finally:
            os.close(reading)

    def _store(self, read, place: int, new_name: str) -> None:
        """Writes what "read" gives; the file only gets its name once it is whole."""
        from native_host_server import _renameat2_noreplace
        writing = os.open(TEMPORARY, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC,
                          0o600, dir_fd=place)
        try:
            try:
                steps = 0
                while chunk := read():
                    if self.stop.is_set():
                        raise Stopped
                    room = os.fstatvfs(writing)
                    if self.at_home and room.f_bavail * room.f_frsize < KEEP_FREE:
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

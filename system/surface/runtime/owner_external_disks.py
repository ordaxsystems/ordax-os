#!/usr/bin/env python3
"""USB disks the owner plugs in, and the Windows disk of this computer.

Plugging a disk in does nothing by itself. The page may only ask to open or to
remove a volume from the list made here, by its identifier and never by a path.
A disk is listed only when it is on USB, sits in a port that is not internal
and holds nothing the running system uses. There is no formatting, repair or
partitioning, and nothing on the disk can run.

The Windows (NTFS) disk inside the computer is the owner's own disk: it opens by
itself, ready to use, as one more folder. It is first opened read-only, for the
kernel's disk layer too, and becomes writable only when Windows left it whole.
If Windows was paused on it, the owner decides once and the answer is kept for
that disk. NTFS is the only kind listed from an internal disk.
"""
from __future__ import annotations

import ctypes
import errno
import fcntl
import json
import os
import re
import stat
import struct
import subprocess
import threading
from pathlib import Path

PATH = "/__ordax/native/external-disks"
SCHEMA = "ordax.external-disks/1"
MOUNT_ROOT = "/run/ordax-external"
PREFIX = "Disco USB "
WINDOWS_PREFIX = "Disco do Windows"
OPTIONS = {"vfat": "utf8=1,umask=0077,errors=remount-ro", "exfat": "iocharset=utf8,umask=0077,errors=remount-ro",
           "ext4": "errors=remount-ro", "ntfs": "iocharset=utf8,umask=0077"}
DRIVERS = {"ntfs": "ntfs3"}
BLKROSET = 0x125D
MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC, MS_NOATIME = 1, 2, 4, 8, 1024
MNT_DETACH, UMOUNT_NOFOLLOW = 2, 8
ANSWERS = "/ordax/state/ordax/windows-disks.json"
MIN_SIZE = 1024 * 1024
# Below this an internal Windows volume is its own recovery area.
MIN_WINDOWS = 2 * 1024 ** 3
_DISK = re.compile(r"sd[a-z]{1,2}")


class ExternalDiskError(Exception):
    """The reason is one of: gone, format, busy, failed, copying, windows."""


def folder(name: str) -> str | None:
    """Where an open disk lives, given its folder name in the owner's space."""
    target = os.path.join(MOUNT_ROOT, name)
    return target if name.startswith((PREFIX, WINDOWS_PREFIX)) and os.path.ismount(target) else None


def clean_name(text: str) -> str:
    """The label was written by whoever formatted the disk: only plain text stays."""
    text = "".join(letter if letter.isprintable() and letter not in "/\\" else " " for letter in text)
    return " ".join(text.split())[:40].strip(" .")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""


def _call(name: str, *arguments) -> None:
    libc = ctypes.CDLL(None, use_errno=True)
    if getattr(libc, name)(*arguments) != 0:
        number = ctypes.get_errno()
        raise OSError(number, os.strerror(number))


def mount(device: str, target: str, kind: str, read_only: bool, extra: str = "") -> None:
    flags = MS_NOSUID | MS_NODEV | MS_NOEXEC | MS_NOATIME | (MS_RDONLY if read_only else 0)
    _call("mount", os.fsencode(device), os.fsencode(target), DRIVERS.get(kind, kind).encode(), ctypes.c_ulong(flags),
          (OPTIONS[kind] + extra).encode())


def format_of(head: bytes) -> str:
    """The format a volume says it has; the blkid of the stick only knows labels."""
    if head[1080:1082] == b"\x53\xef":
        return "ext4"
    return {b"EXFAT   ": "exfat", b"NTFS    ": "ntfs"}.get(head[3:11], "vfat" if head[82:90] == b"FAT32   " else "")


def lock_writes(held: int, locked: bool = True) -> None:
    """While locked the kernel refuses every write to this volume."""
    fcntl.ioctl(held, BLKROSET, struct.pack("i", int(locked)))


def windows_is_paused(target: str) -> bool:
    """Fast startup and hibernation leave Windows' memory of the disk in this file."""
    try:
        with open(os.path.join(target, "hiberfil.sys"), "rb") as handle:
            return handle.read(4).upper() in (b"HIBR", b"WAKE")
    except FileNotFoundError:
        return False
    except OSError:
        return True


def unmount(target: str, flags: int = UMOUNT_NOFOLLOW) -> None:
    _call("umount2", os.fsencode(target), flags)


def on_outside_usb(disk: Path) -> bool:
    """True for a disk behind a USB port the owner can reach."""
    for place in disk.resolve().parents:
        if (place / "idVendor").is_file():
            return _read(place / "removable") != "fixed"
    return False


class ExternalDisks:
    def __init__(self, user_root: str, *, sys_root: str = "/sys", dev_root: str = "/dev",
                 mounts: str = "/proc/1/mountinfo", formats: str = "/proc/filesystems",
                 answers: str = ANSWERS, run=subprocess.run) -> None:
        self.user_root = user_root
        self.sys = Path(sys_root)
        self.dev = Path(dev_root)
        self.mounts = Path(mounts)
        self.formats = Path(formats)
        self.answers = Path(answers)
        self.run = run
        self.lock = threading.Lock()
        self.known: dict[str, tuple[str, str]] = {}
        self.writable: set[str] = set()

    def _disks_behind(self, place: Path) -> set[str]:
        """The whole disk under a partition, or every disk under a mapped one."""
        if (place / "partition").is_file():
            return {place.parent.name}
        below = list((place / "slaves").glob("*"))
        return set().union(*(self._disks_behind(item.resolve()) for item in below)) if below else {place.name}

    def _mounted(self) -> tuple[set[str], dict[str, str]]:
        """Disks the system uses, and the folder of each volume opened here."""
        system, opened, writable = set(), {}, set()
        number = os.stat(self.user_root).st_dev
        used = {f"{os.major(number)}:{os.minor(number)}"}
        if not (self.sys / "dev/block" / min(used)).exists():
            raise OSError(errno.ENODEV, "the system disk is unknown, so no disk is offered")
        for line in self.mounts.read_text(encoding="utf-8", errors="surrogateescape").splitlines():
            device, _root, point, options = line.split()[2:6]
            if f"{MOUNT_ROOT}/" in point:
                name = point.rpartition(f"{MOUNT_ROOT}/")[2]
                if "ro" not in options.split(","):
                    writable.add(device)
                opened[device] = re.sub(r"\\([0-7]{3})", lambda code: chr(int(code[1], 8)), name)
            else:
                used.add(device)
        for device in used:
            place = self.sys / "dev/block" / device
            if place.exists():
                system |= self._disks_behind(place.resolve())
        self.writable = writable
        return system, opened

    def _opens(self, kind: str) -> bool:
        """NTFS only exists in a kernel newer than the first sticks."""
        return kind in OPTIONS and (kind not in DRIVERS or DRIVERS[kind] in _read(self.formats).split())

    def _format(self, name: str, key: str) -> tuple[str, str]:
        if key not in self.known:
            try:
                with open(self.dev / name, "rb") as device:
                    kind = format_of(device.read(4096))
                text = self.run(["/sbin/blkid", str(self.dev / name)], capture_output=True, timeout=20,
                                check=False).stdout.decode("utf-8", "replace")
            except (OSError, subprocess.SubprocessError):
                return "", ""
            label = re.search(r'\sLABEL="([^"]*)"', text)
            self.known[key] = (kind, clean_name(label[1]) if label else "")
        return self.known[key]

    def _volumes(self) -> list[dict]:
        system, opened = self._mounted()
        found = []
        for disk in sorted((self.sys / "block").iterdir()):
            if not _DISK.fullmatch(disk.name) or disk.name in system:
                continue
            outside = on_outside_usb(disk)
            parts = sorted(item for item in disk.iterdir() if (item / "partition").is_file()) or [disk]
            model = clean_name(f"{_read(disk / 'device/vendor')} {_read(disk / 'device/model')}")
            rows = []
            for part in parts:
                size = int(_read(part / "size") or 0) * 512
                if size < (MIN_SIZE if outside else MIN_WINDOWS):
                    continue
                key = f"{part.name}-{_read(disk / 'diskseq')}"
                kind, label = self._format(part.name, key)
                if not outside and kind != "ntfs":
                    continue
                device = _read(part / "dev")
                rows.append({"id": key, "outside": outside, "name": label or model or "sem nome", "size": size, "kind": kind,
                             "device": device, "node": part.name, "folder": opened.get(device),
                             "readOnly": _read(part / "ro") == "1" if kind != "ntfs" else device not in self.writable})
            # A reserved strip beside the real volume would only confuse.
            found += [row for row in rows if row["kind"] in (*OPTIONS, "ntfs")] or rows[:1]
        self.known = {row["id"]: self.known[row["id"]] for row in found if row["id"] in self.known}
        return found

    def _forget_unplugged(self) -> None:
        for device, name in self._mounted()[1].items():
            if not (self.sys / "dev/block" / device).exists():
                target = os.path.join(MOUNT_ROOT, name)
                unmount(target, MNT_DETACH | UMOUNT_NOFOLLOW)
                os.rmdir(target)

    def _serial(self, row: dict) -> str:
        """The number Windows gave the volume; it survives another port or boot."""
        with open(self.dev / row["node"], "rb") as device:
            return device.read(512)[72:80].hex()

    def _allowed(self) -> list[str]:
        try:
            answers = json.loads(self.answers.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [item for item in answers if isinstance(item, str)] if isinstance(answers, list) else []

    def open_windows(self) -> None:
        """The disk inside the computer, already there when the owner opens Files."""
        with self.lock:
            rows = [row for row in self._volumes() if not row["outside"] and not row["folder"] and self._opens(row["kind"])]
        for row in rows:
            try:
                self.open(row["id"])
                self.write(row["id"], self._serial(row) in self._allowed())
            except (ExternalDiskError, OSError) as error:
                print(f"ordax-disks: {row['node']}: {error}", flush=True)

    def _find(self, identifier: object) -> dict:
        for row in self._volumes():
            if row["id"] == identifier:
                return row
        raise ExternalDiskError("gone")

    def read(self) -> dict:
        with self.lock:
            self._forget_unplugged()
            return {"schema": SCHEMA, "disks": [{
                "id": row["id"], "name": row["name"], "size": row["size"], "readOnly": row["readOnly"],
                "state": "open" if row["folder"] else "ready" if self._opens(row["kind"])
                else "ntfs" if row["kind"] == "ntfs" else "unknown",
                "folder": row["folder"], "windows": row["kind"] == "ntfs",
            } for row in self._volumes()]}

    def opened(self, identifier: object) -> str:
        with self.lock:
            folder_name = self._find(identifier)["folder"]
        if not folder_name:
            raise ExternalDiskError("gone")
        return folder_name

    def open(self, identifier: object) -> str:
        with self.lock:
            row = self._find(identifier)
            if row["folder"]:
                return row["folder"]
            if not self._opens(row["kind"]):
                raise ExternalDiskError("format")
            node = str(self.dev / row["node"])
            try:
                # While this is held the name cannot pass to another disk.
                held = os.open(node, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
            except OSError as error:
                raise ExternalDiskError("gone") from error
            try:
                number = os.fstat(held)
                if not stat.S_ISBLK(number.st_mode) or self._find(identifier)["device"] != \
                        f"{os.major(number.st_rdev)}:{os.minor(number.st_rdev)}":
                    raise ExternalDiskError("gone")
                title = f"{PREFIX}{row['name']}" if row["outside"] else WINDOWS_PREFIX
                name, count = title, 1
                while os.path.lexists(os.path.join(self.user_root, name)) or folder(name):
                    count += 1
                    name = f"{title} {count}"
                target = os.path.join(MOUNT_ROOT, name)
                os.makedirs(MOUNT_ROOT, mode=0o700, exist_ok=True)
                os.makedirs(target, mode=0o700, exist_ok=True)
                try:
                    if row["kind"] == "ntfs":
                        lock_writes(held)
                    mount(node, target, row["kind"], row["readOnly"])
                except OSError as error:
                    os.rmdir(target)
                    raise ExternalDiskError("failed") from error
                return name
            finally:
                os.close(held)

    def write(self, identifier: object, anyway: bool) -> str:
        """Lets the owner write to an open Windows volume. Any doubt keeps it read-only."""
        with self.lock:
            row = self._find(identifier)
            if row["kind"] != "ntfs" or not row["folder"]:
                raise ExternalDiskError("gone")
            if not row["readOnly"]:
                return row["folder"]
            node, target = str(self.dev / row["node"]), os.path.join(MOUNT_ROOT, row["folder"])
            if not anyway and windows_is_paused(target):
                raise ExternalDiskError("windows")
            held = os.open(node, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
            try:
                try:
                    unmount(target)
                except OSError as error:
                    raise ExternalDiskError("busy" if error.errno == errno.EBUSY else "failed") from error
                try:
                    lock_writes(held, False)
                    mount(node, target, "ntfs", False, ",windows_names" + (",force" if anyway else ""))
                except OSError as error:
                    # Marked as in use, or worse: back to how it was.
                    lock_writes(held)
                    mount(node, target, "ntfs", True)
                    raise ExternalDiskError("failed" if anyway else "windows") from error
                if anyway:
                    self._remember(row)
                return row["folder"]
            finally:
                os.close(held)

    def _remember(self, row: dict) -> None:
        try:
            answers = sorted({*self._allowed(), self._serial(row)})
            fresh = self.answers.with_suffix(".new")
            fresh.write_text(json.dumps(answers), encoding="utf-8")
            os.replace(fresh, self.answers)
        except OSError:
            pass  # it only means asking again next time

    def remove(self, identifier: object) -> None:
        """Everything reaches the disk first; a disk in use stays open."""
        with self.lock:
            row = self._find(identifier)
            if not row["folder"]:
                return
            target = os.path.join(MOUNT_ROOT, row["folder"])
            held = os.open(self.dev / row["node"], os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
            try:
                inside = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
                try:
                    _call("syncfs", inside)
                finally:
                    os.close(inside)
                unmount(target)
                os.fsync(held)
                if row["kind"] == "ntfs":
                    lock_writes(held)
            except OSError as error:
                raise ExternalDiskError("busy" if error.errno == errno.EBUSY else "failed") from error
            finally:
                os.close(held)
            os.rmdir(target)

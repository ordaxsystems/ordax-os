#!/usr/bin/env python3
"""USB disks the owner plugs in, and the Windows disk of this computer.

Plugging a disk in does nothing by itself. The page may only ask to open or to
remove a volume from the list made here, by its identifier and never by a path.
A disk is listed only when it is on USB, sits in a port that is not internal
and holds nothing the running system uses. There is no formatting, repair or
partitioning, and nothing on the disk can run.

The Windows (NTFS) disk inside the computer may be old. Nothing waits for it:
what touches it runs beside the page, with a limit, and the kernel is told to
give up early on it. A healthy one opens by itself, read-only. One with any sign
of trouble opens only when the owner asks, and is only ever read: to rescue what
is on it. On a healthy disk writing is the owner's decision, kept for that disk,
never offered while Windows is paused on the volume or left it to be checked
(owner_windows_disk). The first failure takes it back to read-only and forgets
the decision. NTFS is the only kind listed from an internal disk.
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
import time
from pathlib import Path

import owner_windows_disk

PATH = "/__ordax/native/external-disks"
SCHEMA = "ordax.external-disks/1"
MOUNT_ROOT = "/run/ordax-external"
PREFIX = "Disco USB "
WINDOWS_PREFIX = "Disco do Windows"
OPTIONS = {"vfat": "utf8=1,umask=0077,errors=remount-ro", "exfat": "iocharset=utf8,umask=0077,errors=remount-ro",
           "ext4": "errors=remount-ro", "ntfs": "iocharset=utf8,umask=0077"}
WRITABLE_NTFS = ",windows_names"
DRIVERS = {"ntfs": "ntfs3"}
CLOSED = ("bitlocker", "broken")  # said by name, never opened
BLKROSET = 0x125D
MS_RDONLY, MS_NOSUID, MS_NODEV, MS_NOEXEC, MS_REMOUNT, MS_NOATIME = 1, 2, 4, 8, 32, 1024
MNT_DETACH, UMOUNT_NOFOLLOW = 2, 8
ANSWERS = "/ordax/state/ordax/windows-disks.json"
MIN_SIZE = 1024 * 1024
# Below this an internal Windows volume is its own recovery area.
MIN_WINDOWS = 2 * 1024 ** 3
LOOK_SECONDS = 5
# How long a page waits for a disk, and how long the kernel waits for one inside
# the computer: enough to start spinning, far less than its own 30 s and 5 tries.
PATIENCE = 8
DISK_SECONDS = 15
_DISK = re.compile(r"sd[a-z]{1,2}")


class ExternalDiskError(Exception):
    """The reason is one of: gone, format, busy, failed, copying, windows, dirty, worn, slow."""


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
    if head[3:11] == b"-FVE-FS-":
        return "bitlocker"
    return {b"EXFAT   ": "exfat", b"NTFS    ": "ntfs"}.get(head[3:11], "vfat" if head[82:90] == b"FAT32   " else "")


def lock_writes(held: int, locked: bool = True) -> None:
    """While locked the kernel refuses to open this volume for writing."""
    fcntl.ioctl(held, BLKROSET, struct.pack("i", int(locked)))


def stop_writes(node: str, target: str) -> None:
    """Same folder, read-only from now on. Refused while a file is being written."""
    _call("mount", os.fsencode(node), os.fsencode(target), None,
          ctypes.c_ulong(MS_REMOUNT | MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC | MS_NOATIME),
          (OPTIONS["ntfs"] + WRITABLE_NTFS).encode())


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
                 answers: str = ANSWERS, messages: str = "/dev/kmsg", run=subprocess.run) -> None:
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
        self.failures = owner_windows_disk.Failures(messages)
        self.failed: set[str] = set()  # whole disks that failed since this computer started
        self.spots: dict[str, int | None] = {}
        self.turns: dict[str, threading.Lock] = {}
        self.calmed: set[str] = set()
        self.naming: set[str] = set()
        self.stopped: set[str] = set()

    def _beside(self, disk: str, work, patience: float | None = None):
        """One thing at a time on each disk, and nobody waits longer than the limit for it."""
        patience = PATIENCE if patience is None else patience
        turn = self.turns.setdefault(disk, threading.Lock())
        if not turn.acquire(timeout=patience):
            raise ExternalDiskError("slow")
        outcome: list = []

        def run() -> None:
            try:
                outcome.append((work(), None))
            except Exception as error:  # noqa: BLE001 - handed to whoever asked
                outcome.append((None, error))
            finally:
                turn.release()
        helper = threading.Thread(target=run, name="ordax-disk", daemon=True)
        helper.start()
        helper.join(patience)
        if not outcome:
            raise ExternalDiskError("slow")
        value, error = outcome[0]
        if error:
            raise error
        return value

    def _calm(self, disk: Path) -> None:
        """The kernel gives up early on a disk inside; a bad spot is not insisted on."""
        if disk.name in self.calmed:
            return
        self.calmed.add(disk.name)
        for place, value in [(disk / "device/timeout", DISK_SECONDS),
                             *((item / "max_retries", 1) for item in (disk / "device/scsi_disk").glob("*"))]:
            try:
                place.write_text(str(value))
            except OSError as error:
                print(f"ordax-disks: {place}: {error}", flush=True)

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

    def _look_at(self, name: str, key: str, disk: str) -> None:
        try:
            with open(self.dev / name, "rb") as device:
                kind = format_of(device.read(4096))
            text = self.run(["/sbin/blkid", str(self.dev / name)], capture_output=True, timeout=20,
                            check=False).stdout.decode("utf-8", "replace")
        except (OSError, subprocess.SubprocessError):
            if not on_outside_usb(self.sys / "block" / disk):
                self.known[key] = ("broken", "")  # a disk inside is not asked over and over
            return
        label = re.search(r'\sLABEL="([^"]*)"', text)
        self.known[key] = (kind, clean_name(label[1]) if label else "")

    def _format(self, name: str, key: str, disk: str) -> tuple[str, str]:
        if key not in self.known:
            try:
                # A disk that is still busy with an earlier question is not asked again.
                busy = self.turns.get(disk)
                if busy is None or not busy.locked():
                    self._beside(disk, lambda: self._look_at(name, key, disk), 2)
            except ExternalDiskError:
                pass
        return self.known.get(key, ("", ""))

    def _volumes(self) -> list[dict]:
        system, opened = self._mounted()
        found = []
        for disk in sorted((self.sys / "block").iterdir()):
            if not _DISK.fullmatch(disk.name) or disk.name in system:
                continue
            outside = on_outside_usb(disk)
            if not outside:
                self._calm(disk)
            parts = sorted(item for item in disk.iterdir() if (item / "partition").is_file()) or [disk]
            model = clean_name(f"{_read(disk / 'device/vendor')} {_read(disk / 'device/model')}")
            rows = []
            for part in parts:
                size = int(_read(part / "size") or 0) * 512
                if size < (MIN_SIZE if outside else MIN_WINDOWS):
                    continue
                key = f"{part.name}-{_read(disk / 'diskseq')}"
                kind, label = self._format(part.name, key, disk.name)
                if not outside and kind not in ("ntfs", *CLOSED) and key in self.known:
                    continue
                device = _read(part / "dev")
                rows.append({"id": key, "outside": outside, "name": label or model or "sem nome", "size": size, "kind": kind,
                             "device": device, "node": part.name, "disk": disk.name, "folder": opened.get(device),
                             "readOnly": _read(part / "ro") == "1" if kind != "ntfs" else device not in self.writable})
            # A reserved strip beside the real volume would only confuse.
            found += [row for row in rows if row["kind"] in (*OPTIONS, *CLOSED)] or rows[:1]
        for key in self.known.keys() - {row["id"] for row in found}:
            self.known.pop(key, None)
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
        """The volumes the owner allowed writing to."""
        try:
            answers = json.loads(self.answers.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        # An earlier version kept a plain list, for a decision that is no longer offered.
        allowed = answers.get("allowed") if isinstance(answers, dict) else None
        return [item for item in allowed if isinstance(item, str)] if isinstance(allowed, list) else []

    def _answer(self, serial: str, allowed: bool) -> None:
        """Keeps or forgets the owner's decision for one volume."""
        answers = set(self._allowed())
        if (serial in answers) == allowed:
            return
        answers ^= {serial}
        try:
            fresh = self.answers.with_suffix(".new")
            fresh.write_text(json.dumps({"allowed": sorted(answers)}), encoding="utf-8")
            os.replace(fresh, self.answers)
        except OSError:
            pass  # it only means asking again next time

    def _look_for_failures(self) -> None:
        names = self.failures.new()
        if names:
            self.failed |= {disk.name for disk in (self.sys / "block").iterdir()
                            if disk.name in names or names & set(disk.resolve().parts)}

    def _worn(self, row: dict, again: bool = False) -> bool:
        """Any sign of trouble: what the disk itself admits to, or what it did since this computer started.

        A disk on USB is not asked: its adapter may hang."""
        self._look_for_failures()
        if row["disk"] not in self.failed and not row["outside"] and (again or row["disk"] not in self.spots):
            self.spots[row["disk"]] = owner_windows_disk.bad_spots(str(self.dev / row["disk"]))
            self._look_for_failures()
        return row["disk"] in self.failed or bool(self.spots.get(row["disk"]))

    def open_windows(self) -> None:
        """A healthy disk inside the computer is already there when the owner opens Files."""
        with self.lock:
            rows = [row for row in self._volumes() if not row["outside"] and not row["folder"] and self._opens(row["kind"])]
        for row in rows:
            try:
                if self._beside(row["disk"], lambda row=row: self._worn(row)):
                    continue
                self.open(row["id"])
                if self._beside(row["disk"], lambda row=row: self._serial(row)) in self._allowed():
                    self.write(row["id"])
            except (ExternalDiskError, OSError) as error:
                print(f"ordax-disks: {row['node']}: {error}", flush=True)

    def leave_windows(self) -> None:
        """Before this computer hibernates: Windows may be started while OrdaX sleeps."""
        with self.lock:
            rows = [row for row in self._volumes() if row["kind"] == "ntfs" and row["folder"]]
        for row in rows:
            self.remove(row["id"])

    def watch(self) -> None:
        """Opens the disk inside and stays beside it."""
        look = self.open_windows
        while True:
            try:
                look()
            except Exception as error:  # the next look may still protect the disk
                print(f"ordax-disks: {error}", flush=True)
            look = self.step_back
            time.sleep(LOOK_SECONDS)

    def step_back(self) -> None:
        """A Windows disk that failed goes back to read-only, for good."""
        self._look_for_failures()
        if not self.failed:
            return
        with self.lock:
            rows = [row for row in self._volumes() if row["kind"] == "ntfs" and row["folder"] and not row["readOnly"]
                    and row["disk"] in self.failed]
        for row in rows:
            self.stopped.add(row["id"])
            self._beside(row["disk"], lambda row=row: self._stop(row))

    def _stop(self, row: dict) -> None:
        try:
            self._answer(self._serial(row), False)
        except OSError:
            pass  # a disk this bad also fails the questions asked before writing
        node = str(self.dev / row["node"])
        stop_writes(node, os.path.join(MOUNT_ROOT, row["folder"]))
        held = os.open(node, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            lock_writes(held)
        finally:
            os.close(held)

    def _find(self, identifier: object) -> dict:
        with self.lock:
            for row in self._volumes():
                if row["id"] == identifier:
                    return row
        raise ExternalDiskError("gone")

    def read(self) -> dict:
        with self.lock:
            self._forget_unplugged()
            return {"schema": SCHEMA, "disks": [{
                "id": row["id"], "name": row["name"], "size": row["size"], "readOnly": row["readOnly"],
                "state": "open" if row["folder"] else "slow" if row["id"] not in self.known else "ready" if self._opens(row["kind"])
                else row["kind"] if row["kind"] in ("ntfs", *CLOSED) else "unknown",
                "folder": row["folder"], "windows": row["kind"] == "ntfs",
                "worn": bool(self.spots.get(row["disk"])) or row["disk"] in self.failed,
                "stopped": row["id"] in self.stopped and row["readOnly"],
            } for row in self._volumes()]}

    def opened(self, identifier: object) -> str:
        folder_name = self._find(identifier)["folder"]
        if not folder_name:
            raise ExternalDiskError("gone")
        return folder_name

    def open(self, identifier: object) -> str:
        return self._beside(self._find(identifier)["disk"], lambda: self._open(identifier))

    def _open(self, identifier: object) -> str:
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
            name = self._new_name(f"{PREFIX}{row['name']}" if row["outside"] else WINDOWS_PREFIX)
            target = os.path.join(MOUNT_ROOT, name)
            try:
                os.makedirs(MOUNT_ROOT, mode=0o700, exist_ok=True)
                os.makedirs(target, mode=0o700, exist_ok=True)
                try:
                    if row["kind"] == "ntfs":
                        lock_writes(held)
                    mount(node, target, row["kind"], row["readOnly"])
                except OSError as error:
                    os.rmdir(target)
                    raise ExternalDiskError("failed") from error
            finally:
                self.naming.discard(name)
            return name
        finally:
            os.close(held)

    def _new_name(self, title: str) -> str:
        """Two disks may open at the same time, with the same label."""
        with self.lock:
            name, count = title, 1
            while os.path.lexists(os.path.join(self.user_root, name)) or folder(name) or name in self.naming:
                count += 1
                name = f"{title} {count}"
            self.naming.add(name)
            return name

    def write(self, identifier: object) -> str:
        """Lets the owner write to an open Windows volume. Any doubt keeps it read-only."""
        return self._beside(self._find(identifier)["disk"], lambda: self._write(identifier))

    def _write(self, identifier: object) -> str:
        row = self._find(identifier)
        if row["kind"] != "ntfs" or not row["folder"]:
            raise ExternalDiskError("gone")
        if not row["readOnly"]:
            return row["folder"]
        node, target = str(self.dev / row["node"]), os.path.join(MOUNT_ROOT, row["folder"])
        held = os.open(node, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            if self._worn(row, again=True):
                raise ExternalDiskError("worn")
            if self.failures.messages is None:
                raise ExternalDiskError("failed")  # nobody would notice the disk failing
            reason = owner_windows_disk.PAUSED if owner_windows_disk.paused_in(target) \
                else owner_windows_disk.left_whole(held)
            if reason:
                raise ExternalDiskError(reason)
            try:
                unmount(target)
            except OSError as error:
                raise ExternalDiskError("busy" if error.errno == errno.EBUSY else "failed") from error
            try:
                lock_writes(held, False)
                mount(node, target, "ntfs", False, WRITABLE_NTFS)
            except OSError as error:
                # The driver found something after all: back to how it was.
                lock_writes(held)
                mount(node, target, "ntfs", True)
                raise ExternalDiskError("dirty") from error
            self.stopped.discard(row["id"])
            self._answer(self._serial(row), True)
            return row["folder"]
        finally:
            os.close(held)

    def remove(self, identifier: object) -> None:
        """Everything reaches the disk first; a disk in use stays open."""
        return self._beside(self._find(identifier)["disk"], lambda: self._remove(identifier))

    def _remove(self, identifier: object) -> None:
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

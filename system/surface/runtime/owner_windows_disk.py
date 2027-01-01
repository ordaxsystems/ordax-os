#!/usr/bin/env python3
"""What has to be true before anything is written to a Windows (NTFS) disk.

Three questions, all answered by reading only:

* did Windows leave the volume whole? Read from the volume itself, so it does
  not depend on which driver is used: the "needs checking" mark, and the log
  that Windows leaves open when it was only paused (fast startup, hibernation)
  or cut off. The rules are the ones ntfs-3g has used for years.
* is the disk worn? The disk's own count of bad spots (SMART).
* did it fail while in use? What the kernel said about it.
"""
from __future__ import annotations

import ctypes
import errno
import fcntl
import os
import re
import struct

PAUSED, DIRTY = "windows", "dirty"
SG_IO = 0x2285
# Reallocated, waiting to be reallocated, and unreadable spots.
BAD_SPOTS = (5, 197, 198)
# The last one is the port of a disk that froze until the kernel reset it.
_FAILED = re.compile(r"(?:I/O|critical [a-z ]+) error, dev (sd[a-z]+)\b|ntfs3: (sd[a-z]+)\d*: Mark volume as dirty"
                     r"|\b(ata\d+)(?:\.\d+)?: (?:exception Emask|failed command)")


class NotReadable(ValueError):
    """The volume does not look as expected, so nothing may be written."""


def _u16(data: bytes, at: int) -> int:
    return struct.unpack_from("<H", data, at)[0]


def _u32(data: bytes, at: int) -> int:
    return struct.unpack_from("<I", data, at)[0]


class _Volume:
    def __init__(self, held: int) -> None:
        self.held = held
        boot = self._at(0, 512)
        if boot[3:11] != b"NTFS    ":
            raise NotReadable("not NTFS")
        sector, per_cluster, per_record = _u16(boot, 11), boot[13], struct.unpack_from("<b", boot, 64)[0]
        self.cluster = sector * (per_cluster if per_cluster <= 128 else 1 << (256 - per_cluster))
        self.record = per_record * self.cluster if per_record > 0 else 1 << -per_record
        if self.cluster not in range(512, 2 ** 21 + 1) or self.record not in range(512, 65537):
            raise NotReadable("unlikely sizes")
        self.table = struct.unpack_from("<Q", boot, 48)[0] * self.cluster

    def _at(self, place: int, size: int) -> bytes:
        data = os.pread(self.held, size, place)
        if len(data) != size:
            raise NotReadable("the volume ends too soon")
        return data

    def attribute(self, number: int, kind: int) -> bytes:
        """One unnamed attribute of one of the volume's own first files."""
        data = bytearray(self._at(self.table + number * self.record, self.record))
        if data[:4] != b"FILE":
            raise NotReadable("no such file record")
        fixes, count = _u16(data, 4), _u16(data, 6)
        for index in range(1, count):
            # The end of each sector carries a stamp; the real bytes are kept apart.
            if data[index * 512 - 2:index * 512] != data[fixes:fixes + 2]:
                raise NotReadable("half-written file record")
            data[index * 512 - 2:index * 512] = data[fixes + 2 * index:fixes + 2 * index + 2]
        place = _u16(data, 20)
        while _u32(data, place) != 0xFFFFFFFF:
            size = _u32(data, place + 4)
            if size < 24 or place + size > len(data):
                break
            if _u32(data, place) == kind and data[place + 9] == 0:
                return bytes(data[place:place + size])
            place += size
        raise NotReadable("no such attribute")

    def marked(self) -> bool:
        """Windows, or a driver, asked for this volume to be checked."""
        information = self.attribute(3, 0x70)
        return bool(_u16(information, _u16(information, 20) + 10) & 0x4001)

    def log(self) -> bytes:
        attribute = self.attribute(2, 0x80)
        if not attribute[8]:
            raise NotReadable("the log is never this small")
        runs = attribute[_u16(attribute, 32):]
        width, reach = runs[0] & 15, runs[0] >> 4
        length = int.from_bytes(runs[1:1 + width], "little") * self.cluster
        start = int.from_bytes(runs[1 + width:1 + width + reach], "little", signed=True) * self.cluster
        if not width or not reach or start <= 0:
            raise NotReadable("the log has no place")
        return self._at(start, min(length, 8192))


def _log_state(log: bytes) -> str:
    """Empty, as a fresh or a just written volume, or closed by Windows: both are whole."""
    if log.count(0xFF) == len(log):
        return ""
    newest, state = -1, DIRTY
    for page in (log[:4096], log[4096:8192]):
        if page[:4] != b"RSTR" or len(page) < 4096:
            continue
        area, major = _u16(page, 24), _u16(page, 28)
        if area > 4000:
            continue
        number = struct.unpack_from("<Q", page, area)[0]
        if number <= newest:
            continue
        newest = number
        if major >= 2:
            # Windows 8 and later write 1.1 here only when they really let go.
            state = PAUSED
        else:
            state = "" if _u16(page, area + 12) == 0xFFFF or _u16(page, area + 14) & 2 else DIRTY
    return state


def left_whole(held: int) -> str:
    """Empty when the volume may be written to, or why not. Any doubt is a no."""
    try:
        volume = _Volume(held)
        return DIRTY if volume.marked() else _log_state(volume.log())
    except (OSError, NotReadable, struct.error, IndexError):
        return DIRTY


def paused_in(target: str) -> bool:
    """Windows' memory of the disk, in the root of an open volume."""
    try:
        with open(os.path.join(target, "hiberfil.sys"), "rb") as handle:
            head = handle.read(4096)
        return len(head) < 4096 or head[:4].upper() in (b"HIBR", b"RSTR")
    except FileNotFoundError:
        return False
    except OSError:
        return True


class _Order(ctypes.Structure):
    _fields_ = [("interface", ctypes.c_int), ("direction", ctypes.c_int), ("order_size", ctypes.c_ubyte),
                ("sense_size", ctypes.c_ubyte), ("pieces", ctypes.c_ushort), ("size", ctypes.c_uint),
                ("data", ctypes.c_void_p), ("order", ctypes.c_void_p), ("sense", ctypes.c_void_p),
                ("timeout", ctypes.c_uint), ("flags", ctypes.c_uint), ("number", ctypes.c_int),
                ("user", ctypes.c_void_p), ("status", ctypes.c_ubyte), ("masked", ctypes.c_ubyte),
                ("message", ctypes.c_ubyte), ("sense_used", ctypes.c_ubyte), ("host", ctypes.c_ushort),
                ("driver", ctypes.c_ushort), ("left", ctypes.c_int), ("took", ctypes.c_uint), ("info", ctypes.c_uint)]


def spots_in(report: bytes) -> int | None:
    """Bad spots in a SMART report, or None when it is not one."""
    if len(report) != 512 or sum(report) % 256 or not any(report):
        return None
    found = 0
    for place in range(2, 362, 12):
        if report[place] in BAD_SPOTS:
            found += _u32(report, place + 5)
    return found


def bad_spots(node: str) -> int | None:
    """Asks a SATA disk for its own report. It reads; no test is started."""
    order = (ctypes.c_ubyte * 16)(0x85, 4 << 1, 0x0E, 0, 0xD0, 0, 1, 0, 0, 0, 0x4F, 0, 0xC2, 0, 0xB0, 0)
    report, sense = (ctypes.c_ubyte * 512)(), (ctypes.c_ubyte * 32)()
    request = _Order(interface=ord("S"), direction=-3, order_size=16, sense_size=32, size=512,
                     data=ctypes.addressof(report), order=ctypes.addressof(order), sense=ctypes.addressof(sense),
                     timeout=10000)
    try:
        held = os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            fcntl.ioctl(held, SG_IO, request)
        finally:
            os.close(held)
    except OSError:
        return None
    return None if request.status or request.host else spots_in(bytes(report))


class Failures:
    """Disks (or their ports) the kernel complained about since the last look.

    The first look goes back to the start of this computer."""

    def __init__(self, path: str = "/dev/kmsg") -> None:
        self.path = path
        self.messages = None

    def new(self) -> set[str]:
        found: set[str] = set()
        try:
            if self.messages is None:
                self.messages = open(self.path, "rb", buffering=0, opener=lambda path, flags: os.open(path, flags | os.O_NONBLOCK))
            while line := self.messages.read(8192):  # one message at a time; None when there are no more
                found |= self.named(line.decode("utf-8", "replace"))
        except OSError as error:
            if error.errno == errno.EPIPE:  # older lines were dropped; what is left still counts
                return found | self.new()
        return found

    @staticmethod
    def named(text: str) -> set[str]:
        return {name for names in _FAILED.findall(text) for name in names if name}

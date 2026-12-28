#!/usr/bin/python3
"""Write the list replay.sh follows: which parts of the engine image this boot read.

The page cache already knows. The image is mounted through a loop device, so
every byte the boot needed is resident in the image file; mincore() lists them
without reading anything. Runs once per engine image, after the first screen.
"""
from __future__ import annotations

import ctypes
import mmap
import os
import re
import sys

BLOCK = 65536
JOIN_BLOCKS = 2            # a gap up to 128 KiB costs less than another seek
MINIMUM_BYTES = 20 << 20   # less than this was not a cold boot of the engine
MAXIMUM_BYTES = 225 << 20  # more than this was a full hash of the image


def resident_pages(path: str) -> bytes:
    libc = ctypes.CDLL(None, use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_long]
    libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p]
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        size = os.fstat(descriptor).st_size
        address = libc.mmap(None, size, mmap.PROT_READ, mmap.MAP_SHARED, descriptor, 0)
    finally:
        os.close(descriptor)
    if address in (None, ctypes.c_void_p(-1).value):
        raise OSError(ctypes.get_errno(), "mmap failed")
    try:
        vector = (ctypes.c_char * ((size + mmap.PAGESIZE - 1) // mmap.PAGESIZE))()
        if libc.mincore(address, size, vector) != 0:
            raise OSError(ctypes.get_errno(), "mincore failed")
        return vector.raw
    finally:
        libc.munmap(address, size)


def extents(pages: bytes) -> list[tuple[int, int]]:
    per_block = BLOCK // mmap.PAGESIZE
    joined: list[list[int]] = []
    for block in range(0, (len(pages) + per_block - 1) // per_block):
        if not any(page & 1 for page in pages[block * per_block:(block + 1) * per_block]):
            continue
        if joined and block - joined[-1][1] <= JOIN_BLOCKS:
            joined[-1][1] = block + 1
        else:
            joined.append([block, block + 1])
    return [(start, end - start) for start, end in joined]


def main(image: str, destination: str, sha256: str) -> int:
    if not re.fullmatch(r"[0-9a-f]{64}", sha256) or set(sha256) == {"0"}:
        return 0
    found = extents(resident_pages(image))
    total = sum(count for _, count in found) * BLOCK
    if not MINIMUM_BYTES <= total <= MAXIMUM_BYTES:
        print(f"ordax-boot-readahead: {total >> 20} MiB resident; not a usable measurement")
        return 0
    temporary = f"{destination}.tmp"
    with open(temporary, "w", encoding="ascii") as handle:
        handle.write(f"ordax.boot-readahead/1 {sha256}\n")
        handle.writelines(f"{start} {count}\n" for start, count in found)
    os.replace(temporary, destination)
    print(f"ordax-boot-readahead: recorded {total >> 20} MiB in {len(found)} pieces")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))

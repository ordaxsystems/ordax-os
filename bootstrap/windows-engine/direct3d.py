#!/usr/bin/env python3
"""Two Direct3D in the image, one chosen at each start (windows_launch.py).

direct3d.py DXVK.tar.gz IMAGE_ROOT

/opt/direct3d/vulkan is DXVK, for a graphics card with a good Vulkan driver;
/opt/direct3d/opengl is Wine's own, for all the others. Neither is in Wine's own
folder: Wine looks there first and would never reach the other.

The Vulkan drivers of virtual machines and of other processors leave the image.
"""
import json
from pathlib import Path
import struct
import sys
import tarfile

NAMES = ("d3d8", "d3d9", "d3d10core", "d3d11", "dxgi")
FOLDERS = {"x64": "x86_64-windows", "x32": "i386-windows"}
DRIVERS = ("intel", "intel_hasvk", "radeon", "nouveau", "lvp")
SIGNATURE = b"Wine builtin DLL".ljust(32, b"\0")  # tools/winebuild/spec32.c: part of Wine, not of the program


def signed(dll: bytes) -> bytes:
    header = struct.unpack_from("<I", dll, 0x3C)[0]
    if dll[:2] != b"MZ" or header < 0x40 + len(SIGNATURE):
        raise SystemExit("this DLL has no room for Wine's signature")
    return dll[:0x40] + SIGNATURE + dll[0x40 + len(SIGNATURE):]


def keep_drivers(root: str) -> None:
    kept = []
    for about in sorted(Path(root, "usr/share/vulkan/icd.d").glob("*.json")):
        name = about.name.split("_icd")[0]
        if name in DRIVERS:
            kept.append(name)
            continue
        library = Path(json.loads(about.read_text())["ICD"]["library_path"]).name
        Path(root, "usr/lib/x86_64-linux-gnu", library).unlink(missing_ok=True)
        about.unlink()
    if sorted(kept) != sorted(DRIVERS):
        raise SystemExit(f"Vulkan drivers in the image: {kept}")
    print("Vulkan drivers:", *kept)


def main(archive: str, root: str) -> None:
    version = json.loads(Path(__file__).with_name("source.json").read_text())["dxvk"]["version"]
    wine, places = Path(root, "opt/wine/lib/wine"), Path(root, "opt/direct3d")
    with tarfile.open(archive) as packed:
        for bits, folder in FOLDERS.items():
            for kind in ("vulkan", "opengl"):
                (places / kind / folder).mkdir(parents=True)
            for name in NAMES:
                (wine / folder / f"{name}.dll").rename(places / "opengl" / folder / f"{name}.dll")
                dll = packed.extractfile(f"dxvk-{version}/{bits}/{name}.dll").read()
                (places / "vulkan" / folder / f"{name}.dll").write_bytes(signed(dll))
    keep_drivers(root)


if __name__ == "__main__":
    main(*sys.argv[1:])

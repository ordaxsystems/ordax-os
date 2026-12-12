#!/usr/bin/env python3
"""Assemble the dispatch-only arm64 proof image (phase 2).

Inputs are the three artifacts the parametrized builders produce
with ``--arch arm64 --allow-planned-arch``:

- kernel ``Image`` (bootstrap/kernel/build.py, cross GCC),
- initramfs.cpio.gz (bootstrap/initramfs/build.py, cross static),
- systemd-bootaa64.efi (boot/esp/build.py, Meson cross file).

Output is a GPT disk image: 256 MiB FAT32 ESP labelled ORDAX-ESP
with ``EFI/BOOT/BOOTAA64.EFI`` + loader entries (serial console
ttyAMA0, the PL011 on QEMU virt) and a 512 MiB ext4 partition
labelled ORDAX, empty on purpose — there is no arm64 rootfs/Surface
yet, so PID 1 reaches its named recovery/rescue path instead of a
faked desktop. The receipt says exactly that: arm64 stays
``planned``, no boot/hardware/physical claim. Phase 3 boots this
image under QEMU virt + AAVMF; phase 4 is real hardware.

Assembly uses mkfs.vfat + mtools (no mount, no sudo) and sgdisk,
the same partition geometry as the owner USB image. Verification
re-parses the GPT and the PE/kernel headers in pure Python.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import arch_profiles as arch  # noqa: E402

SECTOR = 512
ESP_START = 2048                      # 1 MiB alignment, as owner image
ESP_SECTORS = 524288                  # 256 MiB
ORDAX_START = ESP_START + ESP_SECTORS
ORDAX_SECTORS = 1048576               # 512 MiB
TOTAL_SECTORS = ORDAX_START + ORDAX_SECTORS + 2048
EFI_GUID = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
LINUX_GUID = "0fc63daf-8483-4772-8e79-3d69d8477de4"
PE_MACHINE = {"x86_64": 0x8664, "arm64": 0xAA64}


class ImageError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def deterministic_uuid(seed: str, label: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"ordax-arm64-image:{seed}:{label}"))


def loader_entries(profile: dict) -> dict[str, str]:
    """systemd-boot entries; serial first, tty0 last (owns console)."""
    serial = profile["serialConsole"]
    return {
        "loader/loader.conf":
            "default ordax-arm64.conf\ntimeout 1\neditor no\n"
            "console-mode keep\n",
        "loader/entries/ordax-arm64.conf":
            "title OrdaX ARM64 (prova, sem suporte)\n"
            "linux /ordax/vmlinuz\ninitrd /ordax/initrd.gz\n"
            f"options console={serial},115200n8 console=tty0 "
            "quiet loglevel=3 ordax.arch=arm64\n",
        "loader/entries/ordax-arm64-recovery.conf":
            "title OrdaX ARM64 Recovery (prova, sem suporte)\n"
            "linux /ordax/vmlinuz\ninitrd /ordax/initrd.gz\n"
            f"options console={serial},115200n8 console=tty0 "
            "loglevel=7 ordax.mode=recovery ordax.arch=arm64\n",
    }


def esp_layout(profile: dict) -> list[str]:
    return [
        f"EFI/BOOT/{profile['efiFallbackName']}",
        f"EFI/systemd/{profile['systemdBootName']}",
        "loader/loader.conf",
        "loader/entries/ordax-arm64.conf",
        "loader/entries/ordax-arm64-recovery.conf",
        "ordax/vmlinuz",
        "ordax/initrd.gz",
    ]


def esp_directories(profile: dict) -> list[str]:
    """Unique ESP parent directories, shallowest first.

    mmd without -p fails when the parent chain does not exist yet
    (``::EFI/BOOT`` before ``::EFI``) and fails again on a directory
    that already exists, so the layout's repeated parents
    (``loader/entries`` x2, ``ordax`` x2) must be created exactly
    once each, with -p covering the intermediate levels.
    """
    parents = {str(Path(relative).parent)
               for relative in esp_layout(profile)}
    parents.discard(".")
    return sorted(parents, key=lambda p: (p.count("/"), p))


def pe_machine(path: Path) -> int:
    data = path.read_bytes()[:4096]
    if len(data) < 0x40 or data[:2] != b"MZ":
        raise ImageError(f"bootloader is not a PE/EFI image: {path}")
    pe_offset = struct.unpack_from("<I", data, 0x3C)[0]
    if pe_offset + 6 > len(data):
        raise ImageError(f"bootloader PE header out of bounds: {path}")
    if data[pe_offset:pe_offset + 4] != b"PE\0\0":
        raise ImageError(f"bootloader has no PE signature: {path}")
    return struct.unpack_from("<H", data, pe_offset + 4)[0]


def verify_inputs(profile: dict, kernel: Path, initramfs: Path,
                  bootloader: Path) -> dict:
    for label, path in (("kernel", kernel), ("initramfs", initramfs),
                        ("bootloader", bootloader)):
        if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
            raise ImageError(f"{label} input missing or unsafe: {path}")
    machine = pe_machine(bootloader)
    if machine != PE_MACHINE[profile["arch"]]:
        raise ImageError(
            f"bootloader PE machine {machine:#06x} != "
            f"{profile['arch']} ({PE_MACHINE[profile['arch']]:#06x}); "
            "refusing to label another arch as arm64")
    if bootloader.name != profile["systemdBootName"]:
        raise ImageError(
            f"bootloader must be named {profile['systemdBootName']}, "
            f"got {bootloader.name}")
    head = kernel.read_bytes()[:64]
    if profile["arch"] == "arm64" and head[56:60] != b"ARM\x64":
        raise ImageError("kernel lacks the arm64 Image header magic (ARM\\x64)")
    if initramfs.read_bytes()[:2] != b"\x1f\x8b":
        raise ImageError("initramfs is not gzip")
    return {
        name: {"sha256": sha256_file(path), "size": path.stat().st_size}
        for name, path in (("vmlinuz", kernel), ("initrd.gz", initramfs),
                           (profile["systemdBootName"], bootloader))
    }


def run(argv: list[str]) -> None:
    print("+", " ".join(str(a) for a in argv), flush=True)
    try:
        subprocess.run([str(a) for a in argv], check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ImageError(f"command failed: {' '.join(map(str, argv))}") from exc


def require_tools() -> None:
    missing = [name for name in ("mkfs.vfat", "mmd", "mcopy", "sgdisk",
                                 "mkfs.ext4")
               if not shutil.which(name)]
    if missing:
        raise ImageError(
            f"missing image tools {missing} "
            "(CI: dosfstools mtools gdisk e2fsprogs)")


def assemble(profile: dict, kernel: Path, initramfs: Path,
             bootloader: Path, out_dir: Path, source_commit: str) -> dict:
    if profile["arch"] != "arm64":
        raise ImageError("arm64_image assembles the arm64 proof image only")
    inputs = verify_inputs(profile, kernel, initramfs, bootloader)
    require_tools()
    out_dir.mkdir(parents=True, exist_ok=True)
    image_out = out_dir / "ordax-arm64-proof.img"
    receipt_out = out_dir / "ordax-arm64-proof.receipt.json"
    if image_out.exists() or receipt_out.exists():
        raise ImageError("refusing to overwrite an existing arm64 proof image")
    entries = loader_entries(profile)
    with tempfile.TemporaryDirectory(prefix="ordax-arm64-",
                                     dir=out_dir) as temporary:
        work = Path(temporary)
        esp_image, ordax_image, disk_image = (
            work / "esp.img", work / "ordax.img", work / "disk.img")
        for path, size in ((esp_image, ESP_SECTORS * SECTOR),
                           (ordax_image, ORDAX_SECTORS * SECTOR),
                           (disk_image, TOTAL_SECTORS * SECTOR)):
            with path.open("xb") as handle:
                handle.truncate(size)
        run(["mkfs.vfat", "-F", "32", "-n", "ORDAX-ESP",
             "-i", source_commit[:8].upper(), "--invariant", esp_image])
        # Empty ORDAX on purpose: no arm64 rootfs exists yet. PID 1
        # finds the media and takes its named recovery path.
        run(["mkfs.ext4", "-F", "-L", "ORDAX",
             "-U", deterministic_uuid(source_commit, "ordax-ext4"),
             "-m", "0", ordax_image])
        tree = work / "esp-tree"
        files = {
            f"EFI/BOOT/{profile['efiFallbackName']}": bootloader,
            f"EFI/systemd/{profile['systemdBootName']}": bootloader,
            "ordax/vmlinuz": kernel,
            "ordax/initrd.gz": initramfs,
        }
        for relative, source in files.items():
            target = tree / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        for relative, text in entries.items():
            target = tree / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        for directory in esp_directories(profile):
            run(["mmd", "-p", "-i", esp_image, "::" + directory])
        for relative in esp_layout(profile):
            run(["mcopy", "-i", esp_image, tree / relative,
                 "::" + relative])
        run(["sgdisk", "--clear",
             f"--disk-guid={deterministic_uuid(source_commit, 'disk')}",
             f"--new=1:{ESP_START}:+{ESP_SECTORS // 2048}M",
             "--typecode=1:ef00", "--change-name=1:ORDAX-ESP",
             f"--partition-guid=1:{deterministic_uuid(source_commit, 'partition-1')}",
             f"--new=2:{ORDAX_START}:+{ORDAX_SECTORS // 2048}M",
             "--typecode=2:8300", "--change-name=2:ORDAX",
             f"--partition-guid=2:{deterministic_uuid(source_commit, 'partition-2')}",
             disk_image])
        with disk_image.open("r+b") as disk:
            for source, offset in ((esp_image, ESP_START * SECTOR),
                                   (ordax_image, ORDAX_START * SECTOR)):
                disk.seek(offset)
                with source.open("rb") as handle:
                    shutil.copyfileobj(handle, disk, 1024 * 1024)
        os.replace(disk_image, image_out)
    receipt = {
        "$schema": "ordax.arm64-proof-image/1",
        "status": "planned-arch-proof-candidate",
        "arch": "arm64",
        "arch_status": profile["status"],
        "source_commit": source_commit,
        "image": image_out.name,
        "image_size_bytes": image_out.stat().st_size,
        "image_sha256": sha256_file(image_out),
        "esp_layout": esp_layout(profile),
        "inputs": inputs,
        "rootfs_present": False,
        "surface_present": False,
        "boot_proven": False,
        "hardware_proven": False,
        "physical_write_authorized": False,
        "public_release": False,
        "next_proof": "QEMU virt + AAVMF boot markers (phase 3), "
                      "then real UEFI arm64 hardware (phase 4)",
    }
    receipt_out.write_text(json.dumps(receipt, indent=2, sort_keys=True)
                           + "\n", encoding="utf-8")
    return receipt


def parse_gpt(image: Path) -> list[dict]:
    with image.open("rb") as handle:
        handle.seek(SECTOR)
        header = handle.read(SECTOR)
        if header[:8] != b"EFI PART":
            raise ImageError("image has no GPT header")
        entries_lba, count, entry_size = struct.unpack_from("<QII", header, 72)
        handle.seek(entries_lba * SECTOR)
        raw = handle.read(count * entry_size)
    partitions = []
    for index in range(count):
        entry = raw[index * entry_size:(index + 1) * entry_size]
        type_guid = str(uuid.UUID(bytes_le=entry[:16]))
        if type_guid == "00000000-0000-0000-0000-000000000000":
            continue
        first, last = struct.unpack_from("<QQ", entry, 32)
        name = entry[56:128].decode("utf-16-le").rstrip("\0")
        partitions.append({
            "index": len(partitions) + 1, "name": name,
            "type_guid": type_guid, "first_sector": first,
            "sectors": last - first + 1,
        })
    return partitions


def verify(image: Path, receipt_path: Path) -> dict:
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("$schema") != "ordax.arm64-proof-image/1":
        raise ImageError("unexpected arm64 proof receipt schema")
    if receipt.get("boot_proven") is not False or \
            receipt.get("arch_status") != "planned":
        raise ImageError("receipt overclaims arm64 proof")
    if sha256_file(image) != receipt["image_sha256"]:
        raise ImageError("image digest disagrees with receipt")
    partitions = parse_gpt(image)
    expected = [
        {"index": 1, "name": "ORDAX-ESP", "type_guid": EFI_GUID,
         "first_sector": ESP_START, "sectors": ESP_SECTORS},
        {"index": 2, "name": "ORDAX", "type_guid": LINUX_GUID,
         "first_sector": ORDAX_START, "sectors": ORDAX_SECTORS},
    ]
    if partitions != expected:
        raise ImageError(f"GPT layout mismatch: {partitions}")
    return {"status": "verified", "partitions": partitions,
            "boot_proven": False, "arch_status": "planned"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build_parser = sub.add_parser("build")
    build_parser.add_argument("--kernel", type=Path, required=True)
    build_parser.add_argument("--initramfs", type=Path, required=True)
    build_parser.add_argument("--bootloader", type=Path, required=True)
    build_parser.add_argument("--out-dir", type=Path, required=True)
    build_parser.add_argument("--source-commit", required=True)
    build_parser.add_argument("--allow-planned-arch", action="store_true",
                              help="obrigatório: prova dispatch, sem claim")
    verify_parser = sub.add_parser("verify")
    verify_parser.add_argument("--image", type=Path, required=True)
    verify_parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            profile = arch.require_buildable(
                "arm64", what=Path(__file__).name,
                allow_planned=args.allow_planned_arch)
            result = assemble(profile, args.kernel, args.initramfs,
                              args.bootloader, args.out_dir,
                              args.source_commit)
        else:
            result = verify(args.image, args.receipt)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (ImageError, arch.ArchError, OSError, KeyError,
            json.JSONDecodeError) as exc:
        print(f"arm64-image: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Try a new development Base once, and keep it only after it worked.

The Owner image boots `loader/entries/ordax-dev.conf`, a layout the A/B stage,
arm and promotion helpers never recognised: on real devices the new kernel was
downloaded, called ready, and never booted. This is that layout's own path.

  stage    copies kernel and initramfs to the slot that is not in use, writes
           `ordax-dev-next.conf` and asks systemd-boot for it on the next start
           only (LoaderEntryOneShot). The default entry is not touched: a Base
           that does not start is gone at the next power cycle.
  promote  run on that trial boot once the desktop is healthy: the default entry
           now points at the new slot. The recovery entry stays on the old one.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys

HERE = Path(__file__).resolve().parent
CURRENT = Path("loader/entries/ordax-dev.conf")
NEXT = Path("loader/entries/ordax-dev-next.conf")
FS_IOC_GETFLAGS, FS_IOC_SETFLAGS, FS_IMMUTABLE_FL = 0x80086601, 0x40086602, 0x10
ONE_SHOT = "LoaderEntryOneShot-4a67b082-0a4c-41cf-b6c7-440b29bb8c4f"
SHA40 = re.compile(r"[0-9a-f]{40}")
SPARE_BYTES = 8 * 1024 * 1024


class OwnerBootError(RuntimeError):
    pass


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"ordax_owner_boot_{name}", HERE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_entry(path: Path) -> dict[str, str]:
    if path.is_symlink() or not path.is_file():
        raise OwnerBootError(f"{path.name} is missing or unsafe")
    values = dict(line.strip().split(None, 1) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    if not {"title", "linux", "initrd", "options"} <= set(values):
        raise OwnerBootError(f"{path.name} is incomplete")
    return values


def slot_of(entry: dict[str, str]) -> str:
    slots = [item.split("=", 1)[1] for item in entry["options"].split() if item.startswith("ordax.base_slot=")]
    if len(slots) != 1 or slots[0] not in {"a", "b"}:
        raise OwnerBootError("the entry in use names no single slot")
    return slots[0]


def entry_for(current: dict[str, str], slot: str, candidate: str | None = None) -> str:
    options = [item for item in current["options"].split()
               if not item.startswith(("ordax.base_slot=", "ordax.base_candidate="))]
    options.append(f"ordax.base_slot={slot}")
    if candidate:
        options.append(f"ordax.base_candidate={candidate}")
    title = current["title"] + (" (ensaio)" if candidate else "")
    return (f"title {title}\nlinux /ordax/base/{slot}/vmlinuz\ninitrd /ordax/base/{slot}/initrd.gz\n"
            f"options {' '.join(options)}\n")


def publish(target: Path, data: bytes) -> None:
    """Write beside, read back, then rename: the old file stands until then."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".new")
    with temporary.open("wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    if temporary.read_bytes() != data:
        temporary.unlink()
        raise OwnerBootError(f"{target.name} was not written correctly")
    os.replace(temporary, target)
    descriptor = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def stage(esp: Path, candidate: Path, manifest: dict, sha: str) -> str:
    current = read_entry(esp / CURRENT)
    slot = "b" if slot_of(current) == "a" else "a"
    files = {}
    for key, name in (("kernel", "vmlinuz"), ("initramfs", "initrd.gz")):
        data = (candidate / manifest[key]["name"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != manifest[key]["sha256"]:
            raise OwnerBootError(f"candidate {name} differs from its manifest")
        files[esp / "ordax/base" / slot / name] = data
    needed = sum(len(data) for data in files.values()) + SPARE_BYTES
    if shutil.disk_usage(esp).free < needed:
        raise OwnerBootError("not enough room in the boot partition")
    for path, data in files.items():
        publish(path, data)
    publish(esp / NEXT, entry_for(current, slot, sha).encode("utf-8"))
    return slot


def let_change(variable: Path) -> None:
    """Linux keeps a firmware variable that already exists from being written by
    accident: a second request before the restart has to say that it means it."""
    try:
        descriptor = os.open(variable, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return
    try:
        flags = struct.unpack("i", fcntl.ioctl(descriptor, FS_IOC_GETFLAGS, bytes(4)))[0]
        if flags & FS_IMMUTABLE_FL:
            fcntl.ioctl(descriptor, FS_IOC_SETFLAGS, struct.pack("i", flags & ~FS_IMMUTABLE_FL))
    finally:
        os.close(descriptor)


def ask_once(efivars: Path) -> None:
    payload = struct.pack("<I", 7) + (NEXT.name + "\0").encode("utf-16-le")
    let_change(efivars / ONE_SHOT)
    descriptor = os.open(efivars / ONE_SHOT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        if os.write(descriptor, payload) != len(payload):
            raise OwnerBootError("the one-time choice was not written whole")
    finally:
        os.close(descriptor)


def promote(esp: Path, cmdline: str, sha: str) -> str:
    words = cmdline.split()
    if words.count(f"ordax.base_candidate={sha}") != 1:
        raise OwnerBootError("this start is not the trial of that Base")
    trial = read_entry(esp / NEXT)
    slot = slot_of(trial)
    if f"ordax.base_slot={slot}" not in words or f"ordax.base_candidate={sha}" not in trial["options"].split():
        raise OwnerBootError("the trial entry is not the one that started")
    publish(esp / CURRENT, entry_for(read_entry(esp / CURRENT), slot).encode("utf-8"))
    (esp / NEXT).unlink()
    return slot


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("stage", "promote"))
    parser.add_argument("--root-source", type=Path, required=True)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--requested-source-commit", required=True)
    parser.add_argument("--mount-root", type=Path, required=True)
    parser.add_argument("--efivars", type=Path, default=Path("/sys/firmware/efi/efivars"))
    parser.add_argument("--mounts", type=Path, default=Path("/proc/self/mounts"))
    args = parser.parse_args()
    sha = args.source_commit
    readonly = _load("esp_readonly")
    try:
        if not SHA40.fullmatch(sha) or not SHA40.fullmatch(args.requested_source_commit):
            raise OwnerBootError("invalid Base identity")
        candidate = args.candidate_root / sha
        manifest = _load("dev_channel").verify_materialized(candidate, sha) if args.action == "stage" else {}
        device = _load("esp_discovery").discover_esp(root_source=args.root_source)["esp_device"]
        if args.mount_root.is_symlink():
            raise OwnerBootError("mountpoint is unsafe")
        args.mount_root.mkdir(parents=True, exist_ok=True)
        if os.path.ismount(args.mount_root):
            raise OwnerBootError("mountpoint is already in use")
        # A read-only check cut short can leave the partition mounted under a
        # /run that a later desktop covered. The kernel refuses a second mount
        # with another mode, but not the same mode turned writable.
        shared = str(device) in {line.split(" ", 1)[0] for line in args.mounts.read_text(encoding="utf-8").splitlines()}
        run = readonly._run_mount_command
        run(["/bin/mount", "-t", "vfat", "-o", f"{'ro' if shared else 'rw'},nosuid,nodev,noexec",
             str(device), str(args.mount_root)], "ESP mount")
        try:
            if shared:
                run(["/bin/mount", "-o", "remount,rw,nosuid,nodev,noexec", str(args.mount_root)], "ESP remount")
            if args.action == "stage":
                slot = stage(args.mount_root, candidate, manifest, sha)
            else:
                slot = promote(args.mount_root, Path("/proc/cmdline").read_text(encoding="utf-8"), sha)
        finally:
            os.sync()
            if shared:
                run(["/bin/mount", "-o", "remount,ro,nosuid,nodev,noexec", str(args.mount_root)], "ESP release")
            run(["/bin/umount", str(args.mount_root)], "ESP unmount")
        if args.action == "stage":
            ask_once(args.efivars)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"dev-owner-boot: ERROR: {exc}", file=sys.stderr)
        return 1
    done = args.action == "promote"
    print(json.dumps({
        "$schema": "prototype-ordax.dev-owner-boot/1", "status": "promoted" if done else "armed",
        "source_commit": sha, "requested_source_commit": args.requested_source_commit, "slot": slot,
        "health_verified": done, "postflight_verified": done, "reboot_requested": False,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

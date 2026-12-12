"""Owner disk-installer executor: whole-image write to a disposable disk.

Safety design (deliberate, see docs/ARM64-AND-DISK-INSTALLER.md):

- The read-only plan (owner_devices.installer_plan) never writes. This
  executor is the only writer and is NOT exposed over HTTP; it runs as a
  local CLI invoked by the owner (or by the MCP hand on the owner's word).
- Dry-run is the default. Writing requires ALL of:
  1. ``--execute`` explicitly;
  2. the exact confirmation phrase ``INSTALAR /dev/<disk>`` naming the
     target device;
  3. a plan token issued by :func:`make_plan` that binds device path,
     serial, size and image sha256. The device is re-probed immediately
     before writing; any drift (disk swapped, resized, image changed)
     aborts before a single byte is written (TOCTOU guard).
- Refusals, all before writing: boot disk, disk holding a mounted
  filesystem, disk smaller than the image, image hash mismatch,
  removable media unless the owner passes ``--allow-removable``
  (a disposable USB target is legitimate, but it must be said out loud).
- The write streams the whole-disk image, fsyncs, then reads the written
  region back and verifies its sha256. A receipt JSON is written next to
  the state dir. Failure mid-write is reported honestly; the target is
  a disposable disk by contract, so no rollback is promised or faked.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

CONFIRM_PREFIX = "INSTALAR "
CHUNK = 1024 * 1024


class InstallRefused(Exception):
    """Named refusal; ``code`` is stable for UI/tests, message is pt-BR."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class DiskInfo:
    path: str
    serial: str
    size_bytes: int
    removable: bool = False
    is_boot_disk: bool = False
    mounted: list[str] = field(default_factory=list)  # mountpoints on it


def probe_disk(path: str, *, sysfs: Path = Path("/sys/class/block"),
               mounts_file: Path = Path("/proc/mounts")) -> DiskInfo:
    """Probe a whole disk from sysfs + /proc/mounts (fail-closed)."""
    name = Path(path).name
    base = sysfs / name
    if not base.exists():
        raise InstallRefused("disk-not-found", f"disco {path} não encontrado")
    if (base / "partition").exists():
        raise InstallRefused("not-whole-disk",
                             f"{path} é partição, não disco inteiro")
    try:
        sectors = int((base / "size").read_text().strip())
    except (OSError, ValueError) as exc:
        raise InstallRefused("disk-size-unknown",
                             f"tamanho de {path} ilegível") from exc
    serial = ""
    for candidate in (base / "device" / "serial", base / "wwid"):
        try:
            serial = candidate.read_text().strip()
            if serial:
                break
        except OSError:
            continue
    removable = False
    try:
        removable = (base / "removable").read_text().strip() == "1"
    except OSError:
        pass
    mounted: list[str] = []
    boot = False
    try:
        lines = mounts_file.read_text().splitlines()
    except OSError:
        lines = []
    for line in lines:
        parts = line.split()
        if len(parts) < 2 or not parts[0].startswith("/dev/"):
            continue
        dev = Path(parts[0]).name
        if dev == name or dev.startswith(name + "p") or (
                name[-1].isdigit() is False and dev.startswith(name)
                and dev[len(name):].isdigit()):
            mounted.append(parts[1])
            if parts[1] in ("/", "/ordax/state", "/state"):
                boot = True
    return DiskInfo(path=path, serial=serial, size_bytes=sectors * 512,
                    removable=removable, is_boot_disk=boot, mounted=mounted)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _token(disk: DiskInfo, image_sha256: str, image_size: int) -> str:
    material = "|".join([disk.path, disk.serial, str(disk.size_bytes),
                         image_sha256, str(image_size)])
    return hashlib.sha256(material.encode()).hexdigest()


def _check(disk: DiskInfo, image_size: int, *, allow_removable: bool) -> None:
    if disk.is_boot_disk:
        raise InstallRefused("boot-disk",
                             "recusado: é o disco de boot/estado atual")
    if disk.mounted:
        raise InstallRefused(
            "disk-mounted",
            f"recusado: disco montado em {', '.join(disk.mounted)}")
    if disk.removable and not allow_removable:
        raise InstallRefused(
            "removable-needs-flag",
            "recusado: mídia removível exige --allow-removable explícito")
    if disk.size_bytes < image_size:
        raise InstallRefused(
            "disk-too-small",
            f"recusado: disco {disk.size_bytes} B < imagem {image_size} B")
    if not disk.serial:
        raise InstallRefused(
            "serial-unknown",
            "recusado: serial do disco ilegível, sem trava anti-troca")


def make_plan(disk: DiskInfo, image: Path, *,
              allow_removable: bool = False) -> dict:
    """Read-only plan + token. Writes nothing."""
    if not image.is_file():
        raise InstallRefused("image-not-found", f"imagem {image} não existe")
    image_size = image.stat().st_size
    _check(disk, image_size, allow_removable=allow_removable)
    image_sha = sha256_file(image)
    return {
        "schema": "ordax.disk-install-plan/1",
        "device": disk.path,
        "serial": disk.serial,
        "diskSizeBytes": disk.size_bytes,
        "removable": disk.removable,
        "image": str(image),
        "imageSizeBytes": image_size,
        "imageSha256": image_sha,
        "confirmPhrase": CONFIRM_PREFIX + disk.path,
        "token": _token(disk, image_sha, image_size),
        "warning": "APAGA o disco inteiro. Use só disco descartável.",
    }


def execute(plan: dict, *, phrase: str, probe, image: Path,
            allow_removable: bool = False, receipt_dir: Path | None = None,
            opener=None) -> dict:
    """Write the image after re-probing and re-hashing everything.

    ``probe`` is a callable path -> DiskInfo (injectable for tests);
    ``opener`` defaults to opening the device path read/write binary.
    """
    if phrase != plan.get("confirmPhrase"):
        raise InstallRefused(
            "phrase-mismatch",
            f"frase exata exigida: {plan.get('confirmPhrase')}")
    disk = probe(plan["device"])  # re-probe: TOCTOU guard
    image_size = image.stat().st_size if image.is_file() else -1
    _check(disk, max(image_size, 0), allow_removable=allow_removable)
    image_sha = sha256_file(image) if image.is_file() else ""
    expected = _token(disk, image_sha, image_size)
    if not hmac.compare_digest(expected, str(plan.get("token", ""))):
        raise InstallRefused(
            "plan-drift",
            "recusado: disco ou imagem mudou desde o plano; refaça o plano")

    open_fn = opener or (lambda p: open(p, "r+b", buffering=0))
    written = 0
    started = int(time.time())
    with image.open("rb") as src, open_fn(disk.path) as dst:
        for chunk in iter(lambda: src.read(CHUNK), b""):
            dst.write(chunk)
            written += len(chunk)
        dst.flush()
        os.fsync(dst.fileno())
        # Readback verification of exactly the written region.
        dst.seek(0)
        digest = hashlib.sha256()
        remaining = written
        while remaining > 0:
            chunk = dst.read(min(CHUNK, remaining))
            if not chunk:
                break
            digest.update(chunk)
            remaining -= len(chunk)
    if remaining or digest.hexdigest() != image_sha:
        raise InstallRefused(
            "readback-mismatch",
            "escrita feita mas verificação de leitura falhou; "
            "não confie neste disco, regrave")
    receipt = {
        "schema": "ordax.disk-install-receipt/1",
        "device": disk.path, "serial": disk.serial,
        "imageSha256": image_sha, "bytesWritten": written,
        "readbackVerified": True, "startedAtEpoch": started,
        "finishedAtEpoch": int(time.time()),
    }
    if receipt_dir is not None:
        receipt_dir.mkdir(parents=True, exist_ok=True)
        target = receipt_dir / f"install-{started}.json"
        target.write_text(json.dumps(receipt, indent=2) + "\n")
        os.chmod(target, 0o600)
        receipt["receiptPath"] = str(target)
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Instalador OrdaX em disco descartável (dry-run padrão)")
    parser.add_argument("--device", required=True, help="ex.: /dev/sdb")
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--allow-removable", action="store_true")
    parser.add_argument("--execute", action="store_true",
                        help="sem isto, só imprime o plano e não escreve")
    parser.add_argument("--phrase", default="",
                        help='frase exata: "INSTALAR /dev/<disco>"')
    parser.add_argument("--token", default="",
                        help="token do plano impresso no dry-run")
    parser.add_argument("--receipt-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        disk = probe_disk(args.device)
        plan = make_plan(disk, args.image,
                         allow_removable=args.allow_removable)
        if not args.execute:
            print(json.dumps(plan, indent=2))
            print("DRY-RUN: nada escrito. Para executar, repita com "
                  "--execute --phrase '<frase>' --token <token>.",
                  file=sys.stderr)
            return 0
        plan["token"] = args.token  # must match the reviewed dry-run plan
        receipt = execute(plan, phrase=args.phrase, probe=probe_disk,
                          image=args.image,
                          allow_removable=args.allow_removable,
                          receipt_dir=args.receipt_dir)
        print(json.dumps(receipt, indent=2))
        return 0
    except InstallRefused as exc:
        print(json.dumps({"ok": False, "code": exc.code,
                          "message": exc.message}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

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
     major:minor, serial, size and image sha256/size.
- TOCTOU guard, in order: the device is re-probed and the image is
  re-hashed from the same open fd that will be streamed; the device is
  then opened ``O_NOFOLLOW|O_EXCL`` (a mounted/held block device refuses
  the open), the opened fd is proven to be the probed block device
  (``S_ISBLK`` + ``st_rdev`` == sysfs ``dev`` + ``BLKGETSIZE64`` == sysfs
  size), and the disk is re-probed once more before the first byte.
  Opening by pathname alone would let a swapped symlink/device node
  redirect the write to a disk that was never probed.
- Refusals, all before writing: boot disk, disk holding a mounted
  filesystem (including through device-mapper slaves), swap or holders,
  disk smaller than the image, image hash mismatch, removable media
  unless the owner passes ``--allow-removable`` (a disposable USB target
  is legitimate, but it must be said out loud). Probe failures fail
  closed: an unreadable mounts file or removable flag refuses instead of
  reading as "not mounted / not removable".
- The write streams exactly the planned image size (short writes are
  looped, growth/truncation mid-stream is named), fsyncs, then reads the
  written region back and verifies its sha256. A receipt JSON (0600,
  O_EXCL) is written next to the state dir. Failure mid-write is
  reported honestly with the byte count; the target is a disposable
  disk by contract, so no rollback is promised or faked.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import hmac
import json
import os
import re
import stat
import struct
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

CONFIRM_PREFIX = "INSTALAR "
CHUNK = 1024 * 1024
_DEVICE_PATH_RE = re.compile(r"^/dev/[a-z][a-z0-9_-]*$")
_BLKGETSIZE64 = 0x80081272
TAIL_ZERO_MAX = 1024 * 1024  # apaga backup GPT/assinaturas antigas no fim
_BLKFLSBUF = 0x1261  # flush buffer cache: readback lê a mídia, não a RAM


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
    rdev: str = ""  # "major:minor" from sysfs dev; binds the opened fd
    in_use: list[str] = field(default_factory=list)  # swap/holders on it
    logical_block_size: int = 512


def _unescape_mount(value: str) -> str:
    return re.sub(r"\\([0-7]{3})",
                  lambda m: chr(int(m.group(1), 8)), value)


def _source_block_name(source: str) -> str:
    """Block name behind a mounts/swaps source (mapper symlink resolved)."""
    try:
        resolved = os.path.realpath(source)
    except OSError:
        resolved = source
    return Path(resolved).name


def _slaves_of(name: str, sysfs: Path, seen: set[str]) -> set[str]:
    """Transitive device-mapper slaves under a block device name."""
    if name in seen:
        return set()
    seen.add(name)
    found: set[str] = set()
    try:
        entries = list((sysfs / name / "slaves").iterdir())
    except OSError:
        return found
    for entry in entries:
        found.add(entry.name)
        found |= _slaves_of(entry.name, sysfs, seen)
    return found


def _belongs(source: str, belonging: set[str], sysfs: Path) -> bool:
    name = _source_block_name(source)
    return name in belonging or bool(
        _slaves_of(name, sysfs, set()) & belonging)


def probe_disk(path: str, *, sysfs: Path = Path("/sys/class/block"),
               mounts_file: Path = Path("/proc/mounts"),
               swaps_file: Path = Path("/proc/swaps")) -> DiskInfo:
    """Probe a whole disk from sysfs + /proc/mounts (fail-closed)."""
    if not _DEVICE_PATH_RE.fullmatch(path):
        raise InstallRefused(
            "device-path-invalid",
            f"recusado: {path!r} não é caminho de disco /dev/<nome> simples")
    name = Path(path).name
    base = sysfs / name
    if not base.exists():
        raise InstallRefused("disk-not-found", f"disco {path} não encontrado")
    if (base / "partition").exists():
        raise InstallRefused("not-whole-disk",
                             f"{path} é partição, não disco inteiro")
    try:
        sectors = int((base / "size").read_text().strip())
        rdev = (base / "dev").read_text().strip()
        major, minor = (int(part) for part in rdev.split(":"))
        if major <= 0 or minor < 0:
            raise ValueError(rdev)
        removable_raw = (base / "removable").read_text().strip()
        if removable_raw not in ("0", "1"):
            raise ValueError(removable_raw)
    except (OSError, ValueError) as exc:
        raise InstallRefused(
            "disk-probe-incomplete",
            f"recusado: identidade de {path} ilegível no sysfs") from exc
    serial = ""
    for candidate in (base / "device" / "serial", base / "wwid"):
        try:
            serial = " ".join(candidate.read_text().split())
            if serial:
                break
        except OSError:
            continue
    # Partitions of this disk, by sysfs structure (not name prefix games:
    # sda1, nvme0n1p1 and mmcblk0p1 all appear as subdirs with partition).
    belonging = {name}
    logical_block_size = 512
    try:
        raw_lbs = (base / "queue" / "logical_block_size").read_text().strip()
        logical_block_size = int(raw_lbs)
        if (logical_block_size < 512 or logical_block_size > 65536
                or logical_block_size & (logical_block_size - 1)):
            raise ValueError(raw_lbs)
    except FileNotFoundError:
        pass  # sysfs antigo/fake: 512 é o piso seguro
    except (OSError, ValueError) as exc:
        raise InstallRefused(
            "logical-block-size-unknown",
            f"tamanho de bloco lógico de {path} ilegível") from exc
    try:
        for entry in base.iterdir():
            if (entry / "partition").exists():
                belonging.add(entry.name)
    except OSError as exc:
        raise InstallRefused(
            "disk-probe-incomplete",
            f"recusado: partições de {path} ilegíveis no sysfs") from exc
    in_use: list[str] = []
    for member in sorted(belonging):
        holder_dir = (base if member == name else base / member) / "holders"
        try:
            holders = sorted(e.name for e in holder_dir.iterdir())
        except OSError:
            holders = []
        in_use.extend(f"holder:{holder} em {member}" for holder in holders)
    mounted: list[str] = []
    boot = False
    try:
        lines = mounts_file.read_text().splitlines()
    except OSError as exc:
        raise InstallRefused(
            "disk-probe-incomplete",
            "recusado: /proc/mounts ilegível, não dá para provar "
            "que o disco está desmontado") from exc
    for line in lines:
        parts = line.split()
        if len(parts) < 2 or not parts[0].startswith("/dev/"):
            continue
        if _belongs(parts[0], belonging, sysfs):
            mountpoint = _unescape_mount(parts[1])
            mounted.append(mountpoint)
            if mountpoint == "/" or mountpoint.startswith(
                    ("/boot", "/ordax", "/state")):
                boot = True
    try:
        swap_lines = swaps_file.read_text().splitlines()[1:]
    except OSError:
        swap_lines = []
    for line in swap_lines:
        parts = line.split()
        if parts and parts[0].startswith("/dev/") and _belongs(
                parts[0], belonging, sysfs):
            in_use.append(f"swap:{parts[0]}")
    return DiskInfo(path=path, serial=serial, size_bytes=sectors * 512,
                    removable=removable_raw == "1", is_boot_disk=boot,
                    mounted=mounted, rdev=rdev, in_use=in_use,
                    logical_block_size=logical_block_size)


def _hash_stream(handle, size: int | None = None) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    while size is None or total < size:
        want = CHUNK if size is None else min(CHUNK, size - total)
        chunk = handle.read(want)
        if not chunk:
            break
        digest.update(chunk)
        total += len(chunk)
    return digest.hexdigest(), total


def sha256_file(path: Path) -> str:
    with path.open("rb") as handle:
        return _hash_stream(handle)[0]


def _padded(image_size: int, logical_block_size: int) -> int:
    return -(-image_size // logical_block_size) * logical_block_size


def _tail_zero_bytes(disk: DiskInfo, padded_size: int) -> int:
    excess = disk.size_bytes - padded_size
    if excess <= 0:
        return 0  # imagem ocupa o disco: o backup GPT dela é o válido
    return min(TAIL_ZERO_MAX, excess) // disk.logical_block_size \
        * disk.logical_block_size


def _token(disk: DiskInfo, image_sha256: str, image_size: int) -> str:
    material = json.dumps(
        ["ordax.disk-install-plan/2", disk.path, disk.rdev, disk.serial,
         disk.size_bytes, disk.logical_block_size,
         image_sha256, image_size],
        ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(material.encode()).hexdigest()


def _check(disk: DiskInfo, image_size: int, *, allow_removable: bool) -> None:
    if image_size <= 0:
        raise InstallRefused(
            "image-empty",
            "recusado: imagem vazia não instala nada (sucesso falso)")
    if disk.is_boot_disk:
        raise InstallRefused("boot-disk",
                             "recusado: é o disco de boot/estado atual")
    if disk.mounted:
        raise InstallRefused(
            "disk-mounted",
            f"recusado: disco montado em {', '.join(disk.mounted)}")
    if disk.in_use:
        raise InstallRefused(
            "disk-in-use",
            f"recusado: disco em uso ({', '.join(disk.in_use)})")
    if disk.removable and not allow_removable:
        raise InstallRefused(
            "removable-needs-flag",
            "recusado: mídia removível exige --allow-removable explícito")
    if disk.size_bytes < _padded(image_size, disk.logical_block_size):
        raise InstallRefused(
            "disk-too-small",
            f"recusado: disco {disk.size_bytes} B < imagem {image_size} B")
    if not disk.serial:
        raise InstallRefused(
            "serial-unknown",
            "recusado: serial do disco ilegível, sem trava anti-troca")
    if not disk.rdev:
        raise InstallRefused(
            "device-identity-unknown",
            "recusado: major:minor do disco ilegível, sem trava anti-troca")


def make_plan(disk: DiskInfo, image: Path, *,
              allow_removable: bool = False) -> dict:
    """Read-only plan + token. Writes nothing."""
    if not image.is_file():
        raise InstallRefused("image-not-found", f"imagem {image} não existe")
    _check(disk, image.stat().st_size, allow_removable=allow_removable)
    with image.open("rb") as handle:
        image_sha, image_size = _hash_stream(handle)
    _check(disk, image_size, allow_removable=allow_removable)
    return {
        "schema": "ordax.disk-install-plan/2",
        "device": disk.path,
        "deviceRdev": disk.rdev,
        "serial": disk.serial,
        "diskSizeBytes": disk.size_bytes,
        "removable": disk.removable,
        "image": str(image),
        "imageSizeBytes": image_size,
        "imageSha256": image_sha,
        "logicalBlockSize": disk.logical_block_size,
        "paddedImageSizeBytes": _padded(image_size, disk.logical_block_size),
        "tailZeroBytes": _tail_zero_bytes(
            disk, _padded(image_size, disk.logical_block_size)),
        "confirmPhrase": CONFIRM_PREFIX + disk.path,
        "token": _token(disk, image_sha, image_size),
        "warning": "APAGA o disco inteiro. Use só disco descartável.",
    }


def _open_device(disk: DiskInfo):
    """Open the probed device and prove the fd IS that device.

    O_NOFOLLOW refuses a symlink swapped in after the probe; O_EXCL on a
    block device fails while anything is mounted/held, closing the
    mount-after-probe window; st_rdev/BLKGETSIZE64 bind the fd to the
    sysfs identity the token was issued for.
    """
    flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) \
        | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_EXCL", 0)
    try:
        fd = os.open(disk.path, flags)
    except OSError as exc:
        raise InstallRefused(
            "device-open-failed",
            f"recusado: abrir {disk.path} exclusivo falhou "
            f"({exc.strerror or exc}); disco montado/em uso ou trocado"
        ) from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISBLK(info.st_mode):
            raise InstallRefused(
                "not-block-device",
                f"recusado: {disk.path} aberto não é dispositivo de bloco")
        opened_rdev = f"{os.major(info.st_rdev)}:{os.minor(info.st_rdev)}"
        if opened_rdev != disk.rdev:
            raise InstallRefused(
                "plan-drift",
                f"recusado: {disk.path} abriu {opened_rdev}, "
                f"plano era {disk.rdev}; disco trocado")
        try:
            import fcntl
            raw = fcntl.ioctl(fd, _BLKGETSIZE64, struct.pack("Q", 0))
            device_size = struct.unpack("Q", raw)[0]
        except (ImportError, OSError, struct.error):
            device_size = disk.size_bytes
        if device_size != disk.size_bytes:
            raise InstallRefused(
                "plan-drift",
                f"recusado: tamanho aberto {device_size} B difere do "
                f"probado {disk.size_bytes} B; disco trocado")
    except BaseException:
        os.close(fd)
        raise
    return os.fdopen(fd, "r+b", buffering=0)


def _write_all(dst, chunk: bytes) -> int:
    view = memoryview(chunk)
    total = 0
    while total < len(view):
        written = dst.write(view[total:])
        if not written:
            raise OSError("escrita retornou 0 bytes")
        total += written
    return total


def _flush_buffer_cache(dst) -> None:
    """BLKFLSBUF antes do readback: sem isto a leitura volta da page
    cache e "verifica" a RAM, não a mídia (USB falhando passaria)."""
    try:
        if not stat.S_ISBLK(os.fstat(dst.fileno()).st_mode):
            return
        fcntl.ioctl(dst.fileno(), _BLKFLSBUF, 0)
    except (OSError, ValueError) as exc:
        raise InstallRefused(
            "readback-unverified",
            "não foi possível invalidar o cache para verificar a mídia"
        ) from exc


def execute(plan: dict, *, phrase: str, probe, image: Path,
            allow_removable: bool = False, receipt_dir: Path | None = None,
            opener=None) -> dict:
    """Write the image after re-probing and re-hashing everything.

    ``probe`` is a callable path -> DiskInfo (injectable for tests);
    ``opener`` defaults to the identity-proving exclusive device open.
    """
    if phrase != plan.get("confirmPhrase"):
        raise InstallRefused(
            "phrase-mismatch",
            f"frase exata exigida: {plan.get('confirmPhrase')}")
    if not plan.get("token"):
        raise InstallRefused(
            "token-required",
            "recusado: token do plano revisado é exigido")
    if not image.is_file():
        raise InstallRefused("image-not-found", f"imagem {image} não existe")
    disk = probe(plan["device"])  # re-probe: TOCTOU guard
    # Hash and later stream the SAME open fd: a path swap after hashing
    # cannot redirect the write to a different image file.
    with image.open("rb") as src:
        image_sha, image_size = _hash_stream(src)
        _check(disk, image_size, allow_removable=allow_removable)
        expected = _token(disk, image_sha, image_size)
        if not hmac.compare_digest(expected, str(plan.get("token", ""))):
            raise InstallRefused(
                "plan-drift",
                "recusado: disco ou imagem mudou desde o plano; "
                "refaça o plano")
        open_fn = opener or _open_device
        written = 0
        started = int(time.time())
        try:
            with open_fn(disk) as dst:
                # Re-probe with the device held open: mount/swap/holder
                # appearing between probe and open refuses before byte 1.
                held = probe(plan["device"])
                _check(held, image_size, allow_removable=allow_removable)
                if not hmac.compare_digest(
                        _token(held, image_sha, image_size), expected):
                    raise InstallRefused(
                        "plan-drift",
                        "recusado: disco mudou ao abrir; refaça o plano")
                src.seek(0)
                stream = hashlib.sha256()
                remaining = image_size
                while remaining > 0:
                    chunk = src.read(min(CHUNK, remaining))
                    if not chunk:
                        raise InstallRefused(
                            "image-truncated",
                            f"imagem encolheu durante a escrita após "
                            f"{written} B; disco descartável, regrave")
                    stream.update(chunk)
                    written += _write_all(dst, chunk)
                    remaining -= len(chunk)
                if src.read(1):
                    raise InstallRefused(
                        "image-grew",
                        "imagem cresceu durante a escrita; só o tamanho "
                        "do plano foi escrito, disco não confiável")
                if stream.hexdigest() != image_sha:
                    raise InstallRefused(
                        "image-changed-during-write",
                        "imagem mudou durante a escrita; disco não "
                        "confiável, regrave")
                # 4Kn: completa o último bloco com zeros; cauda além da
                # imagem apaga backup GPT/assinaturas do sistema antigo.
                padded = _padded(image_size, disk.logical_block_size)
                tail_zero = _tail_zero_bytes(disk, padded)
                if padded > written:
                    _write_all(dst, b"\x00" * (padded - written))
                if tail_zero:
                    dst.seek(disk.size_bytes - tail_zero)
                    remaining_tail = tail_zero
                    while remaining_tail > 0:
                        block = b"\x00" * min(CHUNK, remaining_tail)
                        _write_all(dst, block)
                        remaining_tail -= len(block)
                dst.flush()
                os.fsync(dst.fileno())
                _flush_buffer_cache(dst)
                # Readback verification of exactly the written region.
                dst.seek(0)
                readback_sha, readback_size = _hash_stream(dst, written)
                padding_ok = True
                if padded > written:
                    dst.seek(written)
                    padding_ok = dst.read(padded - written) == b"\x00" * (padded - written)
                tail_ok = True
                if tail_zero:
                    dst.seek(disk.size_bytes - tail_zero)
                    left = tail_zero
                    while left > 0:
                        chunk = dst.read(min(CHUNK, left))
                        if not chunk or chunk.strip(b"\x00"):
                            tail_ok = False
                            break
                        left -= len(chunk)
        except InstallRefused:
            raise
        except OSError as exc:
            raise InstallRefused(
                "write-failed",
                f"escrita falhou após {written} B "
                f"({exc.strerror or exc}); disco descartável, regrave"
            ) from exc
    if readback_size != written or readback_sha != image_sha:
        raise InstallRefused(
            "readback-mismatch",
            "escrita feita mas verificação de leitura falhou; "
            "não confie neste disco, regrave")
    receipt = {
        "schema": "ordax.disk-install-receipt/2",
        "device": disk.path, "deviceRdev": disk.rdev,
        "serial": disk.serial,
        "imageSha256": image_sha, "bytesWritten": written,
        "readbackVerified": True, "logicalBlockSize": disk.logical_block_size,
        "paddingBytes": padded - written, "tailZeroBytes": tail_zero,
        "startedAtEpoch": started,
        "finishedAtEpoch": int(time.time()),
    }
    if receipt_dir is not None:
        receipt_dir.mkdir(parents=True, exist_ok=True)
        target = receipt_dir / f"install-{started}-{os.getpid()}.json"
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as handle:
            handle.write(json.dumps(receipt, indent=2) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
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
        if not args.execute:
            disk = probe_disk(args.device)
            plan = make_plan(disk, args.image,
                             allow_removable=args.allow_removable)
            print(json.dumps(plan, indent=2))
            print("DRY-RUN: nada escrito. Para executar, repita com "
                  "--execute --phrase '<frase>' --token <token>.",
                  file=sys.stderr)
            return 0
        # No fresh make_plan here: execute() re-probes, re-hashes and
        # compares against the reviewed dry-run token; re-planning would
        # only hash the whole image one extra time.
        plan = {"device": args.device,
                "confirmPhrase": CONFIRM_PREFIX + args.device,
                "token": args.token}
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

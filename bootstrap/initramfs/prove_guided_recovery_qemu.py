#!/usr/bin/env python3
"""QEMU proof for the guided-recovery rescue path (issue #2005).

Direct-kernel proof: it boots the REAL fixed initramfs (the capsule
built by bootstrap/initramfs/build.py, which embeds the canonical
guided-recovery flow as /sbin/ordax-guided-recovery) against a
synthetic, disposable two-partition USB disk whose ORDAX ext4 carries
ONE named, host-verified metadata corruption:

    gdesc0-checksum-flip -- the bg_checksum field of group descriptor
    0 is XORed with 0xFFFF after a clean mke2fs. blkid still proves
    LABEL="ORDAX" / TYPE="ext4" (media identity intact), while the
    kernel's read-only mount probe must refuse the filesystem
    (metadata_csum group-descriptor verification), which is exactly
    the owner-development discovery branch that lands in rescue()
    with ORDAX_ROOT_PROBE_FAILED=1.

The proof then requires, on the serial log, that rescue() ran the
EMBEDDED guided flow, that the flow failed closed and named at
`detectado` (PID 1 provisions only ORDAX_GR_DEVICE; the backup input
is absent by construction in this scenario), and that the maintenance
shell followed. Host-side, both partition regions of the disposable
disk must be byte-identical before and after the boot: the damaged
device is never written. This proves slices (1) and (2) of the
guided-recovery QEMU matrix -- named corruption in, rescue + embedded
flow + fail-closed diagnosis out, zero writes.

Slices (3) and (4) live in the same script as opt-in scenarios
(--scenario field-kit / field-kit-power-loss): a second disposable
GPT disk (the field kit: vfat ORDAX-KIT carrying bundle, release
agent, trust anchor and diagnostics, plus an empty ext4
ORDAX-BACKUP) and a bidirectional serial console
(-serial unix:...,server,nowait) whose driver performs the exact
operator procedure at the rescue shell -- identify the kit by
blkid label, mount it, export the ORDAX_GR_* inputs, re-run the
embedded flow, type the consent on the console -- to readback-ok,
with host-side assertions on the backup partition afterwards. The
power-loss scenario SIGKILLs QEMU at named serial markers (K1
during backup, K2 at the consent prompt, K3 during
materialization), checks the named partial-state expectations on
the surviving backup partition, and then REQUIRES the procedure to
be redone on the same disks to readback-ok: no partial state may
ever count as a valid backup or release.

The field-kit scenarios refuse to run without operator-media
inputs that share one trust anchor: a bundle signed by the
release-acquisition pipeline (--kit-bundle-dir), the pinned
release agent (--kit-agent), its trust file (--kit-trust) and the
diagnostics command (--kit-diagnose). This harness never
fabricates a bundle or stubs the agent: without those inputs the
scenario fails closed, named, before any disk is built. Producing
them is a CI step of the release pipeline (its Go fixtures sign
bundles with the test/dev anchor); on a host without them the
machinery is still pinned by the unit tests against a scripted
serial guest.

No physical target device is accepted or touched: the disks are
sparse files built in a temporary directory and destroyed
afterwards, except for the bounded failure evidence preserved
next to --out (the F40 pattern).
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable
import uuid
import zlib

SCHEMA = "prototype-ordax.guided-recovery-qemu-proof/1"
FAILURE_SCHEMA = "prototype-ordax.guided-recovery-qemu-proof-failure/1"
SERIAL_TAIL_LINES = 160
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
ROOT = Path(__file__).resolve().parents[2]

SECTOR = 512
ESP_BYTES = 64 * 1024 * 1024
ORDAX_BYTES = 64 * 1024 * 1024
FIRST_USABLE_LBA = 2048
ESP_TYPE_GUID = "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
LINUX_FS_TYPE_GUID = "0FC63DAF-8483-4772-8E79-3D69D8477DE4"
EXT4_BLOCK_SIZE = 4096
# ext4 superblock (at partition byte 1024) field offsets used here.
SB_LOG_BLOCK_SIZE_OFFSET = 1024 + 24
SB_DESC_SIZE_OFFSET = 1024 + 254
# bg_checksum is a __le16 at offset 30 of every group descriptor.
GDESC_CHECKSUM_OFFSET = 30

DEFAULT_TIMEOUT_SECONDS = 180.0

# Serial evidence. The strings are the verbatim output of
# bootstrap/initramfs/root/init (rescue) and
# bootstrap/recovery/guided-recovery (gr_fail) on /dev/console.
RESCUE_PROBE_FAILED_MARKER = (
    "recuperacao local (sem reparo automatico do sistema de "
    "arquivos): ORDAX USB identified, but ext4 read-only probe failed"
)
GUEST_EXT4_METADATA_ERROR_RE = re.compile(
    r"EXT4-fs \([a-z]{2,}\d*\): [^\n]*(?i:checksum|corrupt)"
)
GUIDED_DETECTADO_FAILURE_MARKER = (
    "OrdaX recuperacao guiada: FALHA no estado detectado"
)
GUIDED_MISSING_BACKUP_MARKER = "ORDAX_GR_BACKUP_DIR nao definido"
GUIDED_NOTHING_WRITTEN_MARKER = (
    "nada foi escrito no dispositivo danificado nem ativado"
)
GUIDED_READBACK_MARKER = "readback-ok"
MAINTENANCE_SHELL_MARKER = (
    "recuperacao guiada encerrou sem concluir; shell de manutencao"
)

# ---------------------------------------------------------------------------
# Slices (3) and (4): the field kit, the serial operator procedure and
# power loss. The markers below are the verbatim state lines of
# bootstrap/recovery/guided-recovery on /dev/console.
# ---------------------------------------------------------------------------

FIELD_KIT_TIMEOUT_SECONDS = 900.0
KIT_BYTES = 64 * 1024 * 1024
BACKUP_BYTES = 256 * 1024 * 1024
KIT_LABEL = "ORDAX-KIT"
BACKUP_LABEL = "ORDAX-BACKUP"

FLOW_STATE_MARKERS = {
    "detectado":
        "OrdaX recuperacao guiada: estado detectado",
    "diagnosticado":
        "OrdaX recuperacao guiada: estado diagnosticado",
    "backup-verificado":
        "OrdaX recuperacao guiada: estado backup-verificado",
    "consentido":
        "OrdaX recuperacao guiada: estado consentido",
    "materializado":
        "OrdaX recuperacao guiada: estado materializado",
    "readback-ok":
        "OrdaX recuperacao guiada: estado readback-ok",
}
FLOW_STATE_ORDER = [
    "detectado", "diagnosticado", "backup-verificado",
    "consentido", "materializado", "readback-ok",
]
CONSENT_PROMPT_MARKER = "OrdaX recuperacao guiada: CONSENTIMENTO NECESSARIO"
FLOW_FAILURE_MARKER = "OrdaX recuperacao guiada: FALHA no estado"

# Named power-loss kill points (slice 4). Each trigger is a serial
# marker: the kill lands when the marker is observed, which by the
# flow's construction is inside the named window -- never by clock.
KILL_POINTS = {
    "K1": {
        "window": "during backup (dd running)",
        "trigger_marker": FLOW_STATE_MARKERS["diagnosticado"],
    },
    "K2": {
        "window": "after verified backup, at the consent prompt",
        "trigger_marker": CONSENT_PROMPT_MARKER,
    },
    "K3": {
        "window": "during materialization (release agent running)",
        "trigger_marker": FLOW_STATE_MARKERS["consentido"],
    },
}


def _arch_profile():
    """Per-arch constants from bootstrap/arch/arch_profiles.py (SSOT)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "ordax_arch_profiles", ROOT / "bootstrap/arch/arch_profiles.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    try:
        return module.require_implemented(what=Path(__file__).name)
    except module.ArchError as exc:
        raise SystemExit(str(exc)) from exc


ARCH = _arch_profile()


class ProofError(RuntimeError):
    pass


def run(argv: list[str], *, check: bool = True) -> subprocess.CompletedProcess[bytes]:
    try:
        result = subprocess.run(
            argv, check=False, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as exc:
        raise ProofError(f"unable to execute {argv[0]}: {exc}") from exc
    if check and result.returncode != 0:
        raise ProofError(
            f"command failed ({result.returncode}): {' '.join(argv)}: "
            + result.stderr.decode("utf-8", errors="replace").strip())
    return result


def capture(argv: list[str]) -> str:
    return run(argv).stdout.decode("utf-8", errors="replace")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_region(path: Path, offset: int, length: int) -> str:
    digest = hashlib.sha256()
    remaining = length
    with path.open("rb") as handle:
        handle.seek(offset)
        while remaining > 0:
            chunk = handle.read(min(1024 * 1024, remaining))
            if not chunk:
                raise ProofError(f"short read on {path} at {offset}")
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


def regular(path: Path, label: str, *, minimum: int = 1) -> Path:
    if not path.is_file() or path.is_symlink():
        raise ProofError(f"{label} is not a regular file: {path}")
    if path.stat().st_size < minimum:
        raise ProofError(f"{label} is too small: {path}")
    return path


def require_programs(field_kit: bool = False) -> None:
    programs = [
        ARCH["qemuBinary"], "mke2fs", "mkfs.vfat", "blkid",
        "dumpe2fs", "debugfs",
    ]
    if field_kit:
        # Populating the kit's vfat partition follows the house
        # pattern of bootstrap/arch/arm64_image.py: mkfs.vfat +
        # mtools, no mount, no sudo (CI: dosfstools mtools e2fsprogs).
        programs += ["mmd", "mcopy"]
    missing = [name for name in programs if shutil.which(name) is None]
    if missing:
        raise ProofError(f"missing required programs: {', '.join(missing)}")


# ---------------------------------------------------------------------------
# Slice (1): the damaged ORDAX partition image, with a named corruption.
# ---------------------------------------------------------------------------

def build_ordax_partition_image(path: Path, size_bytes: int = ORDAX_BYTES) -> None:
    """Create a clean, labelled ext4 image with a known marker file."""

    with path.open("wb") as handle:
        handle.truncate(size_bytes)
    run([
        "mke2fs", "-q", "-t", "ext4", "-b", str(EXT4_BLOCK_SIZE),
        "-L", "ORDAX", "-O", "metadata_csum", "-F", str(path),
    ])
    marker = path.parent / "ordax-recovery-proof-marker.txt"
    marker.write_text(
        "ordax guided-recovery qemu proof marker\n", encoding="ascii")
    run(["debugfs", "-w", "-R", f"write {marker} /ordax-recovery-proof-marker",
         str(path)])
    run(["debugfs", "-w", "-R", "mkdir /state", str(path)])
    marker.unlink()


def _superblock_u16(image: Path, offset: int) -> int:
    with image.open("rb") as handle:
        handle.seek(offset)
        return struct.unpack("<H", handle.read(2))[0]


def _superblock_u32(image: Path, offset: int) -> int:
    with image.open("rb") as handle:
        handle.seek(offset)
        return struct.unpack("<I", handle.read(4))[0]


def apply_named_corruption(image: Path, name: str) -> dict[str, Any]:
    """Apply the one supported named corruption; return its descriptor.

    gdesc0-checksum-flip: XOR bg_checksum of group descriptor 0 with
    0xFFFF. Deterministic and byte-exact: the same input image always
    yields the same corrupted image, and the descriptor records the
    field, the offset and both values so the receipt names the damage
    instead of describing it as random corruption.
    """

    if name != "gdesc0-checksum-flip":
        raise ProofError(f"unknown named corruption: {name}")
    block_size = 1024 << _superblock_u32(image, SB_LOG_BLOCK_SIZE_OFFSET)
    if block_size != EXT4_BLOCK_SIZE:
        raise ProofError(
            f"corruption layout expects a {EXT4_BLOCK_SIZE}-byte block "
            f"size, image has {block_size}")
    desc_size = _superblock_u16(image, SB_DESC_SIZE_OFFSET) or 32
    # With a >1K block size the group descriptor table starts at the
    # block after the superblock block: byte offset == block_size.
    offset = block_size + GDESC_CHECKSUM_OFFSET
    with image.open("r+b") as handle:
        handle.seek(offset)
        original = struct.unpack("<H", handle.read(2))[0]
        corrupted = original ^ 0xFFFF
        handle.seek(offset)
        handle.write(struct.pack("<H", corrupted))
    return {
        "name": name,
        "field": "ext4 group descriptor 0 bg_checksum",
        "group": 0,
        "descriptor_size_bytes": desc_size,
        "offset_bytes_in_partition": offset,
        "original_value": f"0x{original:04x}",
        "corrupted_value": f"0x{corrupted:04x}",
        "operation": "xor 0xffff",
    }


def verify_named_corruption(image: Path, descriptor: dict[str, Any]) -> dict[str, Any]:
    """Host-side proof the damage is exactly the named one.

    blkid must still identify the media (LABEL/TYPE from the intact
    superblock) while dumpe2fs must report group 0's stored checksum
    differing from the expected one. Anything else means the scenario
    is not the one the guest is claimed to face, so the proof refuses
    to boot.
    """

    blkid = capture(["blkid", "-p", "-o", "export", str(image)])
    identity = dict(
        line.split("=", 1) for line in blkid.splitlines() if "=" in line)
    if identity.get("LABEL") != "ORDAX" or identity.get("TYPE") != "ext4":
        raise ProofError(
            "blkid no longer identifies the corrupted image as "
            f"LABEL=ORDAX ext4: {blkid.strip()!r}")
    dump = capture(["dumpe2fs", str(image)])
    match = re.search(
        r"Group 0: \(Blocks \d+-\d+\) csum 0x([0-9a-f]+) "
        r"\(EXPECTED 0x([0-9a-f]+)\)", dump)
    if match is None:
        raise ProofError(
            "dumpe2fs does not report a group 0 checksum expectation; "
            "the named corruption is not verifiable on this image")
    stored, expected = match.group(1), match.group(2)
    if stored.lower() == expected.lower():
        raise ProofError(
            "group 0 checksum matches its expectation; the named "
            "corruption was not applied")
    if stored.lower() != descriptor["corrupted_value"][2:]:
        raise ProofError(
            f"group 0 stored checksum 0x{stored} is not the corrupted "
            f"value {descriptor['corrupted_value']} the descriptor claims")
    return {
        "blkid_label": identity["LABEL"],
        "blkid_type": identity["TYPE"],
        "dumpe2fs_group0_stored_checksum": f"0x{stored}",
        "dumpe2fs_group0_expected_checksum": f"0x{expected}",
    }


# ---------------------------------------------------------------------------
# Slice (1b): the disposable GPT USB disk, assembled without loop devices.
# ---------------------------------------------------------------------------

def _deterministic_guid(source_commit: str, purpose: str) -> uuid.UUID:
    return uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"ordax-guided-recovery-qemu:{source_commit}:{purpose}")


def build_esp_image(path: Path, size_bytes: int = ESP_BYTES) -> None:
    with path.open("wb") as handle:
        handle.truncate(size_bytes)
    run(["mkfs.vfat", "-n", "ORDAX-ESP", str(path)])


def _write_gpt_disk(
    disk: Path,
    partitions: list[dict[str, Any]],
    source_commit: str,
    guid_purpose: str,
) -> dict[str, Any]:
    """Write a GPT disk around the given partition images.

    Pure-Python GPT (protective MBR + primary/backup tables) so the
    proof needs no sgdisk and no loop device. Each partition spec is
    {purpose, type_guid, size_bytes, name, image}; partitions are
    laid out in order, each start aligned up to a FIRST_USABLE_LBA
    boundary, and the returned layout maps purpose -> geometry.
    """

    disk_guid = _deterministic_guid(source_commit, guid_purpose)
    layout: dict[str, Any] = {}
    entries = []
    cursor = FIRST_USABLE_LBA
    for spec in partitions:
        sectors = spec["size_bytes"] // SECTOR
        start = cursor + (-cursor) % FIRST_USABLE_LBA
        entry = bytearray(128)
        entry[0:16] = uuid.UUID(spec["type_guid"]).bytes_le
        entry[16:32] = _deterministic_guid(
            source_commit, spec["purpose"]).bytes_le
        struct.pack_into("<Q", entry, 32, start)
        struct.pack_into("<Q", entry, 40, start + sectors - 1)
        encoded = spec["name"].encode("utf-16le")
        entry[56:56 + len(encoded)] = encoded
        entries.append(bytes(entry))
        layout[spec["purpose"]] = {
            "start_lba": start,
            "sectors": sectors,
            "offset_bytes": start * SECTOR,
            "size_bytes": spec["size_bytes"],
        }
        cursor = start + sectors
    last_usable = cursor - 1
    # One spare sector, then the 32 backup-entry sectors and the
    # backup header: the backup table must start AFTER the last
    # usable sector, never on top of the final partition sector.
    total_sectors = last_usable + 1 + 32 + 1
    entries_blob = b"".join(entries) + bytes(128 * 128 - len(entries) * 128)
    entries_crc = zlib.crc32(entries_blob) & 0xFFFFFFFF

    def header(my_lba: int, alternate_lba: int, entries_lba: int) -> bytes:
        blob = bytearray(512)
        blob[0:8] = b"EFI PART"
        struct.pack_into("<I", blob, 8, 0x00010000)   # revision 1.0
        struct.pack_into("<I", blob, 12, 92)          # header size
        struct.pack_into("<Q", blob, 24, my_lba)
        struct.pack_into("<Q", blob, 32, alternate_lba)
        struct.pack_into("<Q", blob, 40, 34)          # first usable
        struct.pack_into("<Q", blob, 48, last_usable)
        blob[56:72] = disk_guid.bytes_le
        struct.pack_into("<Q", blob, 72, entries_lba)
        struct.pack_into("<I", blob, 80, 128)         # entry count
        struct.pack_into("<I", blob, 84, 128)         # entry size
        struct.pack_into("<I", blob, 88, entries_crc)
        crc = zlib.crc32(bytes(blob[:92])) & 0xFFFFFFFF
        struct.pack_into("<I", blob, 16, crc)
        return bytes(blob)

    with disk.open("wb") as handle:
        handle.truncate(total_sectors * SECTOR)
        mbr = bytearray(512)
        mbr[446] = 0x00
        mbr[450] = 0xEE  # protective GPT partition type
        struct.pack_into("<I", mbr, 454, 1)
        struct.pack_into("<I", mbr, 458, min(total_sectors - 1, 0xFFFFFFFF))
        mbr[510:512] = b"\x55\xaa"
        handle.seek(0)
        handle.write(bytes(mbr))
        handle.seek(1 * SECTOR)
        handle.write(header(1, total_sectors - 1, 2))
        handle.seek(2 * SECTOR)
        handle.write(entries_blob)
        for spec in partitions:
            start = layout[spec["purpose"]]["start_lba"]
            handle.seek(start * SECTOR)
            with spec["image"].open("rb") as source:
                shutil.copyfileobj(source, handle, 1024 * 1024)
        handle.seek((total_sectors - 33) * SECTOR)
        handle.write(entries_blob)
        handle.seek((total_sectors - 1) * SECTOR)
        handle.write(header(total_sectors - 1, 1, total_sectors - 33))

    layout = {
        "disk_bytes": total_sectors * SECTOR,
        "sector_bytes": SECTOR,
        **layout,
    }
    return layout


def assemble_gpt_disk(
    disk: Path,
    esp_image: Path,
    ordax_image: Path,
    source_commit: str,
) -> dict[str, Any]:
    """Write the damaged USB disk: partition 1 is the ESP (vfat,
    ORDAX-ESP), partition 2 the ORDAX ext4 -- the geometry the
    owner-development discovery in the fixed initramfs enumerates."""

    return _write_gpt_disk(disk, [
        {"purpose": "esp", "type_guid": ESP_TYPE_GUID,
         "size_bytes": ESP_BYTES, "name": "ORDAX-ESP", "image": esp_image},
        {"purpose": "ordax", "type_guid": LINUX_FS_TYPE_GUID,
         "size_bytes": ORDAX_BYTES, "name": "ORDAX", "image": ordax_image},
    ], source_commit, "disk")


def assemble_kit_disk(
    disk: Path,
    kit_image: Path,
    backup_image: Path,
    source_commit: str,
) -> dict[str, Any]:
    """Write the field-kit disk (slice 3): partition 1 is the vfat
    ORDAX-KIT (read-only operator media: bundle, agent, trust,
    diagnostics), partition 2 the empty ext4 ORDAX-BACKUP -- the
    distinct, writable media the guided flow's backup requires.
    Neither label collides with the damaged disk's ORDAX/ORDAX-ESP
    identity, so owner-development discovery is not confused."""

    return _write_gpt_disk(disk, [
        {"purpose": "kit", "type_guid": ESP_TYPE_GUID,
         "size_bytes": KIT_BYTES, "name": KIT_LABEL, "image": kit_image},
        {"purpose": "backup", "type_guid": LINUX_FS_TYPE_GUID,
         "size_bytes": BACKUP_BYTES, "name": BACKUP_LABEL,
         "image": backup_image},
    ], source_commit, "kit-disk")


# ---------------------------------------------------------------------------
# Slice (3a): field-kit inputs and the kit partition images.
# ---------------------------------------------------------------------------

KIT_INPUT_BLOCKER = (
    "field-kit scenarios require operator media that shares one "
    "trust anchor: a bundle signed by the release-acquisition "
    "pipeline (--kit-bundle-dir with release-envelope.json and "
    "release-manifest.json), the pinned release agent "
    "(--kit-agent), its trust file (--kit-trust), the diagnostics "
    "command (--kit-diagnose) and the bundle's exact commit "
    "(--kit-expected-commit). This harness never fabricates a "
    "bundle and never stubs the agent; producing these inputs is "
    "a CI step of the release pipeline. Missing or invalid: "
)


def require_kit_inputs(args: argparse.Namespace) -> dict[str, Any]:
    """Validate the operator-media inputs; fail closed, named.

    Only presence and shape are checked host-side -- the signature
    is verified in the guest by the canonical agent itself, which
    is the whole point of carrying the real bundle. The returned
    descriptor records hashes and sizes for the receipt, so the
    proof names exactly which anchor was exercised.
    """

    missing = [
        flag
        for flag, value in (
            ("--kit-bundle-dir", args.kit_bundle_dir),
            ("--kit-agent", args.kit_agent),
            ("--kit-trust", args.kit_trust),
            ("--kit-diagnose", args.kit_diagnose),
            ("--kit-expected-commit", args.kit_expected_commit),
        )
        if not value
    ]
    if missing:
        raise ProofError(KIT_INPUT_BLOCKER + ", ".join(missing))
    bundle_dir = Path(args.kit_bundle_dir)
    if not bundle_dir.is_dir():
        raise ProofError(KIT_INPUT_BLOCKER + f"not a directory: {bundle_dir}")
    for name in ("release-envelope.json", "release-manifest.json"):
        regular(bundle_dir / name, f"bundle {name}")
    agent = regular(Path(args.kit_agent), "release agent")
    trust = regular(Path(args.kit_trust), "trust file")
    diagnose = regular(Path(args.kit_diagnose), "diagnostics command")
    if COMMIT_RE.fullmatch(args.kit_expected_commit) is None:
        raise ProofError(
            KIT_INPUT_BLOCKER
            + "--kit-expected-commit must be lowercase 40-hex")
    return {
        "expected_commit": args.kit_expected_commit,
        "bundle_envelope_sha256": sha256_file(
            bundle_dir / "release-envelope.json"),
        "bundle_manifest_sha256": sha256_file(
            bundle_dir / "release-manifest.json"),
        "agent_sha256": sha256_file(agent),
        "agent_bytes": agent.stat().st_size,
        "trust_sha256": sha256_file(trust),
        "diagnose_sha256": sha256_file(diagnose),
    }


def build_kit_partition_image(
    path: Path,
    staging: Path,
    bundle_dir: Path,
    agent: Path,
    trust: Path,
    diagnose: Path,
    size_bytes: int = KIT_BYTES,
) -> None:
    """Create the vfat ORDAX-KIT image and populate it with mtools.

    Layout (the field kit of record): /bundle/ (the signed bundle
    tree, copied recursively), /ordax-release-agent, /ordax-diagnose
    and /trust/release-ed25519.json. The staging tree mirrors the
    target names exactly, so one recursive mcopy lays it down.
    """

    with path.open("wb") as handle:
        handle.truncate(size_bytes)
    run(["mkfs.vfat", "-n", KIT_LABEL, str(path)])
    bundle_stage = staging / "bundle"
    shutil.copytree(bundle_dir, bundle_stage)
    trust_stage = staging / "trust"
    trust_stage.mkdir(parents=True)
    shutil.copyfile(trust, trust_stage / "release-ed25519.json")
    shutil.copyfile(agent, staging / "ordax-release-agent")
    shutil.copyfile(diagnose, staging / "ordax-diagnose")
    for source in (
        bundle_stage, trust_stage,
        staging / "ordax-release-agent", staging / "ordax-diagnose",
    ):
        run(["mcopy", "-i", str(path), "-s", str(source), "::"])


def build_backup_partition_image(
    path: Path, size_bytes: int = BACKUP_BYTES,
) -> None:
    """Create the empty, labelled ext4 image for ORDAX-BACKUP: the
    distinct writable media the backup (and, inside it, the
    materialization root) lives on."""

    with path.open("wb") as handle:
        handle.truncate(size_bytes)
    run([
        "mke2fs", "-q", "-t", "ext4", "-b", str(EXT4_BLOCK_SIZE),
        "-L", BACKUP_LABEL, "-O", "metadata_csum", "-F", str(path),
    ])


# ---------------------------------------------------------------------------
# Slice (2): boot the fixed initramfs and judge the serial evidence.
# ---------------------------------------------------------------------------

def evaluate_serial(log: str) -> dict[str, bool]:
    """Judge one boot's serial log. Pure: the same log always judges
    the same, so the unit tests pin the verdicts without QEMU."""

    return {
        # rescue() was reached through the failed RO probe branch --
        # not through "device not found", which prints a different
        # rescue reason and would mean the scenario never happened.
        "rescue_reached_for_failed_ext4_probe":
            RESCUE_PROBE_FAILED_MARKER in log,
        # The guest kernel named the metadata damage class itself.
        "guest_named_metadata_corruption":
            GUEST_EXT4_METADATA_ERROR_RE.search(log) is not None,
        # The flow that ran is the one embedded in the fixed capsule:
        # the partition's own copy is unreachable by construction.
        "embedded_guided_flow_executed":
            GUIDED_DETECTADO_FAILURE_MARKER in log,
        # Fail-closed at the first missing input, named: PID 1
        # provisions only ORDAX_GR_DEVICE, so with no operator media
        # the backup input is the named absence.
        "guided_flow_failed_closed_at_detectado":
            GUIDED_MISSING_BACKUP_MARKER in log
            and GUIDED_NOTHING_WRITTEN_MARKER in log,
        # No completion state was reached or claimed.
        "guided_flow_claimed_no_completion":
            GUIDED_READBACK_MARKER not in log,
        # After the named failure, rescue() handed the operator the
        # maintenance shell instead of exiting or looping the flow.
        "maintenance_shell_reached":
            MAINTENANCE_SHELL_MARKER in log,
    }


def build_qemu_command(
    kernel: Path,
    initramfs: Path,
    disk: Path,
    serial_log: Path,
) -> list[str]:
    cmdline = " ".join([
        f"console={ARCH['serialConsole']}",
        "rdinit=/init",
        "ordax.distribution_profile=owner-development",
        "ordax.recovery=guided",
        "loglevel=7",
    ])
    return [
        ARCH["qemuBinary"],
        "-machine", ARCH["qemuMachine"],
        "-accel", "tcg,thread=multi",
        "-m", "1024",
        "-smp", "2",
        "-kernel", str(kernel),
        "-initrd", str(initramfs),
        "-append", cmdline,
        "-device", "qemu-xhci,id=xhci",
        "-drive", f"if=none,id=ordaxusb,file={disk},format=raw,cache=none",
        "-device", "usb-storage,drive=ordaxusb,bus=xhci.0,removable=on",
        "-display", "none",
        "-serial", f"file:{serial_log}",
        "-monitor", "none",
        "-net", "none",
        "-no-reboot",
    ]


def _serial_tail(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return f"<unable to read serial log: {exc}>"
    return "\n".join(lines[-SERIAL_TAIL_LINES:])


def preserve_failure_diagnostics(
    work: Path,
    out: Path,
    *,
    phase: str,
    exc: Exception,
    source_commit: str,
    checks: dict[str, bool],
) -> None:
    """Persist bounded failure evidence before the work tree is removed
    (the F40 pattern): full serial/stderr copies next to --out plus a
    failure receipt with the bounded serial tail."""

    out.parent.mkdir(parents=True, exist_ok=True)
    serial_logs: dict[str, str] = {}
    preserved_files: list[str] = []
    copy_errors: dict[str, str] = {}
    diagnostics = sorted(work.glob("serial*.log")) + sorted(
        work.glob("serial*.log.stderr"))
    for path in diagnostics:
        if path.name.endswith(".log"):
            serial_logs[path.name] = _serial_tail(path)
        try:
            shutil.copyfile(path, out.parent / path.name)
            preserved_files.append(path.name)
        except OSError as copy_exc:
            copy_errors[path.name] = str(copy_exc)

    receipt = {
        "$schema": FAILURE_SCHEMA,
        "status": "fail",
        "phase": phase,
        "source_commit": source_commit,
        "error_type": type(exc).__name__,
        "error": str(exc),
        "serial_tail_lines": SERIAL_TAIL_LINES,
        "serial_logs": serial_logs,
        "preserved_files": preserved_files,
        "copy_errors": copy_errors,
        "checks": dict(checks),
    }
    try:
        out.write_text(
            json.dumps(receipt, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    except OSError as write_exc:
        print(
            "guided-recovery-qemu-proof: unable to write failure "
            f"receipt: {write_exc}", file=sys.stderr)
    print(
        "guided-recovery-qemu-proof: FAILURE_RECEIPT="
        + json.dumps(receipt, sort_keys=True), file=sys.stderr)


def _stop_qemu(process: subprocess.Popen) -> str:
    if process.poll() is not None:
        return "qemu-exited"
    process.terminate()
    try:
        process.wait(timeout=10)
        return "terminated-after-evidence"
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)
        return "killed-after-evidence"


def prove(args: argparse.Namespace) -> dict[str, Any]:
    if COMMIT_RE.fullmatch(args.source_commit) is None:
        raise ProofError("source commit must be lowercase 40-hex")
    kernel = regular(Path(args.kernel), "kernel")
    initramfs = regular(Path(args.initramfs), "initramfs")
    require_programs()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    checks: dict[str, bool] = {}

    with tempfile.TemporaryDirectory(
            prefix="ordax-guided-recovery-qemu-") as temp:
        work = Path(temp)
        phase = "build_disk"
        try:
            esp_image = work / "esp.img"
            ordax_image = work / "ordax.img"
            build_esp_image(esp_image)
            build_ordax_partition_image(ordax_image)
            descriptor = apply_named_corruption(ordax_image, args.corruption)
            verification = verify_named_corruption(ordax_image, descriptor)
            disk = work / "disposable-usb.img"
            layout = assemble_gpt_disk(
                disk, esp_image, ordax_image, args.source_commit)
            hashes_before = {
                name: sha256_region(
                    disk, layout[name]["offset_bytes"],
                    layout[name]["size_bytes"])
                for name in ("esp", "ordax")
            }

            phase = "boot"
            serial_log = work / "serial.log"
            stderr_log = work / "serial.log.stderr"
            command = build_qemu_command(kernel, initramfs, disk, serial_log)
            started = time.monotonic()
            with stderr_log.open("wb") as stderr:
                try:
                    process = subprocess.Popen(
                        command, stdout=subprocess.DEVNULL, stderr=stderr)
                except OSError as exc:
                    raise ProofError(
                        f"QEMU launch failed: {exc}") from exc
                deadline = started + max(1.0, args.timeout_seconds)
                outcome = "timeout"
                while time.monotonic() < deadline:
                    if serial_log.is_file():
                        log = serial_log.read_text(
                            encoding="utf-8", errors="replace")
                        checks.update(evaluate_serial(log))
                        if all(checks.values()) and len(checks) == 6:
                            outcome = "evidence-complete"
                            break
                    if process.poll() is not None:
                        outcome = "qemu-exited"
                        break
                    time.sleep(0.25)
                stop = _stop_qemu(process)
            observed_seconds = round(time.monotonic() - started, 3)
            log = serial_log.read_text(
                encoding="utf-8", errors="replace") \
                if serial_log.is_file() else ""
            checks.update(evaluate_serial(log))
            if outcome != "evidence-complete":
                raise ProofError(
                    f"serial evidence incomplete (outcome={outcome}, "
                    f"stop={stop}); checks: "
                    + json.dumps(checks, sort_keys=True))

            phase = "final_checks"
            hashes_after = {
                name: sha256_region(
                    disk, layout[name]["offset_bytes"],
                    layout[name]["size_bytes"])
                for name in ("esp", "ordax")
            }
            checks["damaged_partition_bytes_unchanged"] = \
                hashes_before["ordax"] == hashes_after["ordax"]
            checks["esp_partition_bytes_unchanged"] = \
                hashes_before["esp"] == hashes_after["esp"]
            if not all(checks.values()):
                raise ProofError(
                    "post-boot checks failed: "
                    + json.dumps(checks, sort_keys=True))

            # Preserve the passing serial next to the receipt: the
            # evidence outlives the disposable work tree.
            preserved_serial = out.parent / "guided-recovery-qemu-serial.log"
            shutil.copyfile(serial_log, preserved_serial)
            receipt = {
                "$schema": SCHEMA,
                "status": "pass",
                "source_commit": args.source_commit,
                "corruption": descriptor,
                "corruption_verification": verification,
                "disk_layout": layout,
                "partition_sha256_before": hashes_before,
                "partition_sha256_after": hashes_after,
                "checks": checks,
                "serial_log": preserved_serial.name,
                "qemu": {
                    "binary": ARCH["qemuBinary"],
                    "machine": ARCH["qemuMachine"],
                    "boot_mode": "direct-kernel-fixed-initramfs",
                    "timeout_seconds": args.timeout_seconds,
                    "observed_seconds": observed_seconds,
                    "stop": stop,
                },
                "kernel_sha256": sha256_file(kernel),
                "initramfs_sha256": sha256_file(initramfs),
                "physical_target_device_touched": False,
            }
        except ProofError as exc:
            preserve_failure_diagnostics(
                work, out, phase=phase, exc=exc,
                source_commit=args.source_commit, checks=checks)
            raise
        except OSError as exc:
            wrapped = ProofError(f"{type(exc).__name__}: {exc}")
            preserve_failure_diagnostics(
                work, out, phase=phase, exc=wrapped,
                source_commit=args.source_commit, checks=checks)
            raise wrapped from exc

    out.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(
        "guided-recovery-qemu-proof: PASS_RECEIPT="
        + json.dumps(receipt, sort_keys=True))
    return receipt


# ---------------------------------------------------------------------------
# Slice (3b): the bidirectional serial console and the operator
# procedure, driven exactly as the field operator drives it.
# ---------------------------------------------------------------------------

class SerialConsole:
    """Driver for a QEMU unix-socket serial console.

    QEMU is the server (-serial unix:<path>,server,nowait); this is
    the client. expect() searches the accumulated stream from a
    cursor, so sequential expects enforce stream order. The tty
    echoes every line sent; synchronisation therefore never keys
    on the sent text itself but on evaluated sentinels: a command
    `echo ORDAX_SYNC_$((6*7))` is echoed verbatim by the tty, while
    only its execution prints `ORDAX_SYNC_42`.
    """

    def __init__(
        self, socket_path: Path, *, connect_timeout: float = 60.0,
    ) -> None:
        self.socket_path = socket_path
        self.connect_timeout = connect_timeout
        self._sock: socket.socket | None = None
        self._buffer = bytearray()
        self._cursor = 0
        self._sentinel_count = 0

    def connect(self) -> None:
        deadline = time.monotonic() + self.connect_timeout
        while True:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.connect(str(self.socket_path))
            except OSError:
                sock.close()
                if time.monotonic() >= deadline:
                    raise ProofError(
                        "serial console socket never appeared: "
                        f"{self.socket_path}")
                time.sleep(0.1)
                continue
            sock.setblocking(False)
            self._sock = sock
            return

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    def text(self) -> str:
        return self._buffer.decode("utf-8", errors="replace")

    def _fill(self, timeout: float) -> bool:
        """Read once; True if bytes arrived, False on timeout/EOF."""
        if self._sock is None:
            raise ProofError("serial console is not connected")
        ready, _, _ = select.select([self._sock], [], [], max(0.0, timeout))
        if not ready:
            return False
        try:
            chunk = self._sock.recv(65536)
        except BlockingIOError:
            return False
        if not chunk:
            return False
        self._buffer += chunk
        return True

    def expect(
        self, patterns: list[str], timeout: float, *, what: str = "marker",
    ) -> tuple[int, str]:
        """Wait until one of `patterns` appears at/after the cursor.

        Returns (pattern index, matched text) and advances the
        cursor past the match, so later expects cannot re-match
        earlier output (the tty echo of a sent line included).
        """

        deadline = time.monotonic() + timeout
        while True:
            text = self.text()
            best: tuple[int, int, int] | None = None
            for index, pattern in enumerate(patterns):
                at = text.find(pattern, self._cursor)
                if at >= 0 and (best is None or at < best[0]):
                    best = (at, index, at + len(pattern))
            if best is not None:
                _, index, end = best
                self._cursor = end
                return index, patterns[index]
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                tail = text[-2000:]
                raise ProofError(
                    f"timed out waiting for {what} "
                    f"({', '.join(patterns)}); serial tail: {tail!r}")
            self._fill(min(remaining, 0.5))

    def expect_regex(
        self, pattern: str, timeout: float, *, what: str = "pattern",
    ) -> re.Match[str]:
        deadline = time.monotonic() + timeout
        regex = re.compile(pattern)
        while True:
            match = regex.search(self.text(), self._cursor)
            if match is not None:
                self._cursor = match.end()
                return match
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ProofError(
                    f"timed out waiting for {what} ({pattern}); "
                    f"serial tail: {self.text()[-2000:]!r}")
            self._fill(min(remaining, 0.5))

    def send_line(self, line: str) -> None:
        if self._sock is None:
            raise ProofError("serial console is not connected")
        self._sock.sendall(line.encode("utf-8") + b"\n")

    def _sentinel(self) -> tuple[str, str]:
        self._sentinel_count += 1
        tag = self._sentinel_count
        return (
            f"echo ORDAX_CMD_{tag}_$((6*7))",
            f"ORDAX_CMD_{tag}_42",
        )

    def run_command(self, line: str, timeout: float) -> None:
        """Run a line whose exit status carries no meaning (exports,
        probes) and synchronise on its evaluated sentinel."""

        expr, expected = self._sentinel()
        self.send_line(line)
        self.send_line(expr)
        self.expect([expected], timeout, what=f"sentinel after {line!r}")

    def run_checked(self, line: str, timeout: float) -> None:
        """Run a line that must succeed: the shell itself reports
        ORDAX_OK_42 / ORDAX_FAIL_42 (evaluated, never tty echo)."""

        self.send_line(
            f"{line} && echo ORDAX_OK_$((6*7)) || echo ORDAX_FAIL_$((6*7))")
        index, _ = self.expect(
            ["ORDAX_OK_42", "ORDAX_FAIL_42"], timeout,
            what=f"result of {line!r}")
        if index == 1:
            raise ProofError(f"guest command failed: {line}")

    def handshake(self, timeout: float) -> None:
        """Prove the maintenance shell is executing our lines."""

        self.send_line("echo ORDAX_DRIVER_SYNC_$((6*7))")
        self.expect(
            ["ORDAX_DRIVER_SYNC_42"], timeout,
            what="maintenance shell handshake")


_BLKID_LINE_RE = re.compile(r"^(/dev/\S+):\s+(.*)$")
_BLKID_LABEL_RE = re.compile(r'LABEL="([^"]+)"')


def parse_blkid_labels(output: str) -> dict[str, str]:
    """Map LABEL -> device from guest `blkid` output. Pure."""

    devices: dict[str, str] = {}
    for line in output.splitlines():
        match = _BLKID_LINE_RE.match(line.strip())
        if match is None:
            continue
        label = _BLKID_LABEL_RE.search(match.group(2))
        if label is not None:
            devices[label.group(1)] = match.group(1)
    return devices


def evaluate_field_kit_serial(log: str) -> dict[str, bool]:
    """Judge the field-kit boot's serial evidence. Pure.

    The rescue preconditions are slice (2)'s; the operator run is
    judged from its LAST `estado detectado` (the automatic attempt
    at rescue() also prints one, followed by its named failure):
    from that anchor, the six flow states must appear in order and
    no failure line may follow the anchor.
    """

    checks = evaluate_serial(log)
    anchor = log.rfind(FLOW_STATE_MARKERS["detectado"])
    ordered = False
    clean = False
    if anchor >= 0:
        positions = []
        cursor = anchor
        for state in FLOW_STATE_ORDER:
            at = log.find(FLOW_STATE_MARKERS[state], cursor)
            if at < 0:
                break
            positions.append(at)
            cursor = at + len(FLOW_STATE_MARKERS[state])
        ordered = len(positions) == len(FLOW_STATE_ORDER)
        clean = FLOW_FAILURE_MARKER not in log[anchor:]
    return {
        "rescue_reached_for_failed_ext4_probe":
            checks["rescue_reached_for_failed_ext4_probe"],
        "automatic_attempt_failed_closed_at_detectado":
            checks["guided_flow_failed_closed_at_detectado"],
        "maintenance_shell_reached":
            checks["maintenance_shell_reached"],
        "operator_flow_states_in_order": ordered,
        "operator_flow_claimed_no_failure": clean,
        "operator_flow_reached_readback": ordered and clean,
    }


def audit_state_sequence(audit_text: str) -> list[str]:
    """The state= values of a guided-recovery audit log, in order."""

    return re.findall(r"state=([a-z][a-z0-9-]*)", audit_text)


def evaluate_backup_snapshot(snapshot: dict[str, Any]) -> dict[str, bool]:
    """Judge a post-run snapshot of the ORDAX-BACKUP partition.

    `snapshot` is read_backup_snapshot()'s output. The final audit
    run must be the complete six-state sequence (an earlier
    power-loss run may precede it), the sidecar must match the
    backup image, and the materialized envelope must be the
    consented bundle's envelope.
    """

    sequence = audit_state_sequence(snapshot["audit_text"])
    tail = sequence[-len(FLOW_STATE_ORDER):] \
        if len(sequence) >= len(FLOW_STATE_ORDER) else []
    image_hash = snapshot["backup_image_sha256"]
    return {
        "backup_image_present": image_hash is not None,
        "backup_sidecar_matches_image":
            snapshot["backup_sidecar_sha256"] is not None
            and snapshot["backup_sidecar_sha256"] == image_hash,
        "audit_final_run_is_complete_ordered_sequence":
            tail == FLOW_STATE_ORDER,
        "materialized_envelope_matches_bundle":
            snapshot["materialized_envelope_sha256"] is not None
            and snapshot["materialized_envelope_sha256"]
            == snapshot["bundle_envelope_sha256"],
        "no_unexpected_materialized_entries":
            snapshot["materialized_top_level"] in ([], ["releases"]),
    }


def evaluate_power_loss_expectations(
    point: str, snapshot: dict[str, Any],
) -> dict[str, bool]:
    """Judge the surviving backup partition after a named kill.

    `snapshot` is the light form: {files, audit_text}. The named
    expectations of slice (4): a backup only counts with its
    sidecar AND its audit state; consent and materialization may
    only exist if the kill window had already passed them.
    """

    if point not in KILL_POINTS:
        raise ProofError(f"unknown kill point: {point}")
    files = snapshot["files"]
    sequence = audit_state_sequence(snapshot["audit_text"])
    image = "ordax-root-backup.img" in files
    sidecar = "ordax-root-backup.img.sha256" in files
    materialized = any(
        name == "materialized" or name.startswith("materialized/")
        for name in files)
    checks: dict[str, bool] = {}
    if point == "K1":
        # Killed during dd: at most a partial image WITHOUT the
        # sidecar, and no backup-verificado audit state -- a backup
        # in that shape counts as no backup in any resume.
        checks.update({
            "backup_not_counted_as_verified":
                "backup-verificado" not in sequence
                and not (image and sidecar),
            "no_consent_recorded": "consentido" not in sequence,
            "no_materialization": not materialized,
        })
    elif point == "K2":
        # Killed at the consent prompt: the verified backup is
        # complete and consistent, but nothing was consented and
        # nothing was materialized.
        checks.update({
            "backup_verificado_recorded":
                "backup-verificado" in sequence,
            "backup_image_and_sidecar_present": image and sidecar,
            "no_consent_recorded": "consentido" not in sequence,
            "no_materialization": not materialized,
        })
    else:  # K3
        # Killed during materialization: consent was recorded, the
        # release was never claimed complete (no readback-ok), and
        # any materialized/ content is partial garbage that only a
        # full agent re-run on resume may redeem.
        checks.update({
            "consent_recorded": "consentido" in sequence,
            "no_readback_claimed": "readback-ok" not in sequence,
        })
    return checks


def snapshot_backup_partition(
    kit_disk: Path, layout: dict[str, Any], dest: Path,
) -> dict[str, Any]:
    """Extract the ORDAX-BACKUP partition of the kit disk and dump
    its files host-side (debugfs rdump): the evidence the final
    assertions and the power-loss expectations judge."""

    backup = layout["backup"]
    dest.mkdir(parents=True, exist_ok=True)
    image = dest / "backup-partition.img"
    with kit_disk.open("rb") as source, image.open("wb") as target:
        source.seek(backup["offset_bytes"])
        remaining = backup["size_bytes"]
        while remaining > 0:
            chunk = source.read(min(1024 * 1024, remaining))
            if not chunk:
                raise ProofError("short read extracting backup partition")
            target.write(chunk)
            remaining -= len(chunk)
    files_dir = dest / "backup-files"
    files_dir.mkdir(parents=True, exist_ok=True)
    run(["debugfs", "-R", f"rdump / {files_dir}", str(image)])
    return read_backup_snapshot(files_dir)


def read_backup_snapshot(files_dir: Path) -> dict[str, Any]:
    """Read an rdump'ed backup partition into a judgeable snapshot."""

    files = sorted(
        str(path.relative_to(files_dir))
        for path in files_dir.rglob("*") if path.is_file())
    audit_path = files_dir / "guided-recovery-audit.log"
    audit_text = audit_path.read_text(encoding="utf-8", errors="replace") \
        if audit_path.is_file() else ""
    image = files_dir / "ordax-root-backup.img"
    sidecar = files_dir / "ordax-root-backup.img.sha256"
    sidecar_hash = None
    if sidecar.is_file():
        fields = sidecar.read_text(
            encoding="utf-8", errors="replace").split()
        if fields and re.fullmatch(r"[0-9a-f]{64}", fields[0]):
            sidecar_hash = fields[0]
    materialized = files_dir / "materialized"
    top_level = sorted(
        entry.name for entry in materialized.iterdir()) \
        if materialized.is_dir() else []
    envelope_hashes = {}
    releases = materialized / "releases"
    if releases.is_dir():
        for release in sorted(releases.iterdir()):
            envelope = release / "release-envelope.json"
            if envelope.is_file():
                envelope_hashes[release.name] = sha256_file(envelope)
    return {
        "files": files,
        "audit_text": audit_text,
        "backup_image_sha256":
            sha256_file(image) if image.is_file() else None,
        "backup_sidecar_sha256": sidecar_hash,
        "materialized_top_level": top_level,
        "materialized_envelope_sha256": envelope_hashes,
    }


class FieldKitSession:
    """The operator procedure of slice (3), step for step: the
    same commands the field operator types at the rescue shell."""

    def __init__(self, console: SerialConsole, expected_commit: str) -> None:
        self.console = console
        self.expected_commit = expected_commit

    def wait_maintenance_shell(self, timeout: float) -> None:
        self.console.handshake(timeout)

    def identify_kit(self, timeout: float) -> dict[str, str]:
        """Identify the kit partitions by blkid label -- never by
        presuming a device name or enumeration order."""

        self.console.run_command("blkid", timeout)
        devices = parse_blkid_labels(self.console.text())
        missing = [
            label for label in (KIT_LABEL, BACKUP_LABEL)
            if label not in devices]
        if missing:
            raise ProofError(
                "kit partitions not found by label: "
                + ", ".join(missing)
                + f"; blkid reported: {devices}")
        return {
            "kit": devices[KIT_LABEL],
            "backup": devices[BACKUP_LABEL],
        }

    def mount_kit(self, devices: dict[str, str], timeout: float) -> None:
        self.console.run_checked("mkdir -p /kit /backup", timeout)
        self.console.run_checked(
            f"mount -t vfat -o ro {devices['kit']} /kit", timeout)
        self.console.run_checked(
            f"mount -t ext4 -o rw {devices['backup']} /backup", timeout)

    def verify_damaged_device(self, timeout: float) -> str:
        """ORDAX_GR_DEVICE is provisioned by PID 1 (rescue) and
        inherited by the maintenance shell; prove it is the
        partition the discovery found, do not re-derive it. The
        printf output itself is the synchronisation point (the
        tty echo carries the unexpanded format string, which the
        regex cannot match)."""

        self.console.send_line(
            "printf 'ORDAX_GR_DEVICE_IS=%s\\n' \"$ORDAX_GR_DEVICE\"")
        match = self.console.expect_regex(
            r"ORDAX_GR_DEVICE_IS=(/dev/\S+)", timeout,
            what="inherited ORDAX_GR_DEVICE")
        return match.group(1)

    def export_flow_env(self, timeout: float) -> None:
        for line in (
            "export ORDAX_GR_BACKUP_DIR=/backup",
            "export ORDAX_GR_BUNDLE_DIR=/kit/bundle",
            "export ORDAX_GR_AGENT=/kit/ordax-release-agent",
            "export ORDAX_GR_TRUST=/kit/trust/release-ed25519.json",
            "export ORDAX_GR_DIAGNOSE=/kit/ordax-diagnose",
            f"export ORDAX_GR_EXPECTED_COMMIT={self.expected_commit}",
        ):
            self.console.run_command(line, timeout)

    def run_flow(
        self,
        timeout: float,
        *,
        kill_trigger: str | None = None,
        kill: Callable[[], None] | None = None,
    ) -> str:
        """Run the embedded flow in the foreground.

        Returns "readback-ok" on completion. With a kill trigger
        (slice 4), invokes kill() the moment the trigger marker is
        observed and returns "killed": the trigger markers are the
        state lines that open the K1/K2/K3 windows, so the kill
        lands inside the named window by construction.
        """

        if kill_trigger is not None and kill_trigger not in (
            FLOW_STATE_MARKERS["diagnosticado"],
            CONSENT_PROMPT_MARKER,
            FLOW_STATE_MARKERS["consentido"],
        ):
            raise ProofError(f"unsupported kill trigger: {kill_trigger!r}")
        self.console.send_line("/sbin/ordax-guided-recovery")
        steps: list[tuple[str, str]] = [
            ("marker", FLOW_STATE_MARKERS["detectado"]),
            ("marker", FLOW_STATE_MARKERS["diagnosticado"]),
            ("marker", FLOW_STATE_MARKERS["backup-verificado"]),
            ("consent", CONSENT_PROMPT_MARKER),
            ("marker", FLOW_STATE_MARKERS["consentido"]),
            ("marker", FLOW_STATE_MARKERS["materializado"]),
            ("marker", FLOW_STATE_MARKERS["readback-ok"]),
        ]
        for kind, marker in steps:
            self.console.expect([marker], timeout, what=marker)
            if kill_trigger is not None and marker == kill_trigger:
                assert kill is not None
                kill()
                return "killed"
            if kind == "consent":
                # The flow is blocked reading /dev/console: the
                # consent is the operator's gesture, typed now.
                self.console.send_line(
                    f"RESTAURAR {self.expected_commit}")
        return "readback-ok"

    def poweroff(self, timeout: float) -> None:
        self.console.send_line("poweroff -f")


def build_field_kit_qemu_command(
    kernel: Path,
    initramfs: Path,
    disk: Path,
    kit_disk: Path,
    serial_socket: Path,
) -> list[str]:
    """The slice (2) boot plus the kit disk and a bidirectional
    serial console: -serial unix:...,server,nowait replaces the
    write-only file: serial, because the operator procedure sends
    as well as receives."""

    cmdline = " ".join([
        f"console={ARCH['serialConsole']}",
        "rdinit=/init",
        "ordax.distribution_profile=owner-development",
        "ordax.recovery=guided",
        "loglevel=7",
    ])
    return [
        ARCH["qemuBinary"],
        "-machine", ARCH["qemuMachine"],
        "-accel", "tcg,thread=multi",
        "-m", "1024",
        "-smp", "2",
        "-kernel", str(kernel),
        "-initrd", str(initramfs),
        "-append", cmdline,
        "-device", "qemu-xhci,id=xhci",
        "-drive", f"if=none,id=ordaxusb,file={disk},format=raw,cache=none",
        "-device", "usb-storage,drive=ordaxusb,bus=xhci.0,removable=on",
        "-drive", f"if=none,id=ordaxkit,file={kit_disk},format=raw,cache=none",
        "-device", "usb-storage,drive=ordaxkit,bus=xhci.0,removable=on",
        "-display", "none",
        "-serial", f"unix:{serial_socket},server,nowait",
        "-monitor", "none",
        "-net", "none",
        "-no-reboot",
    ]


def _boot_field_kit(
    command: list[str],
    serial_socket: Path,
    serial_log: Path,
    stderr_log: Path,
    timeout: float,
    *,
    kill_point: str | None,
    expected_commit: str,
) -> dict[str, Any]:
    """Boot once and drive the operator procedure.

    Returns the boot record. On a kill point, the record's
    outcome is "killed" and QEMU is already SIGKILLed (power loss
    is not a graceful stop). The serial transcript is always
    flushed to serial_log so failure diagnostics can preserve it.
    """

    record: dict[str, Any] = {"kill_point": kill_point}
    console = SerialConsole(serial_socket)
    started = time.monotonic()
    with stderr_log.open("wb") as stderr:
        try:
            process = subprocess.Popen(
                command, stdout=subprocess.DEVNULL, stderr=stderr)
        except OSError as exc:
            raise ProofError(f"QEMU launch failed: {exc}") from exc
        try:
            console.connect()
            session = FieldKitSession(console, expected_commit)
            session.wait_maintenance_shell(timeout)
            devices = session.identify_kit(timeout)
            record["kit_devices"] = devices
            record["damaged_device"] = session.verify_damaged_device(
                timeout)
            session.mount_kit(devices, timeout)
            session.export_flow_env(timeout)
            if kill_point is None:
                outcome = session.run_flow(timeout)
                record["stop"] = "poweroff"
                session.poweroff(timeout)
                deadline = time.monotonic() + 30.0
                while process.poll() is None \
                        and time.monotonic() < deadline:
                    time.sleep(0.25)
                if process.poll() is None:
                    record["stop"] = _stop_qemu(process)
                else:
                    record["stop"] = "qemu-exited-after-poweroff"
            else:
                trigger = KILL_POINTS[kill_point]["trigger_marker"]

                def _kill() -> None:
                    process.kill()

                outcome = session.run_flow(
                    timeout, kill_trigger=trigger, kill=_kill)
                if outcome != "killed":
                    raise ProofError(
                        f"kill point {kill_point} never armed: the "
                        "flow completed without the trigger marker")
                process.wait(timeout=10)
                record["stop"] = "sigkill-power-loss"
            record["outcome"] = outcome
        finally:
            serial_log.write_text(console.text(), encoding="utf-8")
            console.close()
            if process.poll() is None:
                _stop_qemu(process)
    record["observed_seconds"] = round(time.monotonic() - started, 3)
    return record


def prove_field_kit(args: argparse.Namespace) -> dict[str, Any]:
    """Slices (3) and (4): the field-kit completion and, with
    --kill-point, the power-loss matrix with mandatory resume."""

    if COMMIT_RE.fullmatch(args.source_commit) is None:
        raise ProofError("source commit must be lowercase 40-hex")
    kill_point = args.kill_point if args.scenario == "field-kit-power-loss" \
        else None
    if args.scenario == "field-kit-power-loss" and kill_point is None:
        raise ProofError(
            "field-kit-power-loss requires --kill-point K1, K2 or K3")
    kernel = regular(Path(args.kernel), "kernel")
    initramfs = regular(Path(args.initramfs), "initramfs")
    kit_inputs = require_kit_inputs(args)
    require_programs(field_kit=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    checks: dict[str, bool] = {}
    boots: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(
            prefix="ordax-guided-recovery-field-kit-") as temp:
        work = Path(temp)
        phase = "build_disk"
        try:
            esp_image = work / "esp.img"
            ordax_image = work / "ordax.img"
            build_esp_image(esp_image)
            build_ordax_partition_image(ordax_image)
            descriptor = apply_named_corruption(ordax_image, args.corruption)
            verification = verify_named_corruption(ordax_image, descriptor)
            disk = work / "disposable-usb.img"
            layout = assemble_gpt_disk(
                disk, esp_image, ordax_image, args.source_commit)
            kit_image = work / "kit.img"
            backup_image = work / "backup.img"
            build_kit_partition_image(
                kit_image, work / "kit-staging",
                Path(args.kit_bundle_dir), Path(args.kit_agent),
                Path(args.kit_trust), Path(args.kit_diagnose))
            build_backup_partition_image(backup_image)
            kit_disk = work / "field-kit.img"
            kit_layout = assemble_kit_disk(
                kit_disk, kit_image, backup_image, args.source_commit)
            hashes_before = {
                name: sha256_region(
                    disk, layout[name]["offset_bytes"],
                    layout[name]["size_bytes"])
                for name in ("esp", "ordax")
            }

            timeout = args.timeout_seconds
            serial_socket = work / "serial.sock"

            def boot(
                serial_name: str, point: str | None,
            ) -> dict[str, Any]:
                # A previous boot's listening socket file must not
                # shadow the new QEMU's bind.
                serial_socket.unlink(missing_ok=True)
                command = build_field_kit_qemu_command(
                    kernel, initramfs, disk, kit_disk, serial_socket)
                record = _boot_field_kit(
                    command, serial_socket, work / serial_name,
                    work / f"{serial_name}.stderr", timeout,
                    kill_point=point,
                    expected_commit=kit_inputs["expected_commit"])
                record["serial_log"] = serial_name
                return record

            phase = "boot"
            if kill_point is not None:
                first = boot("serial.log", kill_point)
                boots.append(first)
                phase = "power_loss_expectations"
                snap = snapshot_backup_partition(
                    kit_disk, kit_layout, work / "snapshot-killed")
                expectations = evaluate_power_loss_expectations(
                    kill_point, snap)
                checks.update({
                    f"power_loss_{kill_point.lower()}_{name}": value
                    for name, value in expectations.items()
                })
                if not all(expectations.values()):
                    raise ProofError(
                        f"power-loss expectations failed for "
                        f"{kill_point}: "
                        + json.dumps(expectations, sort_keys=True))
                # Mandatory resume: same disks, full procedure.
                # The flow restarts from detectado by construction
                # (there is no resume); the partial state left by
                # the kill must not count, and the redo must reach
                # readback-ok.
                phase = "resume_boot"
                boots.append(boot("serial-resume.log", None))
            else:
                boots.append(boot("serial.log", None))

            phase = "final_checks"
            final_log = (work / boots[-1]["serial_log"]).read_text(
                encoding="utf-8", errors="replace")
            serial_checks = evaluate_field_kit_serial(final_log)
            checks.update(serial_checks)
            snapshot = snapshot_backup_partition(
                kit_disk, kit_layout, work / "snapshot-final")
            snapshot["bundle_envelope_sha256"] = \
                kit_inputs["bundle_envelope_sha256"]
            snapshot["materialized_envelope_sha256"] = \
                snapshot["materialized_envelope_sha256"].get(
                    kit_inputs["expected_commit"])
            backup_checks = evaluate_backup_snapshot(snapshot)
            checks.update(backup_checks)
            checks["backup_image_is_damaged_partition"] = \
                snapshot["backup_image_sha256"] == hashes_before["ordax"]
            hashes_after = {
                name: sha256_region(
                    disk, layout[name]["offset_bytes"],
                    layout[name]["size_bytes"])
                for name in ("esp", "ordax")
            }
            checks["damaged_partition_bytes_unchanged"] = \
                hashes_before["ordax"] == hashes_after["ordax"]
            checks["esp_partition_bytes_unchanged"] = \
                hashes_before["esp"] == hashes_after["esp"]
            if not all(checks.values()):
                raise ProofError(
                    "field-kit checks failed: "
                    + json.dumps(checks, sort_keys=True))

            preserved = []
            for record in boots:
                target = out.parent / record["serial_log"]
                shutil.copyfile(work / record["serial_log"], target)
                preserved.append(target.name)
            receipt = {
                "$schema": SCHEMA,
                "status": "pass",
                "scenario": args.scenario,
                "kill_point": kill_point,
                "source_commit": args.source_commit,
                "corruption": descriptor,
                "corruption_verification": verification,
                "disk_layout": layout,
                "kit_layout": kit_layout,
                "kit_inputs": kit_inputs,
                "boots": boots,
                "partition_sha256_before": hashes_before,
                "partition_sha256_after": hashes_after,
                "checks": checks,
                "serial_logs": preserved,
                "qemu": {
                    "binary": ARCH["qemuBinary"],
                    "machine": ARCH["qemuMachine"],
                    "boot_mode": "direct-kernel-fixed-initramfs",
                    "timeout_seconds": timeout,
                },
                "kernel_sha256": sha256_file(kernel),
                "initramfs_sha256": sha256_file(initramfs),
                "physical_target_device_touched": False,
            }
        except ProofError as exc:
            preserve_failure_diagnostics(
                work, out, phase=phase, exc=exc,
                source_commit=args.source_commit, checks=checks)
            raise
        except OSError as exc:
            wrapped = ProofError(f"{type(exc).__name__}: {exc}")
            preserve_failure_diagnostics(
                work, out, phase=phase, exc=wrapped,
                source_commit=args.source_commit, checks=checks)
            raise wrapped from exc

    out.write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    print(
        "guided-recovery-qemu-proof: PASS_RECEIPT="
        + json.dumps(receipt, sort_keys=True))
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="QEMU proof of the guided-recovery rescue path "
                    "(named ext4 corruption, fail-closed embedded flow; "
                    "field-kit and power-loss scenarios with operator "
                    "media).")
    parser.add_argument("--kernel", required=True,
                        help="built OrdaX kernel image for the fixed initramfs")
    parser.add_argument("--initramfs", required=True,
                        help="initramfs.cpio.gz built by "
                             "bootstrap/initramfs/build.py")
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--out", required=True,
                        help="proof receipt path (failure receipt on error)")
    parser.add_argument("--corruption", default="gdesc0-checksum-flip",
                        choices=["gdesc0-checksum-flip"])
    parser.add_argument(
        "--scenario", default="rescue-only",
        choices=["rescue-only", "field-kit", "field-kit-power-loss"],
        help="rescue-only (default): slices 1+2; field-kit: slice 3, "
             "the operator procedure to readback-ok; "
             "field-kit-power-loss: slice 4, a named kill point "
             "plus the mandatory resume")
    parser.add_argument(
        "--kill-point", choices=sorted(KILL_POINTS),
        help="power-loss kill point (field-kit-power-loss only)")
    parser.add_argument(
        "--kit-bundle-dir",
        help="signed local bundle directory from the "
             "release-acquisition pipeline (field-kit scenarios)")
    parser.add_argument(
        "--kit-agent",
        help="pinned ordax-release-agent binary sharing the "
             "bundle's trust anchor (field-kit scenarios)")
    parser.add_argument(
        "--kit-trust",
        help="Ed25519 trust file for the bundle anchor "
             "(field-kit scenarios)")
    parser.add_argument(
        "--kit-diagnose",
        help="ordax-diagnose command carried on the kit "
             "(field-kit scenarios)")
    parser.add_argument(
        "--kit-expected-commit",
        help="the bundle's exact commit, 40 lowercase hex "
             "(field-kit scenarios)")
    parser.add_argument("--timeout-seconds", type=float, default=None,
                        help="per-boot deadline; default 180s for "
                             "rescue-only, 900s for field-kit "
                             "scenarios")
    args = parser.parse_args(argv)
    if args.timeout_seconds is None:
        args.timeout_seconds = DEFAULT_TIMEOUT_SECONDS \
            if args.scenario == "rescue-only" \
            else FIELD_KIT_TIMEOUT_SECONDS
    try:
        if args.scenario == "rescue-only":
            prove(args)
        else:
            prove_field_kit(args)
    except ProofError as exc:
        print(f"guided-recovery-qemu-proof: ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

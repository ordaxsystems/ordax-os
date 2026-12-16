#!/usr/bin/env python3
"""Arm one staged OrdaX base candidate for a single systemd-boot attempt.

This owner validates the staged candidate entry and writes only LoaderEntryOneShot.
It never changes the default/current/recovery entries and never reboots.
The candidate must target the inactive slot: the slot the current entry
boots is parsed from that entry, and arming a candidate that aliases the
known-good slot (or whose active slot cannot be determined) fails closed
before any EFI write.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import sys

LOADER_GUID = "4a67b082-0a4c-41cf-b6c7-440b29bb8c4f"
VARIABLE_NAME = f"LoaderEntryOneShot-{LOADER_GUID}"
EFI_VARIABLE_ATTRIBUTES = 0x00000007  # NV | BS | RT
ENTRY_ID = "ordax-candidate.conf"
CANDIDATE_ENTRY = Path("loader/entries/ordax-candidate+01-00.conf")
CURRENT_ENTRY = Path("loader/entries/ordax.conf")
RECOVERY_ENTRY = Path("loader/entries/ordax-recovery.conf")
PROMOTED_CURRENT_TRIES_LEFT = 3
COUNTED_CURRENT_ENTRY_RE = re.compile(r"^ordax\+(\d{2})-(\d{2})\.conf$")
SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
SLOT_RE = re.compile(r"^[ab]$")
ACTIVE_SLOT_RE = re.compile(r"^/ordax/base/([ab])/vmlinuz$")
LEGACY_KERNEL_PATH = "/ordax/vmlinuz"
LEGACY_INITRAMFS_PATH = "/ordax/initrd.gz"
LEGACY_BASELINE_SLOT = "a"


class ActivateError(RuntimeError):
    pass


def require_directory(path: Path, label: str) -> Path:
    """Reject symlinked directory operands before any boot or EFI write."""
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise ActivateError(f"{label} is unavailable") from exc
    if not stat.S_ISDIR(metadata.st_mode):
        raise ActivateError(f"{label} must be a real directory")
    return path


def read_entry(path: Path) -> dict[str, list[str]]:
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise ActivateError(f"boot entry unavailable: {path.name}") from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise ActivateError(f"boot entry must be a regular file: {path.name}")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ActivateError(f"cannot read boot entry: {path.name}") from exc
    if len(text.encode("utf-8")) > 16 * 1024:
        raise ActivateError("boot entry is unexpectedly large")

    values: dict[str, list[str]] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition(" ")
        if not separator or not key or not value.strip():
            raise ActivateError("malformed boot entry")
        values.setdefault(key, []).append(value.strip())
    return values


def single(values: dict[str, list[str]], key: str) -> str:
    candidates = values.get(key, [])
    if len(candidates) != 1:
        raise ActivateError(f"boot entry must contain exactly one {key}")
    return candidates[0]


def parse_boot_counter(name: str) -> tuple[int, int] | None:
    """Parse a systemd-boot counted entry name into (tries_left, tries_done).

    Mirrors the counter this module arms for candidates
    (ordax-candidate+01-00.conf): the loader renames the entry on every
    attempt, spending one try. Names that are not counted current entries
    return None.
    """
    match = COUNTED_CURRENT_ENTRY_RE.fullmatch(name)
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def counted_current_entry_path(tries_left: int, tries_done: int = 0) -> Path:
    """The counted current entry name for a remaining-try budget."""
    if not 0 <= tries_left <= 99 or not 0 <= tries_done <= 99:
        raise ActivateError("boot counter is out of range")
    return CURRENT_ENTRY.with_name(
        f"ordax+{tries_left:02d}-{tries_done:02d}.conf"
    )


def locate_current_entry(root: Path) -> Path:
    """Return the relative path of the one current boot entry.

    The current entry exists in exactly one form: plain (ordax.conf), or
    boot-counted (ordax+NN-MM.conf, the same systemd-boot entry id) while
    a promotion awaits confirmation. Zero forms, both forms, several
    counted forms or an unsafe counted file all fail closed: guessing
    which file is the known-good default would let callers act on the
    wrong entry.
    """
    entries = root / "loader" / "entries"
    counted: list[Path] = []
    try:
        paths = sorted(entries.glob("ordax+*.conf"))
    except OSError as exc:
        raise ActivateError("cannot inspect current boot entries") from exc
    for path in paths:
        if parse_boot_counter(path.name) is None:
            continue
        try:
            metadata = path.lstat()
        except OSError:
            continue
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise ActivateError(
                f"counted current boot entry is unsafe: {path.name}"
            )
        counted.append(path)

    plain = root / CURRENT_ENTRY
    try:
        plain_metadata = plain.lstat()
    except FileNotFoundError:
        plain_metadata = None
    except OSError as exc:
        raise ActivateError("cannot inspect current boot entry") from exc
    if plain_metadata is not None and counted:
        raise ActivateError(
            "current boot entry is ambiguous: plain and counted forms coexist"
        )
    if len(counted) > 1:
        raise ActivateError("multiple counted current boot entries")
    if counted:
        return counted[0].relative_to(root)
    if plain_metadata is None:
        raise ActivateError("current boot entry is missing")
    if stat.S_ISLNK(plain_metadata.st_mode) or not stat.S_ISREG(
        plain_metadata.st_mode
    ):
        raise ActivateError("current boot entry is unsafe")
    return CURRENT_ENTRY


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _preserved_copy_matches(root: Path, legacy_path: str, slot_path: str) -> bool:
    """True only when the slot copy is a regular file byte-identical to legacy."""
    digests: list[str] = []
    for relative in (legacy_path, slot_path):
        path = root / relative.lstrip("/")
        try:
            metadata = path.lstat()
        except OSError:
            return False
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            return False
        try:
            digests.append(_sha256_file(path))
        except OSError:
            return False
    return digests[0] == digests[1]


def _legacy_enrollment_active(root: Path, entry: dict[str, list[str]]) -> bool:
    """Prove the legacy transition state the contract declares.

    docs/contracts/base-update.json (legacy_transition) pins the enrolled
    state: the current entry still boots the legacy paths, the legacy bytes
    were preserved into the previous slot ("a") before the candidate was
    staged, and the legacy entries remain unchanged. The preservation is
    accepted only with byte proof — stage.py's enrollment itself refuses a
    baseline copy whose bytes diverge from the legacy source — so a legacy
    entry on an ESP that never enrolled (or whose copy diverged) does not
    satisfy this check and the caller still fails closed.
    """
    try:
        initrd = single(entry, "initrd")
    except ActivateError:
        return False
    if initrd != LEGACY_INITRAMFS_PATH:
        return False
    baseline = f"/ordax/base/{LEGACY_BASELINE_SLOT}"
    return _preserved_copy_matches(
        root, LEGACY_KERNEL_PATH, f"{baseline}/vmlinuz"
    ) and _preserved_copy_matches(
        root, LEGACY_INITRAMFS_PATH, f"{baseline}/initrd.gz"
    )


def active_slot(root: Path) -> str:
    """Return the slot the known-good current entry boots.

    The current entry is the only on-ESP record of which slot is live, so
    an entry whose kernel path does not name a slot fails closed instead
    of letting the caller guess which slot is safe to arm against. The one
    exception is the contract's legacy transition: a legacy entry whose
    bytes stage.py verifiably preserved into slot "a" names that slot by
    proof, not by guess (see _legacy_enrollment_active).
    """
    entry = read_entry(root / locate_current_entry(root))
    linux = single(entry, "linux")
    match = ACTIVE_SLOT_RE.fullmatch(linux)
    if match is not None:
        return match.group(1)
    if linux == LEGACY_KERNEL_PATH and _legacy_enrollment_active(root, entry):
        return LEGACY_BASELINE_SLOT
    raise ActivateError("cannot determine the active slot from the current entry")


def validate_candidate_entry(esp_root: Path, release_sha: str, candidate_slot: str) -> dict:
    if not SHA40_RE.fullmatch(release_sha):
        raise ActivateError("invalid release SHA")
    if not SLOT_RE.fullmatch(candidate_slot):
        raise ActivateError("invalid candidate slot")
    root = require_directory(esp_root, "ESP root")
    # Checking the resolved target would incorrectly accept a symlinked ESP
    # root or an ESP subdirectory redirected outside the mounted partition.
    for relative in (
        Path("loader"),
        Path("loader/entries"),
        Path("ordax"),
        Path("ordax/base"),
        Path(f"ordax/base/{candidate_slot}"),
    ):
        require_directory(root / relative, f"ESP directory {relative}")

    # The current entry may be plain or boot-counted (a promotion inside
    # its confirmation window); the locator fails closed unless exactly
    # one safe form exists.
    locate_current_entry(root)
    path = root / RECOVERY_ENTRY
    try:
        metadata = path.lstat()
    except OSError as exc:
        raise ActivateError(
            f"known-good boot entry missing: {RECOVERY_ENTRY.name}"
        ) from exc
    if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
        raise ActivateError(
            f"known-good boot entry is unsafe: {RECOVERY_ENTRY.name}"
        )

    if active_slot(root) == candidate_slot:
        raise ActivateError("candidate slot is the active slot")

    candidate = root / CANDIDATE_ENTRY
    values = read_entry(candidate)
    linux = single(values, "linux")
    initrd = single(values, "initrd")
    options = single(values, "options").split()

    expected_kernel = f"/ordax/base/{candidate_slot}/vmlinuz"
    expected_initrd = f"/ordax/base/{candidate_slot}/initrd.gz"
    if linux != expected_kernel or initrd != expected_initrd:
        raise ActivateError("candidate entry does not target the expected inactive slot")
    required_options = {
        "ordax.mode=normal",
        f"ordax.base_slot={candidate_slot}",
        f"ordax.base_candidate={release_sha}",
    }
    if not required_options.issubset(set(options)):
        raise ActivateError("candidate entry identity/options do not match staged release")

    for relative in (
        Path(expected_kernel.lstrip("/")),
        Path(expected_initrd.lstrip("/")),
    ):
        target = root / relative
        try:
            metadata = target.lstat()
        except OSError as exc:
            raise ActivateError(f"staged candidate artifact missing: {relative.name}") from exc
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise ActivateError(f"staged candidate artifact is unsafe: {relative.name}")

    return {
        "entry_id": ENTRY_ID,
        "entry_path": "/" + CANDIDATE_ENTRY.as_posix(),
        "candidate_slot": candidate_slot,
        "release_sha": release_sha,
    }


def efivar_payload(entry_id: str = ENTRY_ID) -> bytes:
    if entry_id != ENTRY_ID:
        raise ActivateError("unexpected one-shot entry id")
    encoded = (entry_id + "\x00").encode("utf-16-le")
    return struct.pack("<I", EFI_VARIABLE_ATTRIBUTES) + encoded


def write_oneshot_variable(efivarfs_root: Path, payload: bytes) -> Path:
    root = require_directory(efivarfs_root, "efivarfs root")
    target = root / VARIABLE_NAME

    # Hold the exact, non-symlinked directory across inspection and writing.
    # A string-path check followed by O_TRUNC could otherwise race against a
    # symlink substituted for the efivarfs mountpoint.
    directory_flags = (
        os.O_RDONLY
        | getattr(os, "O_DIRECTORY", 0)
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        directory_fd = os.open(root, directory_flags)
    except OSError as exc:
        raise ActivateError("cannot open real efivarfs root") from exc

    try:
        try:
            existing = os.stat(
                VARIABLE_NAME, dir_fd=directory_fd, follow_symlinks=False
            )
        except FileNotFoundError:
            existing = None
        except OSError as exc:
            raise ActivateError("cannot inspect LoaderEntryOneShot variable") from exc
        if existing is not None and stat.S_ISLNK(existing.st_mode):
            raise ActivateError("LoaderEntryOneShot variable path must not be a symlink")

        flags = (
            os.O_WRONLY
            | os.O_CREAT
            | os.O_TRUNC
            | getattr(os, "O_CLOEXEC", 0)
            | getattr(os, "O_NOFOLLOW", 0)
        )
        try:
            descriptor = os.open(
                VARIABLE_NAME, flags, 0o600, dir_fd=directory_fd
            )
        except OSError as exc:
            raise ActivateError("cannot write LoaderEntryOneShot") from exc
        try:
            offset = 0
            while offset < len(payload):
                written = os.write(descriptor, payload[offset:])
                if written <= 0:
                    raise ActivateError("short write to LoaderEntryOneShot")
                offset += written
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        os.close(directory_fd)
    return target


def arm(esp_root: Path, efivarfs_root: Path, release_sha: str, candidate_slot: str) -> dict:
    identity = validate_candidate_entry(esp_root, release_sha, candidate_slot)
    target = write_oneshot_variable(efivarfs_root, efivar_payload())
    return {
        "$schema": "prototype-ordax.base-update-activation-result/1",
        **identity,
        "selector": "LoaderEntryOneShot",
        "variable": target.name,
        "default_entry_changed": False,
        "reboot_requested": False,
        "armed": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--esp-root", type=Path, required=True)
    parser.add_argument("--efivarfs-root", type=Path, default=Path("/sys/firmware/efi/efivars"))
    parser.add_argument("--release-sha", required=True)
    parser.add_argument("--candidate-slot", choices=("a", "b"), required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(
            arm(args.esp_root, args.efivarfs_root, args.release_sha, args.candidate_slot),
            indent=2,
            sort_keys=True,
        ))
        return 0
    except (OSError, ActivateError) as exc:
        print(f"base-update-activate: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

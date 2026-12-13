#!/usr/bin/env python3
"""Confirm a promoted OrdaX base after a later healthy boot of that slot.

Promotion (promote.py) commits the new current entry boot-counted under
the same systemd-boot entry id (ordax+03-00.conf, id ordax.conf), so every
boot attempt spends one of its tries. This owner closes that window: when
a later boot of the promoted slot proves the same boot-local agreement
promotion required -- base heartbeat, Surface heartbeat and boot id from
one and the same boot, matching the durable active-slot record -- it
restores the plain ordax.conf name with the counted entry's exact bytes,
clearing the counter. If no boot confirms in time, the tries run out,
systemd-boot stops selecting the entry automatically and the machine
falls back to the recovery entry (previous slot) on its own.

Confirmation is fail-closed and idempotent. A plain current entry is a
no-op ("not-required"). A counted entry whose evidence disagrees is left
untouched. A crash between writing the plain entry and removing the
counted one is completed by the next run instead of being treated as
corruption. Evidence is only ever read from the current boot: the base
heartbeat exists only when this boot wrote it, and a missing or stale
heartbeat fails closed rather than confirming on old evidence.

Every failure of this module is reported as ConfirmationError: the
PromotionError/ActivateError of the sibling owners are translated at
this border, so callers never see a raw sibling error.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import sys

HERE = Path(__file__).resolve().parent


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load base-update dependency: {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_activate = _load("ordax_base_update_confirm_activate", "activate.py")
_promote = _load("ordax_base_update_confirm_promote", "promote.py")

SLOTS = _promote.SLOTS
CURRENT_ENTRY = _activate.CURRENT_ENTRY
ACTIVE_RECORD_RELATIVE = _promote.ACTIVE_RECORD_RELATIVE
ACTIVE_RECORD_SCHEMA = "prototype-ordax.base-active-slot/1"
PROOF_SCHEMA = "prototype-ordax.base-update-confirmation-proof/1"
CONFIRMATION_SCHEMA = "prototype-ordax.base-update-promotion-confirmation/1"
SLOT_RE = re.compile(r"^[ab]$")


class ConfirmationError(RuntimeError):
    pass


def parse_boot_counter(name: str) -> tuple[int, int] | None:
    """Parse a systemd-boot counted entry name into (tries_left, tries_done).

    The canonical counter helpers live in activate.py (the entry owner);
    this wrapper only keeps this module's public surface stable.
    """
    return _activate.parse_boot_counter(name)


def counted_current_entry_path(
    tries_left: int, tries_done: int = 0
) -> Path:
    """The counted current entry name for a remaining-try budget."""
    try:
        return _activate.counted_current_entry_path(tries_left, tries_done)
    except _activate.ActivateError as exc:
        raise ConfirmationError(str(exc)) from exc


def _slot_from_cmdline(cmdline: str) -> str:
    slots = []
    for token in cmdline.split():
        key, separator, value = token.partition("=")
        if not separator:
            continue
        if key == "ordax.base_candidate":
            raise ConfirmationError(
                "a trial boot must be promoted, not confirmed"
            )
        if key == "ordax.base_slot":
            slots.append(value)
    if len(slots) != 1 or SLOT_RE.fullmatch(slots[0]) is None:
        raise ConfirmationError(
            "current boot slot identity is missing or invalid"
        )
    return slots[0]


def _validate_active_record(value: dict) -> dict:
    expected = {"$schema", "releaseSha", "activeSlot", "recoverySlot", "bootId"}
    if set(value) != expected:
        raise ConfirmationError("active-slot record shape is invalid")
    if value.get("$schema") != ACTIVE_RECORD_SCHEMA:
        raise ConfirmationError("active-slot record schema is invalid")
    release_sha = value.get("releaseSha")
    if (
        not isinstance(release_sha, str)
        or not _promote.SHA40_RE.fullmatch(release_sha)
    ):
        raise ConfirmationError(
            "active-slot record release identity is invalid"
        )
    if value.get("activeSlot") not in SLOTS or value.get("recoverySlot") not in SLOTS:
        raise ConfirmationError("active-slot record slots are invalid")
    if value["activeSlot"] == value["recoverySlot"]:
        raise ConfirmationError("active-slot record slots must differ")
    return value


def evaluate_confirmation(
    *,
    cmdline: str,
    boot_id: str,
    base_heartbeat: dict,
    surface_heartbeat: dict,
    active_record: dict,
) -> dict:
    """Prove this boot is a healthy later boot of the promoted slot.

    The agreement mirrors promote.evaluate_health, anchored on the
    durable active-slot record instead of a staged candidate: the
    running slot is the record's active slot, the base heartbeat belongs
    to this boot and names the promoted release, and the Surface
    heartbeat belongs to this same boot and agrees with the base
    runtime. A boot carrying candidate identity is a trial boot and is
    rejected: trials are promoted, never confirmed.
    """
    try:
        current_boot_id = _promote.validate_boot_id(boot_id)
        base = _promote.validate_base_heartbeat(base_heartbeat)
        surface = _promote.validate_surface_heartbeat(surface_heartbeat)
    except _promote.PromotionError as exc:
        raise ConfirmationError(str(exc)) from exc
    record = _validate_active_record(active_record)
    slot = _slot_from_cmdline(cmdline)

    comparisons = {
        "cmdline_slot": slot == record["activeSlot"],
        "base_candidate_release": base["candidateSha"] == record["releaseSha"],
        "base_slot": base["slot"] == record["activeSlot"],
        "base_current_boot": base["bootId"] == current_boot_id,
        "surface_release_matches_base_runtime": (
            surface["sourceSha"] == base["sourceSha"]
        ),
        "surface_current_boot": surface["bootId"] == current_boot_id,
    }
    failed = sorted(key for key, passed in comparisons.items() if not passed)
    if failed:
        raise ConfirmationError(
            "promotion confirmation mismatch: " + ",".join(failed)
        )

    return {
        "$schema": PROOF_SCHEMA,
        "release_sha": record["releaseSha"],
        "runtime_source_sha": base["sourceSha"],
        "active_slot": record["activeSlot"],
        "recovery_slot": record["recoverySlot"],
        "boot_id": current_boot_id,
        "checks": comparisons,
        "healthy": True,
    }


def _validate_promoted_entry(path: Path, slot: str) -> bytes:
    try:
        values = _activate.read_entry(path)
        linux = _activate.single(values, "linux")
        initrd = _activate.single(values, "initrd")
        options = _activate.single(values, "options").split()
    except _activate.ActivateError as exc:
        raise ConfirmationError(str(exc)) from exc
    if linux != f"/ordax/base/{slot}/vmlinuz":
        raise ConfirmationError(
            "promoted entry does not target the active slot"
        )
    if initrd != f"/ordax/base/{slot}/initrd.gz":
        raise ConfirmationError(
            "promoted entry does not target the active slot"
        )
    required = {"ordax.mode=normal", f"ordax.base_slot={slot}"}
    if not required.issubset(set(options)):
        raise ConfirmationError(
            "promoted entry identity does not match the active slot"
        )
    if any(option.startswith("ordax.base_candidate=") for option in options):
        raise ConfirmationError(
            "promoted entry still carries candidate identity"
        )
    try:
        return path.read_bytes()
    except OSError as exc:
        raise ConfirmationError("cannot read promoted entry") from exc


def _write_plain_current(root: Path, payload: bytes) -> None:
    target = root / CURRENT_ENTRY
    temporary = _promote._temporary_sibling(target, "confirm")
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_CLOEXEC", 0)
        | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        descriptor = os.open(temporary, flags, 0o644)
        try:
            offset = 0
            while offset < len(payload):
                written = os.write(descriptor, payload[offset:])
                if written <= 0:
                    raise ConfirmationError(
                        "short write while confirming boot entry"
                    )
                offset += written
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(temporary, target)
        _promote.fsync_directory(target.parent)
    except ConfirmationError:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    except OSError as exc:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise ConfirmationError(
            "cannot write confirmed current boot entry"
        ) from exc


def _locate_counted_entries(entries: Path) -> list[tuple[Path, tuple[int, int]]]:
    counted = []
    try:
        paths = sorted(entries.glob("ordax+*.conf"))
    except OSError as exc:
        raise ConfirmationError(
            "cannot inspect current boot entries"
        ) from exc
    for path in paths:
        counter = parse_boot_counter(path.name)
        if counter is None:
            continue
        try:
            metadata = path.lstat()
        except OSError:
            continue
        if stat.S_ISLNK(metadata.st_mode) or not stat.S_ISREG(metadata.st_mode):
            raise ConfirmationError(
                f"counted current boot entry is unsafe: {path.name}"
            )
        counted.append((path, counter))
    return counted


def confirm_promotion(
    *,
    esp_root: Path,
    confirmation: dict,
) -> dict:
    if (
        confirmation.get("$schema") != PROOF_SCHEMA
        or confirmation.get("healthy") is not True
    ):
        raise ConfirmationError(
            "a validated healthy confirmation proof is required"
        )
    slot = confirmation.get("active_slot")
    release_sha = confirmation.get("release_sha")
    if (
        slot not in SLOTS
        or not isinstance(release_sha, str)
        or not _promote.SHA40_RE.fullmatch(release_sha)
    ):
        raise ConfirmationError("confirmation proof is malformed")

    root = esp_root.resolve()
    if not root.is_dir() or esp_root.is_symlink():
        raise ConfirmationError("ESP root must be an existing directory")
    entries = root / "loader" / "entries"
    plain = root / CURRENT_ENTRY
    counted = _locate_counted_entries(entries)

    if not counted:
        try:
            metadata = plain.lstat()
        except OSError:
            metadata = None
        if (
            metadata is not None
            and not stat.S_ISLNK(metadata.st_mode)
            and stat.S_ISREG(metadata.st_mode)
        ):
            return {
                "$schema": CONFIRMATION_SCHEMA,
                "status": "not-required",
                "confirmed": False,
                "current_entry": "/" + CURRENT_ENTRY.as_posix(),
                "active_slot": slot,
                "recovery_slot": confirmation["recovery_slot"],
                "release_sha": release_sha,
                "reboot_requested": False,
            }
        raise ConfirmationError("no current boot entry to confirm")
    if len(counted) != 1:
        raise ConfirmationError(
            "exactly one counted current boot entry is required"
        )
    counted_path, (tries_left, tries_done) = counted[0]

    payload = _validate_promoted_entry(counted_path, slot)
    if plain.is_symlink() or plain.exists():
        # A previous confirmation crashed after writing the plain entry
        # but before removing the counted one. Both names carry the same
        # entry id and must agree on the slot; completing the cleanup is
        # the only safe outcome. A plain entry that disagrees (or is not
        # a regular file) fails closed inside _validate_promoted_entry.
        _validate_promoted_entry(plain, slot)
    else:
        _write_plain_current(root, payload)

    try:
        counted_path.unlink()
        _promote.fsync_directory(entries)
    except OSError as exc:
        raise ConfirmationError(
            "counted entry could not be removed after confirmation"
        ) from exc

    return {
        "$schema": CONFIRMATION_SCHEMA,
        "status": "confirmed",
        "confirmed": True,
        "current_entry": "/" + CURRENT_ENTRY.as_posix(),
        "active_slot": slot,
        "recovery_slot": confirmation["recovery_slot"],
        "release_sha": release_sha,
        "boot_id": confirmation["boot_id"],
        "counted_entry_removed": counted_path.name,
        "tries_left_observed": tries_left,
        "tries_done_observed": tries_done,
        "reboot_requested": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--esp-root", type=Path, required=True)
    parser.add_argument("--state-root", type=Path, required=True)
    parser.add_argument("--cmdline", type=Path, default=Path("/proc/cmdline"))
    parser.add_argument(
        "--boot-id", type=Path, default=Path("/run/ordax-update/base-boot-id")
    )
    parser.add_argument("--base-heartbeat", type=Path, required=True)
    parser.add_argument("--surface-heartbeat", type=Path, required=True)
    args = parser.parse_args()
    try:
        confirmation = evaluate_confirmation(
            cmdline=args.cmdline.read_text(encoding="utf-8"),
            boot_id=args.boot_id.read_text(encoding="utf-8").strip(),
            base_heartbeat=_promote.load_json(args.base_heartbeat),
            surface_heartbeat=_promote.load_json(args.surface_heartbeat),
            active_record=_promote.load_json(
                args.state_root / ACTIVE_RECORD_RELATIVE
            ),
        )
        result = confirm_promotion(
            esp_root=args.esp_root, confirmation=confirmation
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["confirmed"] else 2
    except (
        OSError,
        UnicodeError,
        ConfirmationError,
        _promote.PromotionError,
        _activate.ActivateError,
    ) as exc:
        print(f"base-update-confirm: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

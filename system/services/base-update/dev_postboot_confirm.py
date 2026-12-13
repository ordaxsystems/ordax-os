#!/usr/bin/env python3
"""Confirm a promoted development Base after a healthy later boot.

Promotion (bootstrap/base-update/promote.py) commits the promoted current
entry boot-counted (ordax+03-00.conf, same systemd-boot id as ordax.conf),
so every later boot attempt spends one of its tries. This coordinator is
the runtime wiring that closes that window: on a later, normal boot of
the promoted slot it proves the same boot-local agreement promotion
required -- base heartbeat, Surface heartbeat and boot id from one and
the same boot, matching the durable active-slot record -- and only then
mounts ORDAX-ESP read-write, revalidates the evidence at the commit
border, and delegates the atomic rename to
bootstrap/base-update/confirm.py.

A trial boot is never confirmed here: a cmdline carrying
ordax.base_candidate= belongs to dev_postboot_promote.py, and this
coordinator reports it as not-a-confirmation-boot. The counted entry
never carries candidate identity either; putting the token back on it
(route rejected in favour of this wiring) would re-enter the promotion
path on every agent cycle and break the trial/promotion distinction
every base-update gate keys on. Instead, the Guardian's entrypoint
publishes the base heartbeat for a post-promotion boot from the
active-slot record itself, and confirm.py revalidates that record
strictly before any ESP write.

The read-only layout preflight runs before the mount, exactly like the
promotion coordinator's: the layout inspector locates the current entry
under either of its names (plain or boot-counted), so the counted state
confirmation exists to close is fully inspectable before anything is
written. confirm.py still validates the counted entry itself at the
commit border, and the read-only postflight revalidates the converged
layout once the plain entry exists again.

It never requests another reboot and never writes LoaderEntryOneShot.
Every failure is reported as PostbootConfirmationError.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SOURCE_ROOT = HERE.parents[2]
SCHEMA = "prototype-ordax.dev-base-postboot-confirmation/1"
RW_MOUNT_OPTIONS = {"rw", "nosuid", "nodev", "noexec"}


class PostbootConfirmationError(RuntimeError):
    pass


class NotConfirmationBoot(PostbootConfirmationError):
    pass


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise PostbootConfirmationError(f"cannot load dependency: {path.name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_confirm = _load(
    SOURCE_ROOT / "bootstrap/base-update/confirm.py",
    "ordax_postboot_confirm",
)
_promote = _load(
    SOURCE_ROOT / "bootstrap/base-update/promote.py",
    "ordax_postboot_confirm_promote",
)
_discovery = _load(HERE / "esp_discovery.py", "ordax_postboot_confirm_discovery")
_readonly = _load(HERE / "esp_readonly.py", "ordax_postboot_confirm_readonly")


def _read_text(path: Path, label: str, max_bytes: int = 64 * 1024) -> str:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise PostbootConfirmationError(f"{label} is unavailable") from exc
    if len(data) <= 0 or len(data) > max_bytes:
        raise PostbootConfirmationError(f"{label} size is invalid")
    try:
        return data.decode("utf-8")
    except UnicodeError as exc:
        raise PostbootConfirmationError(f"{label} is not valid UTF-8") from exc


def _confirmation_boot_identity(cmdline: str) -> str:
    """Return the booted slot, or classify the boot as not confirmable.

    A candidate token makes the boot a trial: trials are promoted, never
    confirmed. No slot token means the boot carries no A/B identity at
    all (for example a legacy entry). Both are named no-ops, not errors.
    A slot identity that is present but malformed fails closed.
    """
    if "ordax.base_candidate=" in cmdline:
        raise NotConfirmationBoot("running boot is a Base candidate trial")
    slots = []
    for token in cmdline.split():
        key, separator, value = token.partition("=")
        if separator and key == "ordax.base_slot":
            slots.append(value)
    if not slots:
        raise NotConfirmationBoot("running boot carries no Base slot identity")
    if len(slots) != 1 or slots[0] not in ("a", "b"):
        raise PostbootConfirmationError(
            "current boot slot identity is missing or invalid"
        )
    return slots[0]


# Every failure of confirm_running_promotion() is reported as
# PostbootConfirmationError so callers (including this module's CLI) can
# rely on one named error. The mount, mountinfo and layout helpers owned
# by esp_readonly/esp_layout raise their own error types; the adapters
# below are the only places where this module calls them directly, and
# they translate those errors at the border.
def _run_mount(argv: list[str], label: str) -> None:
    try:
        _readonly._run_mount_command(argv, label)
    except _readonly.EspReadonlyPreflightError as exc:
        raise PostbootConfirmationError(str(exc)) from exc


def _mount_record(mountinfo: Path, mount_root: Path) -> dict | None:
    try:
        return _readonly._mount_record(mountinfo, mount_root)
    except _readonly.EspReadonlyPreflightError as exc:
        raise PostbootConfirmationError(str(exc)) from exc


def _evaluate_confirmation(
    *,
    state_root: Path,
    cmdline: str,
    boot_id_file: Path,
    base_heartbeat_file: Path,
    surface_heartbeat_file: Path,
) -> dict:
    try:
        return _confirm.evaluate_confirmation(
            cmdline=cmdline,
            boot_id=_read_text(boot_id_file, "Base boot id", 1024).strip(),
            base_heartbeat=_promote.load_json(base_heartbeat_file),
            surface_heartbeat=_promote.load_json(surface_heartbeat_file),
            active_record=_promote.load_json(
                state_root / _promote.ACTIVE_RECORD_RELATIVE
            ),
        )
    except (_confirm.ConfirmationError, _promote.PromotionError) as exc:
        raise PostbootConfirmationError(str(exc)) from exc


def _readonly_preflight(
    *,
    root_source: Path,
    esp_mount_root: Path,
    dev_root: Path,
    by_label_root: Path,
    sys_class_block: Path,
    mountinfo: Path,
    mount_command: Path,
    umount_command: Path,
    failure: str,
) -> dict:
    try:
        return _readonly.readonly_preflight(
            root_source=root_source,
            mount_root=esp_mount_root,
            dev_root=dev_root,
            by_label_root=by_label_root,
            sys_class_block=sys_class_block,
            mountinfo=mountinfo,
            mount_command=mount_command,
            umount_command=umount_command,
        )
    except _readonly.EspReadonlyPreflightError as exc:
        raise PostbootConfirmationError(failure) from exc


def _require_layout(
    layout: dict,
    *,
    active_slot: str,
    recovery_slot: str | None,
    phase: str,
) -> None:
    if layout.get("layout") != "ab":
        raise PostbootConfirmationError(
            f"{phase} ESP layout is not the promoted A/B layout"
        )
    if layout.get("active_slot") != active_slot:
        raise PostbootConfirmationError(
            f"{phase} ESP active slot differs from the promoted slot"
        )
    recovery = layout.get("recovery_slot")
    if recovery_slot is not None and recovery != recovery_slot:
        raise PostbootConfirmationError(
            f"{phase} ESP recovery slot differs from the active-slot record"
        )
    if recovery not in ("a", "b") or recovery == active_slot:
        raise PostbootConfirmationError(
            f"{phase} ESP recovery slot is invalid"
        )
    if layout.get("candidate_entry_present"):
        raise PostbootConfirmationError(
            f"{phase} ESP still carries a candidate entry"
        )


def confirm_running_promotion(
    *,
    root_source: Path,
    esp_mount_root: Path,
    state_root: Path,
    cmdline_file: Path,
    boot_id_file: Path,
    base_heartbeat_file: Path,
    surface_heartbeat_file: Path,
    dev_root: Path = Path("/dev"),
    by_label_root: Path = Path("/dev/disk/by-label"),
    sys_class_block: Path = Path("/sys/class/block"),
    mountinfo: Path = Path("/proc/self/mountinfo"),
    mount_command: Path = Path("/bin/mount"),
    umount_command: Path = Path("/bin/umount"),
) -> dict:
    cmdline = _read_text(cmdline_file, "kernel cmdline")
    slot = _confirmation_boot_identity(cmdline)

    preflight = _readonly_preflight(
        root_source=root_source,
        esp_mount_root=esp_mount_root,
        dev_root=dev_root,
        by_label_root=by_label_root,
        sys_class_block=sys_class_block,
        mountinfo=mountinfo,
        mount_command=mount_command,
        umount_command=umount_command,
        failure="confirmation ESP failed read-only preflight",
    )
    _require_layout(
        preflight["layout"],
        active_slot=slot,
        recovery_slot=None,
        phase="preflight",
    )

    proof = _evaluate_confirmation(
        state_root=state_root,
        cmdline=cmdline,
        boot_id_file=boot_id_file,
        base_heartbeat_file=base_heartbeat_file,
        surface_heartbeat_file=surface_heartbeat_file,
    )
    if proof["active_slot"] != slot:
        raise PostbootConfirmationError(
            "confirmation proof slot differs from running boot"
        )
    _require_layout(
        preflight["layout"],
        active_slot=proof["active_slot"],
        recovery_slot=proof["recovery_slot"],
        phase="preflight",
    )

    try:
        discovered = _discovery.discover_esp(
            root_source=root_source,
            dev_root=dev_root,
            by_label_root=by_label_root,
            sys_class_block=sys_class_block,
        )
    except _discovery.EspDiscoveryError as exc:
        raise PostbootConfirmationError(str(exc)) from exc

    if discovered["esp_device"] != preflight["esp_device"]:
        raise PostbootConfirmationError(
            "ORDAX-ESP identity changed after read-only preflight"
        )

    esp_device = Path(discovered["esp_device"])
    mounted = False
    result = None
    try:
        _run_mount(
            [
                str(mount_command),
                "-t",
                "vfat",
                "-o",
                "rw,nosuid,nodev,noexec,umask=0022",
                str(esp_device),
                str(esp_mount_root),
            ],
            "postboot confirmation ESP mount",
        )
        mounted = True

        record = _mount_record(mountinfo, esp_mount_root)
        if record is None:
            raise PostbootConfirmationError(
                "confirmation ESP mount is not observable"
            )
        if record["root"] != "/" or record["filesystem"] != "vfat":
            raise PostbootConfirmationError(
                "confirmation ESP mount identity is invalid"
            )
        if record["source"] != str(esp_device):
            raise PostbootConfirmationError(
                "confirmation ESP mount source changed"
            )
        if not RW_MOUNT_OPTIONS.issubset(record["options"]):
            raise PostbootConfirmationError(
                "confirmation ESP mount options are insufficient"
            )

        # Evidence was sampled before the ESP was mounted. Re-evaluate it
        # at the commit border: a Surface that died after its heartbeat,
        # or evidence replaced while the mount ran, must not confirm on
        # stale proof.
        proof = _evaluate_confirmation(
            state_root=state_root,
            cmdline=cmdline,
            boot_id_file=boot_id_file,
            base_heartbeat_file=base_heartbeat_file,
            surface_heartbeat_file=surface_heartbeat_file,
        )

        try:
            confirmation = _confirm.confirm_promotion(
                esp_root=esp_mount_root, confirmation=proof
            )
        except _confirm.ConfirmationError as exc:
            raise PostbootConfirmationError(str(exc)) from exc

        if confirmation.get("status") not in ("confirmed", "not-required"):
            raise PostbootConfirmationError(
                "confirmation helper returned an unexpected status"
            )
        if confirmation.get("active_slot") != proof["active_slot"]:
            raise PostbootConfirmationError(
                "confirmation committed the wrong active slot"
            )
        if confirmation.get("release_sha") != proof["release_sha"]:
            raise PostbootConfirmationError(
                "confirmation committed the wrong release"
            )
        if confirmation.get("reboot_requested") is not False:
            raise PostbootConfirmationError(
                "confirmation unexpectedly requested reboot"
            )

        if hasattr(os, "sync"):
            os.sync()

        result = {
            "$schema": SCHEMA,
            "status": confirmation["status"],
            "release_sha": proof["release_sha"],
            "runtime_source_sha": proof["runtime_source_sha"],
            "boot_id": proof["boot_id"],
            "active_slot": proof["active_slot"],
            "recovery_slot": proof["recovery_slot"],
            "health_verified": True,
            "current_entry_confirmed": bool(confirmation["confirmed"]),
            "counted_entry_removed": confirmation.get("counted_entry_removed"),
            "reboot_requested": False,
            "efi_variable_written": False,
        }
    except Exception:
        if mounted:
            try:
                _run_mount(
                    [str(umount_command), str(esp_mount_root)],
                    "ESP unmount",
                )
            except PostbootConfirmationError:
                pass
        raise

    _run_mount(
        [str(umount_command), str(esp_mount_root)],
        "ESP unmount",
    )
    mounted = False
    if _mount_record(mountinfo, esp_mount_root) is not None:
        raise PostbootConfirmationError(
            "ESP remained mounted after confirmation"
        )

    postflight = _readonly_preflight(
        root_source=root_source,
        esp_mount_root=esp_mount_root,
        dev_root=dev_root,
        by_label_root=by_label_root,
        sys_class_block=sys_class_block,
        mountinfo=mountinfo,
        mount_command=mount_command,
        umount_command=umount_command,
        failure="confirmed ESP failed read-only postflight",
    )

    if postflight["esp_device"] != discovered["esp_device"]:
        raise PostbootConfirmationError(
            "ESP identity changed after confirmation"
        )
    _require_layout(
        postflight["layout"],
        active_slot=proof["active_slot"],
        recovery_slot=proof["recovery_slot"],
        phase="postflight",
    )

    result["postflight_verified"] = True
    result["mount_released"] = True
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root-source", type=Path, required=True)
    parser.add_argument("--esp-mount-root", type=Path, required=True)
    parser.add_argument("--state-root", type=Path, required=True)
    parser.add_argument("--cmdline", type=Path, default=Path("/proc/cmdline"))
    parser.add_argument(
        "--boot-id",
        type=Path,
        default=Path("/run/ordax-update/base-boot-id"),
    )
    parser.add_argument("--base-heartbeat", type=Path, required=True)
    parser.add_argument("--surface-heartbeat", type=Path, required=True)
    parser.add_argument("--dev-root", type=Path, default=Path("/dev"))
    parser.add_argument(
        "--by-label-root",
        type=Path,
        default=Path("/dev/disk/by-label"),
    )
    parser.add_argument(
        "--sys-class-block",
        type=Path,
        default=Path("/sys/class/block"),
    )
    parser.add_argument(
        "--mountinfo",
        type=Path,
        default=Path("/proc/self/mountinfo"),
    )
    args = parser.parse_args()

    try:
        value = confirm_running_promotion(
            root_source=args.root_source,
            esp_mount_root=args.esp_mount_root,
            state_root=args.state_root,
            cmdline_file=args.cmdline,
            boot_id_file=args.boot_id,
            base_heartbeat_file=args.base_heartbeat,
            surface_heartbeat_file=args.surface_heartbeat,
            dev_root=args.dev_root,
            by_label_root=args.by_label_root,
            sys_class_block=args.sys_class_block,
            mountinfo=args.mountinfo,
        )
    except NotConfirmationBoot:
        return 2
    except (
        OSError,
        UnicodeError,
        PostbootConfirmationError,
        _confirm.ConfirmationError,
        _promote.PromotionError,
        _promote._activate.ActivateError,
    ) as exc:
        print(f"dev-base-postboot-confirmation: ERROR: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(value, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

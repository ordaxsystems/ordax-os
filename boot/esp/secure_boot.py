#!/usr/bin/env python3
"""Fail-soft Secure Boot (shim + MOK) ESP layout planner/installer.

Design contract (see docs/SECURE-BOOT.md):

* The default, always-available layout is today's unsigned one
  (``EFI/BOOT/<efiFallbackName>`` = pinned systemd-boot). It boots with Secure
  Boot off and is never made worse by this module.
* The shim+MOK layout is used only when *every* piece is present and
  carries an Authenticode signature table: a Microsoft-UEFI-CA-signed
  shim, MokManager (``mmx64.efi``), a MOK-signed second stage
  (systemd-boot, installed under shim's default second-stage name
  ``grubx64.efi``), a MOK-signed kernel image and the MOK public
  certificate (DER) for enrolment. Anything missing, unsigned or
  malformed degrades to the unsigned layout with named reasons; the
  image build still succeeds and nothing claims Secure Boot.
* This module never writes a firmware variable, never enrols a key and
  never touches PK/KEK/db/dbx. Enrolment is a physical-presence action
  the owner performs in MokManager; automating it would be both a
  brick risk and exactly what Secure Boot exists to prevent.
* Installing is staged: files land in a scratch directory on the ESP,
  hashes are re-verified there, then each file is moved into place.
  On any failure the previous files are restored from backup copies,
  so a half-written ESP never replaces a bootable one.

Signature *presence* is checked by parsing the PE certificate table.
Cryptographic verification against the firmware db / enrolled MOK is
done by the firmware and shim at boot time, not re-implemented here;
``secureBootClaimReady`` therefore also requires a signed UKI (kernel
+ initrd + cmdline in one signed PE image), because a separately
loaded initrd is not verified by shim/systemd-boot.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile

SCHEMA = "ordax.secure-boot-layout/1"


def _arch_profile():
    """Per-arch constants from bootstrap/arch/arch_profiles.py (SSOT)."""
    import importlib.util
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "ordax_arch_profiles", root / "bootstrap/arch/arch_profiles.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module.require_implemented(what=Path(__file__).name)


ARCH = _arch_profile()

# Shim's default second-stage name. systemd-boot works under this name:
# it locates loader entries relative to the ESP root, not its own path.
SECOND_STAGE_NAME = "grubx64.efi"

_UNSIGNED_LAYOUT = (
    ("bootloader", f"EFI/BOOT/{ARCH['efiFallbackName']}"),
    ("bootloader", f"EFI/systemd/{ARCH['systemdBootName']}"),
    ("kernel", "ordax/vmlinuz"),
    ("initramfs", "ordax/initrd.gz"),
)
_SHIM_LAYOUT = (
    ("shim", f"EFI/BOOT/{ARCH['efiFallbackName']}"),
    ("second_stage", f"EFI/BOOT/{SECOND_STAGE_NAME}"),
    ("mok_manager", "EFI/BOOT/mmx64.efi"),
    ("mok_cert", "EFI/BOOT/ordax-mok.cer"),
    ("second_stage", f"EFI/systemd/{ARCH['systemdBootName']}"),
    ("kernel", "ordax/vmlinuz"),
    ("initramfs", "ordax/initrd.gz"),
)
_SHIM_UKI_LAYOUT = _SHIM_LAYOUT + (("uki", "EFI/Linux/ordax.efi"),)

_PE_MACHINE_X86_64 = 0x8664
_PE32_PLUS_MAGIC = 0x20B
_CERT_TABLE_INDEX = 4  # IMAGE_DIRECTORY_ENTRY_SECURITY


class SecureBootError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_pe(path: Path) -> dict:
    """Parse just enough PE to report arch, signature table and .sbat.

    Never raises for malformed input: problems come back as named
    reasons so the planner can degrade instead of failing the build.
    """
    result = {
        "path": str(path),
        "exists": False,
        "isPe": False,
        "machineX86_64": False,
        "signed": False,
        "sbat": None,
        "sha256": None,
        "reasons": [],
    }
    if path.is_symlink() or not path.is_file():
        result["reasons"].append("missing-or-not-regular-file")
        return result
    result["exists"] = True
    try:
        data = path.read_bytes()
    except OSError:
        result["reasons"].append("unreadable")
        return result
    result["sha256"] = hashlib.sha256(data).hexdigest()
    try:
        if len(data) < 0x40 or data[:2] != b"MZ":
            raise ValueError("no-dos-header")
        pe_off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe_off:pe_off + 4] != b"PE\0\0":
            raise ValueError("no-pe-signature")
        machine, sections, _ts, _sym, _nsym, opt_size, _chars = struct.unpack_from(
            "<HHIIIHH", data, pe_off + 4)
        opt = pe_off + 24
        if struct.unpack_from("<H", data, opt)[0] != _PE32_PLUS_MAGIC:
            raise ValueError("not-pe32-plus")
        result["isPe"] = True
        result["machineX86_64"] = machine == _PE_MACHINE_X86_64
        if not result["machineX86_64"]:
            result["reasons"].append("not-x86-64")
        # Data directories start after the fixed PE32+ optional header.
        dirs = opt + 112
        cert_off, cert_size = struct.unpack_from(
            "<II", data, dirs + _CERT_TABLE_INDEX * 8)
        # The certificate table is addressed by file offset, not RVA.
        result["signed"] = (
            cert_off > 0 and cert_size >= 8
            and cert_off + cert_size <= len(data)
        )
        if not result["signed"]:
            result["reasons"].append("unsigned")
        section_table = opt + opt_size
        for index in range(sections):
            entry = section_table + index * 40
            name = data[entry:entry + 8].split(b"\0", 1)[0]
            if name != b".sbat":
                continue
            raw_size, raw_off = struct.unpack_from("<II", data, entry + 16)
            raw = data[raw_off:raw_off + raw_size]
            result["sbat"] = raw.split(b"\0", 1)[0].decode("utf-8", "replace")
    except (ValueError, struct.error, IndexError):
        result["reasons"].append("malformed-pe")
    return result


def inspect_mok_cert(path: Path, expected_sha256: str | None = None) -> dict:
    """Validate a DER X.509 certificate well enough to ship for enrolment."""
    result = {"path": str(path), "exists": False, "sha256": None, "reasons": []}
    if path.is_symlink() or not path.is_file():
        result["reasons"].append("missing-or-not-regular-file")
        return result
    result["exists"] = True
    try:
        data = path.read_bytes()
    except OSError:
        result["reasons"].append("unreadable")
        return result
    result["sha256"] = hashlib.sha256(data).hexdigest()
    # DER SEQUENCE with a length covering the whole file; full X.509
    # parsing belongs to MokManager/firmware, not this planner.
    if len(data) < 4 or data[0] != 0x30:
        result["reasons"].append("not-der-certificate")
    elif data[1] & 0x80:
        length_bytes = data[1] & 0x7F
        if length_bytes == 0 or length_bytes > 4 or 2 + length_bytes > len(data):
            result["reasons"].append("not-der-certificate")
        else:
            declared = int.from_bytes(data[2:2 + length_bytes], "big")
            if declared != len(data) - 2 - length_bytes:
                result["reasons"].append("der-length-mismatch")
    elif data[1] != len(data) - 2:
        result["reasons"].append("der-length-mismatch")
    if expected_sha256 and result["sha256"] != expected_sha256.lower():
        result["reasons"].append("mok-cert-fingerprint-mismatch")
    return result


def plan_layout(
    *,
    bootloader: Path,
    kernel: Path,
    initramfs: Path,
    shim: Path | None = None,
    mok_manager: Path | None = None,
    second_stage: Path | None = None,
    mok_cert: Path | None = None,
    uki: Path | None = None,
    expected_mok_sha256: str | None = None,
) -> dict:
    """Decide the ESP layout; degrade to unsigned, never fail, never claim."""
    sources = {
        "bootloader": bootloader, "kernel": kernel, "initramfs": initramfs,
        "shim": shim, "mok_manager": mok_manager,
        "second_stage": second_stage, "mok_cert": mok_cert, "uki": uki,
    }
    reasons: list[str] = []
    inspected: dict[str, dict] = {}
    wanted = ("shim", "mok_manager", "second_stage", "mok_cert")
    if any(sources[name] is None for name in wanted):
        reasons.append("shim-mok-inputs-not-provided")
    else:
        for name in ("shim", "mok_manager", "second_stage"):
            info = inspect_pe(sources[name])  # type: ignore[arg-type]
            inspected[name] = info
            reasons.extend(f"{name}:{reason}" for reason in info["reasons"])
        if inspected["shim"]["signed"] and not inspected["shim"]["sbat"]:
            reasons.append("shim:no-sbat-section")
        if inspected["second_stage"]["signed"] and not inspected["second_stage"]["sbat"]:
            reasons.append("second_stage:no-sbat-section")
        cert = inspect_mok_cert(mok_cert, expected_mok_sha256)  # type: ignore[arg-type]
        inspected["mok_cert"] = cert
        reasons.extend(f"mok_cert:{reason}" for reason in cert["reasons"])
        kernel_info = inspect_pe(kernel)
        inspected["kernel"] = kernel_info
        if not kernel_info["signed"]:
            reasons.append("kernel:unsigned")

    uki_signed = False
    if uki is not None:
        uki_info = inspect_pe(uki)
        inspected["uki"] = uki_info
        uki_signed = bool(uki_info["signed"] and uki_info["machineX86_64"])

    if reasons:
        mode = "unsigned-fallback"
        layout = _UNSIGNED_LAYOUT
    elif uki_signed:
        mode = "shim-mok-uki"
        layout = _SHIM_UKI_LAYOUT
    else:
        # Signed shim chain + signed kernel, but the initrd/cmdline are
        # loaded separately and unverified: boots under Secure Boot,
        # yet must not be claimed as a verified chain.
        mode = "shim-mok"
        layout = _SHIM_LAYOUT
        reasons.append("uki-not-provided:initrd-and-cmdline-unverified")

    return {
        "schema": SCHEMA,
        "mode": mode,
        "reasons": reasons,
        # Only a signed UKI closes the chain; physical proof on real
        # hardware is still required before any public claim.
        "secureBootClaimReady": mode == "shim-mok-uki",
        "secureBootProven": False,
        "blocksBoot": False,
        "writesFirmwareVariables": False,
        "files": [
            {"source": name, "sourcePath": str(sources[name]), "target": target}
            for name, target in layout
        ],
        "inspected": inspected,
    }


def install_layout(esp: Path, plan: dict, epoch: int = 0) -> dict:
    """Install a planned layout staged, with rollback to previous files."""
    if esp.is_symlink() or not esp.is_dir():
        raise SecureBootError(f"ESP is not a directory: {esp}")
    staged: list[tuple[Path, Path]] = []
    with tempfile.TemporaryDirectory(prefix=".ordax-sb-stage-", dir=esp) as tmp:
        stage_root = Path(tmp)
        for entry in plan["files"]:
            source = Path(entry["sourcePath"])
            if source.is_symlink() or not source.is_file():
                raise SecureBootError(f"layout source missing: {source}")
            staged_path = stage_root / entry["target"]
            staged_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, staged_path)
            if sha256_file(staged_path) != sha256_file(source):
                raise SecureBootError(f"staged copy hash mismatch: {entry['target']}")
            staged.append((staged_path, esp / entry["target"]))

        backups: list[tuple[Path, Path | None]] = []
        try:
            for staged_path, target in staged:
                target.parent.mkdir(parents=True, exist_ok=True)
                backup = None
                if target.exists():
                    if target.is_symlink() or not target.is_file():
                        raise SecureBootError(f"refusing to replace non-file: {target}")
                    backup = stage_root / "backup" / target.relative_to(esp)
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, backup)
                backups.append((target, backup))
                os.replace(staged_path, target)
                os.utime(target, (epoch, epoch))
        except BaseException:
            # Restore every file already replaced; remove ones that did
            # not exist before. The ESP must end bootable as it started.
            for target, backup in reversed(backups):
                try:
                    if backup is not None and backup.is_file():
                        shutil.copy2(backup, target)
                    elif target.is_file():
                        target.unlink()
                except OSError:
                    pass
            raise
    return {
        "schema": SCHEMA,
        "mode": plan["mode"],
        "installed": [entry["target"] for entry in plan["files"]],
        "secureBootProven": False,
        "blocksBoot": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bootloader", type=Path, required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--initramfs", type=Path, required=True)
    parser.add_argument("--shim", type=Path)
    parser.add_argument("--mok-manager", type=Path)
    parser.add_argument("--second-stage", type=Path)
    parser.add_argument("--mok-cert", type=Path)
    parser.add_argument("--uki", type=Path)
    parser.add_argument("--expected-mok-sha256")
    parser.add_argument("--install-esp", type=Path,
                        help="also install the planned layout into this ESP dir")
    parser.add_argument("--epoch", type=int, default=0)
    args = parser.parse_args(argv)
    plan = plan_layout(
        bootloader=args.bootloader, kernel=args.kernel,
        initramfs=args.initramfs, shim=args.shim,
        mok_manager=args.mok_manager, second_stage=args.second_stage,
        mok_cert=args.mok_cert, uki=args.uki,
        expected_mok_sha256=args.expected_mok_sha256,
    )
    result = {"plan": plan}
    if args.install_esp is not None:
        result["install"] = install_layout(args.install_esp, plan, args.epoch)
    print(json.dumps(result, indent=2, sort_keys=True))
    # Degrading to the unsigned layout is a report, not a build failure.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

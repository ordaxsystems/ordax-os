#!/usr/bin/env python3
"""Disposable OVMF/USB-storage boot proof for an Owner Development image."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]


class ProofError(RuntimeError):
    pass


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ProofError(f"cannot load proof dependency: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec.loader.exec_module(module)
    return module


def prove(image: Path, receipt: Path, source_commit: str, output: Path) -> dict:
    if len(source_commit) != 40 or any(ch not in "0123456789abcdef" for ch in source_commit):
        raise ProofError("source commit must be lowercase 40-hex")
    image_module = load_module("ordax_owner_usb_image_builder", ROOT / "tools/owner-usb-dev-image/build.py")
    image_module.verify_image(image, receipt, source_commit)
    uefi = load_module("ordax_owner_usb_uefi_proof", ROOT / "bootstrap/portable-v2/uefi_boot.py")
    code, vars_template = uefi.find_ovmf()
    output.parent.mkdir(parents=True, exist_ok=True)
    serial_log = output.parent / "owner-usb-dev-qemu-serial.log"
    stderr_log = output.parent / "owner-usb-dev-qemu-stderr.log"
    checks = {
        "source_commit_exact": False,
        "usb_device_discovered_as_removable": False,
        "owner_dev_initramfs_handoff": False,
        "versioned_rootfs_slot_a": False,
        "local_checkout_main_clean": False,
        "ordax_pull_update_path_present": False,
        "surface_runtime_handoff_verified": False,
        "surface_runtime_mode_not_missing": False,
    }
    with tempfile.TemporaryDirectory(prefix="ordax-owner-usb-qemu-") as temp:
        work = Path(temp)
        disk = work / "disposable-usb.img"
        with disk.open("xb") as handle:
            handle.truncate(image.stat().st_size)
        image_module.copy_sparse(image, disk, 0)
        vars_copy = work / "OVMF_VARS.fd"
        shutil.copyfile(vars_template, vars_copy)
        command = [
            "qemu-system-x86_64",
            "-machine", "pc",
            "-accel", "tcg,thread=multi",
            "-m", "1536",
            "-smp", "2",
            "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
            "-drive", f"if=pflash,format=raw,file={vars_copy}",
            "-device", "qemu-xhci,id=xhci",
            "-drive", f"if=none,id=ordaxusb,file={disk},format=raw,cache=none",
            "-device", "usb-storage,drive=ordaxusb,bootindex=1,bus=xhci.0,removable=on",
            "-boot", "order=c,menu=off",
            "-display", "none",
            "-serial", f"file:{serial_log}",
            "-monitor", "none",
            "-net", "none",
            "-no-reboot",
        ]
        process = None
        try:
            with stderr_log.open("wb") as stderr:
                process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=stderr)
                deadline = time.monotonic() + 150
                log = ""
                while time.monotonic() < deadline:
                    if serial_log.is_file():
                        log = serial_log.read_text(encoding="utf-8", errors="replace")
                    checks["source_commit_exact"] = source_commit in log
                    checks["usb_device_discovered_as_removable"] = "ORDAX_OWNER_DEV_HANDOFF=READY" in log
                    checks["owner_dev_initramfs_handoff"] = checks["usb_device_discovered_as_removable"]
                    checks["versioned_rootfs_slot_a"] = (
                        f"Base versionada conhecida como boa: {source_commit} (slot a)." in log
                    )
                    checks["local_checkout_main_clean"] = f"Checkout local verificado: {source_commit}" in log
                    checks["ordax_pull_update_path_present"] = (
                        checks["local_checkout_main_clean"] and "OrdaX Development Base" in log
                    )
                    checks["surface_runtime_handoff_verified"] = (
                        "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED" in log
                    )
                    # The exact failure seen on physical hardware: the
                    # launcher must never again die on the missing mode.
                    checks["surface_runtime_mode_not_missing"] = (
                        checks["surface_runtime_handoff_verified"]
                        and "verified offline EROFS mode is mandatory" not in log
                    )
                    if all(checks.values()):
                        break
                    if process.poll() is not None:
                        break
                    time.sleep(1)
                if serial_log.is_file():
                    log = serial_log.read_text(encoding="utf-8", errors="replace")
                if not all(checks.values()):
                    raise ProofError("Owner USB Dev UEFI boot did not reach all readiness markers; tail:\n" + log[-4000:])
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)

    proof = {
        "$schema": "prototype-ordax.owner-usb-dev-qemu-boot-proof/1",
        "status": "pass",
        "source_commit": source_commit,
        "firmware": "ovmf-non-secure-boot-ci-only",
        "secure_boot_proven": False,
        "qemu_usb_uefi_boot_proven": True,
        "physical_device_touched": False,
        "physical_write_authorized": False,
        "checks": checks,
        "serial_log": serial_log.name,
        "stderr_log": stderr_log.name,
    }
    output.write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return proof


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = prove(args.image, args.receipt, args.source_commit, args.out)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (ProofError, OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        failed = {
            "$schema": "prototype-ordax.owner-usb-dev-qemu-boot-proof/1",
            "status": "fail",
            "source_commit": args.source_commit,
            "secure_boot_proven": False,
            "physical_device_touched": False,
            "physical_write_authorized": False,
            "error": str(exc),
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(failed, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"owner-usb-dev-qemu-proof: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Produce MOK-signed Secure Boot artifacts (sbsign + ukify), fail-soft.

This is the producer half of docs/SECURE-BOOT.md; boot/esp/secure_boot.py
is the planner/installer half. Root cause this closes: the planner could
only *consume* signed artifacts, but nothing in the repo or CI ever
produced them (ukify was disabled in the systemd-boot build, no sbsign
step existed, and the owner image CLI had no way to receive the inputs),
so the shim+MOK layout was unreachable by construction.

Contract, same as the planner: degrade, never brick, never claim.

* The Microsoft-UEFI-CA-signed shim and MokManager are external inputs
  (shim-review + Microsoft signing). This module never fabricates a
  shim and never signs one with the MOK: a MOK-signed shim would not be
  trusted by firmware and pretending otherwise would be a false claim.
* The MOK private key is read from a file the caller provisioned (CI
  secret materialized 0600). It is never printed, never copied into the
  output directory and never embedded in the receipt. A key file that
  is group/other-readable is refused with a named reason.
* Missing tool (sbsign/sbverify/ukify/openssl), missing input or a
  failed verification degrades to ``unsigned-fallback`` with named
  reasons and exit 0, exactly like the planner. Partial outputs are
  removed so a half-signed set can never be installed by accident.
* On success the outputs are: MOK-signed second stage (systemd-boot),
  MOK-signed kernel, MOK-signed UKI (kernel+initrd+cmdline in one PE,
  built and signed by ukify) and the MOK certificate in DER for
  enrolment. Every signed PE is re-checked with sbverify against the
  MOK certificate and with the planner's PE inspection (signature table
  + .sbat where required) before the receipt says so.
* Nothing here writes firmware variables or enrols keys.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

SCHEMA = "ordax.secure-boot-signing/1"

# Must stay identical to the ordax-dev entry options in
# tools/owner-usb-dev-image/build.py: the UKI cmdline is the signed one,
# so any drift would boot the Secure Boot entry differently from the
# fallback entry. A test guards the equality.
OWNER_CMDLINE = (
    "console=ttyS0,115200n8 console=tty0 quiet loglevel=3 "
    "ordax.distribution_profile=owner-development ordax.base_slot=a"
)

TOOLS = ("sbsign", "sbverify", "ukify", "openssl")


def _load_planner():
    path = Path(__file__).resolve().parent / "secure_boot.py"
    spec = importlib.util.spec_from_file_location("ordax_esp_secure_boot_sign", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _regular(path: Path | None) -> bool:
    return path is not None and not path.is_symlink() and path.is_file()


def preflight(*, shim, mok_manager, mok_key, mok_cert, bootloader, kernel,
              initramfs, stub, which=shutil.which) -> list[str]:
    """Named reasons the signed set cannot be produced; empty = go."""
    reasons: list[str] = []
    for name, path in (("shim", shim), ("mok_manager", mok_manager),
                       ("mok_key", mok_key), ("mok_cert", mok_cert),
                       ("bootloader", bootloader), ("kernel", kernel),
                       ("initramfs", initramfs)):
        if path is None:
            reasons.append(f"{name}:not-provided")
        elif not _regular(path):
            reasons.append(f"{name}:missing-or-not-regular-file")
    if _regular(mok_key):
        mode = stat.S_IMODE(mok_key.stat().st_mode)
        if mode & 0o077:
            reasons.append("mok_key:group-or-other-readable")
    if stub is not None and not _regular(stub):
        reasons.append("uki_stub:missing-or-not-regular-file")
    for tool in TOOLS:
        if which(tool) is None:
            reasons.append(f"tool-missing:{tool}")
    return reasons


def _run(argv: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, timeout=600)


def sign_artifacts(*, out_dir: Path, bootloader: Path, kernel: Path,
                   initramfs: Path, shim: Path | None = None,
                   mok_manager: Path | None = None,
                   mok_key: Path | None = None, mok_cert: Path | None = None,
                   stub: Path | None = None, cmdline: str = OWNER_CMDLINE,
                   which=shutil.which, runner=_run) -> dict:
    """Sign second stage + kernel + UKI with the MOK; degrade, never fail."""
    planner = _load_planner()
    receipt: dict = {
        "schema": SCHEMA,
        "mode": "unsigned-fallback",
        "reasons": [],
        "secureBootClaimReady": False,
        "secureBootProven": False,
        "blocksBoot": False,
        "writesFirmwareVariables": False,
        "mokCertSha256": None,
        "artifacts": {},
        "inputs": None,
    }
    reasons = preflight(shim=shim, mok_manager=mok_manager, mok_key=mok_key,
                        mok_cert=mok_cert, bootloader=bootloader, kernel=kernel,
                        initramfs=initramfs, stub=stub, which=which)
    if reasons:
        receipt["reasons"] = reasons
        return receipt

    out_dir.mkdir(parents=True, exist_ok=True)
    second_stage = out_dir / "grubx64.efi"
    signed_kernel = out_dir / "vmlinuz.signed"
    uki = out_dir / "ordax.efi"
    cert_der = out_dir / "ordax-mok.cer"
    outputs = (second_stage, signed_kernel, uki, cert_der)
    steps = [
        ("second_stage", ["sbsign", "--key", str(mok_key), "--cert", str(mok_cert),
                          "--output", str(second_stage), str(bootloader)]),
        ("kernel", ["sbsign", "--key", str(mok_key), "--cert", str(mok_cert),
                    "--output", str(signed_kernel), str(kernel)]),
        ("uki", ["ukify", "build", "--linux", str(kernel),
                 "--initrd", str(initramfs), "--cmdline", cmdline,
                 *(["--stub", str(stub)] if stub else []),
                 "--signtool", "sbsign",
                 "--secureboot-private-key", str(mok_key),
                 "--secureboot-certificate", str(mok_cert),
                 "--output", str(uki)]),
        ("mok_cert_der", ["openssl", "x509", "-in", str(mok_cert),
                          "-outform", "DER", "-out", str(cert_der)]),
    ]
    try:
        for name, argv in steps:
            result = runner(argv)
            if result.returncode != 0:
                receipt["reasons"].append(f"{name}:signing-failed")
                raise _Degrade
        # Cryptographic re-verification against the MOK, not just the
        # presence of a signature table.
        for name, path in (("second_stage", second_stage),
                           ("kernel", signed_kernel), ("uki", uki)):
            result = runner(["sbverify", "--cert", str(mok_cert), str(path)])
            if result.returncode != 0:
                receipt["reasons"].append(f"{name}:sbverify-failed")
                raise _Degrade
            info = planner.inspect_pe(path)
            if not info["signed"] or not info["machineX86_64"]:
                receipt["reasons"].append(f"{name}:signed-pe-check-failed")
                raise _Degrade
            if name == "second_stage" and not info["sbat"]:
                receipt["reasons"].append("second_stage:no-sbat-section")
                raise _Degrade
        cert = planner.inspect_mok_cert(cert_der)
        if cert["reasons"]:
            receipt["reasons"].extend(f"mok_cert:{r}" for r in cert["reasons"])
            raise _Degrade
    except _Degrade:
        for path in outputs:
            path.unlink(missing_ok=True)
        return receipt

    plan = planner.plan_layout(
        bootloader=bootloader, kernel=signed_kernel, initramfs=initramfs,
        shim=shim, mok_manager=mok_manager, second_stage=second_stage,
        mok_cert=cert_der, uki=uki, expected_mok_sha256=cert["sha256"])
    receipt["mode"] = plan["mode"]
    receipt["reasons"] = plan["reasons"]
    receipt["secureBootClaimReady"] = plan["secureBootClaimReady"]
    receipt["mokCertSha256"] = cert["sha256"]
    receipt["artifacts"] = {
        path.name: {"sha256": planner.sha256_file(path), "size": path.stat().st_size}
        for path in outputs
    }
    if plan["mode"] != "unsigned-fallback":
        receipt["inputs"] = {
            "shim": str(shim), "mok_manager": str(mok_manager),
            "second_stage": str(second_stage), "mok_cert": str(cert_der),
            "uki": str(uki), "expected_mok_sha256": cert["sha256"],
            "signed_kernel": str(signed_kernel),
        }
    return receipt


class _Degrade(Exception):
    pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bootloader", type=Path, required=True)
    parser.add_argument("--kernel", type=Path, required=True)
    parser.add_argument("--initramfs", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--shim", type=Path)
    parser.add_argument("--mok-manager", type=Path)
    parser.add_argument("--mok-key", type=Path)
    parser.add_argument("--mok-cert", type=Path)
    parser.add_argument("--uki-stub", type=Path)
    parser.add_argument("--cmdline", default=OWNER_CMDLINE)
    args = parser.parse_args(argv)
    receipt = sign_artifacts(
        out_dir=args.out_dir, bootloader=args.bootloader, kernel=args.kernel,
        initramfs=args.initramfs, shim=args.shim, mok_manager=args.mok_manager,
        mok_key=args.mok_key, mok_cert=args.mok_cert, stub=args.uki_stub,
        cmdline=args.cmdline)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "secure-boot-signing.json").write_text(
        json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2, sort_keys=True))
    # Degrading to the unsigned layout is a report, not a build failure.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

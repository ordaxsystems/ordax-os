#!/usr/bin/env python3
"""Resolve arm64 configs against the pinned sources; fail on any drop.

Phase 2 of docs/ARM64-AND-DISK-INSTALLER.md. Rendering a defconfig
variant is not proof: Buildroot/Kconfig silently drop symbols whose
depends are unmet on arm64 (measured 2026-12-12: Mesa i915/crocus/
radeonsi ABSENT, 24 of 292 x86 kernel fragment lines dropped). This
tool resolves, with the pinned Buildroot and kernel trees given on
the command line:

- minimal, owner-composed (minimal+wifi+owner fragments) and Surface
  Buildroot defconfigs rendered for arm64;
- kernel ``ARCH=arm64 defconfig`` + ordax-arm64.fragment via the
  kernel's own merge_config.sh + olddefconfig.

Any requested line that does not survive resolution verbatim is a
named failure. It also builds the QEMU ``virt`` boot argv and probes
for qemu-system-aarch64 + AAVMF firmware, reporting absence by name —
a probe is never a boot proof, and arm64 stays ``planned`` until an
image actually boots (phase 3) and hardware proves it (phase 4).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import arch_profiles as arch  # noqa: E402

ASSIGN = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)=(.*)$")
NOT_SET = re.compile(r"^# ([A-Za-z][A-Za-z0-9_]*) is not set$")


def parse_config(text: str) -> dict[str, str]:
    """Requested/resolved assignments; last line wins (merge order)."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        stripped = line.strip()
        match = ASSIGN.match(stripped)
        if match:
            out[match.group(1)] = match.group(2)
            continue
        match = NOT_SET.match(stripped)
        if match:
            out[match.group(1)] = "n"
    return out


def dropped(requested: dict[str, str],
            resolved: dict[str, str]) -> list[dict]:
    return [{"symbol": name, "requested": value,
             "resolved": resolved.get(name, "ABSENT")}
            for name, value in sorted(requested.items())
            if resolved.get(name) != value]


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def resolve_buildroot(buildroot: Path, out: Path, name: str,
                      defconfig_text: str, external: Path) -> dict:
    target = out / f"{name}.arm64.defconfig"
    target.write_text(defconfig_text, encoding="utf-8")
    build = out / f"buildroot-{name}"
    run(["make", "-C", str(buildroot), f"O={build}",
         f"BR2_EXTERNAL={external}", f"BR2_DEFCONFIG={target}",
         "defconfig"])
    resolved_text = (build / ".config").read_text(encoding="utf-8")
    (out / f"{name}.arm64.resolved.config").write_text(
        resolved_text, encoding="utf-8")
    requested = parse_config(defconfig_text)
    drops = dropped(requested, parse_config(resolved_text))
    return {"requested": len(requested), "dropped": drops,
            "resolved_sha256": hashlib.sha256(
                resolved_text.encode()).hexdigest()}


def resolve_kernel(kernel: Path, out: Path) -> dict:
    profile = arch.get_profile("arm64")
    fragment = ROOT / profile["kernelFragment"]
    build = out / "kernel-arm64"
    run(["make", "-C", str(kernel), f"O={build}", "ARCH=arm64",
         "defconfig"])
    run([str(kernel / "scripts/kconfig/merge_config.sh"), "-m",
         "-O", str(build), str(build / ".config"), str(fragment)])
    run(["make", "-C", str(kernel), f"O={build}", "ARCH=arm64",
         "olddefconfig"])
    resolved_text = (build / ".config").read_text(encoding="utf-8")
    (out / "kernel.arm64.resolved.config").write_text(
        resolved_text, encoding="utf-8")
    requested = parse_config(fragment.read_text(encoding="utf-8"))
    return {"fragment": profile["kernelFragment"],
            "requested": len(requested),
            "dropped": dropped(requested, parse_config(resolved_text)),
            "resolved_sha256": hashlib.sha256(
                resolved_text.encode()).hexdigest()}


def qemu_virt_argv(kernel_image: str, initrd: str | None = None,
                   firmware: str | None = None,
                   disk: str | None = None) -> list[str]:
    """Boot argv for the arm64 QEMU proof (phase 3 substrate).

    Serial console is the PL011 UART (ttyAMA0) the fragment enables;
    virtio net/blk are the virt machine devices. Firmware (AAVMF) is
    pflash when given; without it QEMU loads the kernel Image
    directly, which proves kernel+initramfs, not the UEFI/ESP path.
    """
    profile = arch.get_profile("arm64")
    argv = [profile["qemuBinary"], "-machine", profile["qemuMachine"],
            "-cpu", "cortex-a72", "-m", "2048", "-nographic",
            "-serial", "mon:stdio", "-kernel", kernel_image,
            "-append", f"console={profile['serialConsole']} quiet"]
    if firmware:
        argv += ["-drive",
                 f"if=pflash,format=raw,readonly=on,file={firmware}"]
    if initrd:
        argv += ["-initrd", initrd]
    if disk:
        argv += ["-drive", f"if=virtio,format=raw,file={disk}",
                 "-device", "virtio-net-pci,netdev=net0",
                 "-netdev", "user,id=net0"]
    return argv


AAVMF_CANDIDATES = (
    "/usr/share/qemu-efi-aarch64/QEMU_EFI.fd",
    "/usr/share/AAVMF/AAVMF_CODE.fd",
    "/usr/share/qemu/AAVMF_CODE.fd",
)


def qemu_probe() -> dict:
    profile = arch.get_profile("arm64")
    binary = shutil.which(profile["qemuBinary"])
    firmware = next((p for p in AAVMF_CANDIDATES
                     if Path(p).is_file()), None)
    missing = []
    if not binary:
        missing.append(profile["qemuBinary"])
    if not firmware:
        missing.append("AAVMF firmware (qemu-efi-aarch64)")
    return {"status": "ready" if not missing else "unavailable",
            "qemu": binary, "firmware": firmware, "missing": missing,
            "claims": "probe only; no kernel/image booted"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--buildroot-dir", type=Path, required=True,
                        help="pinned Buildroot tree (extracted)")
    parser.add_argument("--kernel-dir", type=Path, required=True,
                        help="pinned kernel tree (extracted)")
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)

    minimal_src = (ROOT / "bootstrap/independent-base/configs"
                   "/ordax_minimal_defconfig").read_text(encoding="utf-8")
    surface_src = (ROOT / "bootstrap/surface-runtime/configs"
                   "/ordax_surface_defconfig").read_text(encoding="utf-8")
    owner_text = arch.render_buildroot_defconfig(minimal_src, "arm64")
    for fragment in ("wifi-hardware.fragment",
                     "owner-development.fragment"):
        owner_text += (ROOT / "bootstrap/independent-base/configs"
                       / fragment).read_text(encoding="utf-8")

    receipt: dict = {
        "schema": "ordax.arm64-resolved/1", "arch": "arm64",
        "status": arch.get_profile("arm64")["status"],
        "claims": "resolved configs only; no image, boot or hardware",
        "buildroot": {
            "minimal": resolve_buildroot(
                args.buildroot_dir, out, "minimal",
                arch.render_buildroot_defconfig(minimal_src, "arm64"),
                ROOT / "bootstrap/independent-base"),
            "owner": resolve_buildroot(
                args.buildroot_dir, out, "owner", owner_text,
                ROOT / "bootstrap/independent-base"),
            "surface": resolve_buildroot(
                args.buildroot_dir, out, "surface",
                arch.render_buildroot_defconfig(surface_src, "arm64"),
                ROOT / "bootstrap/surface-runtime/external"),
        },
        "kernel": resolve_kernel(args.kernel_dir, out),
        "qemu_virt": qemu_probe(),
    }
    print(json.dumps(receipt, indent=2))
    drops = [d for section in receipt["buildroot"].values()
             for d in section["dropped"]]
    drops += receipt["kernel"]["dropped"]
    return 1 if drops else 0


if __name__ == "__main__":
    raise SystemExit(main())

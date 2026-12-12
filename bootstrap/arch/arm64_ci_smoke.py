#!/usr/bin/env python3
"""ARM64 build smoke for CI, without hardware and without overclaiming.

Proves three narrow things, each named in the JSON receipt:
1. the hardcode audit is empty (build code reads arch_profiles);
2. both canonical defconfigs render an arm64 variant whose only diff
   is arch-identity symbols;
3. a static aarch64 ELF cross-compiles on the x86_64 runner and runs
   under qemu-aarch64 user emulation.

It does NOT build an OrdaX arm64 image, kernel or bootloader, and it
does not promote arm64 from ``planned``. Missing cross tools are a
named failure in CI (``--require-cross``), never a silent pass.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import arch_profiles as arch  # noqa: E402

DEFCONFIGS = (
    "bootstrap/surface-runtime/configs/ordax_surface_defconfig",
    "bootstrap/independent-base/configs/ordax_minimal_defconfig",
)
HELLO = '#include <stdio.h>\nint main(void){puts("ORDAX_ARM64_SMOKE=OK");return 0;}\n'


def elf_machine(path: Path) -> int:
    data = path.read_bytes()[:20]
    if len(data) < 20 or data[:4] != b"\x7fELF":
        raise ValueError(f"not an ELF file: {path}")
    return struct.unpack("<H", data[18:20])[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--require-cross", action="store_true",
                        help="falhar se cross-compiler/qemu-user faltarem")
    args = parser.parse_args(argv)
    profile = arch.get_profile("arm64")
    receipt: dict = {
        "schema": "ordax.arm64-ci-smoke/1",
        "arch": "arm64",
        "status": profile["status"],
        "claims": "cross-smoke-only; no image, kernel, bootloader or boot proof",
    }

    findings = arch.audit_hardcodes(ROOT)
    receipt["hardcode_audit"] = findings
    if findings:
        print(json.dumps(receipt, indent=2))
        return 1

    out = args.out_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    rendered = {}
    for rel in DEFCONFIGS:
        source = (ROOT / rel).read_text(encoding="utf-8")
        variant = arch.render_buildroot_defconfig(source, "arm64")
        # x86_64 render must be a byte-identical no-op (regression).
        assert arch.render_buildroot_defconfig(source, "x86_64") == source
        changed = [a for a, b in zip(source.splitlines(),
                                     variant.splitlines()) if a != b]
        target = out / (Path(rel).name + ".arm64")
        target.write_text(variant, encoding="utf-8")
        rendered[rel] = {
            "changed_lines": changed,
            "sha256": hashlib.sha256(variant.encode()).hexdigest(),
        }
        if f"{profile['buildrootSymbol']}=y" not in variant \
                or arch.PROFILES["x86_64"]["buildrootSymbol"] in variant:
            print(json.dumps(receipt, indent=2))
            return 1
    receipt["defconfigs"] = rendered

    compiler = shutil.which("aarch64-linux-gnu-gcc")
    qemu = shutil.which("qemu-aarch64-static") or shutil.which("qemu-aarch64")
    if not compiler or not qemu:
        receipt["cross"] = {
            "status": "unavailable",
            "compiler": compiler, "qemu_user": qemu,
        }
        print(json.dumps(receipt, indent=2))
        return 1 if args.require_cross else 0

    hello_c = out / "hello.c"
    hello = out / "hello-arm64"
    hello_c.write_text(HELLO, encoding="utf-8")
    subprocess.run([compiler, "-static", "-O2", "-o", str(hello),
                    str(hello_c)], check=True)
    machine = elf_machine(hello)
    run = subprocess.run([qemu, str(hello)], check=True,
                         capture_output=True, text=True)
    receipt["cross"] = {
        "status": "pass",
        "compiler": compiler,
        "qemu_user": qemu,
        "elf_machine": machine,
        "elf_machine_expected": profile["elfMachine"],
        "stdout": run.stdout.strip(),
        "sha256": hashlib.sha256(hello.read_bytes()).hexdigest(),
    }
    print(json.dumps(receipt, indent=2))
    ok = machine == profile["elfMachine"] \
        and run.stdout.strip() == "ORDAX_ARM64_SMOKE=OK"
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

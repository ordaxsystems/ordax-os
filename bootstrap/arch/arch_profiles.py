"""Architecture profiles: single source for per-arch build constants.

Today only x86_64 is implemented and physically proven. The arm64
profile records the *target* constants for the port (see
docs/ARM64-AND-DISK-INSTALLER.md) with ``status: planned`` — nothing may
claim arm64 support from this file. Builders should read constants from
here instead of hardcoding ``x86_64``/``BOOTX64.EFI``/``systemd-bootx64``
per call site; :func:`audit_hardcodes` lists the call sites still to
migrate.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

PROFILES: dict[str, dict] = {
    "x86_64": {
        "status": "implemented",
        "buildrootSymbol": "BR2_x86_64",
        "kernelArch": "x86_64",
        "efiFallbackName": "BOOTX64.EFI",
        "systemdBootName": "systemd-bootx64.efi",
        "qemuBinary": "qemu-system-x86_64",
        "qemuMachine": None,  # default pc/q35 as today
        "serialConsole": "ttyS0",
        "notes": "Único alvo com prova física (notebook do dono).",
    },
    "arm64": {
        "status": "planned",
        "buildrootSymbol": "BR2_aarch64",
        "kernelArch": "arm64",
        "efiFallbackName": "BOOTAA64.EFI",
        "systemdBootName": "systemd-bootaa64.efi",
        "qemuBinary": "qemu-system-aarch64",
        "qemuMachine": "virt",
        "serialConsole": "ttyAMA0",
        "notes": ("Sem build, sem prova QEMU, sem hardware. Constantes são "
                  "o alvo do port; verificar cada símbolo na fonte "
                  "pinada (Buildroot/kernel) antes de ligar qualquer "
                  "defconfig — nenhum símbolo chutado entra na imagem."),
    },
}

# Hardcode patterns that must become profile lookups before arm64 builds.
HARDCODE_PATTERNS = (
    re.compile(r"BOOTX64\.EFI|systemd-bootx64"),
    re.compile(r"BR2_x86_64"),
    re.compile(r"qemu-system-x86_64"),
    re.compile(r"\bCONFIG_X86_"),
)
SCAN_SUFFIXES = {".py", ".sh", ".mjs", ".js", ".yml", ".yaml", ".json",
                 ".fragment", ".defconfig", ".md"}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}


def audit_hardcodes(root: Path) -> list[dict]:
    """List files still hardcoding x86_64 build constants."""
    findings: list[dict] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix not in SCAN_SUFFIXES:
            continue
        if SKIP_DIRS & set(path.parts):
            continue
        # Docs/tests/evidence mention the names legitimately; only build
        # code hardcoding them blocks the port.
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] in ("docs", "tests"):
            continue
        if path.name == Path(__file__).name:
            continue
        try:
            text = path.read_text(errors="ignore")
        except OSError:
            continue
        hits = sorted({m.group(0) for pat in HARDCODE_PATTERNS
                       for m in pat.finditer(text)})
        if hits:
            findings.append({"path": str(path.relative_to(root)),
                             "hardcodes": hits})
    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--audit", action="store_true",
                        help="listar hardcodes x86_64 ainda não migrados")
    args = parser.parse_args(argv)
    if args.audit:
        print(json.dumps(audit_hardcodes(args.root), indent=2))
    else:
        print(json.dumps(PROFILES, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

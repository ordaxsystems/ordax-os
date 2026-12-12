"""Architecture profiles: single source for per-arch build constants.

Today only x86_64 is implemented and physically proven. The arm64
profile records the *target* constants for the port (see
docs/ARM64-AND-DISK-INSTALLER.md) with ``status: planned`` — nothing may
claim arm64 support from this file. Builders read constants from here
instead of hardcoding ``x86_64``/``BOOTX64.EFI``/``systemd-bootx64``
per call site; :func:`audit_hardcodes` lists call sites still to
migrate. Arch-owned *data* (the x86_64 defconfigs, the x86 kernel
fragment, source contracts naming their own architecture) is listed
in :data:`ARCH_OWNED_DATA` with a reason: those files are the x86_64
instance, and the arm64 variant is rendered from them, never edited
in place.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

PROFILES: dict[str, dict] = {
    "x86_64": {
        "status": "implemented",
        "buildrootSymbol": "BR2_x86_64",
        "buildrootQemuTargetSymbol": "BR2_PACKAGE_QEMU_TARGET_X86_64",
        "kernelArch": "x86_64",
        "kernelImage": "bzImage",
        "kernelFragment": "bootstrap/kernel/config/ordax.fragment",
        "efiFallbackName": "BOOTX64.EFI",
        "systemdBootName": "systemd-bootx64.efi",
        "peMachine": "pei-x86-64",
        "elfMachine": 62,
        "muslLoader": "ld-musl-x86_64.so.1",
        "toolchainTuple": "x86_64-buildroot-linux-musl",
        "qemuBinary": "qemu-system-x86_64",
        "qemuMachine": "pc",
        "qemuFirmware": "OVMF",
        "serialConsole": "ttyS0",
        "notes": "Único alvo com prova física (notebook do dono).",
    },
    "arm64": {
        "status": "planned",
        "buildrootSymbol": "BR2_aarch64",
        "buildrootQemuTargetSymbol": "BR2_PACKAGE_QEMU_TARGET_AARCH64",
        "kernelArch": "arm64",
        "kernelImage": "Image",
        # No arm64 fragment exists yet: symbols must be verified in the
        # pinned Kconfig before any fragment is written. Naming the
        # absence beats guessing CONFIG_* symbols into an image.
        "kernelFragment": None,
        "efiFallbackName": "BOOTAA64.EFI",
        "systemdBootName": "systemd-bootaa64.efi",
        "peMachine": "pei-aarch64-little",
        "elfMachine": 183,
        "muslLoader": "ld-musl-aarch64.so.1",
        "toolchainTuple": "aarch64-buildroot-linux-musl",
        "qemuBinary": "qemu-system-aarch64",
        "qemuMachine": "virt",
        "qemuFirmware": "AAVMF",
        "serialConsole": "ttyAMA0",
        "notes": ("Sem imagem, sem prova QEMU de boot, sem hardware. "
                  "Constantes são o alvo do port; verificar cada símbolo "
                  "na fonte pinada (Buildroot/kernel) antes de ligar "
                  "qualquer defconfig — nenhum símbolo chutado entra "
                  "na imagem."),
    },
}

ALIASES = {"amd64": "x86_64", "x64": "x86_64", "aarch64": "arm64"}
DEFAULT_ARCH = "x86_64"
ENV_VAR = "ORDAX_ARCH"


class ArchError(ValueError):
    """Unknown architecture or a planned arch used as implemented."""


def normalize_arch(name: str | None) -> str:
    value = (name or DEFAULT_ARCH).strip().lower()
    value = ALIASES.get(value, value)
    if value not in PROFILES:
        raise ArchError(
            f"unknown architecture {name!r}; known: {sorted(PROFILES)}")
    return value


def get_profile(name: str | None = None) -> dict:
    """Profile for ``name`` (default: $ORDAX_ARCH, else x86_64)."""
    arch = normalize_arch(name if name is not None
                          else os.environ.get(ENV_VAR))
    return {"arch": arch, **PROFILES[arch]}


def require_implemented(name: str | None = None, *, what: str) -> dict:
    """Fail named, never silently build/prove the wrong architecture."""
    profile = get_profile(name)
    if profile["status"] != "implemented":
        raise ArchError(
            f"{what}: architecture {profile['arch']} is "
            f"{profile['status']} (no image/boot proof yet); "
            "refusing to substitute x86_64 constants")
    return profile


def render_buildroot_defconfig(text: str, name: str | None = None) -> str:
    """Render a defconfig variant for ``name`` from an x86_64 instance.

    Only arch-identity symbols move (BR2_<arch>, QEMU target); every
    other line is byte-identical, so the x86_64 render is a no-op and
    the arm64 render is reviewable as a two-line diff. Symbol presence
    in the pinned Buildroot is a CI gate, not assumed here.
    """
    profile = get_profile(name)
    out = []
    seen_arch = False
    for line in text.splitlines():
        stripped = line.strip()
        replaced = None
        for other in PROFILES.values():
            if stripped == f"{other['buildrootSymbol']}=y":
                replaced = f"{profile['buildrootSymbol']}=y"
                seen_arch = True
            elif stripped == f"{other['buildrootQemuTargetSymbol']}=y":
                replaced = f"{profile['buildrootQemuTargetSymbol']}=y"
        out.append(replaced if replaced is not None else line)
    if not seen_arch:
        raise ArchError("defconfig has no BR2_<arch>=y identity line")
    return "\n".join(out) + ("\n" if text.endswith("\n") else "")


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
# Arch-owned data: the x86_64 instance itself. Code must not hardcode;
# these files legitimately name x86_64 because they *are* the x86_64
# contract/defconfig/fragment the arm64 variant is rendered from.
ARCH_OWNED_DATA = {
    "boot/esp/source.json": "ESP contract of the x86_64 instance",
    "bootstrap/surface-runtime/source.json":
        "runtime contract, architecture: x86_64 instance",
    "bootstrap/kernel/config/ordax.fragment":
        "x86_64 kernel fragment; arm64 fragment does not exist yet",
    "bootstrap/surface-runtime/configs/ordax_surface_defconfig":
        "x86_64 defconfig instance, arm64 rendered from it",
    "bootstrap/independent-base/configs/ordax_minimal_defconfig":
        "x86_64 defconfig instance, arm64 rendered from it",
}


def audit_hardcodes(root: Path) -> list[dict]:
    """List build-code files still hardcoding x86_64 build constants."""
    findings: list[dict] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix not in SCAN_SUFFIXES \
                and not path.name.endswith("_defconfig"):
            continue
        if SKIP_DIRS & set(path.parts):
            continue
        # Docs/tests/evidence mention the names legitimately; only build
        # code hardcoding them blocks the port.
        rel = path.relative_to(root)
        if rel.parts and rel.parts[0] in ("docs", "tests"):
            continue
        if str(rel) in ARCH_OWNED_DATA:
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
            findings.append({"path": str(rel), "hardcodes": hits})
    return findings


def load_profile_module(root: Path):
    """Import helper for builders: load this module from a repo root."""
    import importlib.util
    path = root / "bootstrap/arch/arch_profiles.py"
    spec = importlib.util.spec_from_file_location("ordax_arch_profiles",
                                                  path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--arch", default=None,
                        help="arquitetura (padrão: $ORDAX_ARCH ou x86_64)")
    parser.add_argument("--audit", action="store_true",
                        help="listar hardcodes x86_64 ainda não migrados")
    parser.add_argument("--field", default=None,
                        help="imprimir um campo do perfil (uso em shell/CI)")
    parser.add_argument("--render-defconfig", type=Path, default=None,
                        metavar="PATH",
                        help="renderizar variante do defconfig p/ --arch")
    args = parser.parse_args(argv)
    try:
        if args.audit:
            findings = audit_hardcodes(args.root)
            print(json.dumps(findings, indent=2))
            return 1 if findings else 0
        if args.render_defconfig is not None:
            sys.stdout.write(render_buildroot_defconfig(
                args.render_defconfig.read_text(encoding="utf-8"),
                args.arch))
            return 0
        profile = get_profile(args.arch)
        if args.field:
            if args.field not in profile:
                raise ArchError(f"unknown profile field {args.field!r}")
            print(profile[args.field])
        else:
            print(json.dumps(profile, indent=2, ensure_ascii=False))
    except ArchError as exc:
        print(f"arch_profiles: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

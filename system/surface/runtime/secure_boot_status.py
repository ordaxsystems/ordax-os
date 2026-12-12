"""Fail-soft, read-only Secure Boot status from UEFI efivars.

The current OrdaX USB images are not signed for Secure Boot (no signed
shim/MOK chain is shipped yet; the fail-soft layout planner is
boot/esp/secure_boot.py, design in docs/SECURE-BOOT.md), so firmware with
Secure Boot enforcing may refuse to boot them before any OrdaX code runs.
This module only *reports*
that state, with pt-BR guidance, once the system is up. It never writes a
firmware variable, never enrols a key and never blocks boot: every
unreadable, missing or malformed input degrades to ``unknown``.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


SECURE_BOOT_STATUS_SCHEMA = "ordax.secure-boot-status/1"

# EFI_GLOBAL_VARIABLE GUID; SecureBoot and SetupMode live under it.
EFI_GLOBAL_VARIABLE_GUID = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
DEFAULT_EFIVARS_ROOT = Path("/sys/firmware/efi/efivars")
SECURE_BOOT_VARIABLE = f"SecureBoot-{EFI_GLOBAL_VARIABLE_GUID}"
SETUP_MODE_VARIABLE = f"SetupMode-{EFI_GLOBAL_VARIABLE_GUID}"
# Shim publishes its variables under its own GUID. ShimVersion present
# means this boot actually came through shim; MokListRT present means a
# MOK list exists. Both are read for presence only, never parsed into
# trust decisions and never written.
SHIM_VARIABLE_GUID = "605dab50-e046-4300-abb6-3dd810dd8b23"
SHIM_VERSION_VARIABLE = f"ShimVersion-{SHIM_VARIABLE_GUID}"
MOK_LIST_RT_VARIABLE = f"MokListRT-{SHIM_VARIABLE_GUID}"

# An efivarfs file is a 4-byte little-endian attribute word followed by the
# payload. Both variables carry a single payload byte (0 or 1), so a valid
# file is exactly 5 bytes; anything else is malformed firmware data.
_EFIVAR_HEADER_BYTES = 4
_EFIVAR_FILE_BYTES = _EFIVAR_HEADER_BYTES + 1

_GUIDANCE = {
    "enabled": (
        "O Secure Boot está ativado e a imagem atual do OrdaX não é "
        "assinada para Secure Boot (ainda não há shim nem chave/MOK do "
        "OrdaX), então o firmware pode recusar a inicialização pelo USB. "
        "Para usar esta imagem, desative o Secure Boot nas configurações "
        "UEFI/BIOS da máquina. Quando existir uma chave/MOK do OrdaX, "
        "enrole essa chave (MOK) em vez de desativar o Secure Boot. "
        "Esta verificação é apenas informativa e nunca bloqueia a "
        "inicialização do OrdaX."
    ),
    "disabled": (
        "O Secure Boot está desativado, então a imagem atual do OrdaX, "
        "que não é assinada para Secure Boot, pode inicializar pelo USB. "
        "Nenhuma ação é necessária. Quando existir uma chave/MOK do "
        "OrdaX, considere reativar o Secure Boot e enrolar essa chave "
        "(MOK). Esta verificação é apenas informativa e nunca bloqueia a "
        "inicialização do OrdaX."
    ),
    "setup-mode": (
        "O firmware está em modo de configuração (Setup Mode), no qual o "
        "Secure Boot não está impondo assinaturas, então a imagem atual "
        "do OrdaX, que não é assinada para Secure Boot, pode inicializar "
        "pelo USB. Ainda não há chave/MOK do OrdaX para enrolar; não "
        "enrole chaves de terceiros. Quando existir uma chave/MOK do "
        "OrdaX, enrole essa chave e saia do modo de configuração. Esta "
        "verificação é apenas informativa e nunca bloqueia a "
        "inicialização do OrdaX."
    ),
    "unknown": (
        "Não foi possível confirmar o estado do Secure Boot (BIOS "
        "legado, efivars indisponível ou variável ilegível). Se o USB do "
        "OrdaX não aparecer ou não inicializar, verifique se a máquina "
        "está em modo UEFI e desative o Secure Boot nas configurações "
        "UEFI/BIOS, pois a imagem atual do OrdaX não é assinada para "
        "Secure Boot. Quando existir uma chave/MOK do OrdaX, enrole essa "
        "chave (MOK) em vez de desativar o Secure Boot. Esta verificação "
        "é apenas informativa e nunca bloqueia a inicialização do OrdaX."
    ),
}


def _read_efivar_byte(path: Path) -> tuple[bool | None, str | None]:
    """Return (value, error_reason); exactly one of the two is not None."""
    try:
        with path.open("rb") as handle:
            # Read one byte past a valid file so an oversized payload is
            # detected as malformed instead of silently truncated.
            raw = handle.read(_EFIVAR_FILE_BYTES + 1)
    except FileNotFoundError:
        return None, "variable-missing"
    except OSError:
        return None, "variable-unreadable"
    if len(raw) != _EFIVAR_FILE_BYTES:
        return None, "variable-malformed"
    payload = raw[_EFIVAR_HEADER_BYTES]
    if payload not in (0, 1):
        return None, "variable-malformed"
    return payload == 1, None


def secure_boot_status(
    efivars_root: str | Path = DEFAULT_EFIVARS_ROOT,
    *,
    secure_boot_path: str | Path | None = None,
    setup_mode_path: str | Path | None = None,
) -> dict[str, Any]:
    """Report Secure Boot state without ever raising or blocking boot.

    ``efivars_root`` and the explicit per-variable paths are injectable so
    tests (and non-standard mounts) never touch the real firmware. An
    explicit path wins over the root-derived one.
    """
    root = Path(efivars_root)
    secure_boot_file = (
        Path(secure_boot_path) if secure_boot_path is not None
        else root / SECURE_BOOT_VARIABLE
    )
    setup_mode_file = (
        Path(setup_mode_path) if setup_mode_path is not None
        else root / SETUP_MODE_VARIABLE
    )

    secure_boot, secure_boot_error = _read_efivar_byte(secure_boot_file)
    setup_mode, _setup_mode_error = _read_efivar_byte(setup_mode_file)

    if secure_boot is None:
        status = "unknown"
        reason = secure_boot_error or "variable-unreadable"
        guidance_key = "unknown"
    elif secure_boot and setup_mode:
        # Setup Mode means signatures are not being enforced even though
        # the SecureBoot variable reads 1; key enrolment is open instead.
        status = "disabled"
        reason = "setup-mode"
        guidance_key = "setup-mode"
    elif secure_boot:
        status = "enabled"
        reason = "secure-boot-enforcing"
        guidance_key = "enabled"
    else:
        status = "disabled"
        reason = "secure-boot-off"
        guidance_key = "disabled"

    def _present(name: str) -> bool:
        try:
            return (root / name).is_file()
        except OSError:
            return False

    return {
        "schema": SECURE_BOOT_STATUS_SCHEMA,
        "status": status,
        "secureBoot": secure_boot,
        "setupMode": setup_mode,
        "shimPresent": _present(SHIM_VERSION_VARIABLE),
        "mokListPresent": _present(MOK_LIST_RT_VARIABLE),
        "reason": reason,
        "guidancePtBr": _GUIDANCE[guidance_key],
        # Fail-soft contract: reporting only, whatever the firmware says.
        "blocksBoot": False,
        "failSoft": True,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Report UEFI Secure Boot status (read-only, fail-soft).",
    )
    parser.add_argument("--efivars-root", type=Path, default=DEFAULT_EFIVARS_ROOT)
    parser.add_argument("--secure-boot-path", type=Path, default=None)
    parser.add_argument("--setup-mode-path", type=Path, default=None)
    args = parser.parse_args(argv)
    print(json.dumps(
        secure_boot_status(
            args.efivars_root,
            secure_boot_path=args.secure_boot_path,
            setup_mode_path=args.setup_mode_path,
        ),
        ensure_ascii=False,
        sort_keys=True,
    ))
    # Unknown is a report, not a failure: never fail a boot path on this.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

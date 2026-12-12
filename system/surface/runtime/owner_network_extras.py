#!/usr/bin/env python3
"""Owner network extras: custom DNS and WireGuard VPN import/status.

Two owner-facing capabilities with no product bureaucracy, in the same
fail-soft contract as the other ``owner_*`` runtime modules: operational
problems never raise and never half-apply; every function returns a dict
with ``ok`` plus named errors ``{"code", "message", "messagePt",
"messageEn"}`` (``message`` follows ``lang``, ``"pt"`` default).

Custom DNS
----------
``set_custom_dns`` validates 1-3 nameserver IPs (IPv4 and/or IPv6;
hostnames, the unspecified address and multicast are refused, loopback
is allowed for a local resolver), snapshots the current ``resolv.conf``
byte-for-byte into a DHCP backup **only the first time** (a second custom
change never overwrites the DHCP original), preserves the existing
``search``/``domain``/``options``/``sortlist`` lines, and atomically
replaces ``resolv.conf`` (temp file in the same directory, fsync,
``os.replace``, mode ``0644``).  ``restore_dhcp_dns`` atomically puts
the backup bytes back and removes the backup, so the next custom change
snapshots fresh DHCP state.  If there is no backup, restore refuses
honestly instead of inventing DHCP servers.  A symlinked
``resolv.conf`` is refused, never followed or replaced: replacing the
link itself would silently break whoever owns the link target (e.g.
systemd-resolved), and writing through it would corrupt their file.

WireGuard
---------
``import_wireguard_config`` parses and validates a wg-quick style
config (``[Interface]`` with a real 32-byte base64 ``PrivateKey`` and
``Address`` CIDRs; at least one ``[Peer]`` with ``PublicKey`` and
``AllowedIPs``), refuses the script hooks (``PreUp``/``PostUp``/
``PreDown``/``PostDown`` -- importing a config must never import code
execution) and any unknown key/section, and stores it atomically as
``<dest_dir>/<name>.conf`` with mode ``0600`` in a ``0700`` directory.
The interface name must be a valid Linux interface name (<= 15 chars,
no path separators), so a config name can never traverse out of
``dest_dir``.  **Key material is never returned, logged or echoed in an
error**: results carry only metadata (peer count, addresses, allowed
IPs, endpoints, whether a preshared key exists).

``wireguard_status`` is honest about absence: if the ``wg`` binary is
not installed it returns ``available=False``, ``connected=False`` and a
named warning instead of pretending.  When ``wg`` exists it only runs
``wg show interfaces`` / ``latest-handshakes`` / ``transfer`` (never
``wg show ... dump``, whose first field is the private key) and reports
interface names, latest handshake age and byte counters -- no public
keys either.

This module deliberately does not bring a tunnel up or down and does
not touch routing: importing + status is the owner surface; activation
belongs to the network owner that also owns DHCP/resolver sync.
"""

from __future__ import annotations

import argparse
import base64
import binascii
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys

__all__ = [
    "SCHEMA",
    "DNS_MARKER",
    "OwnerNetworkError",
    "validate_dns_servers",
    "dns_status",
    "set_custom_dns",
    "restore_dhcp_dns",
    "validate_wireguard_config",
    "import_wireguard_config",
    "list_wireguard_configs",
    "wireguard_status",
    "activate_wireguard",
    "deactivate_wireguard",
]

SCHEMA = "ordax.owner-network-extras/1"
DNS_MARKER = "# Managed by OrdaX owner DNS (custom). Restore DHCP to undo."
_BACKUP_SUFFIX = ".ordax-dhcp-backup"
#: glibc reads at most MAXNS (3) nameserver lines; more would be ignored.
MAX_NAMESERVERS = 3
#: WireGuard rekeys every ~120 s and rejects a session after ~180 s
#: without a handshake; older than that the tunnel carries nothing.
HANDSHAKE_FRESH_SECONDS = 180
_MAX_RESOLV_CONF_BYTES = 64 * 1024
_MAX_WG_CONFIG_BYTES = 64 * 1024
_PRESERVED_RESOLV_KEYS = ("search", "domain", "options", "sortlist")
_IFACE_NAME_RE = re.compile(r"^[A-Za-z0-9_=+.\-]{1,15}$")
_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)

_MESSAGES = {
    "invalid_argument": ("Argumento inválido.", "Invalid argument."),
    "dns_no_servers": (
        "Informe pelo menos um servidor DNS.",
        "Provide at least one DNS server.",
    ),
    "dns_too_many_servers": (
        "No máximo 3 servidores DNS (limite do resolv.conf).",
        "At most 3 DNS servers (the resolv.conf limit).",
    ),
    "dns_invalid_ip": (
        "Servidor DNS inválido: use um IP válido (IPv4 ou IPv6).",
        "Invalid DNS server: use a valid IP (IPv4 or IPv6).",
    ),
    "dns_unspecified_ip": (
        "0.0.0.0 / :: não é um servidor DNS utilizável.",
        "0.0.0.0 / :: is not a usable DNS server.",
    ),
    "dns_multicast_ip": (
        "Endereço multicast não pode ser servidor DNS.",
        "A multicast address cannot be a DNS server.",
    ),
    "resolv_conf_symlink": (
        "resolv.conf é um link simbólico; recusado para não quebrar quem o gerencia.",
        "resolv.conf is a symlink; refused so its owner is not broken.",
    ),
    "resolv_conf_unreadable": (
        "Não foi possível ler o resolv.conf atual.",
        "Could not read the current resolv.conf.",
    ),
    "resolv_conf_unwritable": (
        "Não foi possível escrever o resolv.conf.",
        "Could not write resolv.conf.",
    ),
    "no_dhcp_backup": (
        "Sem backup do DNS do DHCP para restaurar.",
        "No DHCP DNS backup to restore.",
    ),
    "dhcp_backup_invalid": (
        "O backup do DNS do DHCP está inválido; restauração recusada.",
        "The DHCP DNS backup is invalid; restore refused.",
    ),
    "wg_config_not_found": (
        "Arquivo de configuração WireGuard não encontrado.",
        "WireGuard config file not found.",
    ),
    "wg_config_too_large": (
        "Configuração WireGuard grande demais.",
        "WireGuard config is too large.",
    ),
    "wg_config_invalid": (
        "Configuração WireGuard inválida.",
        "Invalid WireGuard config.",
    ),
    "wg_missing_interface": (
        "Configuração sem seção [Interface].",
        "Config has no [Interface] section.",
    ),
    "wg_missing_private_key": (
        "Interface sem PrivateKey válida.",
        "Interface has no valid PrivateKey.",
    ),
    "wg_missing_address": (
        "Interface sem Address (CIDR).",
        "Interface has no Address (CIDR).",
    ),
    "wg_no_peers": (
        "Configuração sem nenhum [Peer].",
        "Config has no [Peer].",
    ),
    "wg_peer_incomplete": (
        "Peer sem PublicKey válida ou sem AllowedIPs.",
        "Peer without a valid PublicKey or without AllowedIPs.",
    ),
    "wg_invalid_key": (
        "Chave WireGuard inválida (base64 de 32 bytes esperado).",
        "Invalid WireGuard key (32-byte base64 expected).",
    ),
    "wg_invalid_cidr": (
        "Endereço CIDR inválido na configuração WireGuard.",
        "Invalid CIDR address in the WireGuard config.",
    ),
    "wg_invalid_endpoint": (
        "Endpoint inválido (esperado host:porta).",
        "Invalid endpoint (host:port expected).",
    ),
    "wg_invalid_value": (
        "Valor inválido na configuração WireGuard.",
        "Invalid value in the WireGuard config.",
    ),
    "wg_unknown_key": (
        "Chave desconhecida na configuração WireGuard; importação recusada.",
        "Unknown key in the WireGuard config; import refused.",
    ),
    "wg_script_hook_refused": (
        "Hooks PreUp/PostUp/PreDown/PostDown executam comandos e são recusados na importação.",
        "PreUp/PostUp/PreDown/PostDown hooks run commands and are refused on import.",
    ),
    "wg_invalid_name": (
        "Nome de interface WireGuard inválido (até 15 caracteres, sem barras).",
        "Invalid WireGuard interface name (up to 15 chars, no slashes).",
    ),
    "wg_config_exists": (
        "Já existe uma configuração WireGuard com esse nome; use overwrite para substituir.",
        "A WireGuard config with that name already exists; use overwrite to replace it.",
    ),
    "wg_dest_unwritable": (
        "Não foi possível gravar a configuração WireGuard.",
        "Could not write the WireGuard config.",
    ),
    "wg_not_installed": (
        "Ferramenta wg não instalada; VPN indisponível nesta máquina.",
        "The wg tool is not installed; VPN is unavailable on this machine.",
    ),
    "wg_status_failed": (
        "Não foi possível consultar o estado do WireGuard.",
        "Could not query WireGuard status.",
    ),
    "wg_quick_not_installed": (
        "Ferramenta wg-quick não instalada; ativação da VPN indisponível.",
        "The wg-quick tool is not installed; VPN activation is unavailable.",
    ),
    "wg_activation_failed": (
        "Não foi possível ativar o túnel WireGuard.",
        "Could not activate the WireGuard tunnel.",
    ),
    "wg_deactivation_failed": (
        "Não foi possível desativar o túnel WireGuard.",
        "Could not deactivate the WireGuard tunnel.",
    ),
}


class OwnerNetworkError(Exception):
    """Named error; ``code`` is stable, messages exist in pt and en.

    ``detail`` may carry a *non-secret* locator (section/key name, an IP
    the owner typed).  Callers must never put key material in it.
    """

    def __init__(self, code: str, detail: str | None = None):
        self.code = code
        self.detail = detail
        pt, en = _MESSAGES.get(code, (code, code))
        self.message_pt = pt
        self.message_en = en
        super().__init__(f"{code}: {en}" + (f" ({detail})" if detail else ""))

    def as_dict(self, lang: str = "pt") -> dict:
        entry = {
            "code": self.code,
            "message": self.message_en if lang == "en" else self.message_pt,
            "messagePt": self.message_pt,
            "messageEn": self.message_en,
        }
        if self.detail is not None:
            entry["detail"] = self.detail
        return entry


def _check_lang(lang: object) -> str:
    return lang if lang in ("pt", "en") else "pt"


def _err(errors: list, code: str, lang: str, detail: str | None = None) -> None:
    errors.append(OwnerNetworkError(code, detail).as_dict(lang))


def _as_path(value: object) -> Path | None:
    if isinstance(value, (str, os.PathLike)) and str(value) and "\x00" not in str(value):
        return Path(value)
    return None


def _fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _atomic_write(path: Path, data: bytes, mode: int) -> None:
    """Write ``data`` to ``path`` atomically (same-dir temp, fsync, replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.ordax-tmp-{secrets.token_hex(6)}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
        _fsync_dir(path.parent)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# Custom DNS
# ---------------------------------------------------------------------------

def _validate_one_dns(value: object) -> tuple[str | None, str | None]:
    """Return (normalized_ip, error_code)."""
    if not isinstance(value, str):
        return None, "dns_invalid_ip"
    text = value.strip()
    if not text or "%" in text:  # zone ids are not portable in resolv.conf
        return None, "dns_invalid_ip"
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return None, "dns_invalid_ip"
    if ip.is_unspecified:
        return None, "dns_unspecified_ip"
    if ip.is_multicast:
        return None, "dns_multicast_ip"
    return ip.compressed, None


def validate_dns_servers(servers, *, lang: str = "pt") -> dict:
    """Validate/normalize a nameserver list; duplicates are dropped."""
    lang = _check_lang(lang)
    errors: list = []
    result = {"ok": False, "servers": [], "errors": errors}
    if isinstance(servers, (str, bytes)) or not isinstance(servers, (list, tuple)):
        _err(errors, "invalid_argument", lang)
        return result
    normalized: list[str] = []
    for value in servers:
        ip, code = _validate_one_dns(value)
        if code is not None:
            # Echoing the owner's own typed value helps them fix it; it
            # is an IP literal attempt, never a secret.  Cap its size.
            detail = str(value)[:64] if isinstance(value, str) else None
            _err(errors, code, lang, detail)
        elif ip not in normalized:
            normalized.append(ip)
    if not errors and not normalized:
        _err(errors, "dns_no_servers", lang)
    if len(normalized) > MAX_NAMESERVERS:
        _err(errors, "dns_too_many_servers", lang)
    result["servers"] = normalized
    result["ok"] = not errors
    return result


def _default_backup_path(resolv_conf: Path) -> Path:
    return resolv_conf.parent / (resolv_conf.name + _BACKUP_SUFFIX)


def _parse_resolv_conf(text: str) -> dict:
    nameservers: list[str] = []
    preserved: list[str] = []
    custom = False
    for raw in text.splitlines():
        line = raw.strip()
        if line == DNS_MARKER:
            custom = True
            continue
        if not line or line.startswith(("#", ";")):
            continue
        parts = line.split()
        key = parts[0].lower()
        if key == "nameserver" and len(parts) >= 2:
            nameservers.append(parts[1])
        elif key in _PRESERVED_RESOLV_KEYS:
            preserved.append(line)
    return {"nameservers": nameservers, "preserved": preserved, "custom": custom}


def _read_resolv_conf(path: Path) -> tuple[bytes | None, str | None]:
    """Return (bytes, error_code); (None, None) means it does not exist."""
    if path.is_symlink():
        return None, "resolv_conf_symlink"
    if not os.path.lexists(path):
        return None, None
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_RESOLV_CONF_BYTES:
            return None, "resolv_conf_unreadable"
        return path.read_bytes(), None
    except OSError:
        return None, "resolv_conf_unreadable"


def dns_status(resolv_conf="/etc/resolv.conf", *, backup_path=None, lang: str = "pt") -> dict:
    """Report current nameservers, custom-vs-DHCP and backup availability."""
    lang = _check_lang(lang)
    errors: list = []
    result = {
        "ok": False,
        "schema": SCHEMA,
        "resolvConf": None,
        "exists": False,
        "symlink": False,
        "custom": False,
        "nameservers": [],
        "backupAvailable": False,
        "backupPath": None,
        "errors": errors,
    }
    path = _as_path(resolv_conf)
    backup = _as_path(backup_path) if backup_path is not None else None
    if path is None or (backup_path is not None and backup is None):
        _err(errors, "invalid_argument", lang)
        return result
    backup = backup or _default_backup_path(path)
    result["resolvConf"] = str(path)
    result["backupPath"] = str(backup)
    result["backupAvailable"] = backup.is_file() and not backup.is_symlink()
    result["symlink"] = path.is_symlink()
    data, code = _read_resolv_conf(path)
    if code == "resolv_conf_symlink":
        # Status still succeeds: reporting the symlink *is* the status.
        result["exists"] = True
        result["ok"] = True
        return result
    if code is not None:
        _err(errors, code, lang)
        return result
    if data is None:
        result["ok"] = True
        return result
    parsed = _parse_resolv_conf(data.decode("utf-8", errors="replace"))
    result.update(
        ok=True,
        exists=True,
        custom=parsed["custom"],
        nameservers=parsed["nameservers"],
    )
    return result


def set_custom_dns(servers, resolv_conf="/etc/resolv.conf", *, backup_path=None,
                   lang: str = "pt") -> dict:
    """Atomically install custom nameservers, backing up DHCP state once."""
    lang = _check_lang(lang)
    errors: list = []
    warnings: list = []
    result = {
        "ok": False,
        "schema": SCHEMA,
        "resolvConf": None,
        "nameservers": [],
        "backupPath": None,
        "backupCreated": False,
        "backupAvailable": False,
        "errors": errors,
        "warnings": warnings,
    }
    path = _as_path(resolv_conf)
    backup = _as_path(backup_path) if backup_path is not None else None
    if path is None or (backup_path is not None and backup is None):
        _err(errors, "invalid_argument", lang)
        return result
    backup = backup or _default_backup_path(path)
    result["resolvConf"] = str(path)
    result["backupPath"] = str(backup)

    validated = validate_dns_servers(servers, lang=lang)
    if not validated["ok"]:
        errors.extend(validated["errors"])
        return result
    normalized = validated["servers"]

    current, code = _read_resolv_conf(path)
    if code is not None:
        _err(errors, code, lang)
        return result
    preserved: list[str] = []
    already_custom = False
    if current is not None:
        parsed = _parse_resolv_conf(current.decode("utf-8", errors="replace"))
        preserved = parsed["preserved"]
        already_custom = parsed["custom"]

    try:
        # Snapshot DHCP state exactly once: only from a non-custom file
        # and only when no backup exists yet.
        if current is not None and not already_custom and not os.path.lexists(backup):
            _atomic_write(backup, current, 0o600)
            result["backupCreated"] = True
        lines = [DNS_MARKER]
        lines.extend(f"nameserver {ip}" for ip in normalized)
        lines.extend(preserved)
        _atomic_write(path, ("\n".join(lines) + "\n").encode("utf-8"), 0o644)
    except OSError:
        _err(errors, "resolv_conf_unwritable", lang)
        return result

    result["backupAvailable"] = backup.is_file() and not backup.is_symlink()
    if not result["backupAvailable"]:
        _err(warnings, "no_dhcp_backup", lang)
    result.update(ok=True, nameservers=normalized)
    return result


def restore_dhcp_dns(resolv_conf="/etc/resolv.conf", *, backup_path=None,
                     keep_backup: bool = False, lang: str = "pt") -> dict:
    """Atomically restore the backed-up DHCP ``resolv.conf`` bytes."""
    lang = _check_lang(lang)
    errors: list = []
    result = {
        "ok": False,
        "schema": SCHEMA,
        "resolvConf": None,
        "nameservers": [],
        "backupPath": None,
        "backupRemoved": False,
        "errors": errors,
    }
    path = _as_path(resolv_conf)
    backup = _as_path(backup_path) if backup_path is not None else None
    if path is None or (backup_path is not None and backup is None):
        _err(errors, "invalid_argument", lang)
        return result
    backup = backup or _default_backup_path(path)
    result["resolvConf"] = str(path)
    result["backupPath"] = str(backup)

    if path.is_symlink():
        _err(errors, "resolv_conf_symlink", lang)
        return result
    if backup.is_symlink() or not backup.is_file():
        _err(errors, "no_dhcp_backup", lang)
        return result
    try:
        if backup.stat().st_size > _MAX_RESOLV_CONF_BYTES:
            _err(errors, "dhcp_backup_invalid", lang)
            return result
        data = backup.read_bytes()
    except OSError:
        _err(errors, "dhcp_backup_invalid", lang)
        return result
    parsed = _parse_resolv_conf(data.decode("utf-8", errors="replace"))
    # Never restore a file that would leave the machine without DNS or
    # that is itself a custom file masquerading as the DHCP backup.
    valid = [ip for ip in parsed["nameservers"] if _validate_one_dns(ip)[0] is not None]
    if parsed["custom"] or not valid or len(valid) != len(parsed["nameservers"]):
        _err(errors, "dhcp_backup_invalid", lang)
        return result
    try:
        _atomic_write(path, data, 0o644)
        if not keep_backup:
            os.unlink(backup)
            _fsync_dir(backup.parent)
            result["backupRemoved"] = True
    except OSError:
        _err(errors, "resolv_conf_unwritable", lang)
        return result
    result.update(ok=True, nameservers=parsed["nameservers"])
    return result


# ---------------------------------------------------------------------------
# WireGuard
# ---------------------------------------------------------------------------

_INTERFACE_KEYS = {
    "privatekey": "PrivateKey",
    "address": "Address",
    "dns": "DNS",
    "mtu": "MTU",
    "listenport": "ListenPort",
    "table": "Table",
    "fwmark": "FwMark",
}
_PEER_KEYS = {
    "publickey": "PublicKey",
    "presharedkey": "PresharedKey",
    "allowedips": "AllowedIPs",
    "endpoint": "Endpoint",
    "persistentkeepalive": "PersistentKeepalive",
}
_SCRIPT_HOOKS = {"preup", "postup", "predown", "postdown"}


def _is_wg_key(value: str) -> bool:
    """A WireGuard key is base64 for exactly 32 bytes (44 chars, one pad)."""
    if len(value) != 44 or not value.endswith("="):
        return False
    try:
        return len(base64.b64decode(value, validate=True)) == 32
    except (binascii.Error, ValueError):
        return False


def _split_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _valid_cidrs(values: list[str], *, interface: bool) -> list[str] | None:
    normalized = []
    for value in values:
        try:
            if interface:
                normalized.append(str(ipaddress.ip_interface(value)))
            else:
                normalized.append(str(ipaddress.ip_network(value, strict=False)))
        except ValueError:
            return None
    return normalized


def _valid_endpoint(value: str) -> bool:
    text = value.strip()
    if text.startswith("["):
        closing = text.find("]")
        if closing < 0 or not text[closing + 1:].startswith(":"):
            return False
        host, port = text[1:closing], text[closing + 2:]
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            return False
    else:
        host, sep, port = text.rpartition(":")
        if not sep or not host:
            return False
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if not _HOSTNAME_RE.match(host):
                return False
    return port.isdigit() and 1 <= int(port) <= 65535


def _valid_int(value: str, low: int, high: int) -> bool:
    return value.isdigit() and low <= int(value) <= high


def validate_wireguard_config(config_text, *, lang: str = "pt") -> dict:
    """Validate a wg-quick config; the summary never contains key material."""
    lang = _check_lang(lang)
    errors: list = []
    result = {
        "ok": False,
        "schema": SCHEMA,
        "addresses": [],
        "dns": [],
        "mtu": None,
        "listenPort": None,
        "peerCount": 0,
        "peers": [],
        "errors": errors,
    }
    if not isinstance(config_text, str) or len(config_text.encode("utf-8", "ignore")) > _MAX_WG_CONFIG_BYTES:
        _err(errors, "invalid_argument", lang)
        return result
    # A leading UTF-8 BOM (Windows editors, provider download portals)
    # is framing, not content: without stripping it the first line is
    # "\ufeff[Interface]" and never parses as a section header.
    if config_text.startswith("\ufeff"):
        config_text = config_text[1:]

    interface: dict[str, list[str]] | None = None
    peers: list[dict[str, list[str]]] = []
    section: dict[str, list[str]] | None = None
    section_name = ""
    for raw in config_text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip().lower()
            if name == "interface":
                if interface is not None:
                    _err(errors, "wg_config_invalid", lang, "Interface")
                    return result
                interface = {}
                section, section_name = interface, "Interface"
            elif name == "peer":
                section = {}
                peers.append(section)
                section_name = "Peer"
            else:
                _err(errors, "wg_config_invalid", lang, line[1:-1].strip()[:32])
                return result
            continue
        if section is None or "=" not in line:
            _err(errors, "wg_config_invalid", lang, section_name or None)
            return result
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        # Inline comments are part of wg-quick files; values never
        # legitimately contain '#' or ';' (keys are base64).
        for marker in ("#", ";"):
            if marker in value:
                value = value.split(marker, 1)[0].strip()
        lowered = key.lower()
        if lowered in _SCRIPT_HOOKS:
            _err(errors, "wg_script_hook_refused", lang, key)
            return result
        allowed = _INTERFACE_KEYS if section_name == "Interface" else _PEER_KEYS
        if lowered not in allowed:
            _err(errors, "wg_unknown_key", lang, f"{section_name}.{key}"[:64])
            return result
        canonical = allowed[lowered]
        if canonical in ("PrivateKey", "PublicKey", "PresharedKey", "Endpoint",
                         "MTU", "ListenPort", "PersistentKeepalive", "Table", "FwMark"):
            if canonical in section:
                _err(errors, "wg_config_invalid", lang, f"{section_name}.{canonical}")
                return result
            section[canonical] = [value]
        else:  # Address / DNS / AllowedIPs may repeat and accumulate.
            section.setdefault(canonical, []).extend(_split_list(value))

    if interface is None:
        _err(errors, "wg_missing_interface", lang)
        return result
    private = interface.get("PrivateKey", [""])[0]
    if not private:
        _err(errors, "wg_missing_private_key", lang)
        return result
    if not _is_wg_key(private):
        _err(errors, "wg_invalid_key", lang, "Interface.PrivateKey")
        return result
    addresses = _valid_cidrs(interface.get("Address", []), interface=True)
    if addresses is None:
        _err(errors, "wg_invalid_cidr", lang, "Interface.Address")
        return result
    if not addresses:
        _err(errors, "wg_missing_address", lang)
        return result
    dns_values = interface.get("DNS", [])
    for value in dns_values:
        ip, _code = _validate_one_dns(value)
        if ip is None and not _HOSTNAME_RE.match(value):
            _err(errors, "wg_invalid_value", lang, "Interface.DNS")
            return result
    if "MTU" in interface and not _valid_int(interface["MTU"][0], 576, 65535):
        _err(errors, "wg_invalid_value", lang, "Interface.MTU")
        return result
    if "ListenPort" in interface and not _valid_int(interface["ListenPort"][0], 0, 65535):
        _err(errors, "wg_invalid_value", lang, "Interface.ListenPort")
        return result
    if "Table" in interface and interface["Table"][0] not in ("auto", "off") \
            and not _valid_int(interface["Table"][0], 0, 4294967295):
        _err(errors, "wg_invalid_value", lang, "Interface.Table")
        return result
    if "FwMark" in interface and interface["FwMark"][0] != "off" \
            and not _valid_int(interface["FwMark"][0], 0, 4294967295):
        _err(errors, "wg_invalid_value", lang, "Interface.FwMark")
        return result

    if not peers:
        _err(errors, "wg_no_peers", lang)
        return result
    peer_summaries = []
    for index, peer in enumerate(peers):
        public = peer.get("PublicKey", [""])[0]
        allowed_ips = _valid_cidrs(peer.get("AllowedIPs", []), interface=False)
        if not public or not peer.get("AllowedIPs"):
            _err(errors, "wg_peer_incomplete", lang, f"Peer[{index}]")
            return result
        if not _is_wg_key(public):
            _err(errors, "wg_invalid_key", lang, f"Peer[{index}].PublicKey")
            return result
        if "PresharedKey" in peer and not _is_wg_key(peer["PresharedKey"][0]):
            _err(errors, "wg_invalid_key", lang, f"Peer[{index}].PresharedKey")
            return result
        if allowed_ips is None:
            _err(errors, "wg_invalid_cidr", lang, f"Peer[{index}].AllowedIPs")
            return result
        endpoint = peer.get("Endpoint", [None])[0]
        if endpoint is not None and not _valid_endpoint(endpoint):
            _err(errors, "wg_invalid_endpoint", lang, f"Peer[{index}].Endpoint")
            return result
        if "PersistentKeepalive" in peer and not _valid_int(
            peer["PersistentKeepalive"][0], 0, 65535
        ):
            _err(errors, "wg_invalid_value", lang, f"Peer[{index}].PersistentKeepalive")
            return result
        peer_summaries.append({
            "allowedIps": allowed_ips,
            "endpoint": endpoint,
            "hasPresharedKey": "PresharedKey" in peer,
            "persistentKeepalive": (
                int(peer["PersistentKeepalive"][0]) if "PersistentKeepalive" in peer else None
            ),
        })

    result.update(
        ok=True,
        addresses=addresses,
        dns=dns_values,
        mtu=int(interface["MTU"][0]) if "MTU" in interface else None,
        listenPort=int(interface["ListenPort"][0]) if "ListenPort" in interface else None,
        peerCount=len(peers),
        peers=peer_summaries,
    )
    return result


def import_wireguard_config(dest_dir, *, source_path=None, config_text=None,
                            name=None, overwrite: bool = False,
                            lang: str = "pt") -> dict:
    """Validate and store a WireGuard config as ``<dest_dir>/<name>.conf`` 0600."""
    lang = _check_lang(lang)
    errors: list = []
    result = {
        "ok": False,
        "schema": SCHEMA,
        "name": None,
        "path": None,
        "mode": "0600",
        "summary": None,
        "errors": errors,
    }
    dest = _as_path(dest_dir)
    if dest is None or (source_path is None) == (config_text is None):
        _err(errors, "invalid_argument", lang)
        return result

    if source_path is not None:
        source = _as_path(source_path)
        if source is None:
            _err(errors, "invalid_argument", lang)
            return result
        if not source.is_file():
            _err(errors, "wg_config_not_found", lang)
            return result
        try:
            if source.stat().st_size > _MAX_WG_CONFIG_BYTES:
                _err(errors, "wg_config_too_large", lang)
                return result
            config_text = source.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            _err(errors, "wg_config_invalid", lang)
            return result
        except OSError:
            _err(errors, "wg_config_not_found", lang)
            return result
        if name is None:
            name = source.stem
    if not isinstance(name, str) or not _IFACE_NAME_RE.match(name) or name in (".", ".."):
        _err(errors, "wg_invalid_name", lang)
        return result
    result["name"] = name

    # Store the config BOM-free: wg-quick reads the stored file itself
    # and its parser does not skip a byte order mark either.
    if isinstance(config_text, str) and config_text.startswith("\ufeff"):
        config_text = config_text[1:]
    validated = validate_wireguard_config(config_text, lang=lang)
    if not validated["ok"]:
        errors.extend(validated["errors"])
        return result

    target = dest / f"{name}.conf"
    result["path"] = str(target)
    if os.path.lexists(target) and not overwrite:
        _err(errors, "wg_config_exists", lang, name)
        return result
    if target.is_symlink() or (os.path.lexists(target) and not target.is_file()):
        _err(errors, "wg_dest_unwritable", lang, name)
        return result
    try:
        dest.mkdir(parents=True, exist_ok=True)
        os.chmod(dest, 0o700)
        text = config_text if config_text.endswith("\n") else config_text + "\n"
        _atomic_write(target, text.encode("utf-8"), 0o600)
    except OSError:
        _err(errors, "wg_dest_unwritable", lang, name)
        return result
    summary = {key: validated[key] for key in
               ("addresses", "dns", "mtu", "listenPort", "peerCount", "peers")}
    result.update(ok=True, summary=summary)
    return result


def list_wireguard_configs(dest_dir, *, lang: str = "pt") -> dict:
    """List stored configs with key-free summaries (invalid ones named)."""
    lang = _check_lang(lang)
    errors: list = []
    result = {"ok": False, "schema": SCHEMA, "configs": [], "errors": errors}
    dest = _as_path(dest_dir)
    if dest is None:
        _err(errors, "invalid_argument", lang)
        return result
    if not dest.is_dir():
        result["ok"] = True
        return result
    configs = []
    for entry in sorted(dest.glob("*.conf")):
        item = {"name": entry.stem, "path": str(entry), "valid": False,
                "mode": None, "summary": None, "errorCode": None}
        try:
            item["mode"] = oct(stat.S_IMODE(entry.lstat().st_mode))
            if entry.is_symlink() or entry.stat().st_size > _MAX_WG_CONFIG_BYTES:
                item["errorCode"] = "wg_config_invalid"
            else:
                validated = validate_wireguard_config(
                    entry.read_bytes().decode("utf-8"), lang=lang
                )
                if validated["ok"]:
                    item["valid"] = True
                    item["summary"] = {key: validated[key] for key in
                                       ("addresses", "dns", "mtu", "listenPort",
                                        "peerCount", "peers")}
                else:
                    item["errorCode"] = validated["errors"][0]["code"]
        except (OSError, UnicodeDecodeError):
            item["errorCode"] = "wg_config_invalid"
        configs.append(item)
    result.update(ok=True, configs=configs)
    return result


def _default_runner(argv: list[str]) -> tuple[int, str]:
    completed = subprocess.run(
        argv, capture_output=True, text=True, timeout=5, check=False
    )
    return completed.returncode, completed.stdout


def wireguard_status(dest_dir=None, *, wg_binary=None, runner=None,
                     sysfs_module="/sys/module/wireguard", lang: str = "pt") -> dict:
    """Honest WireGuard status: tool presence, interfaces, handshakes.

    ``available=False`` + ``connected=False`` when ``wg`` is absent --
    never a fabricated tunnel.  ``runner(argv) -> (returncode, stdout)``
    is injectable for tests; raw ``wg`` output is parsed and discarded,
    never returned (and ``dump`` is never requested: it prints the
    private key).
    """
    lang = _check_lang(lang)
    errors: list = []
    warnings: list = []
    result = {
        "ok": True,
        "schema": SCHEMA,
        "available": False,
        "wgQuickAvailable": False,
        "kernelModulePresent": None,
        "connected": False,
        "interfaces": [],
        "configs": [],
        "errors": errors,
        "warnings": warnings,
    }
    if dest_dir is not None:
        listed = list_wireguard_configs(dest_dir, lang=lang)
        result["configs"] = [
            {"name": item["name"], "valid": item["valid"],
             "active": False, "connected": False,
             "handshakeState": "unknown"}
            for item in listed["configs"]
        ]
    module_path = _as_path(sysfs_module) if sysfs_module is not None else None
    if module_path is not None:
        result["kernelModulePresent"] = module_path.is_dir()
    result["wgQuickAvailable"] = _host_tool_argv("wg-quick", []) is not None

    # wg lives in the host rootfs; from the Surface chroot it runs via
    # chroot /proc/1/root. An injected wg_binary keeps the plain argv.
    def wg_argv(*args: str) -> list[str] | None:
        if wg_binary is not None:
            return [wg_binary, *args]
        return _host_tool_argv("wg", list(args))

    if wg_argv("show", "interfaces") is None:
        _err(warnings, "wg_not_installed", lang)
        return result
    result["available"] = True
    run = runner or _default_runner
    try:
        code, stdout = run(wg_argv("show", "interfaces"))
    except (OSError, subprocess.SubprocessError):
        _err(errors, "wg_status_failed", lang)
        result["ok"] = False
        return result
    if code != 0:
        _err(errors, "wg_status_failed", lang)
        result["ok"] = False
        return result

    now = int(datetime.now(timezone.utc).timestamp())
    interfaces = []
    for iface in stdout.split():
        if not _IFACE_NAME_RE.match(iface):
            continue
        entry = {"name": iface, "connected": False,
                 "handshakeState": "unknown",
                 "latestHandshakeAgeSeconds": None,
                 "receivedBytes": None, "sentBytes": None}
        try:
            code, handshakes = run(wg_argv("show", iface, "latest-handshakes"))
            if code == 0:
                stamps = []
                for line in handshakes.splitlines():
                    fields = line.split()
                    # fields[0] is a peer public key: parsed, never kept.
                    if len(fields) == 2 and fields[1].isdigit() and int(fields[1]) > 0:
                        stamps.append(int(fields[1]))
                if stamps:
                    age = max(0, now - max(stamps))
                    entry["latestHandshakeAgeSeconds"] = age
                    entry["connected"] = age <= HANDSHAKE_FRESH_SECONDS
                    entry["handshakeState"] = (
                        "fresh" if entry["connected"] else "stale"
                    )
                else:
                    # wg answered and no peer ever handshook: the
                    # interface is up, the tunnel is not connected.
                    entry["handshakeState"] = "never"
            code, transfer = run(wg_argv("show", iface, "transfer"))
            if code == 0:
                received = sent = 0
                seen = False
                for line in transfer.splitlines():
                    fields = line.split()
                    if len(fields) == 3 and fields[1].isdigit() and fields[2].isdigit():
                        received += int(fields[1])
                        sent += int(fields[2])
                        seen = True
                if seen:
                    entry["receivedBytes"] = received
                    entry["sentBytes"] = sent
        except (OSError, subprocess.SubprocessError):
            _err(warnings, "wg_status_failed", lang, iface)
        interfaces.append(entry)
    result["interfaces"] = interfaces
    result["connected"] = any(entry["connected"] for entry in interfaces)
    by_name = {entry["name"]: entry for entry in interfaces}
    for config in result["configs"]:
        entry = by_name.get(config["name"])
        if entry is not None:
            config["active"] = True
            config["connected"] = entry["connected"]
            config["handshakeState"] = entry["handshakeState"]
    return result



# Host rootfs tools: the Surface runtime chroot has no wg/ip; PID 1's
# root is the host rootfs. Same mechanism as the MCP agent's host_exec.
_HOST_ROOT = Path(os.environ.get("ORDAX_HOST_ROOT", "/proc/1/root"))
_HOST_TOOL_PATHS = {
    "wg": "/usr/bin/wg",
    "wg-quick": "/usr/bin/wg-quick",
}


def _host_tool_argv(name: str, args: list[str]) -> list[str] | None:
    """Argv running a host-rootfs tool, or None when it exists nowhere."""
    absolute = _HOST_TOOL_PATHS[name]
    try:
        distinct_host = _HOST_ROOT.resolve() != Path("/").resolve()
    except OSError:
        distinct_host = False
    busybox = shutil.which("busybox")
    if distinct_host and busybox and os.access(
        _HOST_ROOT / absolute.lstrip("/"), os.X_OK
    ):
        return [busybox, "chroot", str(_HOST_ROOT), absolute, *args]
    local = shutil.which(name)
    if local:
        return [local, *args]
    return None


def _run_bounded(argv: list[str], timeout: float) -> tuple[int, str]:
    completed = subprocess.run(
        argv, capture_output=True, text=True, timeout=timeout, check=False
    )
    return completed.returncode, completed.stdout


def _wg_interfaces(runner, wg_binary) -> list[str] | None:
    """Active interface names, or None when wg cannot be queried."""
    if wg_binary is not None:
        argv = [wg_binary, "show", "interfaces"]
    else:
        argv = _host_tool_argv("wg", ["show", "interfaces"])
        if argv is None:
            return None
    try:
        code, stdout = runner(argv)
    except (OSError, subprocess.SubprocessError):
        return None
    if code != 0:
        return None
    return [name for name in stdout.split() if _IFACE_NAME_RE.match(name)]


def _wireguard_switch(dest_dir, name, *, up: bool, runner=None,
                      wg_binary=None, wg_quick_binary=None,
                      lang: str = "pt") -> dict:
    lang = _check_lang(lang)
    errors: list = []
    result = {
        "ok": False,
        "schema": SCHEMA,
        "name": name if isinstance(name, str) else None,
        "active": False,
        "alreadyActive": False,
        "alreadyInactive": False,
        "errors": errors,
    }
    dest = _as_path(dest_dir)
    if dest is None or not isinstance(name, str) or not _IFACE_NAME_RE.match(name):
        _err(errors, "wg_invalid_name", lang)
        return result
    config = dest / f"{name}.conf"
    if up:
        if config.is_symlink() or not config.is_file():
            _err(errors, "wg_config_not_found", lang, name)
            return result
        try:
            if config.stat().st_size > _MAX_WG_CONFIG_BYTES:
                _err(errors, "wg_config_too_large", lang, name)
                return result
            validated = validate_wireguard_config(
                config.read_bytes().decode("utf-8"), lang=lang
            )
        except (OSError, UnicodeDecodeError):
            _err(errors, "wg_config_invalid", lang, name)
            return result
        if not validated["ok"]:
            errors.extend(validated["errors"])
            return result

    run = runner or (lambda argv: _run_bounded(argv, 30.0))
    interfaces = _wg_interfaces(run, wg_binary)
    if interfaces is None:
        _err(errors, "wg_not_installed", lang)
        return result
    if up and name in interfaces:
        result.update(ok=True, active=True, alreadyActive=True)
        return result
    if not up and name not in interfaces:
        result.update(ok=True, active=False, alreadyInactive=True)
        return result

    # wg-quick takes the config path; the interface name is its stem.
    # The state bind is the same path on host and in the chroot.
    if wg_quick_binary is not None:
        argv = [wg_quick_binary, "up" if up else "down", str(config)]
    else:
        argv = _host_tool_argv(
            "wg-quick", ["up" if up else "down", str(config)]
        )
        if argv is None:
            _err(errors, "wg_quick_not_installed", lang)
            return result
    try:
        code, _stdout = run(argv)
    except (OSError, subprocess.SubprocessError):
        code = 1
    if code != 0:
        # Raw wg-quick output is never returned: named code only. A
        # failed up may have left a partial interface; wg-quick's own
        # trap removes it, and status stays the honest witness.
        _err(errors, "wg_activation_failed" if up else "wg_deactivation_failed",
             lang, name)
        return result
    result.update(ok=True, active=up)
    return result


def activate_wireguard(dest_dir, name, *, runner=None, wg_binary=None,
                       wg_quick_binary=None, lang: str = "pt") -> dict:
    """Bring an imported tunnel up via host wg-quick. Idempotent."""
    return _wireguard_switch(
        dest_dir, name, up=True, runner=runner, wg_binary=wg_binary,
        wg_quick_binary=wg_quick_binary, lang=lang,
    )


def deactivate_wireguard(dest_dir, name, *, runner=None, wg_binary=None,
                         wg_quick_binary=None, lang: str = "pt") -> dict:
    """Bring a tunnel down via host wg-quick. Idempotent."""
    return _wireguard_switch(
        dest_dir, name, up=False, runner=runner, wg_binary=wg_binary,
        wg_quick_binary=wg_quick_binary, lang=lang,
    )


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="owner_network_extras",
        description="DNS personalizado e VPN WireGuard do dono.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    dns_show = sub.add_parser("dns-status")
    dns_show.add_argument("--resolv-conf", default="/etc/resolv.conf")
    dns_set = sub.add_parser("dns-set")
    dns_set.add_argument("servers", nargs="+")
    dns_set.add_argument("--resolv-conf", default="/etc/resolv.conf")
    dns_restore = sub.add_parser("dns-restore")
    dns_restore.add_argument("--resolv-conf", default="/etc/resolv.conf")
    wg_import = sub.add_parser("wg-import")
    wg_import.add_argument("source")
    wg_import.add_argument("--dest-dir", required=True)
    wg_import.add_argument("--name")
    wg_import.add_argument("--overwrite", action="store_true")
    wg_list = sub.add_parser("wg-list")
    wg_list.add_argument("--dest-dir", required=True)
    wg_status = sub.add_parser("wg-status")
    wg_status.add_argument("--dest-dir")
    for command in ("wg-up", "wg-down"):
        switch = sub.add_parser(command)
        switch.add_argument("name")
        switch.add_argument("--dest-dir", required=True)
    args = parser.parse_args(argv)
    if args.command == "dns-status":
        result = dns_status(args.resolv_conf)
    elif args.command == "dns-set":
        result = set_custom_dns(args.servers, args.resolv_conf)
    elif args.command == "dns-restore":
        result = restore_dhcp_dns(args.resolv_conf)
    elif args.command == "wg-import":
        result = import_wireguard_config(
            args.dest_dir, source_path=args.source,
            name=args.name, overwrite=args.overwrite,
        )
    elif args.command == "wg-list":
        result = list_wireguard_configs(args.dest_dir)
    elif args.command == "wg-up":
        result = activate_wireguard(args.dest_dir, args.name)
    elif args.command == "wg-down":
        result = deactivate_wireguard(args.dest_dir, args.name)
    else:
        result = wireguard_status(args.dest_dir)
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(_main())

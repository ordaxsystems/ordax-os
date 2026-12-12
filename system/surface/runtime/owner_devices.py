"""Owner-direct devices: battery detail, printers, disks/installer plan.

Audit finding (frente 2): battery was percent+state only (multi-battery
averaged unweighted, no health/time/low warning), printers did not exist
at all (no CUPS, no USB_PRINTER, no status/print path), and installing to
an internal disk was invisible -- no disk inventory, no plan, only docs
saying it stays out. This module removes those barriers fail-soft:

- ``power_detail``: per-battery health %, cycles, voltage, temperature,
  weighted percent, time-to-empty/full estimate, low/critical flags.
- ``printer_status`` / ``print_text``: CUPS via ``lpstat``/``lp`` when
  present; honest ``available: False`` reason when not. Never raises.
- ``disk_inventory`` / ``installer_plan``: read-only sysfs inventory and
  a named install plan. The plan NEVER writes: it refuses the boot disk,
  removable media and undersized targets, and names the exact confirm
  phrase a future executor must require (destructive = confirm, per the
  owner rule; everything else is barrier-free).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

SCHEMA = "ordax.owner-devices/1"
MIN_INSTALL_BYTES = 8 * 1024**3
MAX_PRINT_CHARS = 200_000
_DEVICE_RE = re.compile(r"^[a-z][a-z0-9]{0,15}$")
_PRINTER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _int(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii", errors="ignore").strip()[:32])
    except (OSError, ValueError):
        return None


def _text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()[:128]
    except OSError:
        return ""


# ---------------------------------------------------------------- battery
def power_detail(root: str | Path = "/sys/class/power_supply") -> dict[str, Any]:
    root = Path(root)
    batteries: list[dict[str, Any]] = []
    external: list[bool] = []
    try:
        names = sorted(os.listdir(root))[:64]
    except OSError:
        return {"schema": SCHEMA, "battery": None, "batteries": [],
                "externalPower": None, "reason": "power-supply-unavailable"}
    for name in names:
        path = root / name
        if not path.is_dir():
            continue
        kind = _text(path / "type").lower()
        if kind != "battery":
            online = _int(path / "online")
            if online in (0, 1):
                external.append(bool(online))
            continue
        if _int(path / "present") == 0:
            continue
        energy_now, energy_full = _int(path / "energy_now"), _int(path / "energy_full")
        charge_now, charge_full = _int(path / "charge_now"), _int(path / "charge_full")
        full_design = _int(path / "energy_full_design") or _int(path / "charge_full_design")
        full = energy_full or charge_full
        now = energy_now if energy_now is not None else charge_now
        percent = _int(path / "capacity")
        if percent is None or not 0 <= percent <= 100:
            percent = (round(now * 100 / full) if now is not None and full else None)
        if percent is None:
            continue
        state = {"charging": "charging", "discharging": "discharging",
                 "full": "full", "not charging": "not-charging"}.get(
                     _text(path / "status").lower(), "unknown")
        power_uw = _int(path / "power_now")
        current_ua = _int(path / "current_now")
        minutes = None
        # energy(uWh)/power(uW) or charge(uAh)/current(uA) -> hours.
        rate, amount = (power_uw, energy_now) if power_uw else (current_ua, charge_now)
        full_amount = energy_full if power_uw else charge_full
        if rate and amount is not None:
            if state == "discharging":
                minutes = round(amount / rate * 60)
            elif state == "charging" and full_amount and full_amount > amount:
                minutes = round((full_amount - amount) / rate * 60)
        voltage_uv = _int(path / "voltage_now")
        temp = _int(path / "temp")
        batteries.append({
            "name": name, "percent": max(0, min(100, percent)), "state": state,
            "healthPercent": (max(0, min(100, round(full * 100 / full_design)))
                              if full and full_design else None),
            "cycleCount": _int(path / "cycle_count"),
            "voltageVolts": round(voltage_uv / 1e6, 2) if voltage_uv else None,
            "temperatureCelsius": round(temp / 10, 1) if temp is not None else None,
            "minutesRemaining": minutes,
            "_weight": full or 1,
        })
    battery = None
    if batteries:
        total_weight = sum(b["_weight"] for b in batteries)
        percent = round(sum(b["percent"] * b["_weight"] for b in batteries) / total_weight)
        states = {b["state"] for b in batteries}
        state = ("charging" if "charging" in states else
                 "full" if states == {"full"} else
                 "discharging" if "discharging" in states else
                 "not-charging" if "not-charging" in states else "unknown")
        known = [b["minutesRemaining"] for b in batteries if b["minutesRemaining"] is not None]
        battery = {"percent": percent, "state": state,
                   "minutesRemaining": max(known) if known else None,
                   "low": percent <= 20 and state == "discharging",
                   "critical": percent <= 10 and state == "discharging"}
    for b in batteries:
        b.pop("_weight", None)
    return {"schema": SCHEMA, "battery": battery, "batteries": batteries,
            "externalPower": True if any(external) else (False if external else None),
            "reason": None}


# ---------------------------------------------------------------- printer
Runner = Callable[..., subprocess.CompletedProcess]


def _run(argv: list[str], runner: Runner | None, **kw: Any) -> subprocess.CompletedProcess:
    return (runner or subprocess.run)(argv, capture_output=True, text=True,
                                      timeout=10, check=False, **kw)


def printer_status(runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    if which("lpstat") is None:
        return {"schema": SCHEMA, "available": False, "reason": "cups-missing",
                "printers": [], "defaultPrinter": None,
                "guidance": "CUPS não está na imagem/runtime; impressora indisponível sem ele."}
    try:
        proc = _run(["lpstat", "-p", "-d"], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"schema": SCHEMA, "available": False, "reason": "cups-unreachable",
                "printers": [], "defaultPrinter": None, "guidance": "cupsd não respondeu."}
    printers, default = [], None
    for line in (proc.stdout or "").splitlines():
        m = re.match(r"printer (\S+) (?:is )?(.*)", line)
        if m:
            printers.append({"name": m.group(1), "state": m.group(2).strip()[:80]})
        m = re.match(r"system default destination: (\S+)", line)
        if m:
            default = m.group(1)
    return {"schema": SCHEMA, "available": True,
            "reason": None if printers else "no-printers",
            "printers": printers, "defaultPrinter": default,
            "guidance": None if printers else "Nenhuma impressora configurada no CUPS."}


def print_text(text: Any, printer: Any = None, runner: Runner | None = None,
               which=shutil.which) -> dict[str, Any]:
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_PRINT_CHARS:
        return {"ok": False, "reason": "print-text-invalid"}
    if printer is not None and not (isinstance(printer, str) and _PRINTER_RE.fullmatch(printer)):
        return {"ok": False, "reason": "printer-name-invalid"}
    if which("lp") is None:
        return {"ok": False, "reason": "cups-missing"}
    argv = ["lp"] + (["-d", printer] if printer else [])
    try:
        proc = _run(argv, runner, input=text)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "reason": "cups-unreachable"}
    if proc.returncode != 0:
        return {"ok": False, "reason": "print-failed",
                "detail": (proc.stderr or "").strip()[:200]}
    return {"ok": True, "reason": None, "detail": (proc.stdout or "").strip()[:200]}


# ------------------------------------------------------------------- disk
def _mounts(proc_mounts: str | Path = "/proc/mounts") -> dict[str, str]:
    result = {}
    try:
        lines = Path(proc_mounts).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return result
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("/dev/"):
            result[parts[0][5:]] = parts[1]
    return result


def disk_inventory(block_root: str | Path = "/sys/block",
                   proc_mounts: str | Path = "/proc/mounts") -> dict[str, Any]:
    root, mounts, disks = Path(block_root), _mounts(proc_mounts), []
    try:
        names = sorted(os.listdir(root))[:64]
    except OSError:
        return {"schema": SCHEMA, "disks": [], "reason": "block-devices-unavailable"}
    for name in names:
        if name.startswith(("loop", "ram", "zram")):
            continue
        path = root / name
        sectors = _int(path / "size")
        if not sectors:
            continue
        partitions = []
        for child in sorted(os.listdir(path)):
            if (path / child / "partition").exists():
                partitions.append({"name": child,
                                   "sizeBytes": (_int(path / child / "size") or 0) * 512,
                                   "mountPoint": mounts.get(child)})
        boot = any(p["mountPoint"] in ("/", "/state", "/ordax/state") for p in partitions) \
            or mounts.get(name) in ("/", "/state")
        disks.append({
            "name": name, "device": f"/dev/{name}", "sizeBytes": sectors * 512,
            "model": _text(path / "device" / "model") or None,
            "removable": _int(path / "removable") == 1,
            "rotational": _int(path / "queue" / "rotational") == 1,
            "isBootDisk": boot, "partitions": partitions,
        })
    return {"schema": SCHEMA, "disks": disks, "reason": None}


def installer_plan(device: Any, block_root: str | Path = "/sys/block",
                   proc_mounts: str | Path = "/proc/mounts") -> dict[str, Any]:
    """Read-only plan; never writes. Destructive step needs exact confirm."""
    name = device[5:] if isinstance(device, str) and device.startswith("/dev/") else device
    if not isinstance(name, str) or not _DEVICE_RE.fullmatch(name):
        return {"ok": False, "reason": "device-invalid", "writes": False}
    disk = next((d for d in disk_inventory(block_root, proc_mounts)["disks"]
                 if d["name"] == name), None)
    if disk is None:
        return {"ok": False, "reason": "device-not-found", "writes": False}
    if disk["isBootDisk"]:
        return {"ok": False, "reason": "device-is-boot-disk", "writes": False, "disk": disk}
    if disk["removable"]:
        return {"ok": False, "reason": "device-removable-use-usb-image", "writes": False, "disk": disk}
    if disk["sizeBytes"] < MIN_INSTALL_BYTES:
        return {"ok": False, "reason": "device-too-small", "writes": False, "disk": disk}
    mounted = [p["name"] for p in disk["partitions"] if p["mountPoint"]]
    return {
        "ok": True, "reason": None, "writes": False, "disk": disk,
        "mountedPartitions": mounted,
        "warning": (f"Instalar em {disk['device']} apaga TODO o conteúdo desse disco, "
                    "incluindo outros sistemas. Backup do state antes (owner-backup)."),
        "confirmPhrase": f"INSTALAR {disk['device']}",
        "steps": [
            "backup do state do dono",
            f"desmontar partições montadas: {', '.join(mounted) or 'nenhuma'}",
            "particionar GPT: ESP FAT32 512 MiB + state ext4 restante",
            "copiar imagem/checkout vivo e semear chave do dono (zero digitação)",
            "instalar entrada UEFI OrdaX; manter USB como recovery",
            "reboot de prova e rollback pelo USB se falhar",
        ],
    }


def owner_devices() -> dict[str, Any]:
    return {"schema": SCHEMA, "power": power_detail(),
            "printers": printer_status(), "disks": disk_inventory()}

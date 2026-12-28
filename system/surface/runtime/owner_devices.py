"""Owner-direct devices: battery detail, printers, scanners, disks/installer plan.

Audit finding (frente 2): battery was percent+state only (multi-battery
averaged unweighted, no health/time/low warning), printers did not exist
at all (no CUPS, no USB_PRINTER, no status/print path), and installing to
an internal disk was invisible -- no disk inventory, no plan, only docs
saying it stays out. This module removes those barriers fail-soft:

- ``power_detail``: per-battery health %, cycles, voltage, temperature,
  weighted percent, time-to-empty/full estimate, low/critical flags.
  Unit-consistent (energy xor charge), signed-rate tolerant, peripheral
  (scope=Device) batteries never drive the system aggregate.
- ``thermal_status``: thermal zones, trip points and cooling devices
  with a named level (normal/warm/hot/critical/unknown).
- ``printer_status`` / ``print_text`` / ``printer_discover`` /
  ``printer_add`` / ``printer_jobs`` / ``printer_cancel``: CUPS via
  ``lpstat``/``lp``/``lpinfo``/``lpadmin``/``cancel`` when present;
  honest ``available: False`` reason when not (missing package vs
  cupsd not answering are distinct). Never raises. cupsd itself is
  started by the first printing request (``on_demand_services``) with
  its config/spool on the persistent state bind, because the runtime
  EROFS is read-only.
- ``scanner_status`` / ``scan_document``: SANE via ``scanimage`` when
  present; scans land in the owner home ``scans/`` directory.
- ``brightness_status`` / ``set_brightness``: display backlight
  (``/sys/class/backlight``, raw/native preferred over ACPI firmware)
  and keyboard backlight (``*kbd_backlight*`` LED class); display
  floor of 5% so the panel can never be driven black by sight.
- ``disk_inventory`` / ``installer_plan``: read-only sysfs inventory and
  a named install plan. The plan NEVER writes: it refuses the boot disk,
  removable media and undersized targets, and names the exact confirm
  phrase a future executor must require (destructive = confirm, per the
  owner rule; everything else is barrier-free).
"""

from __future__ import annotations

import os
import re
import time
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from on_demand_services import ensure_printing

SCHEMA = "ordax.owner-devices/1"
MIN_INSTALL_BYTES = 8 * 1024**3
MAX_PRINT_CHARS = 200_000
_DEVICE_RE = re.compile(r"^[a-z][a-z0-9]{0,15}$")
_PRINTER_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_JOB_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}-\d{1,9}$")
# Device URIs lpadmin may configure: local USB/parallel and network IPP
# family only. No file:/pipe backends (arbitrary command execution).
_PRINTER_URI_RE = re.compile(
    r"^(?:usb|parallel|ipp|ipps|socket|lpd|dnssd|http|https)://[^\s'\"<>]{1,255}$")
_SCANNER_RE = re.compile(r"^[A-Za-z0-9_.:/@-]{1,160}$")
MAX_SCAN_BYTES = 64 * 1024 * 1024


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
        # One unit family per battery: energy (uWh/uW) or charge (uAh/uA).
        # Mixing energy_now with charge_full (or a charge design value)
        # silently produced wrong percent/health on drivers that expose
        # only part of each family.
        unit = None
        now = full = design = rate = None
        for family, now_f, full_f, design_f, rate_f in (
            ("energy", "energy_now", "energy_full", "energy_full_design", "power_now"),
            ("charge", "charge_now", "charge_full", "charge_full_design", "current_now"),
        ):
            cand_now, cand_full = _int(path / now_f), _int(path / full_f)
            if cand_now is not None or cand_full is not None:
                unit, now, full = family, cand_now, cand_full
                design, rate = _int(path / design_f), _int(path / rate_f)
                break
        percent = _int(path / "capacity")
        if percent is None or not 0 <= percent <= 100:
            percent = (round(now * 100 / full)
                       if now is not None and full else None)
        if percent is None:
            continue
        state = {"charging": "charging", "discharging": "discharging",
                 "full": "full", "not charging": "not-charging"}.get(
                     _text(path / "status").lower(), "unknown")
        # Some drivers report discharge current/power as negative.
        rate = abs(rate) if rate else None
        minutes = None
        if rate and now is not None:
            if state == "discharging":
                minutes = round(now / rate * 60)
            elif state == "charging" and full and full > now:
                minutes = round((full - now) / rate * 60)
        voltage_uv = _int(path / "voltage_now")
        temp = _int(path / "temp")
        temp_c = round(temp / 10, 1) if temp is not None else None
        if temp_c is not None and not -20 <= temp_c <= 80:
            temp_c = None  # sentinel/garbage, not a real cell temperature
        level = _text(path / "capacity_level").lower() or None
        scope = _text(path / "scope").lower() or "unknown"
        batteries.append({
            "name": name, "percent": max(0, min(100, percent)), "state": state,
            "scope": scope, "capacityLevel": level,
            "healthPercent": (max(0, min(100, round(full * 100 / design)))
                              if full and design else None),
            "cycleCount": _int(path / "cycle_count"),
            "voltageVolts": round(voltage_uv / 1e6, 2) if voltage_uv else None,
            "temperatureCelsius": temp_c,
            "minutesRemaining": minutes,
            "low": state == "discharging" and (percent <= 20 or level in ("low", "critical")),
            "critical": state == "discharging" and (percent <= 10 or level == "critical"),
            "_weight": full or 1, "_now": now, "_full": full, "_rate": rate,
        })
    # Peripheral (scope=Device) batteries -- mouse, headset -- must not
    # drive the system percent or its low/critical warnings.
    system = [b for b in batteries if b["scope"] != "device"]
    battery = None
    if system:
        total_weight = sum(b["_weight"] for b in system)
        percent = round(sum(b["percent"] * b["_weight"] for b in system) / total_weight)
        states = {b["state"] for b in system}
        state = ("charging" if "charging" in states else
                 "full" if states == {"full"} else
                 "discharging" if "discharging" in states else
                 "not-charging" if "not-charging" in states else "unknown")
        # Aggregate time from totals, not max(): parallel batteries share
        # the load, so sum(amount)/sum(rate) is the honest estimate.
        minutes = None
        active = [b for b in system if b["state"] == state and b["_rate"]
                  and b["_now"] is not None]
        if active and state in ("discharging", "charging"):
            total_rate = sum(b["_rate"] for b in active)
            if state == "discharging":
                minutes = round(sum(b["_now"] for b in active) / total_rate * 60)
            elif all(b["_full"] for b in active):
                minutes = round(sum(b["_full"] - b["_now"] for b in active)
                                / total_rate * 60)
        battery = {"percent": percent, "state": state,
                   "minutesRemaining": minutes,
                   # Aggregate flags follow the aggregate charge; a
                   # single-battery machine also honours capacity_level.
                   "low": state == "discharging" and (percent <= 20 or
                          (len(system) == 1 and system[0]["low"])),
                   "critical": state == "discharging" and (percent <= 10 or
                               (len(system) == 1 and system[0]["critical"]))}
    for b in batteries:
        for key in ("_weight", "_now", "_full", "_rate"):
            b.pop(key, None)
    return {"schema": SCHEMA, "battery": battery, "batteries": batteries,
            "externalPower": True if any(external) else (False if external else None),
            "reason": None}


# ---------------------------------------------------------------- thermal
def thermal_status(root: str | Path = "/sys/class/thermal") -> dict[str, Any]:
    """Thermal zones + cooling devices, fail-soft, never raises.

    Before this, temperature was invisible to the owner: no zone was read
    anywhere and the kernel fragment did not even pin THERMAL/ACPI_THERMAL,
    so a throttling/overheating notebook looked identical to a cool one.
    Level is judged against the zone's own critical trip when present,
    else absolute thresholds; both are reported, nothing is invented.
    """
    root = Path(root)
    zones: list[dict[str, Any]] = []
    cooling: list[dict[str, Any]] = []
    try:
        names = sorted(os.listdir(root))[:128]
    except OSError:
        return {"schema": SCHEMA, "zones": [], "coolingDevices": [],
                "hottestCelsius": None, "level": "unknown",
                "reason": "thermal-unavailable"}
    for name in names:
        path = root / name
        if not path.is_dir():
            continue
        if name.startswith("thermal_zone"):
            milli = _int(path / "temp")
            if milli is None:
                continue
            temp_c = round(milli / 1000, 1)
            if not -20 <= temp_c <= 150:
                continue
            trips = []
            for index in range(16):
                trip_milli = _int(path / f"trip_point_{index}_temp")
                if trip_milli is None:
                    break
                trips.append({
                    "type": _text(path / f"trip_point_{index}_type").lower() or None,
                    "temperatureCelsius": round(trip_milli / 1000, 1),
                })
            zones.append({"name": name,
                          "type": _text(path / "type") or None,
                          "temperatureCelsius": temp_c, "trips": trips})
        elif name.startswith("cooling_device"):
            cur, maximum = _int(path / "cur_state"), _int(path / "max_state")
            if cur is None:
                continue
            cooling.append({"name": name,
                            "type": _text(path / "type") or None,
                            "state": cur, "maxState": maximum,
                            "active": cur > 0})
    hottest = max((z["temperatureCelsius"] for z in zones), default=None)
    if hottest is None:
        level = "unknown"
    else:
        critical_trips = [t["temperatureCelsius"] for z in zones for t in z["trips"]
                          if t["type"] == "critical"]
        critical_at = min(critical_trips) if critical_trips else 100.0
        level = ("critical" if hottest >= critical_at - 5 else
                 "hot" if hottest >= 85 else
                 "warm" if hottest >= 70 else "normal")
    return {"schema": SCHEMA, "zones": zones, "coolingDevices": cooling,
            "hottestCelsius": hottest, "level": level,
            "reason": None if zones else "no-thermal-zones"}


# ---------------------------------------------------------------- printer
Runner = Callable[..., subprocess.CompletedProcess]


def _run(argv: list[str], runner: Runner | None, **kw: Any) -> subprocess.CompletedProcess:
    # CUPS localizes lpstat/lp output; parsing it under the owner's pt-BR
    # locale made every printer invisible ("impressora X está ociosa").
    # Pin the C locale for the tools we parse, never for the owner session.
    env = {**os.environ, "LC_ALL": "C", "LANG": "C"}
    if argv[0] != "scanimage":
        ensure_printing()
    return (runner or subprocess.run)(argv, capture_output=True, text=True,
                                      timeout=10, check=False, env=env, **kw)


def printer_status(runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    if which("lpstat") is None:
        return {"schema": SCHEMA, "available": False, "reason": "cups-missing",
                "printers": [], "defaultPrinter": None,
                "guidance": "CUPS não está na imagem/runtime; impressora indisponível sem ele."}
    try:
        proc = _run(["lpstat", "-p", "-d", "-a"], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"schema": SCHEMA, "available": False, "reason": "cups-unreachable",
                "printers": [], "defaultPrinter": None, "guidance": "cupsd não respondeu."}
    if proc.returncode != 0 and "No destinations added" not in (proc.stderr or ""):
        # cupsd down used to fall through as available/no-printers, sending
        # the owner hunting for a printer that was already configured.
        return {"schema": SCHEMA, "available": False, "reason": "cups-unreachable",
                "printers": [], "defaultPrinter": None,
                "guidance": "cupsd não respondeu.",
                "detail": (proc.stderr or "").strip()[:200]}
    printers, default = [], None
    for line in (proc.stdout or "").splitlines():
        m = re.match(r"printer (\S+) (?:is )?(.*)", line)
        if m:
            state = m.group(2).strip()[:80]
            # CUPS stops a queue on backend error (ErrorPolicy
            # stop-printer): the raw English state hid that jobs pile
            # up forever with no way back. Structure it for the UI.
            printers.append({"name": m.group(1), "state": state,
                             "enabled": not state.startswith("disabled"),
                             "accepting": None})
        m = re.match(r"(\S+) (not )?accepting requests", line)
        if m:
            for printer in printers:
                if printer["name"] == m.group(1):
                    printer["accepting"] = m.group(2) is None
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


def printer_discover(runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    """Devices CUPS can see right now (USB + network backends), via lpinfo."""
    if which("lpinfo") is None:
        return {"schema": SCHEMA, "available": False, "reason": "cups-missing", "devices": []}
    try:
        proc = _run(["lpinfo", "-v"], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"schema": SCHEMA, "available": False, "reason": "cups-unreachable", "devices": []}
    if proc.returncode != 0:
        return {"schema": SCHEMA, "available": False, "reason": "cups-unreachable",
                "devices": [], "detail": (proc.stderr or "").strip()[:200]}
    devices = []
    for line in (proc.stdout or "").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0] in ("direct", "network") and _PRINTER_URI_RE.match(parts[1].strip()):
            devices.append({"kind": parts[0], "uri": parts[1].strip()[:255]})
    return {"schema": SCHEMA, "available": True, "reason": None, "devices": devices[:64]}


def printer_add(name: Any, uri: Any, make_default: Any = False,
                runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    """Configure a queue owner-direct: IPP Everywhere for network/IPP-USB,
    raw queue otherwise (gutenprint PPD choice needs the exact model)."""
    if not (isinstance(name, str) and _PRINTER_RE.fullmatch(name)):
        return {"ok": False, "reason": "printer-name-invalid"}
    if not (isinstance(uri, str) and _PRINTER_URI_RE.match(uri)):
        return {"ok": False, "reason": "printer-uri-invalid"}
    if which("lpadmin") is None:
        return {"ok": False, "reason": "cups-missing"}
    model = "everywhere" if uri.split(":", 1)[0] in ("ipp", "ipps", "dnssd", "http", "https", "usb") else "raw"
    argv = ["lpadmin", "-p", name, "-v", uri, "-E", "-m", model]
    try:
        proc = _run(argv, runner)
        if proc.returncode != 0 and model == "everywhere":
            # Older USB printers do not speak IPP; a raw queue still prints
            # text/PostScript and is named as such, never silently dropped.
            model = "raw"
            proc = _run(["lpadmin", "-p", name, "-v", uri, "-E", "-m", model], runner)
        if proc.returncode == 0 and make_default is True:
            _run(["lpadmin", "-d", name], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "reason": "cups-unreachable"}
    if proc.returncode != 0:
        return {"ok": False, "reason": "printer-add-failed",
                "detail": (proc.stderr or "").strip()[:200]}
    return {"ok": True, "reason": None, "printer": name, "model": model,
            "default": make_default is True}


def printer_jobs(runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    if which("lpstat") is None:
        return {"schema": SCHEMA, "available": False, "reason": "cups-missing", "jobs": []}
    try:
        proc = _run(["lpstat", "-o"], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"schema": SCHEMA, "available": False, "reason": "cups-unreachable", "jobs": []}
    if proc.returncode != 0:
        return {"schema": SCHEMA, "available": False, "reason": "cups-unreachable", "jobs": []}
    jobs = []
    for line in (proc.stdout or "").splitlines():
        parts = line.split()
        if parts and _JOB_RE.fullmatch(parts[0]):
            jobs.append({"id": parts[0], "detail": " ".join(parts[1:])[:120]})
    return {"schema": SCHEMA, "available": True, "reason": None, "jobs": jobs[:128]}


def printer_cancel(job: Any, runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    if not (isinstance(job, str) and _JOB_RE.fullmatch(job)):
        return {"ok": False, "reason": "print-job-invalid"}
    if which("cancel") is None:
        return {"ok": False, "reason": "cups-missing"}
    try:
        proc = _run(["cancel", job], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "reason": "cups-unreachable"}
    if proc.returncode != 0:
        return {"ok": False, "reason": "print-cancel-failed",
                "detail": (proc.stderr or "").strip()[:200]}
    return {"ok": True, "reason": None, "job": job}



_QUEUE_ACTIONS = {
    # pause stops printing but keeps accepting jobs; resume must
    # re-enable AND accept again, or the queue stays a dead end.
    "pause": [["cupsdisable"]],
    "resume": [["cupsenable"], ["cupsaccept"]],
    "set-default": [["lpadmin", "-d"]],
    "remove": [["lpadmin", "-x"]],
    "purge": [["cancel", "-a"]],
}


def printer_queue(printer: Any, action: Any, runner: Runner | None = None,
                  which=shutil.which) -> dict[str, Any]:
    """Queue control owner-direct: pause/resume/default/remove/purge."""
    if not (isinstance(printer, str) and _PRINTER_RE.fullmatch(printer)):
        return {"ok": False, "reason": "printer-name-invalid"}
    if action not in _QUEUE_ACTIONS:
        return {"ok": False, "reason": "printer-queue-action-invalid"}
    for argv in _QUEUE_ACTIONS[action]:
        if which(argv[0]) is None:
            return {"ok": False, "reason": "cups-missing"}
        try:
            proc = _run([*argv, printer], runner)
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False, "reason": "cups-unreachable"}
        if proc.returncode != 0:
            return {"ok": False, "reason": "printer-queue-failed",
                    "detail": (proc.stderr or "").strip()[:200]}
    return {"ok": True, "reason": None, "printer": printer, "action": action}


def printer_job_hold(job: Any, hold: Any, runner: Runner | None = None,
                     which=shutil.which) -> dict[str, Any]:
    """Hold/release one job without cancelling it (lp -i -H)."""
    if not (isinstance(job, str) and _JOB_RE.fullmatch(job)):
        return {"ok": False, "reason": "print-job-invalid"}
    if not isinstance(hold, bool):
        return {"ok": False, "reason": "print-job-hold-invalid"}
    if which("lp") is None:
        return {"ok": False, "reason": "cups-missing"}
    try:
        proc = _run(["lp", "-i", job, "-H", "hold" if hold else "immediate"], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "reason": "cups-unreachable"}
    if proc.returncode != 0:
        return {"ok": False, "reason": "print-job-hold-failed",
                "detail": (proc.stderr or "").strip()[:200]}
    return {"ok": True, "reason": None, "job": job, "held": hold}


# ---------------------------------------------------------------- scanner
def scanner_status(runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    if which("scanimage") is None:
        return {"schema": SCHEMA, "available": False, "reason": "sane-missing",
                "scanners": [],
                "guidance": "SANE não está na imagem/runtime; scanner indisponível sem ele."}
    try:
        proc = _run(["scanimage", "-L"], runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"schema": SCHEMA, "available": False, "reason": "scanner-unreachable",
                "scanners": [], "guidance": "scanimage não respondeu."}
    scanners = []
    for line in (proc.stdout or "").splitlines():
        m = re.match(r"device `([^']+)' is a (.+)", line.strip())
        if m:
            scanners.append({"id": m.group(1)[:160], "model": m.group(2).strip()[:120]})
    return {"schema": SCHEMA, "available": True,
            "reason": None if scanners else "no-scanners",
            "scanners": scanners,
            "guidance": None if scanners else "Nenhum scanner detectado pelo SANE."}


def scan_document(device: Any = None, output_dir: str | Path = "/var/lib/ordax-user/scans",
                  runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    """One page to PNG in the owner home; bounded size, named failures."""
    if device is not None and not (isinstance(device, str) and _SCANNER_RE.fullmatch(device)):
        return {"ok": False, "reason": "scanner-id-invalid"}
    if which("scanimage") is None:
        return {"ok": False, "reason": "sane-missing"}
    argv = ["scanimage", "--format=png", "--resolution=300"]
    if device:
        argv += ["-d", device]
    try:
        proc = (runner or subprocess.run)(argv, capture_output=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "reason": "scanner-unreachable"}
    data = proc.stdout or b""
    if isinstance(data, str):
        data = data.encode("latin-1", "ignore")
    if proc.returncode != 0 or not data.startswith(b"\x89PNG"):
        detail = proc.stderr.decode("utf-8", "ignore") if isinstance(proc.stderr, bytes) else (proc.stderr or "")
        return {"ok": False, "reason": "scan-failed", "detail": detail.strip()[:200]}
    if len(data) > MAX_SCAN_BYTES:
        return {"ok": False, "reason": "scan-too-large"}
    out_dir = Path(output_dir)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / f"scan-{time.strftime('%Y%m%d-%H%M%S')}.png"
        target.write_bytes(data)
    except OSError as exc:
        return {"ok": False, "reason": "scan-save-failed", "detail": str(exc)[:160]}
    return {"ok": True, "reason": None, "path": str(target), "bytes": len(data)}
PRINT_FILE_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".md"}
MAX_PRINT_FILE_BYTES = 512 * 1024**2


def print_file(path: Any, printer: Any = None, copies: Any = 1,
               roots: Any = ("/var/lib/ordax-user", "/state", "/ordax/state"),
               runner: Runner | None = None, which=shutil.which) -> dict[str, Any]:
    """Print an owner document/photo, not just typed text.

    The file must resolve inside an owner root (symlink escape refused),
    be a regular file of a CUPS-filterable type, and copies are bounded.
    """
    if printer is not None and not (isinstance(printer, str) and _PRINTER_RE.fullmatch(printer)):
        return {"ok": False, "reason": "printer-name-invalid"}
    if not isinstance(copies, int) or isinstance(copies, bool) or not 1 <= copies <= 99:
        return {"ok": False, "reason": "print-copies-invalid"}
    if not isinstance(path, str) or not path or len(path) > 1024 or "\x00" in path:
        return {"ok": False, "reason": "print-file-invalid"}
    try:
        target = Path(path).resolve(strict=True)
    except (OSError, RuntimeError):
        return {"ok": False, "reason": "print-file-not-found"}
    allowed = []
    for root in roots or ():
        try:
            allowed.append(Path(root).resolve())
        except (OSError, RuntimeError):
            continue
    if not any(target == root or root in target.parents for root in allowed):
        return {"ok": False, "reason": "print-file-outside-owner-roots"}
    if not target.is_file():
        return {"ok": False, "reason": "print-file-not-found"}
    if target.suffix.lower() not in PRINT_FILE_EXTENSIONS:
        return {"ok": False, "reason": "print-file-type-unsupported"}
    try:
        if target.stat().st_size > MAX_PRINT_FILE_BYTES:
            return {"ok": False, "reason": "print-file-too-large"}
    except OSError:
        return {"ok": False, "reason": "print-file-not-found"}
    if which("lp") is None:
        return {"ok": False, "reason": "cups-missing"}
    argv = ["lp"] + (["-d", printer] if printer else []) + \
        ["-n", str(copies), "-t", target.name[:120], "--", str(target)]
    try:
        proc = _run(argv, runner)
    except (OSError, subprocess.TimeoutExpired):
        return {"ok": False, "reason": "cups-unreachable"}
    if proc.returncode != 0:
        return {"ok": False, "reason": "print-failed",
                "detail": (proc.stderr or "").strip()[:200]}
    return {"ok": True, "reason": None, "detail": (proc.stdout or "").strip()[:200]}


# ------------------------------------------------------------------- disk
def _mounts(proc_mounts: str | Path = "/proc/mounts") -> dict[str, list[str]]:
    # Um dispositivo pode estar montado várias vezes (bind mounts): guardar
    # só o último escondia o mount em "/" e o plano liberava o disco de
    # boot. Todas as montagens contam.
    result: dict[str, list[str]] = {}
    try:
        lines = Path(proc_mounts).read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return result
    for line in lines:
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("/dev/"):
            result.setdefault(parts[0][5:], []).append(parts[1])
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
        try:
            children = sorted(os.listdir(path))
        except OSError:
            children = []  # disco removido no meio do scan: fail-soft
        for child in children:
            if (path / child / "partition").exists():
                points = mounts.get(child, [])
                partitions.append({"name": child,
                                   "sizeBytes": (_int(path / child / "size") or 0) * 512,
                                   "mountPoint": points[0] if points else None,
                                   "mountPoints": points})
        whole_points = mounts.get(name, [])
        boot = any(point in ("/", "/state", "/ordax/state")
                   for p in partitions for point in p["mountPoints"]) \
            or any(point in ("/", "/state", "/ordax/state")
                   for point in whole_points)
        disks.append({
            "name": name, "device": f"/dev/{name}", "sizeBytes": sectors * 512,
            "model": _text(path / "device" / "model") or None,
            "serial": (_text(path / "device" / "serial")
                       or _text(path / "wwid") or None),
            "mountPoints": whole_points,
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
    mounted = [p["name"] for p in disk["partitions"] if p["mountPoints"]]
    if disk.get("mountPoints"):
        mounted.append(disk["name"])  # filesystem no disco inteiro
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


# -------------------------------------------------------------- brightness
# Root cause (frente brilho): brightness existed in NO layer -- no
# BACKLIGHT_CLASS_DEVICE/vendor laptop drivers in the kernel fragment,
# no host read/write of /sys/class/backlight or the keyboard LED class,
# no UI slider. The notebook panel/keyboard backlight was whatever the
# firmware left, unchangeable from the Surface.
_BRIGHTNESS_NAME_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_DISPLAY_TYPE_ORDER = {"raw": 0, "firmware": 1, "platform": 2}


def _brightness_entry(path: Path, kind: str) -> dict[str, Any] | None:
    maximum = _int(path / "max_brightness")
    current = _int(path / "actual_brightness")
    if current is None:
        current = _int(path / "brightness")
    if not maximum or maximum < 1 or current is None:
        return None
    entry = {"name": path.name, "kind": kind,
             "percent": max(0, min(100, round(current * 100 / maximum))),
             "raw": current, "maxRaw": maximum}
    if kind == "display":
        entry["type"] = _text(path / "type").lower() or "unknown"
    return entry


def brightness_status(backlight_root: str | Path = "/sys/class/backlight",
                      leds_root: str | Path = "/sys/class/leds") -> dict[str, Any]:
    displays, keyboards = [], []
    try:
        for name in sorted(os.listdir(backlight_root))[:16]:
            entry = _brightness_entry(Path(backlight_root) / name, "display")
            if entry:
                displays.append(entry)
    except OSError:
        pass
    # Native (raw, e.g. intel_backlight) wins over ACPI firmware so the
    # slider drives the real panel, not the coarse firmware steps.
    displays.sort(key=lambda e: (_DISPLAY_TYPE_ORDER.get(e["type"], 3), e["name"]))
    try:
        for name in sorted(os.listdir(leds_root))[:64]:
            if "kbd_backlight" not in name:
                continue
            entry = _brightness_entry(Path(leds_root) / name, "keyboard")
            if entry:
                keyboards.append(entry)
    except OSError:
        pass
    return {"schema": SCHEMA, "displays": displays, "keyboards": keyboards,
            "reason": None if (displays or keyboards) else "brightness-unavailable"}


def set_brightness(kind: Any, percent: Any, name: Any = None,
                   backlight_root: str | Path = "/sys/class/backlight",
                   leds_root: str | Path = "/sys/class/leds") -> dict[str, Any]:
    if kind not in ("display", "keyboard"):
        return {"ok": False, "reason": "brightness-kind-invalid"}
    if isinstance(percent, bool) or not isinstance(percent, int) or not 0 <= percent <= 100:
        return {"ok": False, "reason": "brightness-percent-invalid"}
    if name is not None and not (isinstance(name, str) and _BRIGHTNESS_NAME_RE.fullmatch(name)):
        return {"ok": False, "reason": "brightness-name-invalid"}
    status = brightness_status(backlight_root, leds_root)
    pool = status["displays"] if kind == "display" else status["keyboards"]
    entry = next((e for e in pool if name is None or e["name"] == name), None)
    if entry is None:
        return {"ok": False, "reason": "brightness-device-not-found"}
    # A display at 0 is a black screen with no way back by sight; the
    # floor keeps the panel readable. Keyboard off (0) is legitimate.
    effective = max(5, percent) if kind == "display" else percent
    raw = round(effective * entry["maxRaw"] / 100)
    if kind == "display":
        raw = max(1, raw)
    root = Path(backlight_root) if kind == "display" else Path(leds_root)
    try:
        (root / entry["name"] / "brightness").write_text(str(raw), encoding="ascii")
    except OSError:
        return {"ok": False, "reason": "brightness-write-failed", "name": entry["name"]}
    after = _brightness_entry(root / entry["name"], kind) or entry
    return {"ok": True, "reason": None, "kind": kind, "name": entry["name"],
            "percent": after["percent"], "raw": after["raw"], "maxRaw": after["maxRaw"]}

def owner_devices() -> dict[str, Any]:
    return {"schema": SCHEMA, "power": power_detail(),
            "thermal": thermal_status(),
            "printers": printer_status(), "scanners": scanner_status(),
            "disks": disk_inventory(), "brightness": brightness_status()}

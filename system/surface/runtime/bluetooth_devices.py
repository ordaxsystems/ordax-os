"""Owner Bluetooth pairing via bluetoothctl. The client alone is not
Bluetooth: ``on_demand_services`` starts the system bus and bluetoothd
inside the runtime chroot on the first request, and this provider talks
to that daemon. Bounded, fail-soft, honest unavailable reasons; no
account or grant in the owner's path. Pairing confirms on the device
itself; this provider never auto-accepts unknown pairing requests.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any, Callable

from on_demand_services import ensure_bluetooth

BLUETOOTH_SCHEMA = "ordax.bluetooth-devices/1"
MAC = re.compile(r"^[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}$")
DEVICE_LINE = re.compile(r"^Device\s+([0-9A-Fa-f:]{17})\s+(.+)$")
MAX_DEVICES = 64
ACTIONS = frozenset({"pair", "trust", "connect", "disconnect", "remove", "untrust"})
# Adapter switches the owner can flip directly. Without these the adapter
# only ever turned on as a side effect of scan/pair: it could never be
# turned off, and the notebook could never be made discoverable so a
# phone can pair to it.
ADAPTER_SETTINGS = frozenset({"power", "discoverable", "pairable"})
ADAPTER_FIELDS = {"power": "powered", "discoverable": "discoverable",
                  "pairable": "pairable"}
# bluetoothctl exits 0 for many BlueZ failures ("Failed to pair:
# org.bluez.Error..."), so the exit code alone is not success evidence.
FAILURE_MARKERS = re.compile(
    r"failed to|org\.bluez\.error|no default controller|not available|"
    r"does not exist|invalid argument|authentication (?:failed|canceled)",
    re.IGNORECASE)
ALREADY_PAIRED = re.compile(r"already (?:exists|paired|bonded)", re.IGNORECASE)


def _command_ok(result: Any) -> bool:
    text = f"{getattr(result, 'stdout', '') or ''}\n{getattr(result, 'stderr', '') or ''}"
    return getattr(result, "returncode", 1) == 0 and not FAILURE_MARKERS.search(text)


class BluetoothError(ValueError):
    pass


def _parse_devices(text: str) -> list[dict[str, Any]]:
    devices, seen = [], set()
    for line in text.splitlines():
        match = DEVICE_LINE.match(line.strip())
        if not match or not MAC.fullmatch(match.group(1)):
            continue
        address = match.group(1).upper()
        if address in seen:
            continue
        seen.add(address)
        devices.append({"address": address, "name": match.group(2).strip()[:120]})
        if len(devices) >= MAX_DEVICES:
            break
    return devices


class BluetoothProvider:
    def __init__(self, *, binary: str | None = None,
                 runner: Callable[..., Any] = subprocess.run,
                 environ: dict[str, str] | None = None,
                 ensure_daemon: Callable[[], bool] | None = None):
        self.environ = dict(os.environ if environ is None else environ)
        self.binary = binary or shutil.which("bluetoothctl", path=self.environ.get("PATH"))
        self.runner = runner
        self.ensure_daemon = ensure_daemon or (
            ensure_bluetooth if runner is subprocess.run else lambda: True)

    def _run(self, args: list[str], timeout: float = 10.0) -> Any:
        if not self.binary:
            raise FileNotFoundError("bluetoothctl is not installed")
        if not self.ensure_daemon():
            # bluetoothctl would wait ten seconds for a daemon that cannot run.
            raise OSError("bluetoothd is not running")
        env = {k: v for k, v in self.environ.items()
               if k in {"PATH", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
                         "DBUS_SYSTEM_BUS_ADDRESS"}}
        env["LC_ALL"] = "C"
        return self.runner([self.binary, *args], check=False, capture_output=True,
                           text=True, timeout=timeout, env=env)

    def _unavailable(self, reason: str) -> dict[str, Any]:
        return {"schema": BLUETOOTH_SCHEMA, "available": False, "reason": reason,
                "powered": False, "discoverable": False, "pairable": False,
                "adapterName": None, "adapterAddress": None, "devices": []}

    def read(self) -> dict[str, Any]:
        try:
            show = self._run(["show"])
            output = show.stdout + show.stderr
            # A dead/absent bluetoothd or system bus is not "no
            # adapter": name it host-unavailable so the owner is not
            # sent hunting for hardware that is present.
            if any(marker in output for marker in (
                    "Failed to connect to bluetoothd",
                    "Waiting to connect to bluetoothd",
                    "org.bluez.Error",
                    "Failed to connect to bus",
                    "Could not connect")):
                return self._unavailable("host-unavailable")
            if show.returncode != 0 or "No default controller" in output:
                return self._unavailable("no-controller")
            powered = "Powered: yes" in show.stdout
            discoverable = "Discoverable: yes" in show.stdout
            pairable = "Pairable: yes" in show.stdout
            name_match = re.search(r"^\s*Name:\s*(.+)$", show.stdout, re.M)
            addr_match = re.search(r"^Controller\s+([0-9A-Fa-f:]{17})", show.stdout, re.M)
            devices_result = self._run(["devices"])
            if not _command_ok(devices_result):
                return self._unavailable("host-unavailable")
            known = _parse_devices(devices_result.stdout)
            # Filter form (same as Connected below); the legacy
            # "paired-devices" alias is deprecated in current BlueZ.
            paired = {d["address"] for d in _parse_devices(self._run(["devices", "Paired"]).stdout)}
            connected = {d["address"] for d in _parse_devices(self._run(["devices", "Connected"]).stdout)}
            trusted = {d["address"] for d in _parse_devices(self._run(["devices", "Trusted"]).stdout)}
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (OSError, subprocess.SubprocessError):
            return self._unavailable("host-unavailable")
        for device in known:
            device["paired"] = device["address"] in paired
            device["connected"] = device["address"] in connected
            device["trusted"] = device["address"] in trusted
        return {"schema": BLUETOOTH_SCHEMA, "available": True, "reason": None,
                "powered": powered, "discoverable": discoverable,
                "pairable": pairable,
                "adapterName": name_match.group(1).strip()[:120] if name_match else None,
                "adapterAddress": addr_match.group(1).upper() if addr_match else None,
                "devices": known}

    def scan(self, seconds: int = 8) -> dict[str, Any]:
        seconds = max(2, min(30, int(seconds)))
        try:
            powered = _command_ok(self._run(["power", "on"]))
            scanned = powered and _command_ok(
                self._run(["--timeout", str(seconds), "scan", "on"], timeout=seconds + 5))
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (OSError, subprocess.SubprocessError):
            return self._unavailable("host-unavailable")
        snapshot = self.read()
        # A failed power-on (rfkill, no controller) must not look like a
        # successful scan that simply found nothing.
        snapshot["lastAction"] = {"action": "scan", "ok": bool(scanned and snapshot["available"])}
        return snapshot

    def act(self, action: str, address: str) -> dict[str, Any]:
        if action not in ACTIONS:
            raise BluetoothError("unsupported bluetooth action")
        if not isinstance(address, str) or not MAC.fullmatch(address):
            raise BluetoothError("bluetooth address is invalid")
        address = address.upper()
        try:
            if action == "pair":
                self._run(["power", "on"])
                result = self._run(["pair", address], timeout=60)
                pair_text = f"{result.stdout or ''}\n{result.stderr or ''}"
                if _command_ok(result) or ALREADY_PAIRED.search(pair_text):
                    self._run(["trust", address])
                    self._run(["connect", address], timeout=30)
            else:
                result = self._run([action, address], timeout=30)
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (OSError, subprocess.SubprocessError):
            return self._unavailable("host-unavailable")
        snapshot = self.read()
        device = next((d for d in snapshot["devices"] if d["address"] == address), None)
        # The post-action snapshot is the evidence; bluetoothctl's exit
        # code reports success for failures it prints as text.
        if snapshot["available"] and action == "pair":
            ok = bool(device and device["paired"])
        elif snapshot["available"] and action == "connect":
            ok = bool(device and device["connected"])
        elif snapshot["available"] and action == "disconnect":
            ok = not (device and device["connected"])
        elif snapshot["available"] and action == "remove":
            ok = not (device and device["paired"])
        else:
            ok = _command_ok(result)
        snapshot["lastAction"] = {"action": action, "address": address, "ok": ok}
        return snapshot

    def set_adapter(self, setting: str, enabled: bool) -> dict[str, Any]:
        """Flip one adapter switch and prove it by readback.

        bluetoothctl exits 0 for refused changes too (rfkill-blocked
        power-on prints an error but succeeds as a process), so the
        post-action snapshot is the only honest verdict: ok is true
        only when the adapter state actually matches the request.
        Discoverable keeps BlueZ's own timeout; it is a pairing
        window the owner opened, not a permanent broadcast.
        """
        if setting not in ADAPTER_SETTINGS:
            raise BluetoothError("unsupported bluetooth adapter setting")
        if not isinstance(enabled, bool):
            raise BluetoothError("bluetooth adapter value is invalid")
        try:
            if setting != "power" and enabled:
                self._run(["power", "on"])
            self._run([setting, "on" if enabled else "off"])
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (OSError, subprocess.SubprocessError):
            return self._unavailable("host-unavailable")
        snapshot = self.read()
        field = ADAPTER_FIELDS[setting]
        snapshot["lastAction"] = {
            "action": f"adapter-{setting}", "enabled": enabled,
            "ok": bool(snapshot["available"] and snapshot[field] is enabled),
        }
        return snapshot

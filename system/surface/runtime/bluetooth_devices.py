"""Owner Bluetooth pairing via bluetoothctl (BlueZ client already in the
runtime defconfig). Bounded, fail-soft, honest unavailable reasons; no
account or grant in the owner's path. Pairing confirms on the device
itself; this provider never auto-accepts unknown pairing requests.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Any, Callable

BLUETOOTH_SCHEMA = "ordax.bluetooth-devices/1"
MAC = re.compile(r"^[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}$")
DEVICE_LINE = re.compile(r"^Device\s+([0-9A-Fa-f:]{17})\s+(.+)$")
MAX_DEVICES = 64
ACTIONS = frozenset({"pair", "trust", "connect", "disconnect", "remove", "untrust"})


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
                 environ: dict[str, str] | None = None):
        self.environ = dict(os.environ if environ is None else environ)
        self.binary = binary or shutil.which("bluetoothctl", path=self.environ.get("PATH"))
        self.runner = runner

    def _run(self, args: list[str], timeout: float = 10.0) -> Any:
        if not self.binary:
            raise FileNotFoundError("bluetoothctl is not installed")
        env = {k: v for k, v in self.environ.items()
               if k in {"PATH", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"}}
        env["LC_ALL"] = "C"
        return self.runner([self.binary, *args], check=False, capture_output=True,
                           text=True, timeout=timeout, env=env)

    def _unavailable(self, reason: str) -> dict[str, Any]:
        return {"schema": BLUETOOTH_SCHEMA, "available": False, "reason": reason,
                "powered": False, "devices": []}

    def read(self) -> dict[str, Any]:
        try:
            show = self._run(["show"])
            if show.returncode != 0 or "No default controller" in (show.stdout + show.stderr):
                return self._unavailable("no-controller")
            powered = "Powered: yes" in show.stdout
            known = _parse_devices(self._run(["devices"]).stdout)
            paired = {d["address"] for d in _parse_devices(self._run(["paired-devices"]).stdout)}
            connected = {d["address"] for d in _parse_devices(self._run(["devices", "Connected"]).stdout)}
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (OSError, subprocess.SubprocessError):
            return self._unavailable("host-unavailable")
        for device in known:
            device["paired"] = device["address"] in paired
            device["connected"] = device["address"] in connected
        return {"schema": BLUETOOTH_SCHEMA, "available": True, "reason": None,
                "powered": powered, "devices": known}

    def scan(self, seconds: int = 8) -> dict[str, Any]:
        seconds = max(2, min(30, int(seconds)))
        try:
            self._run(["power", "on"])
            self._run(["--timeout", str(seconds), "scan", "on"], timeout=seconds + 5)
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (OSError, subprocess.SubprocessError):
            return self._unavailable("host-unavailable")
        return self.read()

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
                if result.returncode == 0:
                    self._run(["trust", address])
                    self._run(["connect", address], timeout=30)
            else:
                result = self._run([action, address], timeout=30)
        except FileNotFoundError:
            return self._unavailable("provider-missing")
        except (OSError, subprocess.SubprocessError):
            return self._unavailable("host-unavailable")
        snapshot = self.read()
        snapshot["lastAction"] = {"action": action, "address": address,
                                  "ok": result.returncode == 0}
        return snapshot

"""Bluetooth and printing daemons, started by the screen that needs them.

Neither runs at boot: they would cost memory and start-up time on every
boot of a small notebook for screens most sessions never open. The
launcher only prepares their persistent directories; the providers call
``ensure_*`` before talking to the daemon. The one exception is a paired
Bluetooth device: its mouse or headset must reconnect without the owner
opening Settings, so ``resume_paired_bluetooth`` starts it after the
first screen is up. Everything is fail-soft: ``False`` means the provider
reports its own honest unavailable reason.
"""
from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import threading
import time

BUS_SOCKET = Path("/run/dbus/system_bus_socket")
BLUETOOTHD = Path("/usr/libexec/bluetooth/bluetoothd")
BONDS = Path("/var/lib/bluetooth")
CUPSD = Path("/usr/sbin/cupsd")
CUPS_SOCKET = Path("/run/cups/cups.sock")
CUPS_CONF = Path("/var/lib/ordax/cups/etc/cupsd.conf")
RESUME_DELAY_SECONDS = 20.0

_lock = threading.Lock()
_daemons: dict[str, subprocess.Popen] = {}


def _listening(path: Path) -> bool:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(1)
        try:
            probe.connect(str(path))
        except OSError:
            return False
    return True


def _alive(name: str) -> bool:
    daemon = _daemons.get(name)
    return daemon is not None and daemon.poll() is None


def _spawn(name: str, argv: list[str]) -> bool:
    try:
        # Output goes to the host log with the server's own; the launcher
        # reaps every process rooted in the runtime when the Surface ends.
        _daemons[name] = subprocess.Popen(argv, stdin=subprocess.DEVNULL, cwd="/")
    except OSError:
        return False
    return True


def _spawn_listening(name: str, argv: list[str], path: Path, timeout: float = 5.0) -> bool:
    if _listening(path):
        return True
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True)  # left by a daemon that was killed
    except OSError:
        return False
    if not _spawn(name, argv):
        return False
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and _alive(name):
        if _listening(path):
            return True
        time.sleep(0.05)
    return False


def ensure_bluetooth() -> bool:
    if not os.access(BLUETOOTHD, os.X_OK):
        return False
    with _lock:
        if _alive("bluetoothd"):
            return True
        if not _spawn_listening(
                "dbus", ["/usr/bin/dbus-daemon", "--system", "--nofork", "--nopidfile"], BUS_SOCKET):
            return False
        if not _spawn("bluetoothd", [str(BLUETOOTHD), "-n"]):
            return False
        time.sleep(0.3)  # long enough to notice a daemon that refuses to run
        return _alive("bluetoothd")


def ensure_printing() -> bool:
    if not os.access(CUPSD, os.X_OK):
        return False
    with _lock:
        return _spawn_listening("cupsd", [str(CUPSD), "-f", "-c", str(CUPS_CONF)], CUPS_SOCKET)


def resume_paired_bluetooth(delay: float = RESUME_DELAY_SECONDS) -> bool:
    """Bring paired devices back, once the first screen no longer waits."""
    try:
        paired = any(BONDS.glob("*/*/info"))
    except OSError:
        paired = False
    if paired:
        timer = threading.Timer(delay, ensure_bluetooth)
        timer.daemon = True
        timer.start()
    return paired

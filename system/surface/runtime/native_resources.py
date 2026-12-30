#!/usr/bin/env python3
"""How tight this computer is right now, and what is using it.

Works the same on a small notebook and on a large desktop: it only reports
what /proc and /sys say. Nothing is ever closed on its own; close() ends one
page or program the person picked, never a part of the system.
"""
from __future__ import annotations

import os
import signal
import threading
import time
from pathlib import Path

PATH = "/__ordax/native/resources"
SCHEMA = "ordax.resource-status/1"
MAX_CONSUMERS = 8
MIN_CONSUMER_BYTES = 8 * 1024 * 1024
CLOSE_SECONDS = 3.0
PAGE = "WebKitWebProces"  # /proc keeps 15 letters
WEB = (PAGE, "WebKitNetworkPr", "WebKitGPUProces")
# What keeps the screen itself up; never offered as something to close.
SCREEN = ("cage", "seatd", "seatd-launch", "dbus-daemon", "dbus-run-sessio", "at-spi-bus-laun", "at-spi2-registr",
          "pipewire", "pipewire-pulse", "wireplumber", "busybox", "sh", "bwrap", "xdg-dbus-proxy")


class ResourceError(ValueError):
    """The picked item is gone or is part of the system."""


def _processes(proc: Path) -> dict[int, dict]:
    found = {}
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            head, _, tail = (entry / "stat").read_text(encoding="utf-8", errors="replace").rpartition(")")
            fields = tail.split()
            memory = 0
            for line in (entry / "status").read_text(encoding="utf-8", errors="replace").splitlines():
                # Its own memory; files shared with others would be counted twice.
                if line.startswith(("RssAnon:", "RssShmem:", "VmSwap:")):
                    memory += int(line.split()[1]) * 1024
            found[int(entry.name)] = {
                "name": head.partition("(")[2], "parent": int(fields[1]), "ticks": int(fields[11]) + int(fields[12]),
                "start": int(fields[19]), "bytes": memory,
            }
        except (OSError, ValueError, IndexError):
            continue  # it ended while we were looking
    return found


def _classify(processes: dict[int, dict]) -> dict[int, str]:
    """pid -> "page", "program" or "system"."""
    pages = [pid for pid, item in processes.items() if item["name"] == PAGE]
    hosts = {processes[pid]["parent"] for pid in pages}
    # The host opens the desktop first; every later page belongs to the browser.
    desktop = {min((pid for pid in pages if processes[pid]["parent"] == host), key=lambda pid: processes[pid]["start"])
               for host in hosts}
    screens = {processes[host]["parent"] for host in hosts if host in processes}
    kinds = {}
    for pid, item in processes.items():
        kind = "system"
        if item["name"] == PAGE:
            kind = "system" if pid in desktop else "page"
        elif item["name"] not in WEB and item["name"] not in SCREEN and pid not in hosts:
            above, seen = item["parent"], set()
            while above in processes and above not in seen:
                if above in hosts or above in screens:
                    kind = "program"
                    break
                seen.add(above)
                above = processes[above]["parent"]
        kinds[pid] = kind
    return kinds


def _number(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").split()[0])
    except (OSError, ValueError, IndexError):
        return None


class NativeResources:
    def __init__(self, user_root: str, proc_root: str = "/proc", sys_root: str = "/sys", clock=time.monotonic) -> None:
        self.user_root, self.proc, self.sys, self.clock = user_root, Path(proc_root), Path(sys_root), clock
        self.lock = threading.Lock()
        self.before: tuple[float, int, int, dict[int, tuple[int, int]]] | None = None

    def _processor(self) -> tuple[int, int]:
        with (self.proc / "stat").open(encoding="ascii") as handle:
            fields = [int(value) for value in handle.readline().split()[1:9]]
        return sum(fields), fields[3] + fields[4]

    def _sample(self) -> tuple[float, int, int, dict[int, dict]]:
        total, idle = self._processor()
        return self.clock(), total, idle, _processes(self.proc)

    def read(self) -> dict:
        with self.lock:
            if self.before is None or self.clock() - self.before[0] > 90:
                # Nothing recent to compare with: a short look is enough.
                when, total, idle, items = self._sample()
                self.before = (when, total, idle, {pid: (item["start"], item["ticks"]) for pid, item in items.items()})
                time.sleep(0.25)
            when, total, idle, processes = self._sample()
            _, total_before, idle_before, ticks_before = self.before
            self.before = (when, total, idle, {pid: (item["start"], item["ticks"]) for pid, item in processes.items()})
        span = max(1, total - total_before)

        def share(ticks: int) -> int:
            return min(100, max(0, round(ticks / span * 100)))

        kinds = _classify(processes)
        groups: dict[str, dict] = {}
        for pid, item in processes.items():
            kind = kinds[pid]
            key = {"system": "system", "program": f"program:{item['name']}"}.get(kind, f"page:{pid}")
            group = groups.setdefault(key, {"kind": kind, "name": item["name"][:80] if kind == "program" else None,
                                            "bytes": 0, "ticks": 0, "pid": pid, "start": item["start"], "own": -1})
            group["bytes"] += item["bytes"]
            start, ticks = ticks_before.get(pid, (item["start"], item["ticks"]))
            group["ticks"] += max(0, item["ticks"] - ticks) if start == item["start"] else 0
            if item["bytes"] > group["own"]:
                group.update(pid=pid, start=item["start"], own=item["bytes"])
        consumers = [{
            "id": None if group["kind"] == "system" else f"{group['pid']}:{group['start']}",
            "kind": group["kind"], "name": group["name"], "bytes": group["bytes"], "processorPercent": share(group["ticks"]),
        } for group in groups.values() if group["bytes"] >= MIN_CONSUMER_BYTES or share(group["ticks"]) >= 5]
        consumers.sort(key=lambda item: -item["bytes"])

        memory = {}
        with (self.proc / "meminfo").open(encoding="ascii") as handle:
            for line in handle:
                name, _, value = line.partition(":")
                memory[name] = int(value.split()[0]) * 1024
        if not 0 < memory.get("MemAvailable", -1) <= memory.get("MemTotal", 0):
            raise ValueError("memory is not reported")
        disk = os.statvfs(self.user_root)
        degrees = [value for path in self.sys.glob("class/thermal/thermal_zone*/temp") if (value := _number(path)) is not None]
        hottest = round(max(degrees, default=0) / 1000)
        return {
            "schema": SCHEMA,
            "memoryTotalBytes": memory["MemTotal"],
            "memoryAvailableBytes": memory["MemAvailable"],
            "storageTotalBytes": disk.f_blocks * disk.f_frsize,
            "storageFreeBytes": min(disk.f_bavail, disk.f_blocks) * disk.f_frsize,
            "processorPercent": share(span - (idle - idle_before)),
            "temperatureCelsius": hottest if 0 < hottest < 200 else None,
            "consumers": consumers[:MAX_CONSUMERS],
        }

    def close(self, identity: str) -> None:
        pid_text, _, start_text = identity.partition(":")
        if not (pid_text.isdigit() and start_text.isdigit()):
            raise ValueError("resource id is invalid")
        pid, processes = int(pid_text), _processes(self.proc)
        item = processes.get(pid)
        # The start time makes sure the number was not handed to someone else.
        if item is None or item["start"] != int(start_text):
            raise ResourceError("gone")
        if _classify(processes)[pid] == "system":
            raise ResourceError("system")
        os.kill(pid, signal.SIGTERM)
        until = time.monotonic() + CLOSE_SECONDS
        while time.monotonic() < until:
            left = _processes(self.proc).get(pid)
            if left is None or left["start"] != item["start"] or left["bytes"] == 0:
                return
            time.sleep(0.1)
        os.kill(pid, signal.SIGKILL)

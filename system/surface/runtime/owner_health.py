#!/usr/bin/env python3
"""How hot and how busy the owner's machine is, for the OrdaX answers."""
from __future__ import annotations

import os
from pathlib import Path

PATH = "/__ordax/native/dev-health"


def _number(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def read(sys_root: str = "/sys", load_path: str = "/proc/loadavg", forge: str | None = None) -> dict:
    hottest = None
    for kind in Path(sys_root, "class/thermal").glob("thermal_zone*/trip_point_*_type"):
        try:
            critical = kind.read_text(encoding="ascii").strip() == "critical"
        except OSError:
            continue
        temperature = _number(kind.parent / "temp") if critical else None
        if temperature is not None and (hottest is None or temperature > hottest):
            hottest = temperature
    policies = list(Path(sys_root, "devices/system/cpu").glob("cpu[0-9]*/cpufreq"))
    limits = [(_number(item / "scaling_max_freq"), _number(item / "cpuinfo_max_freq")) for item in policies]
    try:
        load = float(Path(load_path).read_text(encoding="ascii").split()[0])
    except (OSError, ValueError, IndexError):
        load = 0.0
    return {
        "schema": "ordax.owner-dev-health/1",
        "temperatureC": None if hottest is None else round(hottest / 1000),
        # The thermal guard is the only one that lowers this ceiling.
        "slowedForHeat": any(limit is not None and top is not None and limit < top for limit, top in limits),
        # The paired Forge, as an address to open; never its key.
        "forge": forge,
        "busy": load > (os.cpu_count() or 1) * 1.5,
    }

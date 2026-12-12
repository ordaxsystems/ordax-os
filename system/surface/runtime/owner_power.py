"""Owner-direct power capability: suspend and hibernate, probed honestly.

Suspend already worked host-direct (``mem``/``freeze`` via
``/sys/power/state``). Hibernate is provisioned by the stock Owner
boot: ``ordax-dev-init`` creates/activates a swapfile in state,
persists the resume target (PARTUUID + offset) on the ESP and arms
``/sys/power/resume{,_offset}``; the initramfs resumes from that
record before mounting the ext4 root. Provisioning is fail-soft, so
this probe still decides from live kernel state and hibernate is
never advertised when swap/resume are absent.

This module is the single capability probe + executor for both:

- ``power_capabilities()`` reads ``/sys/power/state`` (advertised states),
  ``/sys/power/disk`` (hibernate modes), ``/proc/swaps`` (an active,
  hibernate-usable swap area -- zram does not count, the image cannot
  live in compressed RAM) and the resume target (``/sys/power/resume``
  major:minor, or ``resume=`` on the kernel command line; ``noresume``
  wins). Hibernate is available only when *all* of ``disk`` state, a real
  disk mode (``platform``/``shutdown``/``suspend``, never the ``test_*``
  or ``reboot`` modes), usable swap and a resume target are present.
- ``request_suspend()`` / ``request_hibernate()`` re-probe at call time
  (no cached capability) and raise a *named* error before writing
  anything when unavailable -- ``hibernate-swap-resume-absent`` when the
  swap area and/or resume target is missing, naming which. When
  available, hibernate writes the chosen mode to ``/sys/power/disk``
  first, then ``disk`` to ``/sys/power/state``; suspend writes its token
  to ``/sys/power/state``. Both writes block until resume, so callers
  must run them off the request thread (as the host already does for
  suspend) and run their own after-resume recovery.

The Surface shows hibernate only when the host advertises it in
``supportedActions`` (see ``power-controls.mjs``), which the host should
build from ``power_capabilities()["supportedActions"]``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

SCHEMA = "ordax.owner-power/1"

POWER_STATE_PATH = "/sys/power/state"
POWER_DISK_PATH = "/sys/power/disk"
POWER_RESUME_PATH = "/sys/power/resume"
PROC_SWAPS_PATH = "/proc/swaps"
PROC_CMDLINE_PATH = "/proc/cmdline"

# Best first, matching the host's existing suspend preference.
SUSPEND_TOKENS = ("mem", "freeze")
HIBERNATE_STATE = "disk"
# Modes that actually power the machine off (or suspend-to-both).
# "reboot" and the "test_*" modes never leave a resumable powered-off
# machine, so they do not make hibernate available.
HIBERNATE_DISK_MODES = ("platform", "shutdown", "suspend")


class OwnerPowerError(OSError):
    """Named power failure; ``reason`` is the stable machine-readable name."""

    reason = "power-unavailable"

    def __init__(self, message: str, *, reason: str | None = None) -> None:
        super().__init__(message)
        if reason is not None:
            self.reason = reason


class SuspendUnsupportedError(OwnerPowerError):
    reason = "suspend-unsupported"


class HibernateUnsupportedError(OwnerPowerError):
    reason = "hibernate-unsupported"


class HibernateSwapResumeAbsentError(HibernateUnsupportedError):
    """Swap area and/or resume target missing: hibernate cannot resume."""

    reason = "hibernate-swap-resume-absent"

    def __init__(self, missing: tuple[str, ...]) -> None:
        self.missing = missing
        super().__init__(
            "hibernate-swap-resume-absent: no usable "
            + " or ".join(missing)
            + " configured, hibernate would not resume"
        )


def _read(path: str | Path, limit: int = 4096) -> str:
    try:
        with open(path, encoding="ascii", errors="ignore") as handle:
            return handle.read(limit)
    except OSError:
        return ""


def _advertised_states(state_path: str | Path) -> list[str]:
    return _read(state_path, 256).split()


def _disk_modes(disk_path: str | Path) -> tuple[list[str], str | None]:
    """Modes from /sys/power/disk; the [bracketed] one is selected."""
    modes: list[str] = []
    selected: str | None = None
    for token in _read(disk_path, 256).split():
        if token.startswith("[") and token.endswith("]") and len(token) > 2:
            token = token[1:-1]
            selected = token
        modes.append(token)
    return modes, selected


def _swap_areas(swaps_path: str | Path) -> list[dict[str, Any]]:
    """Active swap areas from /proc/swaps (sizes are KiB there)."""
    areas: list[dict[str, Any]] = []
    for line in _read(swaps_path, 16384).splitlines()[1:]:  # header
        fields = line.split()
        if len(fields) < 5:
            continue
        filename, kind = fields[0], fields[1]
        try:
            size_kib, used_kib = int(fields[2]), int(fields[3])
        except ValueError:
            continue
        if size_kib <= 0:
            continue
        # The hibernation image cannot live in zram (compressed RAM that
        # vanishes at power-off); only a real partition/file counts.
        usable = kind in ("partition", "file") and not os.path.basename(
            filename
        ).startswith("zram")
        areas.append({
            "path": filename,
            "type": kind,
            "sizeBytes": size_kib * 1024,
            "usedBytes": max(0, used_kib) * 1024,
            "hibernateUsable": usable,
        })
    return areas


def _resume_target(
    resume_path: str | Path, cmdline_path: str | Path
) -> dict[str, Any]:
    """Where the kernel will look for the hibernation image at boot."""
    cmdline = _read(cmdline_path, 8192).split()
    if "noresume" in cmdline:
        return {"present": False, "device": None, "source": None}
    # /sys/power/resume holds "major:minor"; 0:0 means unset. A nonzero
    # value is what the running kernel itself will use.
    sysfs = _read(resume_path, 64).strip()
    if sysfs and sysfs != "0:0":
        return {"present": True, "device": sysfs, "source": "sysfs"}
    for token in cmdline:
        if token.startswith("resume=") and len(token) > len("resume="):
            return {"present": True, "device": token[len("resume="):],
                    "source": "cmdline"}
    return {"present": False, "device": None, "source": None}


def power_capabilities(
    *,
    state_path: str | Path = POWER_STATE_PATH,
    disk_path: str | Path = POWER_DISK_PATH,
    resume_path: str | Path = POWER_RESUME_PATH,
    swaps_path: str | Path = PROC_SWAPS_PATH,
    cmdline_path: str | Path = PROC_CMDLINE_PATH,
) -> dict[str, Any]:
    """Probe suspend/hibernate capability. Never raises, never caches."""
    states = _advertised_states(state_path)

    suspend_state = next((t for t in SUSPEND_TOKENS if t in states), None)
    suspend = {
        "available": suspend_state is not None,
        "state": suspend_state,
        "reason": None if suspend_state is not None else "suspend-unsupported",
    }

    modes, selected_mode = _disk_modes(disk_path)
    disk_mode = next((m for m in HIBERNATE_DISK_MODES if m in modes), None)
    areas = _swap_areas(swaps_path)
    usable_swap = [a for a in areas if a["hibernateUsable"]]
    resume = _resume_target(resume_path, cmdline_path)

    missing = tuple(
        name for name, present in (
            ("swap", bool(usable_swap)),
            ("resume", resume["present"]),
        ) if not present
    )
    if HIBERNATE_STATE not in states:
        hibernate_reason: str | None = "hibernate-unsupported"
    elif disk_mode is None:
        hibernate_reason = "hibernate-disk-mode-unsupported"
    elif missing:
        hibernate_reason = "hibernate-swap-resume-absent"
    else:
        hibernate_reason = None

    hibernate = {
        "available": hibernate_reason is None,
        "state": HIBERNATE_STATE if HIBERNATE_STATE in states else None,
        "diskMode": disk_mode,
        "diskModes": modes,
        "selectedDiskMode": selected_mode,
        "swap": {
            "present": bool(usable_swap),
            "totalBytes": sum(a["sizeBytes"] for a in usable_swap),
            "areas": areas,
        },
        "resume": resume,
        "missing": list(missing),
        "reason": hibernate_reason,
    }

    supported = [
        action for action, cap in (("suspend", suspend), ("hibernate", hibernate))
        if cap["available"]
    ]
    return {
        "schema": SCHEMA,
        "states": states,
        "suspend": suspend,
        "hibernate": hibernate,
        "supportedActions": supported,
    }


def _write(path: str | Path, value: str) -> None:
    with open(path, "w", encoding="ascii") as handle:
        handle.write(value + "\n")


def request_suspend(
    *,
    state_path: str | Path = POWER_STATE_PATH,
    **probe_paths: str | Path,
) -> dict[str, Any]:
    """Suspend via /sys/power/state; blocks until resume.

    Raises SuspendUnsupportedError (named) before writing anything when
    the kernel advertises no mem/freeze state.
    """
    cap = power_capabilities(state_path=state_path, **probe_paths)["suspend"]
    if not cap["available"]:
        raise SuspendUnsupportedError(
            "suspend-unsupported: kernel advertises no mem/freeze state"
        )
    _write(state_path, cap["state"])
    # Execution resumes here after wake.
    return {"action": "suspend", "state": cap["state"]}


def request_hibernate(
    *,
    state_path: str | Path = POWER_STATE_PATH,
    disk_path: str | Path = POWER_DISK_PATH,
    **probe_paths: str | Path,
) -> dict[str, Any]:
    """Hibernate via /sys/power/disk + /sys/power/state; blocks until resume.

    Raises HibernateSwapResumeAbsentError (named, listing what is
    missing) before writing anything when no usable swap area and/or no
    resume target is configured -- writing "disk" then would power off
    into an image nothing can resume from. Other gaps raise
    HibernateUnsupportedError with their own named reason.
    """
    cap = power_capabilities(
        state_path=state_path, disk_path=disk_path, **probe_paths
    )["hibernate"]
    if not cap["available"]:
        if cap["reason"] == "hibernate-swap-resume-absent":
            raise HibernateSwapResumeAbsentError(tuple(cap["missing"]))
        raise HibernateUnsupportedError(
            f"{cap['reason']}: kernel cannot hibernate on this hardware",
            reason=cap["reason"],
        )
    # Mode first: if this write is refused, the state write must not run.
    _write(disk_path, cap["diskMode"])
    _write(state_path, HIBERNATE_STATE)
    # Execution resumes here after wake.
    return {"action": "hibernate", "state": HIBERNATE_STATE,
            "diskMode": cap["diskMode"]}


def request_power(action: str, **paths: str | Path) -> dict[str, Any]:
    """Dispatch "suspend"/"hibernate"; anything else is a named error."""
    if action == "suspend":
        return request_suspend(**paths)
    if action == "hibernate":
        return request_hibernate(**paths)
    raise OwnerPowerError(
        f"power-action-unknown: {action!r}", reason="power-action-unknown"
    )

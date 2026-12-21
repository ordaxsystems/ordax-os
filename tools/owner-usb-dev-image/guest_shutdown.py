#!/usr/bin/env python3
"""ACPI shutdown + ext4-cleanliness proof for the Owner USB Dev boot proof.

Second half of the shutdown evidence prove_boot.py never had (issue
#1932 item 10; gap named by F7 section 2/5 and left open by F31):

* The harness used to end every boot by terminating QEMU from the
  host. That proves nothing about the guest's own power path, and the
  old Creator receipt's ``guest_acpi_shutdown_proven`` /
  ``ext4_clean_after_guest_shutdown`` had no equivalent in any current
  runner. A terminate is not a shutdown and is never labelled one
  here: the receipt distinguishes ``acpi-clean`` (the guest powered
  itself off in response to an ACPI power-button request),
  ``harness-terminate`` and ``timeout-kill`` -- plus the defensive
  ``guest-exited-unrequested`` for a process that was already gone
  before any request, which is never upgraded to ``acpi-clean``.

* The guest side of the chain already exists and needs no product
  change: the kernel ships ``CONFIG_ACPI_BUTTON=y`` ("an ACPI button
  event must reach the existing Guardian power authority"), and the
  Guardian (``system/entrypoint``) runs BusyBox acpid in the
  owner-development profile, mapping the power key to its sealed
  power path (remount read-only, sync, canonical kernel poweroff).
  What was missing is the host side: QEMU ``system_powerdown`` is
  exactly the ACPI power-button press, delivered over the same QMP
  channel framebuffer_capture.py introduced -- never HMP.

* ext4 cleanliness is judged on host-side signals measured on the
  disposable disk AFTER the guest stopped, never on guest claims:
  ``needs_recovery`` in the dumpe2fs feature list means the journal
  still holds unreplayed transactions, i.e. the filesystem was NOT
  unmounted cleanly; the dumpe2fs filesystem state must read
  ``clean``; and a full read-only ``e2fsck -fn`` must exit 0.
  e2fsck alone would NOT be enough: measured on e2fsprogs 1.47, a
  needs_recovery filesystem passes ``e2fsck -fn`` with exit 0 and
  only a "skipping journal recovery" warning, because a read-only
  check cannot replay the journal. The journal flag is therefore
  the primary signal and e2fsck the structural second signal.

This module is annex machinery in the same sense as
framebuffer_capture.py: it never raises into the caller's verdict
path except through named ShutdownError codes that finish_boot
records, and it knows nothing about serial markers. The wiring into
prove_boot.py (QMP socket, finish call, receipt block, required
marker) is specified in the F55 report; the functions here are the
executable core that wiring calls.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


# Boot-end taxonomy recorded in the receipt. Only ACPI_CLEAN may
# ever be described as a clean shutdown, and even it passes the
# gate only together with a clean ext4 verdict (see shutdown_block).
BOOT_END_ACPI_CLEAN = "acpi-clean"
BOOT_END_HARNESS_TERMINATE = "harness-terminate"
BOOT_END_TIMEOUT_KILL = "timeout-kill"
BOOT_END_GUEST_EXITED = "guest-exited-unrequested"

# The Guardian seal (remount read-only + sync + poweroff) takes
# seconds on real hardware; 60s bounds a sick guest without letting
# a hung one eat the proof. Terminate/kill graces mirror the values
# prove_boot.py's finally block has always used.
DEFAULT_POWERDOWN_DEADLINE_SECONDS = 60.0
DEFAULT_TERMINATE_GRACE_SECONDS = 10.0
DEFAULT_KILL_GRACE_SECONDS = 10.0
QMP_TIMEOUT_SECONDS = 5.0
DUMPE2FS_TIMEOUT_SECONDS = 60
E2FSCK_TIMEOUT_SECONDS = 600

EXT4_CLEAN = "clean"
EXT4_DIRTY = "dirty"
EXT4_CHECK_UNAVAILABLE = "check-unavailable"


class ShutdownError(RuntimeError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def _load_framebuffer_capture():
    """Load the sibling QMP machinery (framebuffer_capture.py).

    The QMP connection class is reused, not duplicated: one QMP
    dialect, one incremental-JSON parser, one set of error codes in
    the whole proof. Loaded by path, the same way prove_boot.py
    loads its sibling modules.
    """
    path = Path(__file__).resolve().parent / "framebuffer_capture.py"
    spec = importlib.util.spec_from_file_location(
        "ordax_owner_usb_framebuffer_capture", path)
    if spec is None or spec.loader is None:
        raise ShutdownError(
            f"cannot load QMP dependency: {path}",
            code="qmp-dependency-missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def qmp_powerdown(socket_path: Path,
                  timeout: float = QMP_TIMEOUT_SECONDS) -> None:
    """Send QMP system_powerdown: the ACPI power-button press.

    A fresh connection, like every framebuffer capture: QMP accepts
    one control connection at a time and any previous capture has
    already closed its own. Raises ShutdownError with the QMP
    layer's stable code on any failure; sends nothing else -- in
    particular never "quit", which would be a harness kill wearing
    a guest costume.
    """
    fb = _load_framebuffer_capture()
    try:
        connection = fb._QmpConnection(socket_path, timeout)
    except fb.FramebufferError as exc:
        raise ShutdownError(str(exc), code=exc.code) from exc
    try:
        greeting = connection._read_message()
        if "QMP" not in greeting:
            raise ShutdownError(
                "QMP greeting missing on control socket",
                code="qmp-protocol-error")
        connection.execute("qmp_capabilities")
        connection.execute("system_powerdown")
    except fb.FramebufferError as exc:
        raise ShutdownError(str(exc), code=exc.code) from exc
    finally:
        connection.close()


def _wait_for_exit(process, budget_seconds: float,
                   poll_interval_seconds: float, sleep, monotonic):
    """Seconds until process.poll() reports exit, or None on budget."""
    started = monotonic()
    while True:
        if process.poll() is not None:
            return round(monotonic() - started, 3)
        if monotonic() - started >= budget_seconds:
            return None
        sleep(poll_interval_seconds)


def finish_boot(process, qmp_socket: Path | None, *,
                powerdown_deadline_seconds: float =
                DEFAULT_POWERDOWN_DEADLINE_SECONDS,
                terminate_grace_seconds: float =
                DEFAULT_TERMINATE_GRACE_SECONDS,
                kill_grace_seconds: float = DEFAULT_KILL_GRACE_SECONDS,
                poll_interval_seconds: float = 0.25,
                sleep=time.sleep, monotonic=time.monotonic) -> dict:
    """End one QEMU process, ACPI first, and classify the ending.

    Escalation ladder, each step bounded and recorded: QMP
    system_powerdown (guest seals and powers itself off) ->
    terminate() -> kill(). The returned record is the receipt's
    per-boot shutdown evidence; ``boot_end`` is exactly one of the
    BOOT_END_* constants and ``acpi-clean`` is only reachable when
    the guest exited on its own AFTER a powerdown request that was
    actually sent. A guest that ignores the button degrades the
    record to harness-terminate/timeout-kill -- it never upgrades
    it. Never raises for process behaviour; a QMP failure is
    recorded in ``powerdown_error_code`` and the ladder continues.
    """
    record = {
        "powerdown_requested": False,
        "powerdown_sent": False,
        "powerdown_error_code": None,
        "guest_exited_after_powerdown": False,
        "terminate_sent": False,
        "kill_sent": False,
        "kill_wait_expired": False,
        "shutdown_wait_seconds": None,
        "boot_end": None,
    }
    finish_started = monotonic()
    if process.poll() is not None:
        # Already gone before any request (e.g. the guest crashed
        # QEMU or exited inside the proof window). Not attributable
        # to an ACPI request we never made.
        record["boot_end"] = BOOT_END_GUEST_EXITED
        record["finish_seconds"] = round(monotonic() - finish_started, 3)
        return record
    if qmp_socket is not None:
        record["powerdown_requested"] = True
        try:
            qmp_powerdown(qmp_socket)
            record["powerdown_sent"] = True
        except ShutdownError as exc:
            record["powerdown_error_code"] = exc.code
    if record["powerdown_sent"]:
        waited = _wait_for_exit(process, powerdown_deadline_seconds,
                                poll_interval_seconds, sleep, monotonic)
        if waited is not None:
            record["guest_exited_after_powerdown"] = True
            record["shutdown_wait_seconds"] = waited
            record["boot_end"] = BOOT_END_ACPI_CLEAN
            record["finish_seconds"] = round(
                monotonic() - finish_started, 3)
            return record
    process.terminate()
    record["terminate_sent"] = True
    if _wait_for_exit(process, terminate_grace_seconds,
                      poll_interval_seconds, sleep, monotonic) is not None:
        record["boot_end"] = BOOT_END_HARNESS_TERMINATE
        record["finish_seconds"] = round(monotonic() - finish_started, 3)
        return record
    process.kill()
    record["kill_sent"] = True
    if _wait_for_exit(process, kill_grace_seconds,
                      poll_interval_seconds, sleep, monotonic) is None:
        record["kill_wait_expired"] = True
    record["boot_end"] = BOOT_END_TIMEOUT_KILL
    record["finish_seconds"] = round(monotonic() - finish_started, 3)
    return record


def extract_partition_image(disk: Path, partition_offset: int,
                            dest: Path) -> Path:
    """Sparse-copy the ext4 partition out of the disposable disk.

    Same extraction semantics as prove_boot.inspect_guest_evidence
    (SEEK_DATA/SEEK_HOLE, only allocated extents materialize), kept
    local so the ext4 check does not depend on the evidence
    inspector's internals; the F55 report flags folding the two
    extractions together as optional coordinator cleanup.
    """
    if partition_offset <= 0:
        raise ShutdownError(
            "partition offset unknown; cannot extract ext4 partition",
            code="partition-offset-unknown")
    try:
        size = disk.stat().st_size - partition_offset
        if size <= 0:
            raise ShutdownError(
                "disk is smaller than the partition offset",
                code="partition-extract-failed")
        # The dest is harness-owned scratch inside the proof's work
        # directory, whose lifetime spans every boot of the run: a
        # previous boot's extraction is this function's own earlier
        # output, so replace it -- the exclusive create below still
        # refuses anything that appears after this point (F3439).
        dest.unlink(missing_ok=True)
        with dest.open("xb") as handle:
            handle.truncate(size)
        with disk.open("rb") as src, dest.open("r+b") as dst:
            position = 0
            while position < size:
                try:
                    data = os.lseek(src.fileno(),
                                    partition_offset + position,
                                    os.SEEK_DATA)
                except OSError:
                    break
                hole = min(os.lseek(src.fileno(), data, os.SEEK_HOLE),
                           partition_offset + size)
                src.seek(data)
                dst.seek(data - partition_offset)
                remaining = hole - data
                while remaining:
                    chunk = src.read(min(4 * 1024 * 1024, remaining))
                    if not chunk:
                        break
                    dst.write(chunk)
                    remaining -= len(chunk)
                position = hole - partition_offset
    except OSError as exc:
        raise ShutdownError(
            f"partition extraction failed: {exc}",
            code="partition-extract-failed") from exc
    return dest


def parse_dumpe2fs_header(text: str) -> dict:
    """The two shutdown signals from `dumpe2fs -h` output.

    ``filesystem_state`` is the superblock s_state as printed
    ("clean" / "not clean" / "clean with errors"); ``needs_recovery``
    is the journal flag in the feature list. Either one out of place
    means the last unmount was not clean. Unparseable output yields
    Nones, which inspect_ext4_clean treats as unavailable, never as
    clean.
    """
    state = None
    needs_recovery = None
    for line in text.splitlines():
        if line.startswith("Filesystem state:"):
            state = line.split(":", 1)[1].strip() or None
        elif line.startswith("Filesystem features:"):
            features = line.split(":", 1)[1].split()
            needs_recovery = "needs_recovery" in features
    return {"filesystem_state": state, "needs_recovery": needs_recovery}


def _bounded_last_line(text: str, limit: int = 200) -> str | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1][:limit] if lines else None


def inspect_ext4_clean(partition: Path, *, runner=subprocess.run) -> dict:
    """Judge the partition's last unmount from host-side signals.

    Read-only throughout: dumpe2fs only reads the superblock, and
    e2fsck runs with -n (no changes) plus -f (a full check even when
    the filesystem claims clean -- without -f a "clean" flag would
    end the check before it looked). Verdict ``clean`` requires ALL
    of: superblock state "clean", no needs_recovery flag, e2fsck
    exit 0. Any tool problem is ``check-unavailable`` -- which the
    gate treats as not proven, never as clean.
    """
    record = {
        "filesystem_state": None,
        "needs_recovery": None,
        "e2fsck_exit_code": None,
        "e2fsck_summary": None,
        "journal_recovery_skipped": False,
        "state": EXT4_CHECK_UNAVAILABLE,
        "code": "not-checked",
    }
    if shutil.which("dumpe2fs") is None or shutil.which("e2fsck") is None:
        record["code"] = "e2fsprogs-unavailable"
        return record
    try:
        header = runner(["dumpe2fs", "-h", str(partition)],
                        capture_output=True, text=True,
                        timeout=DUMPE2FS_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        record["code"] = "dumpe2fs-failed"
        return record
    if header.returncode != 0 or not header.stdout:
        record["code"] = "dumpe2fs-failed"
        return record
    record.update(parse_dumpe2fs_header(header.stdout))
    if record["filesystem_state"] is None \
            or record["needs_recovery"] is None:
        record["code"] = "dumpe2fs-unparseable"
        return record
    try:
        check = runner(["e2fsck", "-fn", str(partition)],
                       capture_output=True, text=True,
                       timeout=E2FSCK_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError):
        record["code"] = "e2fsck-failed"
        return record
    record["e2fsck_exit_code"] = check.returncode
    output = (check.stdout or "") + (check.stderr or "")
    record["e2fsck_summary"] = _bounded_last_line(output)
    record["journal_recovery_skipped"] = \
        "skipping journal recovery" in output
    if record["needs_recovery"]:
        record.update(state=EXT4_DIRTY, code="journal-needs-recovery")
    elif record["filesystem_state"] != "clean":
        record.update(state=EXT4_DIRTY, code="superblock-state-not-clean")
    elif check.returncode != 0:
        record.update(state=EXT4_DIRTY, code="e2fsck-reported-errors")
    else:
        record.update(state=EXT4_CLEAN, code="ext4-clean")
    return record


def inspect_disk_ext4_clean(disk: Path, work: Path,
                            partition_offset: int, *,
                            runner=subprocess.run) -> dict:
    """Extract the partition from the stopped disk and judge it."""
    dest = work / "ordax-partition-shutdown.img"
    try:
        extract_partition_image(disk, partition_offset, dest)
    except ShutdownError as exc:
        return {"state": EXT4_CHECK_UNAVAILABLE, "code": exc.code,
                "filesystem_state": None, "needs_recovery": None,
                "e2fsck_exit_code": None, "e2fsck_summary": None,
                "journal_recovery_skipped": False}
    return inspect_ext4_clean(dest, runner=runner)


def shutdown_block(finish_record: dict, ext4_record: dict) -> dict:
    """One boot's receipt shutdown block, honestly combined.

    ``clean_shutdown_proven`` is the gate's currency and it is
    conjunctive on purpose: an ACPI poweroff whose filesystem came
    back dirty is not a clean shutdown, and a clean filesystem
    after a harness terminate is not an ACPI shutdown. Neither
    half can impersonate the other.
    """
    return {
        "attempted": True,
        "method": "qmp-system-powerdown",
        **finish_record,
        "ext4": ext4_record,
        "clean_shutdown_proven": (
            finish_record.get("boot_end") == BOOT_END_ACPI_CLEAN
            and ext4_record.get("state") == EXT4_CLEAN),
    }

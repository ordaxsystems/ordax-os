#!/usr/bin/env python3
"""Disposable OVMF/USB-storage boot proof for an Owner Development image.

Two evidence layers, never conflated:

* Required boot markers come from the serial log (initramfs/dev-init).
  A missing required marker is a failure with the marker named, and
  the workflow gate (``prove_boot.py gate``) fails the run whenever an
  image was assembled but this proof did not pass. The image artifact
  is still uploaded first, for diagnosis; a red run is never a
  flashable candidate.
* Advisory subsystem markers (network, clock, git transport, MCP)
  are classified from whatever evidence the guest actually persisted
  or printed. The QEMU guest runs with ``-net none`` on purpose: no
  real network, no relay announcement, no pull from the proof. A
  subsystem that left no evidence is ``not_observed`` with a stable
  code naming the missing channel -- it is never reported as pass.
  ``classified`` means the guest attempted the operation and named
  the outcome (e.g. an offline ``ls-remote`` failure category).

Boot timing is measured, never estimated: the host records monotonic
offsets from QEMU launch to each required marker, and the guest
persists per-stage ``/proc/uptime`` stamps (seconds since kernel
start, so firmware/loader time is excluded) in
``state/ordax/boot-timing.tsv``. Both are bounded and secret-free;
untrusted guest values collapse to ``invalid`` instead of being echoed.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]

def _arch_profile():
    """Per-arch constants from bootstrap/arch/arch_profiles.py (SSOT)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "ordax_arch_profiles", ROOT / "bootstrap/arch/arch_profiles.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    # Planned arch refuses named here instead of building/proving
    # x86_64 constants under an arm64 label.
    try:
        return module.require_implemented(what=Path(__file__).name)
    except module.ArchError as exc:
        raise SystemExit(str(exc)) from exc


ARCH = _arch_profile()

# Stable remote-check categories emitted by system/supervisor
# classify_fetch_error. Anything else in a receipt is untrusted text
# and collapses to "unknown" instead of being echoed into the proof.
REMOTE_CHECK_REASONS = frozenset({
    "dns", "tls", "auth", "timeout", "connectivity", "transport",
    "runtime-unavailable", "repository-not-found", "rate-limited",
    "http-error", "disk-full", "unknown",
})

# Guest files read from the disposable copy after QEMU stops. Logs and
# receipts only: never the MCP key, the GitHub token, or wpa.conf
# contents (PSK). wpa.conf is stat-only existence evidence.
GUEST_EVIDENCE_FILES = {
    "mcp_launcher_log": "/state/ordax/mcp/launcher.log",
    "remote_check_receipt": "/state/ordax/native-state/remote-check-last.tsv",
    "supervisor_boot_witness": "/state/ordax/native-state/supervisor-boot-witness.json",
    "boot_metrics": "/state/ordax/boot-last.tsv",
    "boot_timing": "/state/ordax/boot-timing.tsv",
    # Bounded secret-free summaries the guest persists on state (the
    # live link-state/time-sync log live on tmpfs and die with QEMU).
    "link_state_summary": "/state/network/link-state-summary",
    "time_sync_summary": "/state/ordax/native-state/time-sync-summary",
}

LINK_STATE_TOKENS = frozenset({
    "connected", "connecting", "authentication-failed",
    "handshake-timeout", "dhcp-failed", "ssid-mismatch",
    "disconnected", "paused", "no-wifi-interface",
})
TIME_SYNC_TOKENS = frozenset({
    "waiting-network", "stepped", "step-failed", "daemon-exited",
})
GUEST_EVIDENCE_STAT_ONLY = {
    "saved_wifi_config_present": "/state/network/wpa.conf",
}
MAX_EVIDENCE_BYTES = 256 * 1024

PROOF_SCHEMA = "prototype-ordax.owner-usb-dev-qemu-boot-proof/3"
BOOT_TIMING_SCHEMA = "ordax.boot-timing/1"
# Guest stage stamps, in boot order. Writers: bootstrap/initramfs/root/init
# (first five) and bootstrap/dev-base/ordax-dev-init (rest). Readers
# (this proof, ordax-diagnose) accept only these names.
BOOT_TIMING_STAGES = (
    "initramfs_start", "usb_discovered", "root_mounted",
    "surface_runtime_ready", "initramfs_handoff",
    "dev_init_start", "rootfs_selected", "swap_provisioned",
    "checkout_verified",
    "network_hardware_init", "optional_hardware_init", "surface_handoff",
)
BOOT_MODES = frozenset({
    "fast-graphical", "pinned-graphical", "recovered-graphical",
    "recovery-no-checkout", "recovery-dirty-checkout",
})
MAX_BOOT_TIMING_LINES = 32
MAX_BOOT_UPTIME_SECONDS = 86400
_UPTIME_RE = re.compile(r"^([0-9]{1,6})\.([0-9]{1,3})$")
_TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class ProofError(RuntimeError):
    def __init__(self, message: str, markers: dict | None = None,
                 code: str = "proof-failed", boot_timing: dict | None = None):
        super().__init__(message)
        self.markers = markers
        self.code = code
        self.boot_timing = boot_timing


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ProofError(f"cannot load proof dependency: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec.loader.exec_module(module)
    return module


def _marker(status: str, code: str, required: bool) -> dict:
    return {"status": status, "code": code, "required": required}


def required_checks(log: str, source_commit: str) -> dict:
    handoff = "ORDAX_OWNER_DEV_HANDOFF=READY" in log
    checkout = f"Checkout local verificado: {source_commit}" in log
    runtime = "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED" in log
    return {
        "source_commit_exact": source_commit in log,
        "usb_device_discovered_as_removable": handoff,
        "owner_dev_initramfs_handoff": handoff,
        "versioned_rootfs_slot_a": (
            f"Base versionada conhecida como boa: {source_commit} (slot a)." in log
        ),
        "local_checkout_main_clean": checkout,
        "ordax_pull_update_path_present": checkout and "OrdaX Development Base" in log,
        "surface_runtime_handoff_verified": runtime,
        # The exact failure seen on physical hardware: the launcher
        # must never again die on the missing mode.
        "surface_runtime_mode_not_missing": (
            runtime and "verified offline EROFS mode is mandatory" not in log
        ),
        # Boot is not proven until dev-init actually launches the
        # Surface, and a Surface that dies inside the proof window
        # (failure line, or the graphical session ending with nobody
        # to log out in QEMU) is a failed boot, not an advisory note.
        "surface_launch_started": "iniciando a Surface local" in log,
        "surface_not_failed_in_window": (
            "iniciando a Surface local" in log
            and "Surface falhou" not in log
            and "sessao grafica encerrada" not in log
        ),
    }


def _remote_check_reason(receipt: str | None) -> str | None:
    if not receipt:
        return None
    fields = receipt.strip().split("\t")
    if len(fields) < 2 or fields[0] != "ordax.remote-check-failure/1":
        return "unknown"
    return fields[1] if fields[1] in REMOTE_CHECK_REASONS else "unknown"


def _witness_stage(witness: str | None) -> str | None:
    if not witness:
        return None
    try:
        stage = json.loads(witness).get("stage")
    except (ValueError, AttributeError):
        return None
    known = {
        "initialized", "poll-loop-entered", "first-run-pending",
        "first-run-verified", "git-remote-started", "git-remote-failed",
        "git-remote-completed",
    }
    return stage if stage in known else None


def _summary_state(summary: str | None, schema: str,
                   tokens: frozenset) -> str | None:
    """Allowlisted state token from a guest summary, else None.

    Absent summary -> None (caller reports not_observed). A present but
    malformed/untrusted summary -> "invalid", never echoed verbatim.
    """
    if not summary:
        return None
    fields = {}
    for line in summary.splitlines():
        key, sep, value = line.partition("=")
        if sep and key in ("schema", "state"):
            fields[key] = value.strip()
    if fields.get("schema") != schema:
        return "invalid"
    state = fields.get("state")
    return state if state in tokens else "invalid"


def _uptime_ms(value: str) -> int | None:
    match = _UPTIME_RE.match(value)
    if match is None:
        return None
    seconds = int(match.group(1))
    if seconds > MAX_BOOT_UPTIME_SECONDS:
        return None
    fraction = match.group(2).ljust(3, "0")
    return seconds * 1000 + int(fraction)


def parse_boot_timing(text: str | None) -> dict:
    """Bounded, allowlisted guest per-stage timing; never echoes raw text.

    Format (ordax.boot-timing/1): schema line, ``stage<TAB>uptime``
    lines, and a final ``complete<TAB>mode<TAB>sha<TAB>epoch`` line
    appended at Surface handoff. A boot that died mid-way leaves no
    ``complete`` line and reports ``incomplete`` with the stages it
    reached. Repeated stages keep the first stamp, except
    ``surface_handoff``/``complete`` where the last (recovery retry)
    wins. Non-monotonic or malformed content is ``invalid``.
    """
    result: dict = {"state": "unavailable", "stages_ms": {}}
    if not text:
        return result
    lines = text.splitlines()
    if len(lines) > MAX_BOOT_TIMING_LINES or not lines \
            or lines[0].strip() != BOOT_TIMING_SCHEMA:
        return {"state": "invalid", "stages_ms": {}}
    stages: dict[str, int] = {}
    complete = None
    previous_ms = -1
    for line in lines[1:]:
        fields = line.split("\t")
        if fields[0] == "complete":
            if len(fields) != 4 or fields[1] not in BOOT_MODES \
                    or not (fields[2] == "unknown" or re.fullmatch(
                        r"[0-9a-f]{40}", fields[2])) \
                    or not re.fullmatch(r"[0-9]{1,12}", fields[3]):
                return {"state": "invalid", "stages_ms": {}}
            complete = {"mode": fields[1], "source_commit": fields[2],
                        "ended_epoch": int(fields[3])}
            continue
        if len(fields) != 2 or fields[0] not in BOOT_TIMING_STAGES:
            return {"state": "invalid", "stages_ms": {}}
        ms = _uptime_ms(fields[1].strip())
        if ms is None or ms < previous_ms:
            return {"state": "invalid", "stages_ms": {}}
        previous_ms = ms
        if fields[0] not in stages or fields[0] == "surface_handoff":
            stages[fields[0]] = ms
    result["stages_ms"] = {name: stages[name]
                           for name in BOOT_TIMING_STAGES if name in stages}
    if stages:
        result["elapsed_to_last_stage_ms"] = max(stages.values())
    if complete is not None:
        result["state"] = "complete"
        result.update(complete)
    elif stages:
        result["state"] = "incomplete"
    else:
        result["state"] = "invalid"
    return result


def parse_boot_last(text: str | None) -> dict:
    """Validated boot-last.tsv (mode, source SHA, end epoch)."""
    if not text:
        return {"state": "unavailable"}
    fields = text.strip().split("\t")
    if len(fields) != 3 or fields[0] not in BOOT_MODES \
            or not (fields[1] == "unknown"
                    or re.fullmatch(r"[0-9a-f]{40}", fields[1])) \
            or not re.fullmatch(r"[0-9]{1,12}", fields[2]):
        return {"state": "invalid"}
    return {"state": "recorded", "mode": fields[0],
            "source_commit": fields[1], "ended_epoch": int(fields[2])}


def evaluate_markers(log: str, source_commit: str,
                     evidence: dict | None = None) -> dict:
    """Structured per-marker result from serial log + guest evidence.

    ``evidence`` maps GUEST_EVIDENCE_FILES keys to text (or None when
    absent/unreadable) plus stat-only booleans. Missing evidence is
    ``not_observed``; only direct guest evidence can produce ``pass``.
    """
    evidence = evidence or {}
    checks = required_checks(log, source_commit)
    markers = {
        name: _marker("pass" if ok else "fail",
                      "marker-observed" if ok else "marker-missing", True)
        for name, ok in checks.items()
    }

    surface_started = "iniciando a Surface local" in log
    # Network: ordax-network --init-hardware runs before the Surface
    # and its failure is printed on serial; silence + Surface start
    # means hardware init returned success. Broker response is read
    # from the persisted link-state-summary the broker mirrors to
    # state; without it, there is no channel this proof can read.
    if "Wi-Fi hardware init failed" in log:
        markers["network_hardware_init"] = _marker(
            "classified", "wifi-hardware-init-failed-surface-continues", False)
    elif surface_started:
        markers["network_hardware_init"] = _marker(
            "pass", "network-hardware-init-ok", False)
    else:
        markers["network_hardware_init"] = _marker(
            "not_observed", "surface-start-not-observed", False)
    link_state = _summary_state(
        evidence.get("link_state_summary"),
        "ordax.link-state-summary/1", LINK_STATE_TOKENS)
    if link_state not in (None, "invalid"):
        # The broker ran and published its bounded link state; the
        # token itself (e.g. no-wifi-interface under -net none) is the
        # honest outcome, not a connectivity claim.
        markers["network_broker_responds"] = _marker(
            "pass", f"broker-link-state-{link_state}", False)
    elif link_state == "invalid":
        markers["network_broker_responds"] = _marker(
            "classified", "broker-link-state-summary-invalid", False)
    elif "network broker" in log.lower() and "respond" in log.lower():
        markers["network_broker_responds"] = _marker(
            "pass", "broker-responded-serial", False)
    else:
        markers["network_broker_responds"] = _marker(
            "not_observed", "broker-evidence-not-persisted", False)

    # Clock: the time-sync agent persists time-sync-summary on state;
    # serial NTP lines are the fallback, and with neither the missing
    # channel is named honestly instead of faking a pass.
    time_sync = _summary_state(
        evidence.get("time_sync_summary"),
        "ordax.time-sync-summary/1", TIME_SYNC_TOKENS)
    if time_sync == "stepped":
        markers["clock_ntp_step"] = _marker("pass", "ntp-stepped", False)
    elif time_sync == "step-failed":
        markers["clock_ntp_step"] = _marker(
            "classified", "ntp-step-failed-retrying", False)
    elif time_sync == "daemon-exited":
        markers["clock_ntp_step"] = _marker(
            "classified", "ntp-daemon-exited-retrying", False)
    elif time_sync == "waiting-network":
        markers["clock_ntp_step"] = _marker(
            "classified", "ntp-waiting-network", False)
    elif time_sync == "invalid":
        markers["clock_ntp_step"] = _marker(
            "classified", "time-sync-summary-invalid", False)
    elif "clock stepped to network time" in log or "relogio sincronizado" in log:
        markers["clock_ntp_step"] = _marker("pass", "ntp-stepped", False)
    elif "clock step failed" in log:
        markers["clock_ntp_step"] = _marker(
            "classified", "ntp-step-failed-retrying", False)
    elif "sincronizacao de relogio excedeu o limite" in log:
        markers["clock_ntp_step"] = _marker(
            "classified", "ntp-sync-timeout", False)
    else:
        markers["clock_ntp_step"] = _marker(
            "not_observed", "clock-evidence-not-persisted", False)

    # Git: checkout verification already ran git rev-parse in the
    # guest. Remote transport is classified from the supervisor's
    # persisted witness/receipt; with -net none a classified failure
    # (dns/connectivity/...) is the expected honest outcome.
    markers["git_local"] = _marker(
        "pass" if checks["local_checkout_main_clean"] else "not_observed",
        "git-rev-parse-verified-checkout"
        if checks["local_checkout_main_clean"] else "checkout-not-verified",
        False)
    reason = _remote_check_reason(evidence.get("remote_check_receipt"))
    stage = _witness_stage(evidence.get("supervisor_boot_witness"))
    if stage == "git-remote-completed":
        markers["git_remote_ls_remote"] = _marker(
            "pass", "ls-remote-completed", False)
    elif reason is not None:
        markers["git_remote_ls_remote"] = _marker(
            "classified", f"remote-check-{reason}", False)
    elif stage == "git-remote-failed":
        markers["git_remote_ls_remote"] = _marker(
            "classified", "remote-check-failed-unrecorded", False)
    elif stage == "git-remote-started":
        markers["git_remote_ls_remote"] = _marker(
            "classified", "ls-remote-started-no-result-in-window", False)
    else:
        markers["git_remote_ls_remote"] = _marker(
            "not_observed", "ls-remote-not-attempted-in-window", False)

    # MCP: launcher log is persistent state. tools/list is only a
    # pass if a client actually called it; this proof has no network
    # channel and must not extract the seeded key to fake one.
    mcp_log = evidence.get("mcp_launcher_log") or ""
    if "stick MCP agent is running" in mcp_log:
        markers["mcp_agent_running"] = _marker(
            "pass", "mcp-agent-running", False)
    elif "stick MCP key absent" in mcp_log or "no pre-provisioned key" in mcp_log:
        markers["mcp_agent_running"] = _marker(
            "classified", "mcp-key-absent-agent-off", False)
    elif "stick MCP agent did not remain running" in mcp_log:
        markers["mcp_agent_running"] = _marker(
            "classified", "mcp-agent-did-not-remain-running", False)
    elif "python3 unavailable" in mcp_log:
        markers["mcp_agent_running"] = _marker(
            "classified", "mcp-python3-unavailable", False)
    else:
        markers["mcp_agent_running"] = _marker(
            "not_observed", "mcp-launcher-log-absent", False)
    if "lan mcp listening" in mcp_log:
        markers["mcp_tools_list_local"] = _marker(
            "classified", "lan-listening-tools-list-not-called-no-network", False)
    else:
        markers["mcp_tools_list_local"] = _marker(
            "not_observed", "mcp-lan-listener-not-observed", False)
    return markers


def _debugfs_read(partition: Path, guest_path: str) -> str | None:
    try:
        stat = subprocess.run(
            ["debugfs", "-R", f"stat {guest_path}", str(partition)],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    if "Inode:" not in stat.stdout:
        return None
    try:
        result = subprocess.run(
            ["debugfs", "-R", f"cat {guest_path}", str(partition)],
            capture_output=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout[:MAX_EVIDENCE_BYTES].decode("utf-8", errors="replace")


def _debugfs_exists(partition: Path, guest_path: str) -> bool:
    try:
        stat = subprocess.run(
            ["debugfs", "-R", f"stat {guest_path}", str(partition)],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return False
    return "Inode:" in stat.stdout


def inspect_guest_evidence(disk: Path, work: Path,
                           partition_offset: int) -> dict:
    """Read persisted guest evidence from the disposable disk copy.

    Fail-soft: any inspector problem yields empty evidence, which the
    marker evaluation reports as not_observed -- never as pass. The
    ext4 partition is sparse-copied out; the guest is already stopped.
    """
    evidence: dict = {}
    if shutil.which("debugfs") is None or partition_offset <= 0:
        return evidence
    partition = work / "ordax-partition.img"
    try:
        size = disk.stat().st_size - partition_offset
        if size <= 0:
            return evidence
        with partition.open("xb") as handle:
            handle.truncate(size)
        with disk.open("rb") as src, partition.open("r+b") as dst:
            position = 0
            while position < size:
                try:
                    data = os.lseek(src.fileno(), partition_offset + position,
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
    except OSError:
        return evidence
    for key, guest_path in GUEST_EVIDENCE_FILES.items():
        evidence[key] = _debugfs_read(partition, guest_path)
    for key, guest_path in GUEST_EVIDENCE_STAT_ONLY.items():
        evidence[key] = _debugfs_exists(partition, guest_path)
    return evidence


def _summary(markers: dict, required: bool) -> dict:
    selected = [m for m in markers.values() if m["required"] is required]
    return {
        status: sum(1 for m in selected if m["status"] == status)
        for status in ("pass", "classified", "not_observed", "fail")
    }


def prove(image: Path, receipt: Path, source_commit: str, output: Path,
          advisory_seconds: int = 45, timeout_seconds: int = 150) -> dict:
    if len(source_commit) != 40 or any(ch not in "0123456789abcdef" for ch in source_commit):
        raise ProofError("source commit must be lowercase 40-hex",
                         code="invalid-source-commit")
    image_module = load_module("ordax_owner_usb_image_builder", ROOT / "tools/owner-usb-dev-image/build.py")
    try:
        image_module.verify_image(image, receipt, source_commit)
    except Exception as exc:
        raise ProofError(f"image verification failed before QEMU: {exc}",
                         code="image-verification-failed") from exc
    uefi = load_module("ordax_owner_usb_uefi_proof", ROOT / "bootstrap/portable-v2/uefi_boot.py")
    try:
        code, vars_template = uefi.find_ovmf()
    except Exception as exc:
        raise ProofError(f"OVMF firmware unavailable: {exc}",
                         code="ovmf-unavailable") from exc
    output.parent.mkdir(parents=True, exist_ok=True)
    serial_log = output.parent / "owner-usb-dev-qemu-serial.log"
    stderr_log = output.parent / "owner-usb-dev-qemu-stderr.log"
    partition_offset = int(getattr(image_module, "ORDAX_START", 0)) * int(
        getattr(image_module, "SECTOR", 512))
    checks: dict = {}
    log = ""
    evidence: dict = {}
    # Host-measured timing: monotonic offsets from QEMU launch. Polling
    # bounds the resolution; the guest stage stamps are the precise
    # per-stage record once the kernel is up.
    marker_first_seen_s: dict[str, float] = {}
    required_ready_s: float | None = None
    qemu_total_s: float | None = None
    outcome = "not-started"
    with tempfile.TemporaryDirectory(prefix="ordax-owner-usb-qemu-") as temp:
        work = Path(temp)
        disk = work / "disposable-usb.img"
        with disk.open("xb") as handle:
            handle.truncate(image.stat().st_size)
        image_module.copy_sparse(image, disk, 0)
        vars_copy = work / "OVMF_VARS.fd"
        shutil.copyfile(vars_template, vars_copy)
        command = [
            ARCH["qemuBinary"],
            "-machine", ARCH["qemuMachine"],
            "-accel", "tcg,thread=multi",
            "-m", "1536",
            "-smp", "2",
            "-drive", f"if=pflash,format=raw,readonly=on,file={code}",
            "-drive", f"if=pflash,format=raw,file={vars_copy}",
            "-device", "qemu-xhci,id=xhci",
            "-drive", f"if=none,id=ordaxusb,file={disk},format=raw,cache=none",
            "-device", "usb-storage,drive=ordaxusb,bootindex=1,bus=xhci.0,removable=on",
            "-boot", "order=c,menu=off",
            "-display", "none",
            "-serial", f"file:{serial_log}",
            "-monitor", "none",
            # No real network by design: subsystem markers classify
            # offline behavior instead of depending on CI egress.
            "-net", "none",
            "-no-reboot",
        ]
        process = None
        started = time.monotonic()
        try:
            with stderr_log.open("wb") as stderr:
                try:
                    process = subprocess.Popen(
                        command, stdout=subprocess.DEVNULL, stderr=stderr)
                except OSError as exc:
                    raise ProofError(f"QEMU launch failed: {exc}",
                                     code="qemu-launch-failed") from exc
                started = time.monotonic()
                deadline = started + max(1, timeout_seconds)
                advisory_deadline = None
                outcome = "timeout"
                while time.monotonic() < deadline:
                    if serial_log.is_file():
                        log = serial_log.read_text(encoding="utf-8", errors="replace")
                    checks = required_checks(log, source_commit)
                    now = time.monotonic()
                    for name, ok in checks.items():
                        if ok and name not in marker_first_seen_s:
                            marker_first_seen_s[name] = round(now - started, 3)
                    if "Surface falhou" in log or "sessao grafica encerrada" in log:
                        outcome = "surface-failed-in-window"
                        break
                    if all(checks.values()):
                        if required_ready_s is None:
                            required_ready_s = round(now - started, 3)
                            # Required boot proven; give the Surface/
                            # supervisor/MCP a bounded window to leave
                            # persisted advisory evidence.
                            advisory_deadline = now + max(0, advisory_seconds)
                            deadline = max(deadline, advisory_deadline)
                        if advisory_deadline is not None and now >= advisory_deadline:
                            outcome = "required-ready"
                            break
                    if process.poll() is not None:
                        outcome = "qemu-exited"
                        break
                    time.sleep(0.25)
                else:
                    outcome = "required-ready" if required_ready_s is not None \
                        and all(checks.values()) else "timeout"
                if serial_log.is_file():
                    log = serial_log.read_text(encoding="utf-8", errors="replace")
                checks = required_checks(log, source_commit)
                now = time.monotonic()
                for name, ok in checks.items():
                    if ok and name not in marker_first_seen_s:
                        marker_first_seen_s[name] = round(now - started, 3)
                if required_ready_s is None and all(checks.values()):
                    required_ready_s = round(now - started, 3)
                    if outcome == "timeout":
                        outcome = "required-ready"
                qemu_total_s = round(now - started, 3)
        finally:
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=10)
        evidence = inspect_guest_evidence(disk, work, partition_offset)

    markers = evaluate_markers(log, source_commit, evidence)
    boot_timing = {
        "host": {
            "clock": "monotonic-from-qemu-launch",
            "outcome": outcome,
            "timeout_seconds": timeout_seconds,
            "advisory_seconds": advisory_seconds,
            "required_ready_seconds": required_ready_s,
            "qemu_observed_seconds": qemu_total_s,
            "marker_first_seen_seconds": marker_first_seen_s,
        },
        "guest": parse_boot_timing(evidence.get("boot_timing")),
        "guest_boot_last": parse_boot_last(evidence.get("boot_metrics")),
    }
    if not all(checks.values()):
        missing = sorted(name for name, ok in checks.items() if not ok)
        raise ProofError(
            "Owner USB Dev UEFI boot did not reach all readiness markers "
            f"(missing: {', '.join(missing)}); tail:\n" + log[-4000:],
            markers=markers, code="required-markers-missing",
            boot_timing=boot_timing)

    proof = {
        "$schema": PROOF_SCHEMA,
        "status": "pass",
        "source_commit": source_commit,
        "firmware": "ovmf-non-secure-boot-ci-only",
        "secure_boot_proven": False,
        "qemu_usb_uefi_boot_proven": True,
        "physical_device_touched": False,
        "physical_write_authorized": False,
        "network": "none-by-design",
        "checks": checks,
        "markers": markers,
        "required_summary": _summary(markers, True),
        "advisory_summary": _summary(markers, False),
        "boot_timing": boot_timing,
        "serial_log": serial_log.name,
        "stderr_log": stderr_log.name,
    }
    output.write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return proof


def _gate_summary(proof: dict | None, verdict: str, reason: str) -> str:
    """Bounded Markdown for $GITHUB_STEP_SUMMARY; allowlisted fields only."""
    lines = ["## Owner USB Dev QEMU boot proof", "",
             f"- Verdict: **{verdict}** ({reason})"]
    if proof:
        lines.append(f"- Source commit: `{proof.get('source_commit', 'unknown')}`")
        timing = proof.get("boot_timing") or {}
        host = timing.get("host") or {}
        guest = timing.get("guest") or {}
        if isinstance(host.get("required_ready_seconds"), (int, float)):
            lines.append(
                f"- Host time to required markers: "
                f"{host['required_ready_seconds']}s "
                f"(outcome: {host.get('outcome', 'unknown')})")
        stages = guest.get("stages_ms") or {}
        if stages:
            rendered = ", ".join(
                f"{name}={stages[name]}ms" for name in BOOT_TIMING_STAGES
                if name in stages and isinstance(stages[name], int))
            lines.append(f"- Guest stage uptime: {rendered} "
                         f"(state: {guest.get('state', 'unknown')})")
        markers = proof.get("markers") or {}
        rows = []
        for name in sorted(markers):
            marker = markers[name]
            if not isinstance(marker, dict) or not _TOKEN_RE.match(str(name)):
                continue
            status = marker.get("status")
            code = marker.get("code")
            if status not in ("pass", "classified", "not_observed", "fail") \
                    or not isinstance(code, str) or not _TOKEN_RE.match(code):
                continue
            rows.append(f"| {name} | {'required' if marker.get('required') else 'advisory'} "
                        f"| {status} | {code} |")
        if rows:
            lines += ["", "| Marker | Class | Status | Code |",
                      "| --- | --- | --- | --- |", *rows]
    return "\n".join(lines) + "\n"


def gate(image: Path, proof_path: Path, summary_out: Path | None = None) -> int:
    """Workflow gate: publish the verdict, fail iff boot is unproven.

    No image (dispatch that never assembled one, e.g. superseded or an
    earlier build failure) is a named skip, never a new failure: the
    step that actually failed keeps owning the red run. An assembled
    image with a missing/invalid/non-pass proof fails here, after the
    artifact upload, so diagnosis keeps the image but the run is red.
    """
    def publish(proof: dict | None, verdict: str, reason: str) -> None:
        text = _gate_summary(proof, verdict, reason)
        print(text)
        if summary_out is not None:
            with summary_out.open("a", encoding="utf-8") as handle:
                handle.write(text)

    if not image.is_file() or image.stat().st_size == 0:
        print("QEMU_BOOT_GATE=SKIPPED_NO_IMAGE")
        publish(None, "skipped", "no assembled image in this run")
        return 0
    proof = None
    try:
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        publish(None, "fail", "proof file missing or invalid JSON")
        print("QEMU_BOOT_GATE=FAIL proof-missing-or-invalid")
        return 1
    markers = proof.get("markers") if isinstance(proof, dict) else None
    required = [m for m in markers.values()
                if isinstance(m, dict) and m.get("required")] \
        if isinstance(markers, dict) else []
    required_ok = bool(required) and all(
        m.get("status") == "pass" for m in required)
    if proof.get("status") == "pass" \
            and proof.get("qemu_usb_uefi_boot_proven") is True and required_ok:
        publish(proof, "pass", "required markers observed in QEMU")
        print("QEMU_BOOT_GATE=PASS")
        return 0
    publish(proof, "fail", "boot not proven for the assembled image")
    print("QEMU_BOOT_GATE=FAIL boot-not-proven")
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["gate"]:
        parser = argparse.ArgumentParser(prog="prove_boot.py gate")
        parser.add_argument("--image", type=Path, required=True)
        parser.add_argument("--proof", type=Path, required=True)
        parser.add_argument("--summary-out", type=Path, default=None,
                            help="append Markdown verdict (e.g. $GITHUB_STEP_SUMMARY)")
        args = parser.parse_args(argv[1:])
        return gate(args.image, args.proof, args.summary_out)
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--advisory-seconds", type=int, default=45,
                        help="bounded window after required boot markers "
                             "for advisory subsystem evidence")
    parser.add_argument("--timeout-seconds", type=int, default=150,
                        help="bounded wait for required boot markers")
    args = parser.parse_args(argv)
    try:
        result = prove(args.image, args.receipt, args.source_commit, args.out,
                       advisory_seconds=args.advisory_seconds,
                       timeout_seconds=args.timeout_seconds)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (ProofError, OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        # A failure receipt is always structured, even when QEMU never
        # started: required markers fail with the failure code named,
        # never silently absent (which readers could mistake for pass).
        code = exc.code if isinstance(exc, ProofError) else "proof-error"
        markers = exc.markers if isinstance(exc, ProofError) else None
        if markers is None:
            markers = evaluate_markers("", args.source_commit, {})
            for marker in markers.values():
                if marker["required"]:
                    marker["code"] = code
        boot_timing = exc.boot_timing if isinstance(exc, ProofError) else None
        if boot_timing is None:
            boot_timing = {
                "host": {"clock": "monotonic-from-qemu-launch",
                         "outcome": "not-started",
                         "required_ready_seconds": None,
                         "qemu_observed_seconds": None,
                         "marker_first_seen_seconds": {}},
                "guest": {"state": "unavailable", "stages_ms": {}},
                "guest_boot_last": {"state": "unavailable"},
            }
        failed = {
            "$schema": PROOF_SCHEMA,
            "status": "fail",
            "code": code,
            "source_commit": args.source_commit,
            "secure_boot_proven": False,
            "qemu_usb_uefi_boot_proven": False,
            "physical_device_touched": False,
            "physical_write_authorized": False,
            "network": "none-by-design",
            "checks": {
                name: marker["status"] == "pass"
                for name, marker in markers.items() if marker["required"]
            },
            "markers": markers,
            "required_summary": _summary(markers, True),
            "advisory_summary": _summary(markers, False),
            "boot_timing": boot_timing,
            "error": str(exc)[-4000:],
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(failed, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"owner-usb-dev-qemu-proof: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

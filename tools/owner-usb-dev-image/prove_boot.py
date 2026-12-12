#!/usr/bin/env python3
"""Disposable OVMF/USB-storage boot proof for an Owner Development image.

Two evidence layers, never conflated:

* Required boot markers come from the serial log (initramfs/dev-init).
  The workflow step is advisory, but inside this proof a missing
  required marker is a failure with the marker named.
* Advisory subsystem markers (network, clock, git transport, MCP)
  are classified from whatever evidence the guest actually persisted
  or printed. The QEMU guest runs with ``-net none`` on purpose: no
  real network, no relay announcement, no pull from the proof. A
  subsystem that left no evidence is ``not_observed`` with a stable
  code naming the missing channel -- it is never reported as pass.
  ``classified`` means the guest attempted the operation and named
  the outcome (e.g. an offline ``ls-remote`` failure category).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]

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


class ProofError(RuntimeError):
    def __init__(self, message: str, markers: dict | None = None):
        super().__init__(message)
        self.markers = markers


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


def prove(image: Path, receipt: Path, source_commit: str, output: Path,
          advisory_seconds: int = 45) -> dict:
    if len(source_commit) != 40 or any(ch not in "0123456789abcdef" for ch in source_commit):
        raise ProofError("source commit must be lowercase 40-hex")
    image_module = load_module("ordax_owner_usb_image_builder", ROOT / "tools/owner-usb-dev-image/build.py")
    image_module.verify_image(image, receipt, source_commit)
    uefi = load_module("ordax_owner_usb_uefi_proof", ROOT / "bootstrap/portable-v2/uefi_boot.py")
    code, vars_template = uefi.find_ovmf()
    output.parent.mkdir(parents=True, exist_ok=True)
    serial_log = output.parent / "owner-usb-dev-qemu-serial.log"
    stderr_log = output.parent / "owner-usb-dev-qemu-stderr.log"
    partition_offset = int(getattr(image_module, "ORDAX_START", 0)) * int(
        getattr(image_module, "SECTOR", 512))
    checks: dict = {}
    log = ""
    evidence: dict = {}
    with tempfile.TemporaryDirectory(prefix="ordax-owner-usb-qemu-") as temp:
        work = Path(temp)
        disk = work / "disposable-usb.img"
        with disk.open("xb") as handle:
            handle.truncate(image.stat().st_size)
        image_module.copy_sparse(image, disk, 0)
        vars_copy = work / "OVMF_VARS.fd"
        shutil.copyfile(vars_template, vars_copy)
        command = [
            "qemu-system-x86_64",
            "-machine", "pc",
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
        try:
            with stderr_log.open("wb") as stderr:
                process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=stderr)
                deadline = time.monotonic() + 150
                advisory_deadline = None
                while time.monotonic() < deadline:
                    if serial_log.is_file():
                        log = serial_log.read_text(encoding="utf-8", errors="replace")
                    checks = required_checks(log, source_commit)
                    if all(checks.values()):
                        if advisory_deadline is None:
                            # Required boot proven; give the Surface/
                            # supervisor/MCP a bounded window to leave
                            # persisted advisory evidence.
                            advisory_deadline = time.monotonic() + max(0, advisory_seconds)
                            deadline = max(deadline, advisory_deadline)
                        if time.monotonic() >= advisory_deadline:
                            break
                        if "sessao grafica encerrada" in log or "Surface falhou" in log:
                            break
                    if process.poll() is not None:
                        break
                    time.sleep(1)
                if serial_log.is_file():
                    log = serial_log.read_text(encoding="utf-8", errors="replace")
                checks = required_checks(log, source_commit)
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
    if not all(checks.values()):
        missing = sorted(name for name, ok in checks.items() if not ok)
        raise ProofError(
            "Owner USB Dev UEFI boot did not reach all readiness markers "
            f"(missing: {', '.join(missing)}); tail:\n" + log[-4000:],
            markers=markers)

    advisory = [m for m in markers.values() if not m["required"]]
    proof = {
        "$schema": "prototype-ordax.owner-usb-dev-qemu-boot-proof/2",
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
        "advisory_summary": {
            status: sum(1 for m in advisory if m["status"] == status)
            for status in ("pass", "classified", "not_observed", "fail")
        },
        "serial_log": serial_log.name,
        "stderr_log": stderr_log.name,
    }
    output.write_text(json.dumps(proof, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return proof


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--advisory-seconds", type=int, default=45,
                        help="bounded window after required boot markers "
                             "for advisory subsystem evidence")
    args = parser.parse_args()
    try:
        result = prove(args.image, args.receipt, args.source_commit, args.out,
                       advisory_seconds=args.advisory_seconds)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (ProofError, OSError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        failed = {
            "$schema": "prototype-ordax.owner-usb-dev-qemu-boot-proof/2",
            "status": "fail",
            "source_commit": args.source_commit,
            "secure_boot_proven": False,
            "physical_device_touched": False,
            "physical_write_authorized": False,
            "network": "none-by-design",
            "error": str(exc),
        }
        if isinstance(exc, ProofError) and exc.markers is not None:
            failed["markers"] = exc.markers
            failed["checks"] = {
                name: marker["status"] == "pass"
                for name, marker in exc.markers.items() if marker["required"]
            }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(failed, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"owner-usb-dev-qemu-proof: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

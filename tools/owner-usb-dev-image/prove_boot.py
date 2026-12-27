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

With ``--framebuffer``, a third, strictly annex layer is captured:
a QMP screendump series (framebuffer_capture.py) anchored to the
graphics-transition serial marker, attached to the receipt as
``framebuffer`` with ``guest_health_inferred`` always False. It is
pixel evidence that a graphical session rendered -- the one thing
serial cannot show -- and it never feeds markers or the verdict.

The proof boots the SAME disposable disk twice by default: the
second boot must reach the same required markers with no fatal
Surface token, or the whole proof fails. One green boot proves the
image starts; the second proves the state the first boot persisted
(a completed first run, a grown filesystem, a written checkout)
still boots -- the sustained-boot criterion of issue #1932.
``--single-boot`` keeps the one-boot behaviour for local diagnosis.

A fatal Surface token additionally triggers a bounded rescue of
guest crash cores from the disposable disk: the dev image's PID 1
points core_pattern at the state partition, and the cores a crashed
process left there are extracted (per-file cap, SHA-256 named in
the failing boot's receipt record) for host-side symbolication.
Like the framebuffer annex, cores never feed markers or the
verdict.

By default each boot must also END cleanly, and that part does
feed the verdict: the harness presses the guest's ACPI power
button over QMP (guest_shutdown.py) instead of terminating QEMU
from the host, and the stopped disk's state partition must judge
ext4-clean (no needs_recovery journal flag, clean superblock,
quiet read-only e2fsck). The required marker
``acpi_shutdown_ext4_clean`` is conjunctive -- an ACPI poweroff
with a dirty filesystem is not a clean shutdown, and a clean
filesystem after a harness terminate is not an ACPI shutdown.
``--no-acpi-shutdown`` keeps the old terminate/kill ending as a
named diagnostic opt-out, with no marker required.

The graphics device QEMU presents is an explicit axis
(``--graphics``, issue #2613): the default ``std`` adds no flag at
all -- the pc machine's built-in VGA every earlier proof ran -- so
the default command stays byte-identical. ``virtio-vga`` and
``virtio-gpu`` present the virtio GPU the historical crash ran
under, the only presentation under which the launcher selects its
virtio WebKit transport; the receipt records the device so a
matrix cell can name the stack it actually exercised.
"""

from __future__ import annotations

import argparse
import hashlib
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

# Guest crash cores (issue #2613): the dev image's PID 1 points the
# kernel core_pattern at /state/ordax/crash/core-%p and raises
# RLIMIT_CORE (bootstrap/dev-base/ordax-dev-init), so a crashed
# Surface process can leave a core on the writable state partition.
# On a fatal-token boot the proof rescues those cores from the
# disposable disk before deleting it, bounded per file, and names
# them in the failure receipt for host-side symbolication. Cores
# are an evidence annex: never marker input, never verdict input.
GUEST_CRASH_DIR = "/state/ordax/crash"
CORE_FILE_RE = re.compile(r"^core-[0-9]{1,10}$")
MAX_CORE_BYTES = 512 * 1024 * 1024
MAX_CRASH_CORES = 8

PROOF_SCHEMA = "prototype-ordax.owner-usb-dev-qemu-boot-proof/3"

GRAPHICS_DEVICES = ("std", "virtio-vga", "virtio-gpu")

# QEMU argv delta per graphics device (issue #2613 matrix). "std"
# adds nothing at all: the pc machine's built-in VGA is what every
# proof before this axis ran, so the default command stays
# byte-identical. The virtio values present the GPU family the
# historical crash ran under -- "-vga virtio" is the same delta
# the Portable runner uses for its graphical proofs, and the
# kernel ships DRM_VIRTIO_GPU=y for exactly this substrate.
GRAPHICS_ARGV = {
    "std": (),
    "virtio-vga": ("-vga", "virtio"),
    "virtio-gpu": ("-device", "virtio-gpu-pci"),
}


def graphics_argv(graphics: str) -> list[str]:
    """QEMU argv delta presenting the named graphics device."""
    try:
        return list(GRAPHICS_ARGV[graphics])
    except KeyError:
        raise ProofError(
            f"unknown QEMU graphics device: {graphics!r}",
            code="invalid-graphics-device") from None
BOOT_TIMING_SCHEMA = "ordax.boot-timing/1"
# Guest stage stamps, in boot order. Writers: bootstrap/initramfs/root/init
# (first seven), bootstrap/dev-base/ordax-dev-init (next seven, up to
# surface_handoff), system/surface/bin/ordax-surface (next three) and
# system/surface/runtime/ordax_browser_host.py (last). Readers
# (this proof, ordax-diagnose) accept only these names.
BOOT_TIMING_STAGES = (
    "initramfs_start", "resume_checked", "usb_discovered", "root_mounted",
    "surface_runtime_verify", "surface_runtime_hash_start",
    "surface_runtime_hash_end", "surface_runtime_ready", "initramfs_handoff",
    "dev_init_start", "rootfs_selected", "swap_provisioned",
    "checkout_verified",
    "network_hardware_init", "optional_hardware_init", "surface_handoff",
    "surface_start", "slot_stage_start", "slot_stage_end", "surface_dispatch",
    "surface_native_ready", "surface_browser_launched",
    "surface_page_load_finished", "desktop_ready",
)
# Token line (not a stage): the Surface runtime verify cache verdict,
# ``surface_runtime_cache<TAB>hit|miss``, recorded between the verify
# and ready stamps so first boot and steady state read differently.
BOOT_TIMING_CACHE_TOKENS = ("hit", "miss")
BOOT_MODES = frozenset({
    "fast-graphical", "pinned-graphical", "recovered-graphical",
    "recovery-no-checkout", "recovery-dirty-checkout",
})
# Fatal Surface failure tokens in the serial log. A boot whose Surface
# dies inside the proof window is a failed boot, never a pass: the
# positive markers alone once let the exact #2613 sequence (WebKit
# segfault after page load) ride on the two PT launcher lines only.
SURFACE_FATAL_TOKENS = (
    "Surface falhou",
    "sessao grafica encerrada",
    "surface-web-process-terminated",
    "surface-boot-probe-unavailable",
    "segfault",
)


def surface_fatal_failure_present(log: str) -> bool:
    return any(token in log for token in SURFACE_FATAL_TOKENS)


# Serial markers of the graphics transition, for the optional QMP
# framebuffer capture (framebuffer_capture.py, issue #1745). Captures
# are anchored to the FIRST of these seen on serial -- never to a
# clock offset from boot, which is what once photographed SeaBIOS
# and called it the Surface.
GRAPHICS_ANCHOR_MARKERS = (
    "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED",
    "iniciando a Surface local",
)


def graphics_anchor_marker(log: str) -> str | None:
    """The graphics-transition serial marker present in log, if any."""
    for marker in GRAPHICS_ANCHOR_MARKERS:
        if marker in log:
            return marker
    return None


MAX_BOOT_TIMING_LINES = 32
MAX_BOOT_UPTIME_SECONDS = 86400
_UPTIME_RE = re.compile(r"^([0-9]{1,6})\.([0-9]{1,3})$")
_TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

WEBKIT_SEGFAULT_RE = re.compile(
    r"WebKitWebProces\[(?P<pid>[1-9][0-9]{0,7})\]: "
    r"segfault at [0-9a-f]{1,16} ip (?P<ip>[0-9a-f]{8,16})(?:\s|$)"
)
WEBKIT_EXEC_MAP_RE = re.compile(
    r"ORDAX_OWNER_WEBKIT_EXEC_MAP=pid:(?P<pid>[1-9][0-9]{0,7});"
    r"range:(?P<start>[0-9a-f]{8,16})-(?P<end>[0-9a-f]{8,16});"
    r"offset:(?P<offset>[0-9a-f]{1,16});"
    r"module:(?P<module>[A-Za-z0-9_.+-]{1,80})"
)


class ProofError(RuntimeError):
    def __init__(self, message: str, markers: dict | None = None,
                 code: str = "proof-failed", boot_timing: dict | None = None,
                 framebuffer: dict | None = None,
                 boots: list | None = None,
                 shutdown: dict | None = None):
        super().__init__(message)
        self.markers = markers
        self.code = code
        self.boot_timing = boot_timing
        self.framebuffer = framebuffer
        self.boots = boots
        self.shutdown = shutdown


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


def webkit_crash_attribution(serial_text: str) -> dict[str, str]:
    """Resolve a kernel WebKit crash against the SAME boot's QEMU-only maps.

    Return bounded redacted evidence only. The result is a module + ELF file
    offset, NOT a function or stack trace. Missing or ambiguous maps fail
    closed as unattributed; never correlate addresses across cold boots (ASLR).
    """
    crashes = list(WEBKIT_SEGFAULT_RE.finditer(serial_text))
    if not crashes:
        return {"status": "not-observed"}
    if len(crashes) != 1:
        return {"status": "unattributed", "reason": "multiple-crashes"}
    pid = crashes[0].group("pid")
    instruction_pointer = int(crashes[0].group("ip"), 16)
    modules: set[tuple[str, int]] = set()
    for line in serial_text.splitlines():
        mapping = WEBKIT_EXEC_MAP_RE.fullmatch(line)
        if mapping is None or mapping.group("pid") != pid:
            continue
        start = int(mapping.group("start"), 16)
        end = int(mapping.group("end"), 16)
        if start <= instruction_pointer < end:
            offset = int(mapping.group("offset"), 16)
            modules.add((mapping.group("module"), offset + instruction_pointer - start))
            if len(modules) > 1:
                return {"status": "unattributed", "reason": "ambiguous-map"}
    if not modules:
        return {"status": "unattributed", "reason": "matching-map-missing"}
    module, offset = next(iter(modules))
    return {"status": "module-attributed", "module": module,
            "elf_file_offset": f"0x{offset:x}", "pid": pid}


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
            and not surface_fatal_failure_present(log)
        ),
        # "Launch started" once passed the proof while the browser host
        # aborted and restarted forever behind the splash. Only the
        # Supervisor's health receipt means the interface is on screen.
        "surface_health_ready": (
            f"ORDAX_SURFACE_HEALTH=READY sha={source_commit}" in log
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
    lines, and a ``complete<TAB>mode<TAB>sha<TAB>epoch`` line appended
    at Surface handoff. The post-handoff Surface stages are appended
    after that ``complete`` line by the Surface processes themselves,
    so ``complete`` closes the dev-init part of the record, not the
    file. One token line is not a stage:
    ``surface_runtime_cache<TAB>hit|miss`` records the verify cache
    verdict and is exposed as ``surface_runtime_cache`` without an ms
    value. A boot that died mid-way leaves no ``complete`` line and
    reports ``incomplete`` with the stages it reached. Repeated stages
    keep the first stamp, except ``surface_handoff``/``complete``
    where the last (recovery retry) wins. Non-monotonic or malformed
    content is ``invalid``.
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
    cache_token = None
    previous_ms = -1
    for line in lines[1:]:
        fields = line.split("\t")
        if fields[0] == "surface_runtime_cache":
            if len(fields) != 2 or fields[1] not in BOOT_TIMING_CACHE_TOKENS:
                return {"state": "invalid", "stages_ms": {}}
            cache_token = fields[1]
            continue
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
    if cache_token is not None:
        result["surface_runtime_cache"] = cache_token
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

    # WebKit crash attribution: advisory only. The crash itself already
    # fails the boot through the required surface checks; this resolver
    # only names the module + ELF file offset from the SAME boot's
    # ORDAX_OWNER_WEBKIT_EXEC_MAP lines (ASLR makes any cross-boot
    # correlation invalid). Missing or ambiguous maps stay unattributed;
    # nothing here can turn a failed boot into a pass.
    attribution = webkit_crash_attribution(log)
    if attribution["status"] == "module-attributed":
        markers["webkit_crash_attribution"] = {
            **_marker("classified", "webkit-crash-module-attributed", False),
            "module": attribution["module"],
            "elf_file_offset": attribution["elf_file_offset"],
            "pid": attribution["pid"],
        }
    elif attribution["status"] == "unattributed":
        markers["webkit_crash_attribution"] = _marker(
            "classified",
            f"webkit-crash-unattributed-{attribution['reason']}", False)
    else:
        markers["webkit_crash_attribution"] = _marker(
            "not_observed", "webkit-crash-not-observed", False)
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


def _sparse_copy_partition(disk: Path, partition: Path,
                           partition_offset: int) -> bool:
    """Sparse-copy the guest ext4 partition out of the disk image.

    Only allocated extents are copied (SEEK_DATA/SEEK_HOLE), so the
    copy costs the guest's real bytes, not the image size. Returns
    False on any problem; callers treat unreadable guest evidence
    as absent, never as pass.
    """
    try:
        size = disk.stat().st_size - partition_offset
        if size <= 0:
            return False
        # Same fixed-name scratch discipline as guest_shutdown's
        # extraction: one work directory serves every boot of the
        # proof, so a previous boot's copy is replaced, not
        # collided with (F3439).
        partition.unlink(missing_ok=True)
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
        return False
    return True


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
    if not _sparse_copy_partition(disk, partition, partition_offset):
        return evidence
    for key, guest_path in GUEST_EVIDENCE_FILES.items():
        evidence[key] = _debugfs_read(partition, guest_path)
    for key, guest_path in GUEST_EVIDENCE_STAT_ONLY.items():
        evidence[key] = _debugfs_exists(partition, guest_path)
    return evidence


def _debugfs_list_cores(partition: Path) -> list[tuple[str, int]]:
    """(name, guest size) for the cores in the guest crash directory.

    Guest-controlled directory entries are untrusted: only the exact
    core-<pid> shape the kernel's core_pattern writes is accepted,
    and the count is bounded like every other evidence channel.
    """
    try:
        result = subprocess.run(
            ["debugfs", "-R", f"ls -p {GUEST_CRASH_DIR}", str(partition)],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    cores: list[tuple[str, int]] = []
    for line in result.stdout.splitlines():
        # debugfs ls -p prints /inode/mode/uid/gid/name/size/ per
        # entry, the size field empty for directories.
        fields = line.strip("/").split("/")
        if len(fields) != 6 or not CORE_FILE_RE.fullmatch(fields[4]):
            continue
        try:
            guest_size = int(fields[5])
        except ValueError:
            continue
        cores.append((fields[4], guest_size))
    cores.sort()
    return cores[:MAX_CRASH_CORES]


def _debugfs_dump_bounded(partition: Path, guest_path: str, dest: Path,
                          cap: int) -> tuple[int, str, bool] | None:
    """Stream one guest file to dest, cutting the stream at cap bytes.

    Returns (bytes written, sha256 hex, truncated), or None when the
    file cannot be read at all. The guest size is untrusted, so the
    stream is cut at the cap instead of being buffered whole: an
    oversized core is extracted truncated and named as such, never
    allowed to fill the host disk.
    """
    try:
        process = subprocess.Popen(
            ["debugfs", "-R", f"cat {guest_path}", str(partition)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return None
    assert process.stdout is not None
    digest = hashlib.sha256()
    written = 0
    truncated = False
    try:
        with dest.open("wb") as handle:
            while True:
                chunk = process.stdout.read(
                    min(1024 * 1024, cap + 1 - written))
                if not chunk:
                    break
                if len(chunk) > cap - written:
                    chunk = chunk[:cap - written]
                    truncated = True
                handle.write(chunk)
                digest.update(chunk)
                written += len(chunk)
                if truncated:
                    break
    except OSError:
        process.kill()
        process.wait()
        dest.unlink(missing_ok=True)
        return None
    if truncated:
        process.kill()
    process.wait()
    if written == 0 and process.returncode != 0:
        dest.unlink(missing_ok=True)
        return None
    return written, digest.hexdigest(), truncated


def extract_guest_crash_cores(disk: Path, work: Path,
                              partition_offset: int,
                              dest_dir: Path) -> dict | None:
    """Rescue guest crash cores from the disposable disk, bounded.

    Called on a fatal-token boot, while the disposable disk still
    exists; the caller deletes it right after. Fail-soft like
    inspect_guest_evidence: any problem yields None, never an
    exception. Returns the receipt block naming each rescued core
    (under dest_dir, by basename), or None when the guest left no
    core behind -- in which case the receipt stays exactly as it
    was before this annex existed.
    """
    if shutil.which("debugfs") is None or partition_offset <= 0:
        return None
    partition = work / "ordax-partition-cores.img"
    if not _sparse_copy_partition(disk, partition, partition_offset):
        return None
    cores = _debugfs_list_cores(partition)
    if not cores:
        return None
    extracted: list[dict] = []
    for name, guest_size in cores:
        dest_dir.mkdir(parents=True, exist_ok=True)
        result = _debugfs_dump_bounded(
            partition, f"{GUEST_CRASH_DIR}/{name}", dest_dir / name,
            MAX_CORE_BYTES)
        if result is None:
            continue
        written, sha256, truncated = result
        extracted.append({
            "file": f"{dest_dir.name}/{name}",
            "guest_path": f"{GUEST_CRASH_DIR}/{name}",
            "guest_size_bytes": guest_size,
            "size_bytes": written,
            "sha256": sha256,
            "truncated": truncated,
        })
    if not extracted:
        return None
    return {"directory": GUEST_CRASH_DIR, "cores": extracted}


def _summary(markers: dict, required: bool) -> dict:
    selected = [m for m in markers.values() if m["required"] is required]
    return {
        status: sum(1 for m in selected if m["status"] == status)
        for status in ("pass", "classified", "not_observed", "fail")
    }


def accel_argv(kvm: Path = Path("/dev/kvm")) -> list[str]:
    """Real CPU when the host offers KVM, emulation otherwise.

    The intermittent WebKit crash of #2613 faults inside JavaScriptCore
    JIT code, and every proof so far ran it on QEMU's software CPU: only a
    hardware-virtualized boot can tell an emulation fault from a real one.
    ``-cpu host`` also exposes the instruction sets a physical PC has.
    """
    if os.access(kvm, os.R_OK | os.W_OK):
        return ["-accel", "kvm", "-cpu", "host"]
    return ["-accel", "tcg,thread=multi"]


def _run_qemu_boot(code: Path, vars_copy: Path, disk: Path,
                   serial_log: Path, stderr_log: Path,
                   source_commit: str, timeout_seconds: int,
                   advisory_seconds: int, fb=None,
                   qmp_socket: Path | None = None,
                   framebuffer_dir: Path | None = None,
                   framebuffer_index_offset: int = 0,
                   graphics: str = "std",
                   acpi_shutdown: bool = True,
                   powerdown_deadline_seconds: float = 60,
                   gs=None) -> dict:
    """Run QEMU once on an existing disposable disk; observe markers.

    The caller owns the disk copy and the OVMF vars copy: this helper
    only launches, polls and stops QEMU, so the SAME disk can be
    booted again afterwards (the second-boot proof). The ending is
    guest_shutdown.finish_boot's ladder: with ``acpi_shutdown`` the
    harness presses the guest's ACPI power button over QMP and the
    guest seals and powers itself off (``acpi-clean``); a guest
    that ignores the button degrades to the harness's bounded
    terminate/wait/kill sequence, recorded honestly as
    ``harness-terminate``/``timeout-kill`` -- never upgraded to an
    ACPI shutdown it was not. The returned ``shutdown_finish`` is
    the raw finish record; prove() combines it with the ext4
    verdict into the boot's shutdown block.

    With ``fb`` (the framebuffer_capture module) the QMP screendump
    series rides along, anchored to the graphics transition on THIS
    boot's serial log, and the returned ``framebuffer`` annex is this
    boot's own. Capture indices continue across boots
    (``framebuffer_index_offset``) so two boots sharing one capture
    directory never overwrite each other's frames.

    ``graphics`` names the display device QEMU presents
    (GRAPHICS_ARGV): the default adds no argv at all; a virtio value
    presents the GPU of the #2613 crash configuration, so the
    launcher's virtio WebKit transport selection is exercised.
    """
    if gs is None:
        gs = load_module(
            "ordax_owner_usb_guest_shutdown",
            Path(__file__).resolve().parent / "guest_shutdown.py")
    command = [
        ARCH["qemuBinary"],
        "-machine", ARCH["qemuMachine"],
        *accel_argv(),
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
    # Graphics device axis (issue #2613): empty for the default, so
    # the historical command is reproduced exactly; a virtio value
    # inserts only its device delta, before any annex channel.
    command += graphics_argv(graphics)
    if fb is not None:
        # QMP control socket for screendump only. This is NOT the
        # HMP text monitor (still "none" above): QMP is the
        # structured JSON channel whose absence of prompt/echo
        # framing removes the #1745 oversized-reply failure mode.
        command += ["-qmp", f"unix:{qmp_socket},server,nowait"]
        # Emulated HDA controller on a silent host backend: a
        # framebuffer proof also gains a real guest /dev/snd
        # playback device, so the splash launcher's one-shot audio
        # gate and the aplay plumbing are exercised end to end.
        # Plumbing proof only: no sound is produced or judged.
        command += [
            "-audiodev", "none,id=ordaxaudio",
            "-device", "intel-hda,id=ordaxhda",
            "-device", "hda-duplex,bus=ordaxhda.0,audiodev=ordaxaudio",
        ]
    if fb is None and acpi_shutdown and qmp_socket is not None:
        # The shutdown proof needs the same QMP channel without
        # the framebuffer flag: system_powerdown is the ACPI
        # power-button press that ends the boot (guest_shutdown).
        # One socket, one connection at a time -- finish_boot
        # connects only after the poll is over.
        command += ["-qmp", f"unix:{qmp_socket},server,nowait"]
    log = ""
    checks: dict = {}
    # Host-measured timing: monotonic offsets from QEMU launch. Polling
    # bounds the resolution; the guest stage stamps are the precise
    # per-stage record once the kernel is up.
    marker_first_seen_s: dict[str, float] = {}
    required_ready_s: float | None = None
    qemu_total_s: float | None = None
    outcome = "timeout"
    # Framebuffer capture series state: anchored to the graphics
    # transition on serial, never to boot time. capture_once
    # never raises, so the annex cannot break the proof loop.
    fb_anchor: str | None = None
    fb_anchor_monotonic: float | None = None
    fb_captures: list = []
    fb_next = 0
    process = None
    shutdown_finish = None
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
            while time.monotonic() < deadline:
                if serial_log.is_file():
                    log = serial_log.read_text(encoding="utf-8", errors="replace")
                checks = required_checks(log, source_commit)
                now = time.monotonic()
                for name, ok in checks.items():
                    if ok and name not in marker_first_seen_s:
                        marker_first_seen_s[name] = round(now - started, 3)
                if fb is not None:
                    if fb_anchor is None:
                        fb_anchor = graphics_anchor_marker(log)
                        if fb_anchor is not None:
                            fb_anchor_monotonic = now
                    if fb_anchor_monotonic is not None:
                        while fb_next < len(fb.CAPTURE_OFFSETS_SECONDS) \
                                and now >= fb_anchor_monotonic \
                                + fb.CAPTURE_OFFSETS_SECONDS[fb_next]:
                            fb_captures.append(fb.capture_once(
                                qmp_socket,
                                framebuffer_dir,
                                framebuffer_index_offset + fb_next,
                                fb.CAPTURE_OFFSETS_SECONDS[fb_next]))
                            fb_next += 1
                if surface_fatal_failure_present(log):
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
        if process is not None:
            # One ending path for every boot, proof on or off:
            # finish_boot without a socket runs the same bounded
            # terminate/kill ladder this finally used to open-code,
            # only now the ending is classified in the receipt. The
            # socket is withheld when acpi_shutdown is off even if
            # the framebuffer channel created it: no powerdown is
            # sent on a diagnostic opt-out.
            shutdown_finish = gs.finish_boot(
                process,
                qmp_socket if acpi_shutdown else None,
                powerdown_deadline_seconds=powerdown_deadline_seconds)
    framebuffer_block = None
    if fb is not None:
        framebuffer_block = fb.summarize(
            fb_anchor,
            round(fb_anchor_monotonic - started, 3)
            if fb_anchor_monotonic is not None else None,
            fb_captures)
    return {
        "log": log,
        "checks": checks,
        "outcome": outcome,
        "marker_first_seen_s": marker_first_seen_s,
        "required_ready_s": required_ready_s,
        "qemu_total_s": qemu_total_s,
        "framebuffer": framebuffer_block,
        "shutdown_finish": shutdown_finish,
    }


def combine_boot_checks(boots: list[dict]) -> dict:
    """AND of the required checks across boots, first-boot order.

    A check is proven only if EVERY boot record reached it; a record
    without the check (or without any checks, e.g. a not-attempted
    record) counts as not reached -- fail-closed.
    """
    names: list[str] = []
    for boot in boots:
        for name in boot.get("checks", {}):
            if name not in names:
                names.append(name)
    return {
        name: all(boot.get("checks", {}).get(name, False)
                  for boot in boots)
        for name in names
    }


def combine_boot_markers(boots: list[dict]) -> dict:
    """Merge per-boot marker dicts without hiding any boot's failure.

    A marker passes only if it passes in every boot that produced
    markers. Otherwise the least-green status wins (fail, then
    classified, then not_observed) with the code of the first boot
    that produced it: one boot's evidence never upgrades another
    boot's failure, and a not-attempted boot (no markers) neither
    upgrades nor downgrades what the attempted boots observed.
    """
    precedence = {"fail": 0, "classified": 1, "not_observed": 2, "pass": 3}
    names: list[str] = []
    for boot in boots:
        for name in boot.get("markers", {}):
            if name not in names:
                names.append(name)
    combined: dict = {}
    for name in names:
        present = [boot["markers"][name] for boot in boots
                   if name in boot.get("markers", {})]
        combined[name] = dict(
            min(present, key=lambda m: precedence[m["status"]]))
    return combined


def _boot_record(index: int, run: dict, markers: dict,
                 boot_timing: dict, serial_log: Path,
                 stderr_log: Path,
                 crash_cores: dict | None = None,
                 shutdown: dict | None = None) -> dict:
    """One boot's section of the receipt: verdict, checks, markers,
    host/guest timing and the log files that prove it. With the
    framebuffer flag on, the boot's own capture annex rides here
    too -- annex only, exactly as at the top level: no marker is
    derived from it and the gate never reads it. Rescued crash
    cores ride the same way: named evidence for host-side
    symbolication, never a verdict input. The shutdown block is
    the opposite kind of passenger: it is the evidence the
    required acpi_shutdown_ext4_clean marker is derived from."""
    record = {
        "boot": index,
        "status": "pass" if all(run["checks"].values()) else "fail",
        "outcome": run["outcome"],
        "checks": run["checks"],
        "markers": markers,
        "required_summary": _summary(markers, True),
        "advisory_summary": _summary(markers, False),
        "boot_timing": boot_timing,
        "serial_log": serial_log.name,
        "stderr_log": stderr_log.name,
    }
    if run.get("framebuffer") is not None:
        record["framebuffer"] = run["framebuffer"]
    if crash_cores is not None:
        record["crash_cores"] = crash_cores
    if shutdown is not None:
        record["shutdown"] = shutdown
    return record


def prove(image: Path, receipt: Path, source_commit: str, output: Path,
          advisory_seconds: int = 45, timeout_seconds: int = 600,
          framebuffer: bool = False, second_boot: bool = True,
          acpi_shutdown: bool = True,
          powerdown_deadline_seconds: int = 60,
          graphics: str = "std") -> dict:
    if len(source_commit) != 40 or any(ch not in "0123456789abcdef" for ch in source_commit):
        raise ProofError("source commit must be lowercase 40-hex",
                         code="invalid-source-commit")
    if graphics not in GRAPHICS_DEVICES:
        raise ProofError(f"unknown QEMU graphics device: {graphics!r}",
                         code="invalid-graphics-device")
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
    # Optional pixel evidence (issue #1745): the QMP/PPM machinery
    # lives in the sibling module so this file's verdict path never
    # depends on it. Loaded only when the flag is on; the module is
    # annex-only and cannot influence markers or the outcome.
    fb = None
    if framebuffer:
        fb = load_module(
            "ordax_owner_usb_framebuffer_capture",
            Path(__file__).resolve().parent / "framebuffer_capture.py")
    # Guest shutdown machinery (ACPI powerdown + ext4 verdict):
    # a stdlib-only sibling, loaded unconditionally -- with the
    # proof off it still ends every boot through finish_boot's
    # classified ladder, so the ending is never unrecorded.
    gs = load_module(
        "ordax_owner_usb_guest_shutdown",
        Path(__file__).resolve().parent / "guest_shutdown.py")
    output.parent.mkdir(parents=True, exist_ok=True)
    serial_log = output.parent / "owner-usb-dev-qemu-serial.log"
    stderr_log = output.parent / "owner-usb-dev-qemu-stderr.log"
    partition_offset = int(getattr(image_module, "ORDAX_START", 0)) * int(
        getattr(image_module, "SECTOR", 512))
    boot_records: list[dict] = []
    with tempfile.TemporaryDirectory(prefix="ordax-owner-usb-qemu-") as temp:
        work = Path(temp)
        disk = work / "disposable-usb.img"
        with disk.open("xb") as handle:
            handle.truncate(image.stat().st_size)
        image_module.copy_sparse(image, disk, 0)
        vars_copy = work / "OVMF_VARS.fd"
        shutil.copyfile(vars_template, vars_copy)
        boot_count = 2 if second_boot else 1
        for index in range(1, boot_count + 1):
            if index == 1:
                boot_serial = serial_log
                boot_stderr = stderr_log
                boot_qmp_socket = work / "ordax-qmp.sock"
            else:
                boot_serial = output.parent / "owner-usb-dev-qemu-serial-boot2.log"
                boot_stderr = output.parent / "owner-usb-dev-qemu-stderr-boot2.log"
                boot_qmp_socket = work / "ordax-qmp-boot2.sock"
            run = _run_qemu_boot(
                code, vars_copy, disk, boot_serial, boot_stderr,
                source_commit, timeout_seconds, advisory_seconds,
                fb=fb,
                qmp_socket=boot_qmp_socket
                if (fb is not None or acpi_shutdown) else None,
                framebuffer_dir=output.parent / "framebuffer",
                framebuffer_index_offset=(
                    (index - 1) * len(fb.CAPTURE_OFFSETS_SECONDS)
                    if fb is not None else 0),
                acpi_shutdown=acpi_shutdown,
                powerdown_deadline_seconds=powerdown_deadline_seconds,
                graphics=graphics,
                gs=gs)
            evidence = inspect_guest_evidence(disk, work, partition_offset)
            crash_cores = None
            if surface_fatal_failure_present(run["log"]):
                # A crashed process may have left a core on the
                # state partition (dev-init's core_pattern). Rescue
                # it now, per boot: the TemporaryDirectory deletes
                # the only copy when the proof ends.
                crash_cores = extract_guest_crash_cores(
                    disk, work, partition_offset,
                    output.parent / (
                        "crash-cores" if index == 1
                        else f"crash-cores-boot{index}"))
            if acpi_shutdown:
                # The disk is stopped and still inside the
                # TemporaryDirectory: judge THIS boot's ending now,
                # per boot, so a later boot's journal replay can
                # never launder an earlier boot's dirty ending.
                ext4_record = gs.inspect_disk_ext4_clean(
                    disk, work, partition_offset)
                boot_shutdown = gs.shutdown_block(
                    run["shutdown_finish"], ext4_record)
            else:
                boot_shutdown = {
                    "attempted": False, **run["shutdown_finish"],
                    "ext4": None, "clean_shutdown_proven": False}
            markers = evaluate_markers(run["log"], source_commit, evidence)
            boot_timing = {
                "host": {
                    "clock": "monotonic-from-qemu-launch",
                    "outcome": run["outcome"],
                    "timeout_seconds": timeout_seconds,
                    "advisory_seconds": advisory_seconds,
                    "required_ready_seconds": run["required_ready_s"],
                    "qemu_observed_seconds": run["qemu_total_s"],
                    "marker_first_seen_seconds": run["marker_first_seen_s"],
                },
                "guest": parse_boot_timing(evidence.get("boot_timing")),
                "guest_boot_last": parse_boot_last(evidence.get("boot_metrics")),
            }
            boot_records.append(_boot_record(
                index, run, markers, boot_timing, boot_serial, boot_stderr,
                crash_cores=crash_cores, shutdown=boot_shutdown))
            if not all(run["checks"].values()):
                # Fail-closed: an unproven boot ends the proof here.
                # A later boot is NOT attempted on a disk whose state
                # is exactly what is under suspicion; the record names
                # the unattempted boot instead of omitting it.
                if index < boot_count:
                    boot_records.append({
                        "boot": index + 1,
                        "status": "not-attempted",
                        "code": "previous-boot-unproven",
                    })
                missing = sorted(
                    name for name, ok in run["checks"].items() if not ok)
                raise ProofError(
                    f"Owner USB Dev UEFI boot {index} did not reach all "
                    "readiness markers "
                    f"(missing: {', '.join(missing)}); tail:\n"
                    + run["log"][-4000:],
                    markers=combine_boot_markers(boot_records),
                    code="required-markers-missing" if index == 1
                    else "second-boot-required-markers-missing",
                    boot_timing=boot_timing,
                    framebuffer=run["framebuffer"], boots=boot_records,
                    shutdown=boot_shutdown if acpi_shutdown else None)

    # Reached only when every attempted boot passed: the loop above
    # raises on the first unproven boot. Top-level checks/markers are
    # the fail-closed combination across boots, so existing readers
    # (the workflow gate above all) keep their exact meaning: a
    # required marker is pass only if it passed in EVERY boot.
    markers = combine_boot_markers(boot_records)
    checks = combine_boot_checks(boot_records)
    if acpi_shutdown:
        # Required, and conjunctive per boot (guest_shutdown's
        # shutdown_block already ANDs the ACPI ending with the
        # ext4 verdict): EVERY attempted boot must have ended
        # cleanly, or the proof fails with the worst boot's reason
        # named -- a dirty first boot is not laundered by a clean
        # second one, nor the reverse.
        shutdown_proven = all(
            boot.get("shutdown", {}).get("clean_shutdown_proven", False)
            for boot in boot_records)
        if shutdown_proven:
            shutdown_code = "acpi-shutdown-ext4-clean"
        else:
            worst_block = next(
                boot["shutdown"] for boot in boot_records
                if not boot.get("shutdown", {}).get(
                    "clean_shutdown_proven", False))
            if worst_block.get("boot_end") != "acpi-clean":
                shutdown_code = f"boot-end-{worst_block.get('boot_end')}"
            else:
                shutdown_code = (
                    f"ext4-{(worst_block.get('ext4') or {}).get('state')}")
        markers["acpi_shutdown_ext4_clean"] = _marker(
            "pass" if shutdown_proven else "fail", shutdown_code, True)
        checks["acpi_shutdown_ext4_clean"] = shutdown_proven
        if not shutdown_proven:
            raise ProofError(
                "Owner USB Dev boot did not end in a proven clean "
                f"ACPI shutdown ({shutdown_code})",
                markers=markers, code="shutdown-not-clean",
                boot_timing=boot_records[-1]["boot_timing"],
                framebuffer=boot_records[-1].get("framebuffer"),
                boots=boot_records,
                shutdown=boot_records[-1]["shutdown"])
    proof = {
        "$schema": PROOF_SCHEMA,
        "status": "pass",
        "source_commit": source_commit,
        "firmware": "ovmf-non-secure-boot-ci-only",
        "graphics": graphics,
        "accelerator": accel_argv()[1].split(",")[0],
        "secure_boot_proven": False,
        "qemu_usb_uefi_boot_proven": True,
        "physical_device_touched": False,
        "physical_write_authorized": False,
        "network": "none-by-design",
        "checks": checks,
        "markers": markers,
        "required_summary": _summary(markers, True),
        "advisory_summary": _summary(markers, False),
        "boot_timing": boot_records[0]["boot_timing"],
        "boots": boot_records,
        "shutdown": boot_records[-1]["shutdown"],
        "second_boot_proven": len(boot_records) > 1
        and boot_records[1]["status"] == "pass",
        "serial_log": serial_log.name,
        "stderr_log": stderr_log.name,
    }
    if boot_records[0].get("framebuffer") is not None:
        # Annex only: gate() never reads this key, and no marker is
        # derived from it. Pixel evidence complements the serial
        # verdict; it cannot create or rescue one. The top-level
        # annex stays the FIRST boot's series (byte-identical to the
        # single-boot receipts of the framebuffer front); every
        # boot's own series lives in its boots[] record.
        proof["framebuffer"] = boot_records[0]["framebuffer"]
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
        shutdown = proof.get("shutdown") or {}
        if shutdown.get("attempted"):
            ext4 = shutdown.get("ext4") or {}
            lines.append(
                f"- Shutdown: {shutdown.get('boot_end', 'unknown')} "
                f"(ext4: {ext4.get('state', 'unknown')})")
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
    parser.add_argument("--timeout-seconds", type=int, default=600,
                        help="bounded wait for required boot markers")
    parser.add_argument("--framebuffer", action="store_true",
                        help="also capture a QMP screendump series "
                             "anchored to the graphics-transition serial "
                             "marker (advisory pixel evidence, issue "
                             "#1745; never part of the verdict)")
    parser.add_argument("--graphics", choices=GRAPHICS_DEVICES,
                        default="std",
                        help="graphics device QEMU presents: std "
                             "(default; no flag, the pc machine's "
                             "built-in VGA) or the virtio GPU of the "
                             "issue #2613 crash configuration "
                             "(virtio-vga / virtio-gpu)")
    parser.add_argument("--single-boot", action="store_true",
                        help="prove only the first boot (quick local "
                             "diagnosis); the gate expects the default "
                             "two-boot proof")
    parser.add_argument("--no-acpi-shutdown", action="store_true",
                        help="diagnosis only: end QEMU by harness "
                             "terminate/kill as before, without the "
                             "ACPI powerdown request or the ext4 "
                             "cleanliness requirement")
    parser.add_argument("--powerdown-deadline-seconds", type=int,
                        default=60,
                        help="bounded wait for the guest to power "
                             "itself off after the ACPI request")
    args = parser.parse_args(argv)
    try:
        result = prove(args.image, args.receipt, args.source_commit, args.out,
                       advisory_seconds=args.advisory_seconds,
                       timeout_seconds=args.timeout_seconds,
                       framebuffer=args.framebuffer,
                       second_boot=not args.single_boot,
                       acpi_shutdown=not args.no_acpi_shutdown,
                       powerdown_deadline_seconds=args.powerdown_deadline_seconds,
                       graphics=args.graphics)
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
            "graphics": args.graphics,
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
            "boots": (exc.boots or []) if isinstance(exc, ProofError) else [],
            "error": str(exc)[-4000:],
        }
        framebuffer_block = exc.framebuffer \
            if isinstance(exc, ProofError) else None
        if framebuffer_block is not None:
            failed["framebuffer"] = framebuffer_block
        shutdown_block = exc.shutdown \
            if isinstance(exc, ProofError) else None
        if shutdown_block is not None:
            failed["shutdown"] = shutdown_block
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(failed, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(f"owner-usb-dev-qemu-proof: ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

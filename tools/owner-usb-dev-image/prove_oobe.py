#!/usr/bin/env python3
"""Disposable OVMF/USB boot proof for the OOBE (first-run) image variant.

The required proof (prove_boot.py) runs against the default Owner Dev
image, which build.py seeds with a *completed* first-run receipt so the
owner stick boots straight to the desktop. Its required markers cannot
distinguish that boot from a guest that actually sat at the Welcome /
OOBE flow: the boot chain (handoff, slot A, checkout, Surface launch)
is identical in both, because first-run state lives in the native
host, not in the boot path. Issue #1932's offline graphical First Run
therefore had no automated proof at all -- the journey was only ever
exercised on the owner's physical notebook.

This proof covers the other variant of the same candidate: an image
assembled with ``build.py build --first-run-seed pending``, which
seeds no first-run receipt. It refuses, by name, any image whose build
receipt does not declare that variant. Its required markers are the
shared boot chain from prove_boot.py (including the F7 fatal-token
predicate) plus the three pieces of evidence only the OOBE state
produces:

* ``first_run_pending_witnessed`` -- the Supervisor's persisted boot
  witness (supervisor-boot-witness.json, read from the disposable
  disk after the boot) held at stage ``first-run-pending``: the
  supervisor's own strict receipt verification failed, it recorded
  the pending stage and held Git discovery, exactly as designed.
* ``first_run_receipt_absent_after_boot`` -- no first-run receipt
  exists on the disposable disk after the boot: the guest did not
  fabricate or auto-complete first run while nobody was watching.
* ``offline_first_run_journey_available`` -- the network broker's
  persisted link-state summary exists with an allowlisted state in a
  guest attached to no network device at all (``-net none``): the
  offline first-run journey was reached with its network machinery
  alive, not stalled waiting for a network that cannot exist here.

Advisory markers reuse prove_boot.evaluate_markers unchanged, so the
subsystem classification (network, clock, git, MCP, WebKit crash
attribution) means the same thing in both receipts; in the OOBE state
the git-remote advisory honestly stays ``not_observed``, because the
Supervisor holds discovery while first run is pending.

With ``--framebuffer``, the QMP screendump annex (framebuffer_
capture.py, issue #1745) is captured exactly as in prove_boot.py:
pixel evidence that the graphical session -- here, the Welcome
screen -- rendered. It is annex only: ``guest_health_inferred``
stays False and it never feeds markers or the verdict.

The receipt is a separate schema and file from the desktop proof,
and gate() here only accepts its own schema + variant: a green OOBE
proof never claims the desktop boot, and vice versa.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
OOBE_SCHEMA = "prototype-ordax.owner-usb-dev-oobe-qemu-proof/1"
OOBE_VARIANT = "first-run-pending"
FIRST_RUN_RECEIPT_GUEST_PATH = "/state/ordax/native-state/first-run.json"
_TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _load_prove_boot():
    spec = importlib.util.spec_from_file_location(
        "ordax_prove_boot", HERE / "prove_boot.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load prove_boot.py beside prove_oobe.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _marker(status: str, code: str, required: bool = True) -> dict:
    return {"status": status, "code": code, "required": required}


def _link_state(prove_boot, evidence: dict) -> str | None:
    return prove_boot._summary_state(
        evidence.get("link_state_summary"),
        "ordax.link-state-summary/1", prove_boot.LINK_STATE_TOKENS)


def oobe_required_checks(prove_boot, log: str, source_commit: str,
                         evidence: dict | None = None,
                         first_run_receipt_present: bool | None = None
                         ) -> dict:
    """Shared boot chain + the OOBE-only required checks.

    ``first_run_receipt_present`` is tri-state: True/False from the
    post-boot disk inspection, None when the inspection itself was
    unavailable -- which fails closed, never passes.
    """
    evidence = evidence or {}
    checks = dict(prove_boot.required_checks(log, source_commit))
    stage = prove_boot._witness_stage(
        evidence.get("supervisor_boot_witness"))
    checks["first_run_pending_witnessed"] = stage == "first-run-pending"
    checks["first_run_receipt_absent_after_boot"] = \
        first_run_receipt_present is False
    checks["offline_first_run_journey_available"] = \
        _link_state(prove_boot, evidence) in prove_boot.LINK_STATE_TOKENS
    return checks


def evaluate_oobe_markers(prove_boot, log: str, source_commit: str,
                          evidence: dict | None = None,
                          first_run_receipt_present: bool | None = None
                          ) -> dict:
    """Structured OOBE marker result from serial log + guest evidence."""
    evidence = evidence or {}
    checks = oobe_required_checks(
        prove_boot, log, source_commit, evidence,
        first_run_receipt_present)
    shared = prove_boot.required_checks(log, source_commit)
    markers = {
        name: _marker("pass" if ok else "fail",
                      "marker-observed" if ok else "marker-missing")
        for name, ok in checks.items() if name in shared
    }
    stage = prove_boot._witness_stage(
        evidence.get("supervisor_boot_witness"))
    if checks["first_run_pending_witnessed"]:
        markers["first_run_pending_witnessed"] = _marker(
            "pass", "supervisor-witness-first-run-pending")
    elif stage is None:
        markers["first_run_pending_witnessed"] = _marker(
            "fail", "supervisor-witness-absent-or-invalid")
    else:
        # Stage comes from prove_boot's allowlist, so it is a safe
        # bounded token to name in the failure code.
        markers["first_run_pending_witnessed"] = _marker(
            "fail", f"supervisor-witness-stage-{stage}")
    if checks["first_run_receipt_absent_after_boot"]:
        markers["first_run_receipt_absent_after_boot"] = _marker(
            "pass", "first-run-receipt-absent")
    elif first_run_receipt_present is None:
        markers["first_run_receipt_absent_after_boot"] = _marker(
            "fail", "first-run-receipt-inspection-unavailable")
    else:
        markers["first_run_receipt_absent_after_boot"] = _marker(
            "fail", "first-run-receipt-present-on-oobe-image")
    link_state = _link_state(prove_boot, evidence)
    if checks["offline_first_run_journey_available"]:
        markers["offline_first_run_journey_available"] = _marker(
            "pass", f"broker-link-state-{link_state}")
    elif link_state == "invalid":
        markers["offline_first_run_journey_available"] = _marker(
            "fail", "broker-link-state-summary-invalid")
    else:
        markers["offline_first_run_journey_available"] = _marker(
            "fail", "broker-evidence-not-persisted")
    # Advisory: the desktop proof's classification, unchanged. Only
    # direct guest evidence can produce a pass there, and nothing in
    # this set can rescue a failed required marker above.
    for name, marker in prove_boot.evaluate_markers(
            log, source_commit, evidence).items():
        if not marker["required"]:
            markers[name] = marker
    return markers


def prove_oobe(image: Path, receipt: Path, source_commit: str,
               output: Path, advisory_seconds: int = 45,
               timeout_seconds: int = 150, framebuffer: bool = False,
               prove_boot=None) -> dict:
    pb = prove_boot if prove_boot is not None else _load_prove_boot()
    if len(source_commit) != 40 or any(
            ch not in "0123456789abcdef" for ch in source_commit):
        raise pb.ProofError("source commit must be lowercase 40-hex",
                            code="invalid-source-commit")
    # Variant pairing first: this proof is only meaningful on an image
    # whose build receipt declares the first-run-pending variant. A
    # seeded (desktop) image -- or a receipt from before the variant
    # existed -- is refused by name instead of producing OOBE evidence
    # it never generated. verify_image below still binds the pair.
    try:
        build_receipt = json.loads(receipt.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise pb.ProofError(f"image receipt unreadable: {exc}",
                            code="image-receipt-unreadable") from exc
    if not isinstance(build_receipt, dict) \
            or build_receipt.get("first_run_seed", "completed") != "pending":
        raise pb.ProofError(
            "image is not the first-run-pending variant "
            "(build it with --first-run-seed pending)",
            code="image-not-oobe-variant")
    image_module = pb.load_module(
        "ordax_owner_usb_image_builder",
        pb.ROOT / "tools/owner-usb-dev-image/build.py")
    try:
        image_module.verify_image(image, receipt, source_commit)
    except Exception as exc:
        raise pb.ProofError(f"image verification failed before QEMU: {exc}",
                            code="image-verification-failed") from exc
    uefi = pb.load_module(
        "ordax_owner_usb_uefi_proof",
        pb.ROOT / "bootstrap/portable-v2/uefi_boot.py")
    try:
        ovmf_code, vars_template = uefi.find_ovmf()
    except Exception as exc:
        raise pb.ProofError(f"OVMF firmware unavailable: {exc}",
                            code="ovmf-unavailable") from exc
    # Optional pixel evidence (issue #1745): same annex machinery as
    # prove_boot.py, loaded only when the flag is on; the annex cannot
    # influence markers or the outcome.
    fb = None
    if framebuffer:
        fb = pb.load_module(
            "ordax_owner_usb_framebuffer_capture",
            HERE / "framebuffer_capture.py")
    output.parent.mkdir(parents=True, exist_ok=True)
    serial_log = output.parent / "owner-usb-dev-qemu-oobe-serial.log"
    stderr_log = output.parent / "owner-usb-dev-qemu-oobe-stderr.log"
    partition_offset = int(getattr(image_module, "ORDAX_START", 0)) * int(
        getattr(image_module, "SECTOR", 512))
    checks: dict = {}
    log = ""
    evidence: dict = {}
    marker_first_seen_s: dict[str, float] = {}
    required_ready_s: float | None = None
    qemu_total_s: float | None = None
    outcome = "not-started"
    with tempfile.TemporaryDirectory(prefix="ordax-owner-usb-oobe-") as temp:
        work = Path(temp)
        disk = work / "disposable-usb.img"
        with disk.open("xb") as handle:
            handle.truncate(image.stat().st_size)
        image_module.copy_sparse(image, disk, 0)
        vars_copy = work / "OVMF_VARS.fd"
        shutil.copyfile(vars_template, vars_copy)
        qmp_socket = work / "ordax-qmp.sock"
        command = [
            pb.ARCH["qemuBinary"],
            "-machine", pb.ARCH["qemuMachine"],
            "-accel", "tcg,thread=multi",
            "-m", "1536",
            "-smp", "2",
            "-drive", f"if=pflash,format=raw,readonly=on,file={ovmf_code}",
            "-drive", f"if=pflash,format=raw,file={vars_copy}",
            "-device", "qemu-xhci,id=xhci",
            "-drive", f"if=none,id=ordaxusb,file={disk},format=raw,cache=none",
            "-device", "usb-storage,drive=ordaxusb,bootindex=1,bus=xhci.0,removable=on",
            "-boot", "order=c,menu=off",
            "-display", "none",
            "-serial", f"file:{serial_log}",
            "-monitor", "none",
            # No real network by design: the offline first-run journey
            # is the claim under proof, so the guest gets no network.
            "-net", "none",
            "-no-reboot",
        ]
        if fb is not None:
            command += ["-qmp", f"unix:{qmp_socket},server,nowait"]
        fb_anchor: str | None = None
        fb_anchor_monotonic: float | None = None
        fb_captures: list = []
        fb_next = 0
        process = None
        started = time.monotonic()
        try:
            with stderr_log.open("wb") as stderr:
                try:
                    process = subprocess.Popen(
                        command, stdout=subprocess.DEVNULL, stderr=stderr)
                except OSError as exc:
                    raise pb.ProofError(f"QEMU launch failed: {exc}",
                                        code="qemu-launch-failed") from exc
                started = time.monotonic()
                deadline = started + max(1, timeout_seconds)
                advisory_deadline = None
                outcome = "timeout"
                while time.monotonic() < deadline:
                    if serial_log.is_file():
                        log = serial_log.read_text(
                            encoding="utf-8", errors="replace")
                    # Live predicate: the shared boot chain. The
                    # OOBE-only checks read persisted evidence, which
                    # only exists once the guest stops (debugfs), so
                    # they are evaluated after the loop -- the advisory
                    # window below is what gives the Supervisor and the
                    # broker time to persist that evidence.
                    checks = pb.required_checks(log, source_commit)
                    now = time.monotonic()
                    for name, ok in checks.items():
                        if ok and name not in marker_first_seen_s:
                            marker_first_seen_s[name] = round(now - started, 3)
                    if fb is not None:
                        if fb_anchor is None:
                            fb_anchor = pb.graphics_anchor_marker(log)
                            if fb_anchor is not None:
                                fb_anchor_monotonic = now
                        if fb_anchor_monotonic is not None:
                            while fb_next < len(fb.CAPTURE_OFFSETS_SECONDS) \
                                    and now >= fb_anchor_monotonic \
                                    + fb.CAPTURE_OFFSETS_SECONDS[fb_next]:
                                fb_captures.append(fb.capture_once(
                                    qmp_socket,
                                    output.parent / "framebuffer",
                                    fb_next,
                                    fb.CAPTURE_OFFSETS_SECONDS[fb_next]))
                                fb_next += 1
                    if pb.surface_fatal_failure_present(log):
                        outcome = "surface-failed-in-window"
                        break
                    if all(checks.values()):
                        if required_ready_s is None:
                            required_ready_s = round(now - started, 3)
                            advisory_deadline = now + max(0, advisory_seconds)
                            deadline = max(deadline, advisory_deadline)
                        if advisory_deadline is not None \
                                and now >= advisory_deadline:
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
                    log = serial_log.read_text(
                        encoding="utf-8", errors="replace")
                checks = pb.required_checks(log, source_commit)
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
        evidence = pb.inspect_guest_evidence(disk, work, partition_offset)
        # The receipt-presence answer is only trustworthy when the
        # evidence inspection actually ran (it keys every evidence
        # file when it completes); otherwise it stays None and the
        # required marker fails closed as inspection-unavailable.
        first_run_receipt_present: bool | None = None
        partition = work / "ordax-partition.img"
        if "supervisor_boot_witness" in evidence and partition.is_file():
            first_run_receipt_present = pb._debugfs_exists(
                partition, FIRST_RUN_RECEIPT_GUEST_PATH)

    framebuffer_block = None
    if fb is not None:
        framebuffer_block = fb.summarize(
            fb_anchor,
            round(fb_anchor_monotonic - started, 3)
            if fb_anchor_monotonic is not None else None,
            fb_captures)
    markers = evaluate_oobe_markers(
        pb, log, source_commit, evidence, first_run_receipt_present)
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
        "guest": pb.parse_boot_timing(evidence.get("boot_timing")),
        "guest_boot_last": pb.parse_boot_last(evidence.get("boot_metrics")),
    }
    checks = {
        name: marker["status"] == "pass"
        for name, marker in markers.items() if marker["required"]
    }
    if not all(checks.values()):
        missing = sorted(name for name, ok in checks.items() if not ok)
        raise pb.ProofError(
            "Owner USB Dev OOBE boot did not prove the first-run "
            f"journey (missing: {', '.join(missing)}); tail:\n"
            + log[-4000:],
            markers=markers, code="oobe-required-markers-missing",
            boot_timing=boot_timing, framebuffer=framebuffer_block)

    proof = {
        "$schema": OOBE_SCHEMA,
        "status": "pass",
        "source_commit": source_commit,
        "variant": OOBE_VARIANT,
        "firmware": "ovmf-non-secure-boot-ci-only",
        "secure_boot_proven": False,
        "qemu_oobe_boot_proven": True,
        "first_run_completed_claimed": False,
        "physical_device_touched": False,
        "physical_write_authorized": False,
        "network": "none-by-design",
        "checks": checks,
        "markers": markers,
        "required_summary": pb._summary(markers, True),
        "advisory_summary": pb._summary(markers, False),
        "boot_timing": boot_timing,
        "serial_log": serial_log.name,
        "stderr_log": stderr_log.name,
    }
    if framebuffer_block is not None:
        # Annex only, as in prove_boot.py: pixel evidence that the
        # Welcome screen rendered; it never feeds the verdict.
        proof["framebuffer"] = framebuffer_block
    output.write_text(
        json.dumps(proof, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    return proof


def _oobe_summary(proof: dict | None, verdict: str, reason: str) -> str:
    """Bounded Markdown for $GITHUB_STEP_SUMMARY; allowlisted fields only."""
    lines = ["## Owner USB Dev QEMU OOBE proof", "",
             f"- Verdict: **{verdict}** ({reason})"]
    if proof:
        lines.append(
            f"- Source commit: `{proof.get('source_commit', 'unknown')}`")
        lines.append(f"- Variant: `{proof.get('variant', 'unknown')}`")
        timing = proof.get("boot_timing") or {}
        host = timing.get("host") or {}
        if isinstance(host.get("required_ready_seconds"), (int, float)):
            lines.append(
                f"- Host time to required markers: "
                f"{host['required_ready_seconds']}s "
                f"(outcome: {host.get('outcome', 'unknown')})")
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
            rows.append(
                f"| {name} | {'required' if marker.get('required') else 'advisory'} "
                f"| {status} | {code} |")
        if rows:
            lines += ["", "| Marker | Class | Status | Code |",
                      "| --- | --- | --- | --- |", *rows]
    return "\n".join(lines) + "\n"


def gate(image: Path, proof_path: Path,
         summary_out: Path | None = None) -> int:
    """Workflow gate for the OOBE proof: named skip, fail iff unproven.

    Mirrors prove_boot.gate: no OOBE image (a dispatch that never
    opted in or never assembled one) is a named skip, never a new
    failure. An assembled variant image with a missing/invalid/
    non-pass proof fails here, after the evidence upload. Only this
    module's own schema + variant can pass: the desktop proof receipt
    is a different claim and is refused.
    """
    def publish(proof: dict | None, verdict: str, reason: str) -> None:
        text = _oobe_summary(proof, verdict, reason)
        print(text)
        if summary_out is not None:
            with summary_out.open("a", encoding="utf-8") as handle:
                handle.write(text)

    if not image.is_file() or image.stat().st_size == 0:
        print("QEMU_OOBE_GATE=SKIPPED_NO_IMAGE")
        publish(None, "skipped", "no assembled OOBE image in this run")
        return 0
    proof = None
    try:
        proof = json.loads(proof_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        publish(None, "fail", "OOBE proof file missing or invalid JSON")
        print("QEMU_OOBE_GATE=FAIL proof-missing-or-invalid")
        return 1
    markers = proof.get("markers") if isinstance(proof, dict) else None
    required = [m for m in markers.values()
                if isinstance(m, dict) and m.get("required")] \
        if isinstance(markers, dict) else []
    required_ok = bool(required) and all(
        m.get("status") == "pass" for m in required)
    if isinstance(proof, dict) and proof.get("status") == "pass" \
            and proof.get("$schema") == OOBE_SCHEMA \
            and proof.get("variant") == OOBE_VARIANT \
            and proof.get("qemu_oobe_boot_proven") is True and required_ok:
        publish(proof, "pass", "OOBE required markers observed in QEMU")
        print("QEMU_OOBE_GATE=PASS")
        return 0
    publish(proof if isinstance(proof, dict) else None, "fail",
            "OOBE boot not proven for the assembled variant image")
    print("QEMU_OOBE_GATE=FAIL oobe-boot-not-proven")
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["gate"]:
        parser = argparse.ArgumentParser(prog="prove_oobe.py gate")
        parser.add_argument("--image", type=Path, required=True)
        parser.add_argument("--proof", type=Path, required=True)
        parser.add_argument("--summary-out", type=Path, default=None,
                            help="append Markdown verdict "
                                 "(e.g. $GITHUB_STEP_SUMMARY)")
        args = parser.parse_args(argv[1:])
        return gate(args.image, args.proof, args.summary_out)
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--advisory-seconds", type=int, default=45,
                        help="bounded window after the shared boot "
                             "markers for the Supervisor/broker to "
                             "persist OOBE evidence")
    parser.add_argument("--timeout-seconds", type=int, default=150,
                        help="bounded wait for the shared boot markers")
    parser.add_argument("--framebuffer", action="store_true",
                        help="also capture a QMP screendump series "
                             "anchored to the graphics-transition "
                             "serial marker (advisory pixel evidence "
                             "of the Welcome screen, issue #1745; "
                             "never part of the verdict)")
    args = parser.parse_args(argv)
    pb = _load_prove_boot()
    try:
        result = prove_oobe(
            args.image, args.receipt, args.source_commit, args.out,
            advisory_seconds=args.advisory_seconds,
            timeout_seconds=args.timeout_seconds,
            framebuffer=args.framebuffer, prove_boot=pb)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except (pb.ProofError, OSError, subprocess.SubprocessError,
            ValueError, KeyError) as exc:
        # A failure receipt is always structured, in the OOBE schema,
        # even when QEMU never started (same rule as prove_boot.main).
        code = exc.code if isinstance(exc, pb.ProofError) \
            else "proof-error"
        markers = exc.markers if isinstance(exc, pb.ProofError) else None
        if markers is None:
            markers = evaluate_oobe_markers(pb, "", args.source_commit,
                                            {}, None)
            for marker in markers.values():
                if marker["required"]:
                    marker["code"] = code
        boot_timing = exc.boot_timing \
            if isinstance(exc, pb.ProofError) else None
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
            "$schema": OOBE_SCHEMA,
            "status": "fail",
            "code": code,
            "source_commit": args.source_commit,
            "variant": OOBE_VARIANT,
            "secure_boot_proven": False,
            "qemu_oobe_boot_proven": False,
            "first_run_completed_claimed": False,
            "physical_device_touched": False,
            "physical_write_authorized": False,
            "network": "none-by-design",
            "checks": {
                name: marker["status"] == "pass"
                for name, marker in markers.items() if marker["required"]
            },
            "markers": markers,
            "required_summary": pb._summary(markers, True),
            "advisory_summary": pb._summary(markers, False),
            "boot_timing": boot_timing,
            "error": str(exc)[-4000:],
        }
        framebuffer_block = exc.framebuffer \
            if isinstance(exc, pb.ProofError) else None
        if framebuffer_block is not None:
            failed["framebuffer"] = framebuffer_block
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(failed, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        print(f"owner-usb-dev-qemu-oobe-proof: ERROR: {exc}",
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

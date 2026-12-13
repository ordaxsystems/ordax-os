#!/usr/bin/env python3
"""Repeated cold-boot loop over the Owner USB Dev QEMU boot proof.

The single-boot proof (prove_boot.py) can only say that one boot of one
image reached its markers. Issue #2613 is an intermittent WebKit crash:
one green boot proves nothing about the next one. This runner repeats
the exact same proof, unchanged, N times against the same image and
the same source commit, and aggregates one loop receipt:

- every boot runs in its own directory, so its serial/stderr logs and
  its pass/fail proof survive beside the loop receipt (the single-boot
  proof writes fixed log names beside its --out; one shared directory
  would overwrite the failing boot's evidence with the next boot's);
- a boot fails the loop when prove() rejects it OR when its serial
  contains a fatal Surface token (the F7 predicate from prove_boot.py,
  re-checked here over the whole serial, so a crash printed after the
  readiness markers cannot ride a green proof);
- the loop never stops at the first failure: the point is the failure
  rate and the first failing boot, so all N boots always run;
- the loop receipt is always written, pass or fail, and claims nothing
  the single-boot proof does not claim (no Welcome, no heartbeat, no
  ACPI/ext4-clean, no physical device).
- every iteration explicitly requests ONE cold boot
  (``second_boot=False``): prove() defaults to the two-boot
  sustained-boot proof, but the loop's unit of evidence is a single
  cold boot -- N iterations must mean N QEMU boots, never 2N, or
  the intermittency rate this runner measures changes meaning.
- the loop runs ONE matrix cell (issue #2613): ``graphics`` names
  the display device QEMU presents and ``framebuffer`` the QMP
  screendump annex; both are threaded unchanged into every prove()
  call and recorded at the top of the loop receipt, so the
  artifact names the stack its boots actually exercised. The
  defaults are the historical cell: std VGA, no annex.

Boots are sequential on purpose: same image, same runner, one QEMU at
a time. Parallel boots on a shared CI runner would contend for CPU and
change the timing this hunt is trying to measure.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys


HERE = Path(__file__).resolve().parent
LOOP_SCHEMA = "prototype-ordax.owner-usb-dev-qemu-boot-loop/1"
MIN_BOOTS = 1
MAX_BOOTS = 20
DEFAULT_BOOTS = 10
PROOF_NAME = "owner-usb-dev-qemu-boot-proof.json"
SERIAL_NAME = "owner-usb-dev-qemu-serial.log"
STDERR_NAME = "owner-usb-dev-qemu-stderr.log"
_TOKEN_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

# Identical to prove_boot.SURFACE_FATAL_TOKENS (F7). Only used when the
# loaded prove_boot predates that predicate; when the predicate exists,
# its token list wins, so this fallback can never silently weaken the
# loop below the single-boot proof on a current tree.
FALLBACK_FATAL_TOKENS = (
    "Surface falhou",
    "sessao grafica encerrada",
    "surface-web-process-terminated",
    "surface-boot-probe-unavailable",
    "segfault",
)

# Identical to prove_boot.GRAPHICS_DEVICES: the display-device axis
# of the #2613 matrix. Validated here so a misspelled cell fails
# before the first boot instead of inside prove().
GRAPHICS_DEVICES = ("std", "virtio-vga", "virtio-gpu")


def _load_prove_boot():
    spec = importlib.util.spec_from_file_location(
        "ordax_prove_boot", HERE / "prove_boot.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(
            "cannot load prove_boot.py beside prove_boot_loop.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def fatal_tokens_in_serial(prove_boot, log: str) -> tuple[str, ...]:
    tokens = getattr(prove_boot, "SURFACE_FATAL_TOKENS",
                     FALLBACK_FATAL_TOKENS)
    return tuple(token for token in tokens if token in log)


def _summary(markers: dict, required: bool) -> dict:
    selected = [m for m in markers.values() if m.get("required") is required]
    return {
        status: sum(1 for m in selected if m.get("status") == status)
        for status in ("pass", "classified", "not_observed", "fail")
    }


def _failure_receipt(prove_boot, exc: BaseException,
                     source_commit: str) -> dict:
    """Per-boot failure receipt, same shape prove_boot.main writes.

    The boot records (boots) and the framebuffer annex ride along
    when the error carries them, exactly as in prove_boot.main's
    receipt; when it does not, no key is invented for them.
    """
    code = getattr(exc, "code", "proof-error")
    markers = getattr(exc, "markers", None)
    if markers is None:
        markers = prove_boot.evaluate_markers("", source_commit, {})
        for marker in markers.values():
            if marker["required"]:
                marker["code"] = code
    boot_timing = getattr(exc, "boot_timing", None)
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
    receipt = {
        "$schema": prove_boot.PROOF_SCHEMA,
        "status": "fail",
        "code": code,
        "source_commit": source_commit,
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
    # Carry the failing boot's own evidence when the error has it:
    # prove() attaches the per-boot records (boots) and, with the
    # framebuffer flag on, the failing boot's capture annex
    # (framebuffer) to ProofError, and prove_boot.main writes both
    # into its failure receipt. Dropping them here would lose the
    # annex of exactly the boot that failed, in silence. Absent --
    # an early failure before any boot ran, the annex flag off, or
    # a non-ProofError error -- the receipt keeps its exact previous
    # shape; no empty key stands in for evidence never produced.
    boots = getattr(exc, "boots", None)
    if boots is not None:
        receipt["boots"] = boots
    framebuffer = getattr(exc, "framebuffer", None)
    if framebuffer is not None:
        receipt["framebuffer"] = framebuffer
    return receipt


def run_loop(image: Path, receipt: Path, source_commit: str, out: Path,
             boots: int, advisory_seconds: int = 45,
             timeout_seconds: int = 150, prove_boot=None,
             graphics: str = "std", framebuffer: bool = False) -> dict:
    if not MIN_BOOTS <= boots <= MAX_BOOTS:
        raise ValueError(
            f"boots must be between {MIN_BOOTS} and {MAX_BOOTS}, "
            f"got {boots}")
    if graphics not in GRAPHICS_DEVICES:
        raise ValueError(
            f"graphics must be one of {GRAPHICS_DEVICES}, "
            f"got {graphics!r}")
    if prove_boot is None:
        prove_boot = _load_prove_boot()
    loop_dir = out.parent
    loop_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    for index in range(1, boots + 1):
        boot_dir = loop_dir / f"boot-{index:02d}"
        boot_out = boot_dir / PROOF_NAME
        status = "pass"
        code = None
        record = None
        try:
            record = prove_boot.prove(
                image, receipt, source_commit, boot_out,
                advisory_seconds=advisory_seconds,
                timeout_seconds=timeout_seconds,
                framebuffer=framebuffer,
                graphics=graphics,
                second_boot=False)
        except prove_boot.ProofError as exc:
            record = _failure_receipt(prove_boot, exc, source_commit)
            status = "fail"
            code = record["code"]
        except (OSError, subprocess.SubprocessError, ValueError,
                KeyError) as exc:
            record = _failure_receipt(prove_boot, exc, source_commit)
            status = "fail"
            code = record["code"]
        if status == "fail":
            # prove() raises before writing its --out; the loop writes
            # the same structured failure receipt main() would write,
            # so a failing boot is never an absent file.
            boot_dir.mkdir(parents=True, exist_ok=True)
            boot_out.write_text(
                json.dumps(record, indent=2, sort_keys=True) + "\n",
                encoding="utf-8")
        serial_path = boot_dir / SERIAL_NAME
        log = serial_path.read_text(encoding="utf-8", errors="replace") \
            if serial_path.is_file() else ""
        fatal = fatal_tokens_in_serial(prove_boot, log)
        if fatal and status == "pass":
            # Fail-closed override: prove() accepted the boot, but its
            # serial carries a fatal Surface token (e.g. a WebKit
            # segfault printed inside the advisory window).
            status = "fail"
            code = "fatal-surface-token-in-serial"
        host = (record.get("boot_timing") or {}).get("host") or {}
        entries.append({
            "index": index,
            "status": status,
            "code": code,
            "outcome": host.get("outcome"),
            "required_ready_seconds": host.get("required_ready_seconds"),
            "fatal_tokens": list(fatal),
            "proof": f"boot-{index:02d}/{PROOF_NAME}",
            "serial_log": f"boot-{index:02d}/{SERIAL_NAME}",
            "stderr_log": f"boot-{index:02d}/{STDERR_NAME}",
        })
    passed = sum(1 for entry in entries if entry["status"] == "pass")
    first_failure = next(
        (entry["index"] for entry in entries if entry["status"] != "pass"),
        None)
    loop = {
        "$schema": LOOP_SCHEMA,
        "status": "pass" if passed == boots else "fail",
        "source_commit": source_commit,
        "graphics": graphics,
        "framebuffer": framebuffer,
        "boots_requested": boots,
        "boots_completed": len(entries),
        "boots_passed": passed,
        "boots_failed": len(entries) - passed,
        "first_failure_boot": first_failure,
        "fatal_token_boots": [entry["index"] for entry in entries
                              if entry["fatal_tokens"]],
        "boots": entries,
        "secure_boot_proven": False,
        "qemu_usb_uefi_boot_loop_proven": passed == boots,
        "physical_device_touched": False,
        "physical_write_authorized": False,
        "network": "none-by-design",
    }
    out.write_text(json.dumps(loop, indent=2, sort_keys=True) + "\n",
                   encoding="utf-8")
    return loop


def _loop_summary(loop: dict | None, verdict: str, reason: str) -> str:
    """Bounded Markdown for $GITHUB_STEP_SUMMARY; own fields only."""
    lines = ["## Owner USB Dev QEMU boot loop", "",
             f"- Verdict: **{verdict}** ({reason})"]
    if loop:
        lines.append(
            f"- Source commit: `{loop.get('source_commit', 'unknown')}`")
        if "graphics" in loop:
            lines.append(
                f"- Graphics cell: {loop.get('graphics')}"
                f" (framebuffer annex:"
                f" {'on' if loop.get('framebuffer') else 'off'})")
        lines.append(
            f"- Boots passed: {loop.get('boots_passed', 0)}/"
            f"{loop.get('boots_requested', 0)}"
            f" (first failure: {loop.get('first_failure_boot')})")
        for entry in loop.get("boots") or []:
            if not isinstance(entry, dict):
                continue
            code = entry.get("code")
            if code is not None and not (
                    isinstance(code, str) and _TOKEN_RE.match(code)):
                code = "unclassified"
            line = f"- boot-{entry.get('index')}: {entry.get('status')}"
            if code:
                line += f" ({code})"
            lines.append(line)
    return "\n".join(lines) + "\n"


def gate(image: Path, loop_path: Path,
         summary_out: Path | None = None) -> int:
    """Loop gate: named skip without an image, fail iff the loop failed.

    Mirrors prove_boot.gate: no image (a dispatch that never assembled
    one) is a named skip, never a new failure; an assembled image with
    a missing/invalid/not-fully-green loop receipt fails here, after
    the evidence upload, so diagnosis keeps the serials but the run
    is red.
    """
    def publish(loop: dict | None, verdict: str, reason: str) -> None:
        text = _loop_summary(loop, verdict, reason)
        print(text)
        if summary_out is not None:
            with summary_out.open("a", encoding="utf-8") as handle:
                handle.write(text)

    if not image.is_file() or image.stat().st_size == 0:
        print("QEMU_BOOT_LOOP_GATE=SKIPPED_NO_IMAGE")
        publish(None, "skipped", "no assembled image in this run")
        return 0
    loop = None
    try:
        loop = json.loads(loop_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        publish(None, "fail", "loop receipt missing or invalid JSON")
        print("QEMU_BOOT_LOOP_GATE=FAIL loop-receipt-missing-or-invalid")
        return 1
    if isinstance(loop, dict) and loop.get("status") == "pass" \
            and loop.get("qemu_usb_uefi_boot_loop_proven") is True \
            and isinstance(loop.get("boots_requested"), int) \
            and loop["boots_requested"] >= 1 \
            and loop.get("boots_passed") == loop["boots_requested"]:
        publish(loop, "pass", "every loop boot reached the required "
                              "markers with no fatal Surface token")
        print("QEMU_BOOT_LOOP_GATE=PASS")
        return 0
    publish(loop if isinstance(loop, dict) else None, "fail",
            "at least one loop boot failed; the first failing boot's "
            "serial is preserved in the loop artifact")
    print("QEMU_BOOT_LOOP_GATE=FAIL loop-not-fully-green")
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["gate"]:
        parser = argparse.ArgumentParser(prog="prove_boot_loop.py gate")
        parser.add_argument("--image", type=Path, required=True)
        parser.add_argument("--loop", type=Path, required=True)
        parser.add_argument("--summary-out", type=Path, default=None,
                            help="append Markdown verdict "
                                 "(e.g. $GITHUB_STEP_SUMMARY)")
        args = parser.parse_args(argv[1:])
        return gate(args.image, args.loop, args.summary_out)
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--boots", type=int, default=DEFAULT_BOOTS,
        help=f"cold boots of the same image, {MIN_BOOTS}..{MAX_BOOTS} "
             "(intermittency hunt; dispatch-only in CI)")
    parser.add_argument("--advisory-seconds", type=int, default=45,
                        help="bounded window after required boot markers "
                             "for advisory subsystem evidence")
    parser.add_argument("--timeout-seconds", type=int, default=150,
                        help="bounded wait for required boot markers")
    parser.add_argument("--graphics", choices=GRAPHICS_DEVICES,
                        default="std",
                        help="graphics device QEMU presents in every "
                             "boot of the loop (issue #2613 matrix "
                             "cell); std = the historical default")
    parser.add_argument("--framebuffer", action="store_true",
                        help="also capture the QMP screendump annex "
                             "in every boot (advisory pixel evidence; "
                             "never part of the verdict)")
    args = parser.parse_args(argv)
    if not MIN_BOOTS <= args.boots <= MAX_BOOTS:
        parser.error(
            f"--boots must be between {MIN_BOOTS} and {MAX_BOOTS}")
    loop = run_loop(args.image, args.receipt, args.source_commit, args.out,
                    boots=args.boots,
                    advisory_seconds=args.advisory_seconds,
                    timeout_seconds=args.timeout_seconds,
                    graphics=args.graphics,
                    framebuffer=args.framebuffer)
    print(json.dumps(loop, indent=2, sort_keys=True))
    print(f"QEMU_BOOT_LOOP={'PASS' if loop['status'] == 'pass' else 'FAIL'} "
          f"passed={loop['boots_passed']}/{loop['boots_requested']} "
          f"first_failure_boot={loop['first_failure_boot']}")
    return 0 if loop["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

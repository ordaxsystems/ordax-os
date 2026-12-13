#!/usr/bin/env python3
"""Boot-loop aggregation: every boot counts, fatal tokens fail the
loop, and a failing boot's serial/proof survive beside the receipt.

The prove_boot dependency is stubbed: these tests exercise the loop's
own aggregation, bounds and fail-closed serial scan without QEMU.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import types
import unittest


ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def _load():
    spec = importlib.util.spec_from_file_location(
        "ordax_prove_boot_loop",
        ROOT / "tools/owner-usb-dev-image/prove_boot_loop.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


loop_mod = _load()


class _ProofError(RuntimeError):
    # Mirrors prove_boot.ProofError: boots/framebuffer attributes
    # always exist and are None unless prove() attached evidence.
    def __init__(self, message, code="required-markers-missing",
                 boots=None, framebuffer=None):
        super().__init__(message)
        self.markers = None
        self.code = code
        self.boot_timing = None
        self.boots = boots
        self.framebuffer = framebuffer


def _stub(serial_by_index, fail_indices=(), error_attrs=None):
    def prove(image, receipt, source_commit, output,
              advisory_seconds=45, timeout_seconds=150,
              second_boot=True, framebuffer=False, graphics="std"):
        output.parent.mkdir(parents=True, exist_ok=True)
        index = int(output.parent.name.split("-")[1])
        (output.parent / loop_mod.SERIAL_NAME).write_text(
            serial_by_index.get(index, ""), encoding="utf-8")
        (output.parent / loop_mod.STDERR_NAME).write_text(
            "", encoding="utf-8")
        if index in fail_indices:
            raise _ProofError(f"boot {index} rejected by prove()",
                              **(error_attrs or {}))
        proof = {
            "status": "pass",
            "boot_timing": {"host": {"outcome": "required-ready",
                                     "required_ready_seconds": 42.0}},
        }
        output.write_text(json.dumps(proof), encoding="utf-8")
        return proof

    return types.SimpleNamespace(
        prove=prove,
        ProofError=_ProofError,
        PROOF_SCHEMA="prototype-ordax.owner-usb-dev-qemu-boot-proof/3",
        evaluate_markers=lambda log, sha, evidence: {
            "stub_required": {"status": "fail", "code": "stub",
                              "required": True}},
    )


class ProveBootLoopTests(unittest.TestCase):
    def test_all_green_boots_pass_and_are_counted(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop = loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=3, prove_boot=_stub({}))
            self.assertEqual(loop["status"], "pass")
            self.assertEqual(loop["boots_passed"], 3)
            self.assertEqual(loop["boots_failed"], 0)
            self.assertIsNone(loop["first_failure_boot"])
            self.assertTrue(loop["qemu_usb_uefi_boot_loop_proven"])
            self.assertTrue(out.is_file())

    def test_prove_failure_is_aggregated_and_evidence_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop = loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=3, prove_boot=_stub({}, fail_indices={2}))
            self.assertEqual(loop["status"], "fail")
            self.assertEqual(loop["boots_passed"], 2)
            self.assertEqual(loop["first_failure_boot"], 2)
            boot2 = Path(temp) / "loop" / "boot-02"
            failed = json.loads((boot2 / loop_mod.PROOF_NAME).read_text(
                encoding="utf-8"))
            self.assertEqual(failed["status"], "fail")
            self.assertEqual(failed["code"], "required-markers-missing")
            self.assertTrue((boot2 / loop_mod.SERIAL_NAME).is_file())

    def test_failure_receipt_carries_boots_and_framebuffer(self):
        # prove() attaches the failing boot's records (boots) and,
        # with the framebuffer flag on, its capture annex to
        # ProofError; prove_boot.main writes both into its failure
        # receipt. The loop's per-boot failure receipt must carry
        # them too -- otherwise the annex of exactly the boot that
        # failed is silently lost.
        boots = [{"boot": 1, "status": "fail",
                  "code": "required-markers-missing"}]
        framebuffer = {"guest_health_inferred": False,
                       "anchor_marker": "stub-anchor",
                       "captures": []}
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop = loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=2, prove_boot=_stub(
                    {}, fail_indices={1},
                    error_attrs={"boots": boots,
                                 "framebuffer": framebuffer}))
            self.assertEqual(loop["status"], "fail")
            self.assertEqual(loop["first_failure_boot"], 1)
            failed = json.loads(
                (Path(temp) / "loop" / "boot-01" / loop_mod.PROOF_NAME)
                .read_text(encoding="utf-8"))
            self.assertEqual(failed["boots"], boots)
            self.assertEqual(failed["framebuffer"], framebuffer)

    def test_failure_receipt_without_extras_keeps_its_shape(self):
        # No boots/framebuffer on the error (early failure, or the
        # annex flag off): the loop's failure receipt must keep
        # exactly the shape it has always had -- no empty key is
        # invented for evidence the error never carried.
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=2, prove_boot=_stub({}, fail_indices={1}))
            failed = json.loads(
                (Path(temp) / "loop" / "boot-01" / loop_mod.PROOF_NAME)
                .read_text(encoding="utf-8"))
            self.assertNotIn("boots", failed)
            self.assertNotIn("framebuffer", failed)
            self.assertEqual(set(failed), {
                "$schema", "status", "code", "source_commit",
                "secure_boot_proven", "qemu_usb_uefi_boot_proven",
                "physical_device_touched", "physical_write_authorized",
                "network", "checks", "markers", "required_summary",
                "advisory_summary", "boot_timing", "error"})

    def test_fatal_token_overrides_a_green_proof(self):
        serials = {3: "surface-page-load-finished\n"
                      "surface-web-process-terminated\n"}
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop = loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=3, prove_boot=_stub(serials))
            self.assertEqual(loop["status"], "fail")
            self.assertEqual(loop["boots_passed"], 2)
            self.assertEqual(loop["first_failure_boot"], 3)
            self.assertEqual(loop["fatal_token_boots"], [3])
            entry = loop["boots"][2]
            self.assertEqual(entry["code"],
                             "fatal-surface-token-in-serial")
            self.assertIn("surface-web-process-terminated",
                          entry["fatal_tokens"])

    def test_loop_requests_one_cold_boot_per_iteration(self):
        # prove() defaults to the two-boot sustained proof; the
        # loop's unit of evidence is ONE cold boot per iteration, so
        # run_loop must pin second_boot=False explicitly -- N
        # iterations means N QEMU boots, never 2N, or the #2613
        # intermittency rate changes meaning (and doubles in cost).
        calls = []
        base = _stub({})

        def recording_prove(image, receipt, source_commit, output,
                            advisory_seconds=45, timeout_seconds=150,
                            **kwargs):
            calls.append(kwargs)
            return base.prove(
                image, receipt, source_commit, output,
                advisory_seconds=advisory_seconds,
                timeout_seconds=timeout_seconds)

        stub = types.SimpleNamespace(
            prove=recording_prove,
            ProofError=base.ProofError,
            PROOF_SCHEMA=base.PROOF_SCHEMA,
            evaluate_markers=base.evaluate_markers)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop = loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=3, prove_boot=stub)
            self.assertEqual(loop["status"], "pass")
        self.assertEqual(len(calls), 3)
        for kwargs in calls:
            self.assertIs(kwargs.get("second_boot"), False)

    def _recording_stub(self, calls):
        base = _stub({})

        def recording_prove(image, receipt, source_commit, output,
                            advisory_seconds=45, timeout_seconds=150,
                            **kwargs):
            calls.append(kwargs)
            return base.prove(
                image, receipt, source_commit, output,
                advisory_seconds=advisory_seconds,
                timeout_seconds=timeout_seconds)

        return types.SimpleNamespace(
            prove=recording_prove,
            ProofError=base.ProofError,
            PROOF_SCHEMA=base.PROOF_SCHEMA,
            evaluate_markers=base.evaluate_markers)

    def test_loop_threads_the_graphics_cell_to_every_boot(self):
        # One loop = one #2613 matrix cell: run_loop must thread
        # graphics/framebuffer unchanged into every prove() call --
        # a boot under a different device is a different cell and
        # would poison the measured rate -- and record the cell at
        # the top of the loop receipt.
        calls = []
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop = loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=2, prove_boot=self._recording_stub(calls),
                graphics="virtio-gpu", framebuffer=True)
            self.assertEqual(loop["status"], "pass")
            self.assertEqual(loop["graphics"], "virtio-gpu")
            self.assertIs(loop["framebuffer"], True)
        self.assertEqual(len(calls), 2)
        for kwargs in calls:
            self.assertEqual(kwargs.get("graphics"), "virtio-gpu")
            self.assertIs(kwargs.get("framebuffer"), True)
            self.assertIs(kwargs.get("second_boot"), False)

    def test_loop_default_cell_is_std_without_framebuffer(self):
        # The defaults reproduce the historical loop exactly: std
        # VGA, no annex -- and the receipt says so, so an old-shape
        # dispatch is distinguishable from a matrix cell.
        calls = []
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            loop = loop_mod.run_loop(
                Path("image.img"), Path("receipt.json"), SHA, out,
                boots=1, prove_boot=self._recording_stub(calls))
            self.assertEqual(loop["status"], "pass")
            self.assertEqual(loop["graphics"], "std")
            self.assertIs(loop["framebuffer"], False)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].get("graphics"), "std")
        self.assertIs(calls[0].get("framebuffer"), False)

    def test_loop_rejects_unknown_graphics(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            with self.assertRaises(ValueError):
                loop_mod.run_loop(
                    Path("image.img"), Path("receipt.json"), SHA, out,
                    boots=1, prove_boot=_stub({}), graphics="qxl")

    def test_boots_bounds_are_enforced(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "loop" / "owner-usb-dev-qemu-boot-loop.json"
            for boots in (0, loop_mod.MAX_BOOTS + 1):
                with self.assertRaises(ValueError):
                    loop_mod.run_loop(
                        Path("image.img"), Path("receipt.json"), SHA, out,
                        boots=boots, prove_boot=_stub({}))

    def test_fatal_scan_falls_back_to_the_f7_token_list(self):
        bare = types.SimpleNamespace()
        self.assertEqual(
            loop_mod.fatal_tokens_in_serial(
                bare, "WebKitWebProces[1]: segfault at 80"),
            ("segfault",))
        self.assertEqual(
            loop_mod.fatal_tokens_in_serial(bare, "a clean boot"), ())


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Boot timing stage contract: emitters and readers must agree.

Regression: ordax-dev-init emitted ``swap_provisioned`` but neither
reader allowlisted it (prove_boot BOOT_TIMING_STAGES, ordax-diagnose
awk order), so every boot that provisioned swap reported its whole
boot-timing record as invalid -- exactly the boots worth measuring.
Derive the emitted set from the sources so a new stage cannot drift
from the readers again.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/initramfs/root/init").read_text(encoding="utf-8")
DEV_INIT = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(
    encoding="utf-8")
DIAGNOSE = (ROOT / "bootstrap/dev-base/ordax-diagnose").read_text(
    encoding="utf-8")
SURFACE = (ROOT / "system/surface/bin/ordax-surface").read_text(
    encoding="utf-8")
BROWSER_HOST = (ROOT / "system/surface/runtime/ordax_browser_host.py"
                ).read_text(encoding="utf-8")


def _load_prove_boot():
    spec = importlib.util.spec_from_file_location(
        "ordax_prove_boot_timing",
        ROOT / "tools/owner-usb-dev-image/prove_boot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _emitted_stages() -> set[str]:
    stages = set()
    for source in (INIT, DEV_INIT, SURFACE):
        stages.update(re.findall(r"boot_timing_mark ([a-z_]+)", source))
        # Buffered initramfs stages and the handoff/complete lines are
        # printf'd directly; complete is the record terminator, not a
        # stage.
        stages.update(re.findall(r"printf '([a-z_]+)\\t", source))
    # complete closes the dev-init part of the record (the Surface
    # stages are appended after it); it is not itself a stage.
    stages.discard("complete")
    # The verify cache verdict line is a token (hit|miss), not an
    # uptime stage either; it has its own test below.
    stages.discard("surface_runtime_cache")
    # The browser host appends its post-handoff stage from Python: the
    # stage name is the value of its *_TIMING_STAGE constant, not a
    # shell boot_timing_mark call.
    stages.update(re.findall(r'TIMING_STAGE = "([a-z_]+)"', BROWSER_HOST))
    return stages


class BootTimingStageContractTests(unittest.TestCase):
    def test_every_emitted_stage_is_allowlisted_by_both_readers(self):
        emitted = _emitted_stages()
        self.assertIn("swap_provisioned", emitted)
        prove_boot = _load_prove_boot()
        self.assertLessEqual(emitted, set(prove_boot.BOOT_TIMING_STAGES))
        match = re.search(r'split\("([a-z_ ]+)", order, " "\)', DIAGNOSE)
        self.assertIsNotNone(match)
        diagnose_order = match.group(1).split()
        self.assertLessEqual(emitted, set(diagnose_order))
        # Both readers print stages in the same canonical order.
        self.assertEqual(list(prove_boot.BOOT_TIMING_STAGES), diagnose_order)

    def test_diagnose_prints_every_allowlisted_stage(self):
        # Regression: the diagnose print loop was bounded at 11 while
        # the order list already had 14 stages, so the last stages were
        # validated but never printed. Pin the bound to the list size.
        match = re.search(r'split\("([a-z_ ]+)", order, " "\)', DIAGNOSE)
        self.assertIsNotNone(match)
        diagnose_order = match.group(1).split()
        bound = re.search(r"for \(i = 1; i <= (\d+); i\+\+\)", DIAGNOSE)
        self.assertIsNotNone(bound)
        self.assertEqual(int(bound.group(1)), len(diagnose_order))

    def test_surface_stages_after_complete_line_parse(self):
        # The Surface writers append their stages after the complete
        # line dev-init wrote at handoff; the record must still parse
        # as complete, with the post-handoff stretch attributed.
        prove_boot = _load_prove_boot()
        sha = "a" * 40
        text = (
            "ordax.boot-timing/1\n"
            "initramfs_start\t1.00\n"
            "surface_handoff\t4.30\n"
            f"complete\tfast-graphical\t{sha}\t1700000000\n"
            "surface_start\t4.50\n"
            "surface_native_ready\t6.00\n"
            "surface_browser_launched\t6.50\n"
            "surface_page_load_finished\t9.25\n"
        )
        parsed = prove_boot.parse_boot_timing(text)
        self.assertEqual(parsed["state"], "complete")
        self.assertEqual(parsed["stages_ms"]["surface_start"], 4500)
        self.assertEqual(parsed["stages_ms"]["surface_native_ready"], 6000)
        self.assertEqual(
            parsed["stages_ms"]["surface_browser_launched"], 6500)
        self.assertEqual(
            parsed["stages_ms"]["surface_page_load_finished"], 9250)
        self.assertEqual(parsed["elapsed_to_last_stage_ms"], 9250)

    def test_swap_boot_timing_record_parses_complete(self):
        prove_boot = _load_prove_boot()
        sha = "a" * 40
        text = (
            "ordax.boot-timing/1\n"
            "initramfs_start\t1.00\n"
            "resume_checked\t1.40\n"
            "usb_discovered\t2.00\n"
            "root_mounted\t2.50\n"
            "surface_runtime_verify\t2.80\n"
            "surface_runtime_ready\t3.00\n"
            "initramfs_handoff\t3.10\n"
            "dev_init_start\t3.20\n"
            "rootfs_selected\t3.40\n"
            "swap_provisioned\t4.00\n"
            "checkout_verified\t4.10\n"
            "network_hardware_init\t4.20\n"
            "surface_handoff\t4.30\n"
            f"complete\tfast-graphical\t{sha}\t1700000000\n"
        )
        parsed = prove_boot.parse_boot_timing(text)
        self.assertEqual(parsed["state"], "complete")
        self.assertEqual(parsed["stages_ms"]["swap_provisioned"], 4000)
        self.assertEqual(parsed["stages_ms"]["surface_runtime_verify"], 2800)
        self.assertEqual(parsed["stages_ms"]["resume_checked"], 1400)

    def test_full_record_with_hash_split_token_and_close_parses(self):
        prove_boot = _load_prove_boot()
        sha = "a" * 40
        text = (
            "ordax.boot-timing/1\n"
            "initramfs_start\t1.00\n"
            "resume_checked\t1.40\n"
            "usb_discovered\t2.00\n"
            "root_mounted\t2.50\n"
            "surface_runtime_verify\t2.80\n"
            "surface_runtime_hash_start\t2.85\n"
            "surface_runtime_hash_end\t9.85\n"
            "surface_runtime_cache\tmiss\n"
            "surface_runtime_ready\t10.00\n"
            "initramfs_handoff\t10.10\n"
            "dev_init_start\t10.20\n"
            "rootfs_selected\t10.40\n"
            "swap_provisioned\t11.00\n"
            "checkout_verified\t11.10\n"
            "network_hardware_init\t11.20\n"
            "optional_hardware_init\t11.30\n"
            "surface_handoff\t11.40\n"
            "surface_start\t11.50\n"
            "desktop_ready\t14.50\n"
            f"complete\tfast-graphical\t{sha}\t1700000000\n"
        )
        parsed = prove_boot.parse_boot_timing(text)
        self.assertEqual(parsed["state"], "complete")
        self.assertEqual(parsed["surface_runtime_cache"], "miss")
        self.assertEqual(parsed["stages_ms"]["surface_runtime_hash_start"],
                         2850)
        self.assertEqual(parsed["stages_ms"]["surface_runtime_hash_end"],
                         9850)
        self.assertEqual(parsed["stages_ms"]["surface_start"], 11500)
        self.assertEqual(parsed["stages_ms"]["desktop_ready"], 14500)
        self.assertNotIn("surface_runtime_cache", parsed["stages_ms"])

    def test_cache_token_emitted_and_handled_by_both_readers(self):
        # The initramfs emits the token line inside the verify block.
        self.assertIn("printf 'surface_runtime_cache\\thit", INIT)
        self.assertIn("printf 'surface_runtime_cache\\tmiss", INIT)
        self.assertLess(INIT.index("surface_runtime_verify"),
                        INIT.index("surface_runtime_cache"))
        self.assertLess(INIT.index("surface_runtime_cache"),
                        INIT.index("surface_runtime_ready"))
        # prove_boot validates the token value; ordax-diagnose has a
        # dedicated awk block for it (it is not an uptime stage).
        self.assertIn('$1 == "surface_runtime_cache"', DIAGNOSE)
        prove_boot = _load_prove_boot()
        bad = ("ordax.boot-timing/1\n"
               "initramfs_start\t1.00\n"
               "surface_runtime_cache\twarm\n")
        self.assertEqual(prove_boot.parse_boot_timing(bad)["state"],
                         "invalid")
        hit = ("ordax.boot-timing/1\n"
               "initramfs_start\t1.00\n"
               "surface_runtime_verify\t2.80\n"
               "surface_runtime_cache\thit\n"
               "surface_runtime_ready\t2.90\n")
        parsed = prove_boot.parse_boot_timing(hit)
        self.assertEqual(parsed["state"], "incomplete")
        self.assertEqual(parsed["surface_runtime_cache"], "hit")

    def test_loader_timeout_matches_owner_image(self):
        loader = (ROOT / "boot/esp/loader/loader.conf").read_text(
            encoding="utf-8")
        self.assertIn("timeout 1", loader.splitlines())

    def test_usb_discovery_poll_budget_is_fine_grained(self):
        # 50 x 0.2s keeps the 10s enumeration budget without up to a
        # dead second after the stick/ESP has already appeared.
        self.assertEqual(INIT.count('while test -n "$attempts_left"'), 1)
        self.assertEqual(
            INIT.count('while test -n "$resume_attempts"'), 1)
        self.assertEqual(INIT.count('"' + "." * 50 + '"'), 2)
        # Post-F228 form: the fine-grained pause lives once, inside the
        # fail-safe poll_pause() helper (whose fractional sleep can
        # never kill PID 1), and both discovery loops call the helper.
        self.assertEqual(INIT.count("sleep 0.2"), 1)
        self.assertEqual(INIT.count("poll_pause"), 3)


if __name__ == "__main__":
    unittest.main()

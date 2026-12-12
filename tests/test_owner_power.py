#!/usr/bin/env python3
"""Owner power capability: suspend/hibernate via /sys/power/state+disk.

Hibernate must be advertised only with disk state + a real disk mode +
usable swap + a resume target; swap/resume absent is the named error
``hibernate-swap-resume-absent`` and nothing is written. The Surface
shows hibernate only when the host advertises that capability.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "system/surface/runtime"))
from owner_power import (  # noqa: E402
    HibernateSwapResumeAbsentError,
    HibernateUnsupportedError,
    OwnerPowerError,
    SuspendUnsupportedError,
    power_capabilities,
    request_hibernate,
    request_power,
    request_suspend,
)

SWAPS_HEADER = "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n"
SWAP_PARTITION = SWAPS_HEADER + "/dev/sda2\t\t\t\tpartition\t8388604\t0\t-2\n"
SWAP_ZRAM = SWAPS_HEADER + "/dev/zram0\t\t\t\tpartition\t4194300\t0\t100\n"


def fixture(t, *, state="freeze mem disk", disk="[platform] shutdown reboot suspend test_resume",
            resume="8:2", swaps=SWAP_PARTITION, cmdline="quiet resume=UUID=abc"):
    r = Path(t)
    paths = {}
    for name, value in (("state", state), ("disk", disk), ("resume", resume),
                        ("swaps", swaps), ("cmdline", cmdline)):
        p = r / name
        if value is not None:
            p.write_text(value + "\n")
        paths[f"{name}_path"] = p
    return paths


class Capability(unittest.TestCase):
    def test_full_capability_advertises_both(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t))
            self.assertEqual(cap["schema"], "ordax.owner-power/1")
            self.assertEqual(cap["suspend"], {"available": True, "state": "mem", "reason": None})
            hib = cap["hibernate"]
            self.assertTrue(hib["available"]); self.assertIsNone(hib["reason"])
            self.assertEqual(hib["diskMode"], "platform")
            self.assertEqual(hib["selectedDiskMode"], "platform")
            self.assertTrue(hib["swap"]["present"])
            self.assertEqual(hib["swap"]["totalBytes"], 8388604 * 1024)
            self.assertEqual(hib["resume"], {"present": True, "device": "8:2", "source": "sysfs"})
            self.assertEqual(cap["supportedActions"], ["suspend", "hibernate"])

    def test_suspend_falls_back_to_freeze_and_unsupported_is_named(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t, state="freeze disk"))
            self.assertEqual(cap["suspend"]["state"], "freeze")
            cap = power_capabilities(**fixture(t, state="disk"))
            self.assertFalse(cap["suspend"]["available"])
            self.assertEqual(cap["suspend"]["reason"], "suspend-unsupported")
            self.assertEqual(cap["supportedActions"], ["hibernate"])

    def test_swap_resume_absent_is_the_named_error(self):
        # Stock OrdaX boot shape: disk state/mode exist, no swap, no resume.
        with tempfile.TemporaryDirectory() as t:
            paths = fixture(t, resume="0:0", swaps=SWAPS_HEADER.rstrip("\n"), cmdline="quiet")
            cap = power_capabilities(**paths)
            self.assertFalse(cap["hibernate"]["available"])
            self.assertEqual(cap["hibernate"]["reason"], "hibernate-swap-resume-absent")
            self.assertEqual(cap["hibernate"]["missing"], ["swap", "resume"])
            self.assertEqual(cap["supportedActions"], ["suspend"])
            state_before = paths["state_path"].read_text()
            with self.assertRaises(HibernateSwapResumeAbsentError) as ctx:
                request_hibernate(**paths)
            self.assertEqual(ctx.exception.reason, "hibernate-swap-resume-absent")
            self.assertEqual(ctx.exception.missing, ("swap", "resume"))
            self.assertIn("hibernate-swap-resume-absent", str(ctx.exception))
            # Nothing written: no power-off into an unresumable image.
            self.assertEqual(paths["state_path"].read_text(), state_before)
            self.assertIn("[platform]", paths["disk_path"].read_text())

    def test_only_swap_or_only_resume_missing_is_named(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t, swaps=SWAPS_HEADER.rstrip("\n")))
            self.assertEqual(cap["hibernate"]["missing"], ["swap"])
            cap = power_capabilities(**fixture(t, resume="0:0", cmdline="quiet"))
            self.assertEqual(cap["hibernate"]["missing"], ["resume"])
            self.assertEqual(cap["hibernate"]["reason"], "hibernate-swap-resume-absent")

    def test_zram_swap_does_not_count(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t, swaps=SWAP_ZRAM.rstrip("\n")))
            self.assertFalse(cap["hibernate"]["swap"]["present"])
            self.assertFalse(cap["hibernate"]["swap"]["areas"][0]["hibernateUsable"])
            self.assertEqual(cap["hibernate"]["reason"], "hibernate-swap-resume-absent")

    def test_resume_from_cmdline_and_noresume_wins(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t, resume="0:0", cmdline="quiet resume=/dev/sda2"))
            self.assertTrue(cap["hibernate"]["available"])
            self.assertEqual(cap["hibernate"]["resume"]["source"], "cmdline")
            cap = power_capabilities(**fixture(t, cmdline="quiet resume=/dev/sda2 noresume"))
            self.assertFalse(cap["hibernate"]["resume"]["present"])
            self.assertEqual(cap["hibernate"]["reason"], "hibernate-swap-resume-absent")

    def test_no_disk_state_or_only_test_modes(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t, state="freeze mem"))
            self.assertEqual(cap["hibernate"]["reason"], "hibernate-unsupported")
            with self.assertRaises(HibernateUnsupportedError):
                request_hibernate(**fixture(t, state="freeze mem"))
            cap = power_capabilities(**fixture(t, disk="[test_resume] reboot test"))
            self.assertEqual(cap["hibernate"]["reason"], "hibernate-disk-mode-unsupported")
            self.assertIsNone(cap["hibernate"]["diskMode"])

    def test_missing_files_fail_soft(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t, state=None, disk=None, resume=None,
                                               swaps=None, cmdline=None))
            self.assertEqual(cap["supportedActions"], [])
            self.assertEqual(cap["suspend"]["reason"], "suspend-unsupported")
            self.assertEqual(cap["hibernate"]["reason"], "hibernate-unsupported")


class Request(unittest.TestCase):
    def test_hibernate_writes_disk_mode_then_disk_state(self):
        with tempfile.TemporaryDirectory() as t:
            paths = fixture(t, disk="platform [shutdown] reboot")
            result = request_hibernate(**paths)
            self.assertEqual(result, {"action": "hibernate", "state": "disk", "diskMode": "platform"})
            self.assertEqual(paths["disk_path"].read_text(), "platform\n")
            self.assertEqual(paths["state_path"].read_text(), "disk\n")

    def test_suspend_writes_best_token(self):
        with tempfile.TemporaryDirectory() as t:
            paths = fixture(t)
            self.assertEqual(request_suspend(**paths), {"action": "suspend", "state": "mem"})
            self.assertEqual(paths["state_path"].read_text(), "mem\n")
            with self.assertRaises(SuspendUnsupportedError) as ctx:
                request_suspend(**fixture(t, state="disk"))
            self.assertEqual(ctx.exception.reason, "suspend-unsupported")

    def test_dispatch_and_unknown_action_named(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(request_power("hibernate", **fixture(t))["action"], "hibernate")
            with self.assertRaises(OwnerPowerError) as ctx:
                request_power("poweroff", **fixture(t))
            self.assertEqual(ctx.exception.reason, "power-action-unknown")


class UiWiring(unittest.TestCase):
    def test_hibernate_ui_only_with_capability(self):
        ui = (ROOT / "system/surface/ui/power-controls.mjs").read_text()
        self.assertIn('id: "hibernate"', ui)
        # The one filter every action goes through: advertised capability.
        self.assertIn(
            "ACTIONS.filter((item) => isPowerActionSupported(snapshot, item.id))", ui)
        contract = (ROOT / "system/contracts/power-actions.mjs").read_text()
        self.assertIn('"hibernate"', contract)
        for catalog in ("power.mjs", "power-locales.mjs"):
            text = (ROOT / f"system/services/i18n/catalog/{catalog}").read_text()
            self.assertIn("power.controls.hibernate.label", text)
            self.assertIn("power.controls.request.hibernate", text)


if __name__ == "__main__":
    unittest.main()

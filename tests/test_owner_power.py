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
    HibernateSwapTooSmallError,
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
            resume="8:2", swaps=SWAP_PARTITION, cmdline="quiet resume=UUID=abc",
            image_size="1073741824", meminfo="MemTotal:       16777216 kB",
            mem_sleep=""):
    # mem_sleep defaults to an empty fixture file: without it the probe
    # fell back to the HOST's real /sys/power/mem_sleep and the suite
    # passed or failed with the machine it ran on (CI runners advertise
    # [s2idle]). Every probe path is a fixture path — no host leaks.
    r = Path(t)
    paths = {}
    for name, value in (("state", state), ("disk", disk), ("resume", resume),
                        ("swaps", swaps), ("cmdline", cmdline),
                        ("image_size", image_size), ("meminfo", meminfo),
                        ("mem_sleep", mem_sleep)):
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
            self.assertEqual(cap["suspend"], {"available": True, "state": "mem", "reason": None,
                                          "memSleep": {"modes": [], "selected": None,
                                                       "deepAvailable": False}})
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


    def test_swap_too_small_or_too_used_is_not_advertised(self):
        # 1 GiB swap, image target 2 GiB: present but useless.
        small = SWAPS_HEADER + "/state/ordax/swapfile file 1048576 0 -2\n"
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(
                t, swaps=small, image_size="2147483648"))
            hib = cap["hibernate"]
            self.assertFalse(hib["available"])
            self.assertEqual(hib["reason"], "hibernate-swap-too-small")
            self.assertEqual(hib["missing"], ["swap-space"])
            self.assertEqual(hib["swap"]["freeBytes"], 1048576 * 1024)
            self.assertEqual(hib["swap"]["requiredBytes"], 2147483648)
            self.assertFalse(hib["swap"]["sufficient"])
            self.assertEqual(cap["supportedActions"], ["suspend"])
        # Big enough on paper, but paging already ate the free space.
        used = SWAPS_HEADER + "/dev/sda2 partition 8388604 8000000 -2\n"
        with tempfile.TemporaryDirectory() as t:
            paths = fixture(t, swaps=used, image_size="2147483648")
            cap = power_capabilities(**paths)
            self.assertEqual(cap["hibernate"]["reason"],
                             "hibernate-swap-too-small")
            with self.assertRaises(HibernateSwapTooSmallError) as ctx:
                request_hibernate(**paths)
            self.assertEqual(ctx.exception.reason, "hibernate-swap-too-small")
            self.assertEqual(paths["state_path"].read_text(),
                             "freeze mem disk\n")

    def test_required_bytes_fall_back_to_two_fifths_of_ram(self):
        with tempfile.TemporaryDirectory() as t:
            cap = power_capabilities(**fixture(t, image_size=None))
            # 16 GiB RAM -> 2/5 target; the 8 GiB fixture swap fits.
            self.assertEqual(cap["hibernate"]["swap"]["requiredBytes"],
                             16777216 * 1024 * 2 // 5)
            self.assertTrue(cap["hibernate"]["available"])

    def test_swap_on_another_device_than_resume_is_not_advertised(self):
        with tempfile.TemporaryDirectory() as t:
            swap_file = Path(t) / "swapfile"
            swap_file.write_bytes(b"\0" * 4096)
            info = swap_file.stat()
            import os
            majmin = f"{os.major(info.st_dev)}:{os.minor(info.st_dev)}"
            swaps = SWAPS_HEADER + f"{swap_file} file 8388604 0 -2\n"
            # Resume points at a different device than the swap file's.
            other = "8:99" if majmin != "8:99" else "8:98"
            cap = power_capabilities(**fixture(t, swaps=swaps, resume=other))
            hib = cap["hibernate"]
            self.assertFalse(hib["available"])
            self.assertEqual(hib["reason"], "hibernate-swap-resume-absent")
            self.assertIn("resume-swap", hib["missing"])
            self.assertFalse(hib["swap"]["resumeDeviceMatch"])
            # Same device: advertised, identity reported.
            cap = power_capabilities(**fixture(t, swaps=swaps, resume=majmin))
            self.assertTrue(cap["hibernate"]["available"])
            self.assertEqual(
                cap["hibernate"]["swap"]["areas"][0]["deviceMajmin"], majmin)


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
            self.assertEqual(request_suspend(**paths),
                             {"action": "suspend", "state": "mem", "memSleep": None})
            self.assertEqual(paths["state_path"].read_text(), "mem\n")
            with self.assertRaises(SuspendUnsupportedError) as ctx:
                request_suspend(**fixture(t, state="disk"))
            self.assertEqual(ctx.exception.reason, "suspend-unsupported")

    def test_suspend_prefers_deep_over_s2idle(self):
        with tempfile.TemporaryDirectory() as t:
            paths = fixture(t)
            mem_sleep = paths["mem_sleep_path"]
            mem_sleep.write_text("[s2idle] deep\n")
            cap = power_capabilities(**paths)
            self.assertEqual(cap["suspend"]["memSleep"],
                             {"modes": ["s2idle", "deep"], "selected": "s2idle",
                              "deepAvailable": True})
            result = request_suspend(**paths)
            self.assertEqual(result["memSleep"], "deep")
            self.assertEqual(mem_sleep.read_text(), "deep\n")
            self.assertEqual(paths["state_path"].read_text(), "mem\n")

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

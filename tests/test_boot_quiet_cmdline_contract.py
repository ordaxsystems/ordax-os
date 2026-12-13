#!/usr/bin/env python3
"""Contract: normal boot entries are quiet, recovery entries are verbose.

The owner's rule (issue #1587 follow-up, 2026-12-11): the physical
screen must not show a kernel log dump on a normal boot, and recovery
must never be masked by the quiet/splash path. The initramfs splash
(bootstrap/initramfs/root/init) keys SPLASH_MODE on the `quiet`
cmdline token and clears it in rescue(), so every normal entry must
carry `quiet loglevel=3` and every recovery entry must carry an
explicit `loglevel=7` and no `quiet`.
"""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

NORMAL_ENTRIES = (
    "boot/esp/loader/entries/ordax.conf",
    "boot/native/loader/ordax-native.conf.in",
    "boot/portable-v2/loader/entries/ordax-portable.conf",
)
RECOVERY_ENTRIES = (
    "boot/esp/loader/entries/ordax-recovery.conf",
    "boot/native/loader/ordax-native-recovery.conf.in",
    "boot/portable-v2/loader/entries/ordax-portable-recovery.conf",
)


def options_line(relative: str) -> str:
    text = (ROOT / relative).read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("options "):
            return " " + line[len("options "):].strip() + " "
    raise AssertionError(f"no options line in {relative}")


class BootQuietCmdlineContractTest(unittest.TestCase):
    def test_normal_entries_boot_quiet(self):
        for relative in NORMAL_ENTRIES:
            options = options_line(relative)
            self.assertIn(" quiet ", options, relative)
            self.assertIn(" loglevel=3 ", options, relative)
        for relative in NORMAL_ENTRIES[:2]:
            # The portable-v2 entry selects its init via rdinit instead
            # of ordax.mode; the ESP and Native entries bind the mode.
            self.assertIn("ordax.mode=normal", options_line(relative), relative)

    def test_recovery_entries_stay_verbose(self):
        for relative in RECOVERY_ENTRIES:
            options = options_line(relative)
            self.assertIn(" loglevel=7 ", options, relative)
            self.assertNotIn(" quiet ", options, relative)
            self.assertIn("ordax.mode=recovery", options, relative)

    def test_owner_dev_image_builder_entries(self):
        builder = (ROOT / "tools/owner-usb-dev-image/build.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("quiet loglevel=3", builder)
        self.assertIn("loglevel=7 ordax.mode=recovery", builder)


if __name__ == "__main__":
    unittest.main()

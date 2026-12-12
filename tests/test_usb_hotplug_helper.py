#!/usr/bin/env python3
"""USB hotplug: modular drivers must load for devices plugged in after boot.

Before the kernel uevent helper, btusb/uvcvideo/usblp/snd-usb-audio/
xpad/Wi-Fi-dongle modules only loaded from boot-time coldplug lists, so
hotplug meant rebooting with the device attached.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "bootstrap/dev-base/ordax-hotplug"


class UsbHotplugHelperTest(unittest.TestCase):
    def run_helper(self, env: dict[str, str]) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "modprobe.log"
            fake = Path(tmp) / "modprobe"
            fake.write_text(
                f'#!/bin/sh\nprintf "%s\\n" "$@" >> {log}\n', encoding="utf-8"
            )
            fake.chmod(0o755)
            full_env = {
                **os.environ,
                "ORDAX_HOTPLUG_MODPROBE": str(fake),
                **env,
            }
            subprocess.run(
                ["/bin/sh", str(HELPER)], env=full_env, check=True, timeout=10
            )
            return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def test_add_uevent_loads_exact_modalias(self) -> None:
        calls = self.run_helper(
            {"ACTION": "add", "MODALIAS": "usb:v0A12p0001d8891dcE0dsc01dp01icE0isc01ip01in00"}
        )
        self.assertEqual(
            calls, ["usb:v0A12p0001d8891dcE0dsc01dp01icE0isc01ip01in00"]
        )

    def test_non_add_and_missing_modalias_are_noops(self) -> None:
        self.assertEqual(self.run_helper({"ACTION": "remove", "MODALIAS": "usb:v1"}), [])
        self.assertEqual(self.run_helper({"ACTION": "change", "MODALIAS": "usb:v1"}), [])
        self.assertEqual(self.run_helper({"ACTION": "add"}), [])
        self.assertEqual(self.run_helper({}), [])

    def test_hostile_modalias_never_reaches_modprobe(self) -> None:
        for modalias in ("-r", "--force", "usb:v1;reboot", "usb:v1 $(reboot)", "a/b"):
            self.assertEqual(
                self.run_helper({"ACTION": "add", "MODALIAS": modalias}), [], modalias
            )

    def test_kernel_and_rootfs_wiring(self) -> None:
        fragment = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text(
            encoding="utf-8"
        )
        self.assertIn("CONFIG_UEVENT_HELPER=y", fragment)
        self.assertIn('CONFIG_UEVENT_HELPER_PATH="/sbin/ordax-hotplug"', fragment)
        post_build = (ROOT / "bootstrap/independent-base/post-build.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn('cp "$ROOT/bootstrap/dev-base/ordax-hotplug"', post_build)
        self.assertIn('"$TARGET_DIR/sbin/ordax-hotplug"', post_build)
        build = (ROOT / "bootstrap/independent-base/build.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('"sbin/ordax-hotplug"', build)
        channel = (ROOT / "tools/dev-base-channel/build.py").read_text(
            encoding="utf-8"
        )
        self.assertIn('"sbin/ordax-hotplug"', channel)
        self.assertTrue(os.access(HELPER, os.X_OK))


if __name__ == "__main__":
    unittest.main()

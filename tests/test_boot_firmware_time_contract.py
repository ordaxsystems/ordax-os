#!/usr/bin/env python3
"""Boot time at the firmware/kernel boundary.

Two stalls lived before any OrdaX code could run:
- the kernel image was XZ-compressed, whose single-threaded
  decompression is the slowest of the supported formats on old
  laptop CPUs, delaying the splash the owner waits for;
- nothing pinned the firmware sysfs fallback off, so a built-in
  driver probing before the rootfs could wait on a userspace helper
  the initramfs does not have instead of failing fast and retrying
  after coldplug from the real firmware directory.
"""

from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
FRAGMENT = ROOT / "bootstrap" / "kernel" / "config" / "ordax.fragment"


class BootFirmwareTimeContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.lines = FRAGMENT.read_text(encoding="utf-8").splitlines()

    def test_kernel_image_uses_fast_decompression(self) -> None:
        self.assertIn("CONFIG_KERNEL_ZSTD=y", self.lines)
        self.assertIn("# CONFIG_KERNEL_XZ is not set", self.lines)
        self.assertNotIn("CONFIG_KERNEL_XZ=y", self.lines)
        self.assertNotIn("CONFIG_KERNEL_GZIP=y", self.lines)

    def test_firmware_miss_fails_fast_without_userspace_helper(self) -> None:
        self.assertIn("CONFIG_FW_LOADER=y", self.lines)
        self.assertIn("# CONFIG_FW_LOADER_USER_HELPER is not set", self.lines)
        self.assertNotIn("CONFIG_FW_LOADER_USER_HELPER=y", self.lines)


if __name__ == "__main__":
    unittest.main()

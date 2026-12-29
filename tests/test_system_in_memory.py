#!/usr/bin/env python3
"""A system started from a stick is read once into memory, only when it fits."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "system/surface/bin/ordax-surface"
BUSYBOX = shutil.which("busybox")


@unittest.skipUnless(BUSYBOX, "busybox is not installed")
class SystemInMemoryTest(unittest.TestCase):
    def run_it(self, bus: str, free_kib: int) -> str:
        text = SCRIPT.read_text(encoding="utf-8")
        start = text.index("keep_system_in_memory() {")
        function = text[start:text.index("\n}\n", start) + 3].replace("/bin/busybox", BUSYBOX)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            image = root / "state/runtime/native-surface/offline/native-surface-runtime.erofs"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"image")
            for name in ("system", "home"):
                (root / name).mkdir()
                (root / name / "file with space").write_text(name)
            number = os.stat(root / "state").st_dev
            disk = root / f"sys/devices/{bus}/block/sdb/sdb2"
            disk.mkdir(parents=True)
            links = root / "sys/dev/block"
            links.mkdir(parents=True)
            (links / f"{number // 256 % 4096}:{number % 256}").symlink_to(disk)
            (root / "meminfo").write_text(f"MemTotal: 1 kB\nMemAvailable:   {free_kib} kB\n")
            before = sorted(str(item) for item in root.rglob("*"))
            subprocess.run(
                ["sh", "-euc", f'STATE_ROOT={root}/state SYSTEM_ROOT={root}/system '
                 f'PERSISTENT_USER_HOME={root}/home HOST_LOG={root}/log\n{function}'
                 f'keep_system_in_memory {root}/sys {root}/meminfo 0'], check=True, timeout=30)
            log = root / "log"
            result = log.read_text() if log.exists() else ""
            after = sorted(str(item) for item in root.rglob("*") if item != log)
            self.assertEqual(before, after)
            return result

    def test_a_stick_with_room_in_memory_is_read_once(self) -> None:
        self.assertIn("runs from memory", self.run_it("pci0000:00/0000:00:14.0/usb1/1-2", 12_000_000))

    def test_a_small_computer_keeps_its_memory(self) -> None:
        self.assertEqual("", self.run_it("pci0000:00/0000:00:14.0/usb1/1-2", 1_500_000))

    def test_an_internal_disk_is_left_alone(self) -> None:
        self.assertEqual("", self.run_it("pci0000:00/0000:00:1f.2/ata1", 12_000_000))

    def test_the_desktop_never_waits_for_it(self) -> None:
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("boot_timing_mark surface_browser_launched\nkeep_system_in_memory &\n", text)


if __name__ == "__main__":
    unittest.main()

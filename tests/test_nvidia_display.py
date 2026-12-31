"""The NVIDIA card is ready before the desktop, and a card that fails never keeps a computer without a screen."""
from __future__ import annotations

from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(encoding="utf-8")
SUPERVISOR = (ROOT / "system/supervisor").read_text(encoding="utf-8")


def function(text: str, name: str) -> str:
    start = text.index(f"\n{name}() {{") + 1
    return text[start:text.index("\n}\n", start) + 3]


class NvidiaDisplayTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.card = self.root / "sys/bus/pci/devices/0000:01:00.0"
        self.card.mkdir(parents=True)
        self.pci("0x10de", "0x1381")  # GeForce GTX 750
        self.drivers = self.root / "graphics-drivers"
        self.drivers.write_text("iris\nnouveau\nsoftpipe\n")
        self.state = self.root / "nvidia-display"
        modprobe = self.root / "modprobe"
        modprobe.write_text('#!/bin/sh\necho "$@" >>"$0.log"\n')
        modprobe.chmod(0o755)

    def pci(self, vendor: str, device: str, kind: str = "0x030000") -> None:
        for name, value in (("vendor", vendor), ("device", device), ("class", kind)):
            (self.card / name).write_text(value + "\n")

    def boot(self) -> list[str]:
        log = self.root / "modprobe.log"
        log.unlink(missing_ok=True)
        body = "\n".join(("set -eu", "say_err() { :; }", f"PCI_SYS_ROOT={self.root}/sys", f"MODPROBE_BIN={self.root}/modprobe",
                          f"NVIDIA_STATE={self.state}", f"GRAPHICS_DRIVERS={self.drivers}", f"NVIDIA_LOADED={self.root}/loaded",
                          "NVIDIA_WAIT=20", function(INIT, "nvidia_card"), function(INIT, "initialize_nvidia_display"),
                          "initialize_nvidia_display", "echo went on"))
        done = subprocess.run(["sh", "-c", body], capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "went on\n", ""))
        return log.read_text().splitlines() if log.exists() else []

    def works(self) -> None:
        body = "\n".join(("set -eu", f"STATE_DIR={self.root}",
                          function(SUPERVISOR, "nvidia_display_works"), "nvidia_display_works"))
        subprocess.run(["sh", "-c", body], check=True, timeout=30)

    def test_a_card_that_works_always_starts_fast(self):
        for _start in range(4):
            self.assertEqual(self.boot(), ["nouveau config=NvClkMode=auto"])
            self.works()

    def test_each_level_fails_twice_before_the_next_and_the_last_is_no_driver(self):
        self.assertEqual([self.boot() for _ in range(6)],
                         [["nouveau config=NvClkMode=auto"]] * 2 + [["nouveau"]] * 2 + [[]] * 2)
        # Another kernel deserves another try.
        self.state.write_text("5.0 off 0\n")
        self.assertEqual(self.boot(), ["nouveau config=NvClkMode=auto"])

    def test_what_was_found_to_work_is_kept(self):
        for _start in range(3):
            self.boot()
        self.works()
        self.assertEqual(self.boot(), ["nouveau"])

    def test_cards_and_images_that_cannot_are_left_alone(self):
        for vendor, device, kind in (("0x10de", "0x1c82", "0x030000"), ("0x10de", "0x13c2", "0x030000"),
                                     ("0x10de", "0x0fbc", "0x040300"), ("0x8086", "0x0152", "0x030000")):
            self.pci(vendor, device, kind)
            self.assertEqual(self.boot(), [], device)
        self.pci("0x10de", "0x1381")
        self.drivers.write_text("iris\n")
        self.assertEqual(self.boot(), [])
        self.drivers.unlink()
        self.assertEqual(self.boot(), [])
        self.assertFalse(self.state.exists())

    def test_nothing_is_tried_that_could_not_be_counted(self):
        self.state.mkdir()
        self.assertEqual(self.boot(), [])

    def test_the_card_comes_before_whoever_draws(self):
        self.assertIn("\n        nvidia_display_works\n", function(SUPERVISOR, "check_owner_initial_surface_health"))
        self.assertLess(INIT.index("\n[ \"$boot_pid\" -ne 1 ] || initialize_nvidia_display\n"),
                        INIT.index("/usr/local/bin/ordax-boot-splash >/run"))


if __name__ == "__main__":
    unittest.main()

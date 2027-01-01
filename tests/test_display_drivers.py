"""The drivers of Intel and AMD cards are loaded from the Base, with their firmware, before anyone draws."""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(encoding="utf-8")
FUNCTION = INIT[INIT.index("initialize_display_drivers() {"):]
FUNCTION = FUNCTION[:FUNCTION.index("\n}\n") + 3]
sys.path.insert(0, str(ROOT / "bootstrap/kernel"))
import module_archive as archive  # noqa: E402


class DisplayDriverTests(unittest.TestCase):
    def boot(self, *devices: tuple[str, str], bound: bool = False, fails: bool = False) -> tuple[list[str], str]:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for number, (vendor, kind) in enumerate(devices):
                device = root / f"bus/pci/devices/{number}"
                device.mkdir(parents=True)
                (device / "vendor").write_text(vendor + "\n")
                (device / "class").write_text(kind + "\n")
                (device / "modalias").write_text(f"pci:{number}{vendor}\n")
                if bound:
                    (device / "driver").mkdir()
            body = "\n".join(("set -eu", 'say_err() { echo "$*"; }', f'bb() {{ echo "$*" >>"{root}/log"; return {int(fails)}; }}',
                              f"PCI_SYS_ROOT={root}", "MODPROBE_BIN=modprobe", FUNCTION, "initialize_display_drivers", "echo went on"))
            done = subprocess.run(["sh", "-c", body], check=True, capture_output=True, text=True, timeout=30)
            self.assertTrue(done.stdout.endswith("went on\n"))
            log = root / "log"
            return log.read_text().splitlines() if log.exists() else [], done.stdout

    def test_each_card_gets_the_driver_it_asks_for(self):
        self.assertEqual(self.boot(("0x8086", "0x060000"), ("0x8086", "0x030000"), ("0x1002", "0x038000"))[0],
                         ["timeout -k 1 15 modprobe pci:10x8086", "timeout -k 1 15 modprobe pci:20x1002"])

    def test_other_computers_do_not_wait_for_it(self):
        self.assertEqual(self.boot(("0x8086", "0x040300"), ("0x1002", "0x040300"), ("0x10de", "0x030000"), ("0x1234", "0x030000"))[0], [])
        self.assertEqual(self.boot(("0x8086", "0x030000"), bound=True)[0], [])
        self.assertEqual(self.boot()[0], [])

    def test_a_failure_leaves_the_display_of_the_firmware(self):
        self.assertIn("seguindo", self.boot(("0x8086", "0x030000"), fails=True)[1])

    def test_it_takes_the_screen_before_the_sound_the_splash_and_the_desktop(self):
        call = INIT.index("|| initialize_display_drivers\n")
        for later in ("|| initialize_nvidia_display\n", "\ninitialize_audio_hardware\n", "\n/usr/local/bin/ordax-boot-splash "):
            self.assertLess(call, INIT.index(later))
        stable = (ROOT / "bootstrap/stable-base/ordax-stable-init").read_text(encoding="utf-8")
        self.assertLess(stable.index("modprobe i915"), stable.index("for module in snd_hda_intel"))

    def test_every_driver_the_start_loads_is_taken_to_the_base(self):
        # A module the matrix does not name is built and then left behind.
        matrix = json.loads((ROOT / "docs/contracts/hardware-support-matrix.json").read_text(encoding="utf-8"))
        families = matrix["required_mvp_capabilities"] + matrix["optional_observed_capabilities"]
        taken = set(archive.load_wifi_policy()["module_basenames"])
        stable = (ROOT / "bootstrap/stable-base/ordax-stable-init").read_text(encoding="utf-8")
        loaded = {"i915", *(name for text in (INIT, stable) for name in re.search(r"for module in (snd_[^;]+);", text)[1].split())}
        self.assertEqual(loaded - taken, set())
        for family in families:
            if family.get("requirement", "").startswith("required") and any(line.endswith("=m") for line in family.get("kernel_requirements", ())):
                self.assertTrue(family.get("module_basenames"), family["id"])


if __name__ == "__main__":
    unittest.main()

"""Idle memory is compressed in memory, within the limits of the storage policy."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(encoding="utf-8")
FRAGMENT = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text(encoding="utf-8").splitlines()
FUNCTION = INIT[INIT.index("provision_compressed_swap() {"):]
FUNCTION = FUNCTION[:FUNCTION.index("\n}\n") + 3]


class CompressedSwapTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name, text in {"disksize": "0", "mem_limit": "0", "reset": "", "swappiness": "60", "page-cluster": "3",
                           "meminfo": "MemTotal:        4000000 kB"}.items():
            (self.root / name).write_text(text + "\n")

    def run_it(self, swapon: int = 0) -> str:
        body = "\n".join(("set -eu", 'say_err() { echo "$*"; }', 'mkswap() { echo "mkswap $*" >>"$ORDAX_ZRAM_SYS/calls"; }',
                          f'swapon() {{ echo "swapon $*" >>"$ORDAX_ZRAM_SYS/calls"; return {swapon}; }}', FUNCTION, "provision_compressed_swap"))
        place = str(self.root)
        return subprocess.run(["sh", "-c", body], check=True, capture_output=True, text=True, timeout=30, env={
            "PATH": "/usr/bin:/bin", "ORDAX_ZRAM_SYS": place, "ORDAX_VM_SYS": place, "ORDAX_MEMINFO": f"{place}/meminfo"}).stdout

    def value(self, name: str) -> str:
        return (self.root / name).read_text().strip()

    def test_half_the_memory_in_a_quarter_of_it(self):
        self.assertEqual(self.run_it(), "")
        self.assertEqual(int(self.value("disksize")), 4000000 * 1024 // 2)
        ratio = json.loads((ROOT / "docs/contracts/portable-runtime-policy.json").read_text())["usb_defaults"]["zram_max_memory_ratio"]
        self.assertEqual(int(self.value("mem_limit")), int(4000000 * 1024 * ratio))
        self.assertEqual(self.value("calls"), "mkswap /dev/zram0\nswapon /dev/zram0")
        self.assertEqual((self.value("swappiness"), self.value("page-cluster")), ("100", "0"))

    def test_once_and_only_where_the_kernel_has_it(self):
        (self.root / "disksize").write_text("2048000000\n")
        self.run_it()
        self.assertFalse((self.root / "calls").exists())
        (self.root / "disksize").unlink()
        self.run_it()
        self.assertFalse((self.root / "disksize").exists())

    def test_a_refusal_changes_nothing_and_the_start_goes_on(self):
        self.assertIn("seguindo sem", self.run_it(swapon=1))
        self.assertEqual((self.value("reset"), self.value("swappiness")), ("1", "60"))

    def test_it_is_in_the_kernel_and_never_writes_to_a_disk(self):
        for line in ("CONFIG_ZRAM=y", "CONFIG_CRYPTO_LZ4=y", "CONFIG_ZRAM_DEF_COMP_LZ4=y"):
            self.assertEqual(FRAGMENT.count(line), 1)
        self.assertNotIn("CONFIG_ZRAM_WRITEBACK=y", FRAGMENT)
        self.assertNotIn("backing_dev", INIT)

    def test_it_is_used_before_the_swapfile_of_hibernation(self):
        self.assertLess(INIT.index("    provision_compressed_swap || true"), INIT.index("    provision_swap_resume || true"))


if __name__ == "__main__":
    unittest.main()

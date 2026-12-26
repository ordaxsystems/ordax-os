"""The hibernation swapfile never lives on the USB stick itself."""
import subprocess
import tempfile
import unittest
from pathlib import Path

DEV_INIT = Path(__file__).resolve().parents[1] / "bootstrap/dev-base/ordax-dev-init"


class SwapfileOnRemovableMediaTests(unittest.TestCase):
    def provision(self, removable, swaps=""):
        source = DEV_INIT.read_text(encoding="utf-8")
        start = source.index("provision_swap_resume() {")
        function = source[start:source.index("\n}\n", start) + 3]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "sdb/sdb2").mkdir(parents=True)
            (root / "sdb/removable").write_text(removable)
            (root / "block").mkdir()
            (root / "block/8:18").symlink_to(root / "sdb/sdb2")
            (root / "mountinfo").write_text("30 1 8:18 /state /state rw - ext4 /dev/sdb2 rw\n")
            swapfile = root / "swapfile"
            swapfile.write_text("old")
            (root / "swaps").write_text(swaps.format(swapfile))
            result = subprocess.run(["sh", "-euc", (
                f"STATE_DIR={root} BIN_DIR={root}\nsay_err() {{ echo \"$*\" >&2; }}\n"
                f"ORDAX_POWER_DIR={root}/none ORDAX_SWAP_FILE={swapfile} ORDAX_PROC_SWAPS={root}/swaps\n"
                f"ORDAX_MOUNTINFO={root}/mountinfo ORDAX_SYS_DEV_BLOCK={root}/block\n"
                + function + "provision_swap_resume\n")], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return swapfile.exists(), result.stderr

    def test_stick_gets_its_space_back(self):
        self.assertEqual(self.provision("1\n"), (False, ""))

    def test_active_swap_is_never_deleted(self):
        self.assertTrue(self.provision("1\n", "Filename Type\n{} file 1 0 -2\n")[0])

    def test_internal_disk_keeps_the_previous_path(self):
        exists, message = self.provision("0\n")
        self.assertTrue(exists)
        self.assertIn("hibernacao indisponivel", message)


if __name__ == "__main__":
    unittest.main()

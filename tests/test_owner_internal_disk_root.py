"""A copy on the machine's own disk and the spare stick never swap roots."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/initramfs/root/init").read_text(encoding="utf-8")


class OwnerInternalDiskRootTests(unittest.TestCase):
    def discover(self, cmdline: str) -> str:
        start = INIT.index('case "$CMDLINE" in\n    *" ordax.root=internal "*)')
        end = INIT.index('case "$OWNER_DEVELOPMENT" in\n    1)\n        # Same 10s')
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary) / "block"
            devices = Path(temporary) / "devices"
            base.mkdir()
            for disk, removable, number in (("mmcblk1", 0, 179), ("sdb", 1, 8)):
                parent = devices / disk
                parent.mkdir(parents=True)
                (parent / "removable").write_text(f"{removable}\n")
                (parent / "dev").write_text(f"{number}:0\n")
                for part in (1, 2):
                    name = f"{disk}p{part}" if disk.startswith("mmc") else f"{disk}{part}"
                    (parent / name).mkdir()
                    (parent / name / "partition").write_text(f"{part}\n")
                    (base / name).symlink_to(parent / name)
            script = INIT[start:end].replace("/sys/class/block", str(base))
            run = subprocess.run(
                ["sh", "-c", f'''
CMDLINE=" {cmdline} "
blkid() {{ case "$1" in *1) echo 'LABEL="ORDAX-ESP"' ;; *) echo 'LABEL="ORDAX"' ;; esac; }}
probe_read_only_filesystem() {{ return 0; }}
{script}
discover_owner_development_device
echo "$ORDAX_DEVICE_MATCHES $ORDAX_DEVICE"'''],
                check=True, capture_output=True, text=True)
        return run.stdout.strip()

    def test_each_boot_entry_finds_only_its_own_medium(self) -> None:
        self.assertEqual(self.discover("quiet"), "1 /dev/sdb2")
        self.assertEqual(self.discover("quiet ordax.root=internal noresume"), "1 /dev/mmcblk1p2")


if __name__ == "__main__":
    unittest.main()

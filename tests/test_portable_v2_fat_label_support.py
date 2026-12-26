from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
BUILDER = (ROOT / "bootstrap/initramfs/build.py").read_text(encoding="utf-8")
PORTABLE_INIT = (ROOT / "bootstrap/initramfs/portable_init.sh").read_text(encoding="utf-8")


class PortableV2FatLabelSupportTests(unittest.TestCase):
    def test_fixed_initramfs_can_identify_fat32_esp_label(self):
        self.assertIn('"CONFIG_BLKID": "y"', BUILDER)
        self.assertIn('"CONFIG_FEATURE_VOLUMEID_FAT": "y"', BUILDER)
        self.assertIn('blkid "$device"', PORTABLE_INIT)
        self.assertIn('LABEL="ORDAX-ESP"', PORTABLE_INIT)
        self.assertIn('resolve_portable_devices /sys/block /dev', PORTABLE_INIT)

    def test_portable_data_label_support_remains_present(self):
        self.assertIn('"CONFIG_FEATURE_VOLUMEID_EXFAT": "y"', BUILDER)
        self.assertIn('LABEL="ORDAX-DATA"', PORTABLE_INIT)
        self.assertIn('resolve_portable_devices /sys/block /dev', PORTABLE_INIT)


if __name__ == "__main__":
    unittest.main()

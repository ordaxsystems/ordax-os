#!/usr/bin/env python3
"""Driver+firmware pairing contract for the wider kernel network set.

Every network driver added to the kernel fragment must be paired, in the
same change, with either a proven Buildroot firmware selection in the
Wi-Fi hardware fragment or an explicit, named pending marker there.
Guessing a BR2_PACKAGE_LINUX_FIRMWARE_* option is forbidden:
verify_resolved_config fails the base build on any fragment line the
pinned Buildroot drops.
"""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
KERNEL = (ROOT / "bootstrap/kernel/config/ordax.fragment").read_text(encoding="utf-8")
FIRMWARE = (
    ROOT / "bootstrap/independent-base/configs/wifi-hardware.fragment"
).read_text(encoding="utf-8")


class KernelNetworkDriverFirmwareContractTest(unittest.TestCase):
    def test_ethernet_first_acquisition_drivers_are_builtin(self):
        # Built in (=y), not modules: DHCP must work before module
        # selection/coldplug, and neither driver requires firmware.
        for selector in ("CONFIG_R8169=y", "CONFIG_USB_RTL8152=y"):
            self.assertIn(selector + "\n", KERNEL, selector)
        self.assertIn("need no mandatory firmware", FIRMWARE)

    def test_wifi_modules_pair_with_firmware_fragment(self):
        # selector -> firmware fragment evidence (selection or pending note)
        pairing = {
            "CONFIG_MT76x0U=m": "mediatek/mt7610u.bin",
            "CONFIG_MT76x0E=m": "mediatek/mt7610e.bin",
            "CONFIG_MT7921E=m": "WIFI_RAM_CODE_MT7961_1.bin",
            "CONFIG_MT7921U=m": "WIFI_RAM_CODE_MT7961_1.bin",
            "CONFIG_RTW88=m": "rtw88/rtw*_fw.bin",
            "CONFIG_RTW88_8822BU=m": "rtw88/rtw*_fw.bin",
            "CONFIG_RTW88_8821CU=m": "rtw88/rtw*_fw.bin",
            "CONFIG_RTW88_8723DU=m": "rtw88/rtw*_fw.bin",
            "CONFIG_RTW88_8822CE=m": "rtw88/rtw*_fw.bin",
            "CONFIG_RTW88_8821CE=m": "rtw88/rtw*_fw.bin",
            "CONFIG_ATH10K_PCI=m": "ath10k QCA9377/QCA988X",
            "CONFIG_BRCMFMAC=m": "brcm/brcmfmac43",
            "CONFIG_RTW89_8852AE=m": "rtw89/rtw*.bin",
            "CONFIG_RTW89_8852BE=m": "rtw89/rtw*.bin",
            "CONFIG_RTW89_8852CE=m": "rtw89/rtw*.bin",
        }
        for selector, firmware_evidence in pairing.items():
            self.assertIn(selector + "\n", KERNEL, selector)
            self.assertIn(firmware_evidence, FIRMWARE, selector)

    def test_no_unproven_firmware_option_is_guessed(self):
        # Only firmware options already proven by CI builds of this
        # fragment may appear as selections; new families stay as
        # documented pending notes until checked against the pinned
        # Buildroot package/linux-firmware/Config.in.
        proven = {
            "BR2_PACKAGE_LINUX_FIRMWARE=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_ATHEROS_7010=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_ATHEROS_9271=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT76X2E=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT7921=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT7922=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_81XX=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_87XX=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_88XX=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_RTW88=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_ATHEROS_10K_QCA9377=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_ATHEROS_10K_QCA998X=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_BRCM_BCM43XX=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_BRCM_BCM43XXX=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_BRCM_BCM4366B1=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_BRCM_BCM4366C0=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_RTW89=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_IBT=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT7921_BT=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_87XX_BT=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_88XX_BT=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_AMDGPU=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RADEON=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_INTEL_SST_DSP=y",
        }
        selections = {
            line.strip()
            for line in FIRMWARE.splitlines()
            if line.strip().startswith("BR2_PACKAGE_LINUX_FIRMWARE")
            and line.strip().endswith("=y")
            and "IWLWIFI" not in line
        }
        self.assertEqual(selections, proven)
        self.assertIn("no symbol is", FIRMWARE)

    def test_wpa3_and_mt7610_decision(self):
        # WPA3/SAE is an explicit selection, not a wpa_supplicant default.
        self.assertIn("BR2_PACKAGE_WPA_SUPPLICANT_WPA3=y\n", FIRMWARE)
        # MT7610: no proven Buildroot option, so no guessed selection; the
        # blob is vendored verbatim with pinned hash + licence instead.
        self.assertIn("vendored verbatim", FIRMWARE)
        import hashlib, json
        prov = json.loads((ROOT / "bootstrap/independent-base/firmware/mediatek/mt7610e.provenance.json").read_text())
        for entry in prov["files"]:
            blob = ROOT / "bootstrap/independent-base/firmware" / entry["file"]
            self.assertEqual(hashlib.sha256(blob.read_bytes()).hexdigest(), entry["sha256"])
            self.assertEqual(blob.stat().st_size, entry["size"])
        self.assertTrue((ROOT / "bootstrap/independent-base/firmware/LICENCE.mediatek").is_file())
        post = (ROOT / "bootstrap/independent-base/post-build.sh").read_text()
        self.assertLess(post.index("mt7610e.bin"), post.index("firmware_policy.py\" \"$firmware_action\""))
        self.assertIn("mt7610u.bin", post)
        self.assertNotIn("BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT7610", FIRMWARE)
        self.assertNotIn("BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT76X0", FIRMWARE)


if __name__ == "__main__":
    unittest.main()

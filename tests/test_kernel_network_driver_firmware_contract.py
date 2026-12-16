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
        for selector in ("CONFIG_R8169=y", "CONFIG_USB_RTL8152=y", "CONFIG_IGB=y", "CONFIG_IGC=y", "CONFIG_IXGBE=y", "CONFIG_ALX=y", "CONFIG_SKY2=y", "CONFIG_FORCEDETH=y", "CONFIG_TIGON3=y", "CONFIG_AQTION=y", "CONFIG_USB_NET_AX88179_178A=y", "CONFIG_USB_NET_SMSC95XX=y", "CONFIG_USB_LAN78XX=y", "CONFIG_USB_NET_CDC_MBIM=y",
            # VM/cloud wired NICs and the remaining USB tether dialects:
            # built in so first-acquisition DHCP works in a guest and on
            # EEM/iPhone tethering, none of them needs firmware.
            "CONFIG_VIRTIO_NET=y", "CONFIG_USB_NET_CDC_EEM=y", "CONFIG_USB_IPHETH=y", "CONFIG_ENA_ETHERNET=y"):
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
            "CONFIG_ATH10K_PCI=m": "ath10k QCA9377/QCA988X/QCA6174",
            "CONFIG_BRCMFMAC=m": "brcm/brcmfmac43",
            "CONFIG_RTW89_8852AE=m": "rtw89/rtw*.bin",
            "CONFIG_RTW89_8852BE=m": "rtw89/rtw*.bin",
            "CONFIG_RTW89_8852CE=m": "rtw89/rtw*.bin",
            "CONFIG_MT76x2E=m": "MEDIATEK_MT76X2E",
            "CONFIG_ATH9K=m": "ATH9K needs no firmware",
            "CONFIG_ATH11K_PCI=m": "ath11k WCN6855",
            "CONFIG_RTL8192CE=m": "rtlwifi/rtl8192c",
            "CONFIG_RTL8188EE=m": "rtl8188e",
            "CONFIG_RTL8723BE=m": "rtl8723b",
            "CONFIG_RTL8821AE=m": "rtl8821ae",
            "CONFIG_RTW88_8822BE=m": "rtw88/rtw*_fw.bin",
            "CONFIG_RTW88_8822CU=m": "rtw88/rtw*_fw.bin",
            "CONFIG_RTW88_8723DE=m": "rtw88/rtw*_fw.bin",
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
            "BR2_PACKAGE_LINUX_FIRMWARE_QUALCOMM_6174=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_ATHEROS_11K_WCN6855=y",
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
            "BR2_PACKAGE_LINUX_FIRMWARE_I915=y",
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

    def test_wcn6855_hw21_covered_by_pinned_whence_links(self):
        # hw2.1 is NOT vendored and gets no symbol of its own: the
        # fragment must keep documenting that the pinned release ships
        # every hw2.1 name as a WHENCE Link: to the hw2.0 file and the
        # pinned package installs those links, so nobody re-vendors
        # what the package already provides. The functional pin (the
        # coverage receipt binds the hw2.1 names; the Owner prune keeps
        # the aliases) lives in test_firmware_policy_neutral.py.
        self.assertIn("every ath11k/WCN6855/hw2.1 name is a WHENCE", FIRMWARE)
        self.assertIn("BR2_PACKAGE_LINUX_FIRMWARE_ATHEROS_11K_WCN6855=y\n", FIRMWARE)


if __name__ == "__main__":
    unittest.main()

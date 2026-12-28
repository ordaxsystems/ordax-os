#!/usr/bin/env python3
"""P1 hardware: audio/BT/webcam/GPU + ath10k/brcmfmac/rtw89.

Symbols verified against pinned Linux 6.6.158 Kconfig and pinned
Buildroot 2026.08 package Config.in files (sha256 in source.json);
no guessed symbol may enter. Physical proof stays pending/not-claimed.
"""
import json
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[1]
K=(ROOT/"bootstrap/kernel/config/ordax.fragment").read_text()
F=(ROOT/"bootstrap/independent-base/configs/wifi-hardware.fragment").read_text()
S=(ROOT/"bootstrap/surface-runtime/configs/ordax_surface_defconfig").read_text()
M=json.loads((ROOT/"docs/contracts/hardware-support-matrix.json").read_text())
class P1(unittest.TestCase):
 def test_kernel_modules(self):
  for s in "CONFIG_ATH10K=m CONFIG_ATH10K_PCI=m CONFIG_BRCMFMAC=m CONFIG_BRCMFMAC_PCIE=y CONFIG_BRCMFMAC_USB=y CONFIG_RTW89=m CONFIG_RTW89_8852AE=m CONFIG_RTW89_8852BE=m CONFIG_RTW89_8852CE=m CONFIG_SND=m CONFIG_SND_HDA_INTEL=m CONFIG_SND_USB_AUDIO=m CONFIG_BT=m CONFIG_BT_HCIBTUSB=m CONFIG_BT_HCIBTUSB_RTL=y CONFIG_BT_HCIBTUSB_MTK=y CONFIG_BT_HCIBTUSB_BCM=y CONFIG_MEDIA_SUPPORT=m CONFIG_MEDIA_USB_SUPPORT=y CONFIG_USB_VIDEO_CLASS=m CONFIG_DRM_AMDGPU=m CONFIG_DRM_RADEON=m CONFIG_DRM_NOUVEAU=m".split():
   self.assertIn(s+"\n",K,s)
  # Promptless tristates cannot be requested directly: olddefconfig drops
  # them unless a selector picks them (BT_MTK rejected, run 48948815158).
  for s in "CONFIG_BT_RTL CONFIG_BT_MTK CONFIG_BT_BCM".split():
   self.assertNotIn("\n"+s+"=",K,s)
 def test_firmware_selections(self):
  for s in "ATHEROS_10K_QCA9377 ATHEROS_10K_QCA998X QUALCOMM_6174 BRCM_BCM43XX BRCM_BCM43XXX RTL_RTW89 IBT MEDIATEK_MT7921_BT RTL_87XX_BT RTL_88XX_BT AMDGPU RADEON INTEL_SST_DSP".split():
   self.assertIn(f"BR2_PACKAGE_LINUX_FIRMWARE_{s}=y\n",F,s)
  self.assertIn("Nouveau GSP firmware is not selected",K)
 def test_userspace_and_matrix(self):
  # AMD/NVIDIA userspace lives in the full profile layer; basic audio,
  # webcam and the Bluetooth client are in the runtime (2026-12-28).
  for s in "BR2_PACKAGE_ALSA_UTILS=y BR2_PACKAGE_BLUEZ5_UTILS_CLIENT=y BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_V4L2=y".split():
   self.assertIn(s+"\n",S,s)
  for s in "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_RADEONSI=y BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_NOUVEAU=y BR2_PACKAGE_PIPEWIRE_V4L2=y".split():
   self.assertNotIn(s+"\n",S,s)
  opt={i["id"]:i for i in M["optional_observed_capabilities"]}
  for id_ in ("audio","bluetooth","webcam","amd-nvidia-gpu-basic"):
   self.assertEqual(opt[id_]["physical_status"],"pending")
   for req in opt[id_]["kernel_requirements"]: self.assertIn(req,K)
  not_claimed={i["id"] for i in M["not_claimed_for_mvp"]}
  self.assertTrue({"audio","bluetooth","webcam","amd-or-nvidia-accelerated-graphics"}<=not_claimed)
if __name__=="__main__": unittest.main()

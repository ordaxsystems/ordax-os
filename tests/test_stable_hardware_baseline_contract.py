import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "docs" / "contracts" / "hardware-support-matrix.json"
SOURCE = ROOT / "bootstrap" / "stable-base" / "source.json"
INIT = ROOT / "bootstrap" / "stable-base" / "ordax-stable-init"
KERNEL = ROOT / "bootstrap" / "kernel" / "config" / "ordax.fragment"


class StableHardwareBaselineContractTests(unittest.TestCase):
    def load_json(self, path: Path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_wifi_baseline_is_exactly_synchronized_across_policy_and_runtime(self):
        matrix = self.load_json(MATRIX)
        source = self.load_json(SOURCE)
        init = INIT.read_text(encoding="utf-8")

        wifi = next(
            item for item in matrix["required_mvp_capabilities"]
            if item["id"] == "wifi-after-base-start"
        )
        expected_modules = wifi["module_basenames"]
        self.assertTrue(set(expected_modules).issubset(source["kernel_modules"]["required_basenames"]))
        self.assertEqual(
            source["kernel_modules"]["coldplug_entrypoints"],
            wifi["coldplug_entrypoints"],
        )
        self.assertTrue(
            set(wifi["coldplug_entrypoints"]).issubset(expected_modules),
        )

        coldplug_match = re.search(
            r"for module in ([^;]+); do",
            init,
        )
        self.assertIsNotNone(coldplug_match)
        coldplug_modules = coldplug_match.group(1).split()
        self.assertEqual(coldplug_modules, wifi["coldplug_entrypoints"])
        self.assertIn("iwlmvm", expected_modules)
        self.assertNotIn("iwlmvm", coldplug_modules)

        fragment = (ROOT / "bootstrap/independent-base/configs/wifi-hardware.fragment").read_text(encoding="utf-8")
        for flag in (
            "BR2_PACKAGE_LINUX_FIRMWARE=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_IWLWIFI_22000=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_RTL_81XX=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_MEDIATEK_MT76X2E=y",
            "BR2_PACKAGE_LINUX_FIRMWARE_ATHEROS_9271=y",
        ):
            self.assertIn(flag, fragment)

    def test_wifi_baseline_modules_are_modular_not_boot_critical_builtins(self):
        matrix = self.load_json(MATRIX)
        kernel = KERNEL.read_text(encoding="utf-8")
        wifi = next(
            item for item in matrix["required_mvp_capabilities"]
            if item["id"] == "wifi-after-base-start"
        )
        config_by_module = {
            "iwlwifi": "CONFIG_IWLWIFI=m",
            "iwlmvm": "CONFIG_IWLMVM=m",
            "rtl8xxxu": "CONFIG_RTL8XXXU=m",
            "mt76x2u": "CONFIG_MT76x2U=m",
            "ath9k_htc": "CONFIG_ATH9K_HTC=m",
            "mt76x0u": "CONFIG_MT76x0U=m",
            "mt76x0e": "CONFIG_MT76x0E=m",
            "mt7921e": "CONFIG_MT7921E=m",
            "mt7921u": "CONFIG_MT7921U=m",
            "rtw88_8822bu": "CONFIG_RTW88_8822BU=m",
            "rtw88_8821cu": "CONFIG_RTW88_8821CU=m",
            "rtw88_8723du": "CONFIG_RTW88_8723DU=m",
            "rtw88_8822ce": "CONFIG_RTW88_8822CE=m",
            "rtw88_8821ce": "CONFIG_RTW88_8821CE=m",
            "ath10k_pci": "CONFIG_ATH10K_PCI=m",
            "brcmfmac": "CONFIG_BRCMFMAC=m",
            "rtw89_8851be": "CONFIG_RTW89_8851BE=m",
            "rtw89_8852ae": "CONFIG_RTW89_8852AE=m",
            "rtw89_8852be": "CONFIG_RTW89_8852BE=m",
            "rtw89_8852ce": "CONFIG_RTW89_8852CE=m",
            "mt76x2e": "CONFIG_MT76x2E=m",
            "ath9k": "CONFIG_ATH9K=m",
            "ath11k_pci": "CONFIG_ATH11K_PCI=m",
            "rtl8192ce": "CONFIG_RTL8192CE=m",
            "rtl8192se": "CONFIG_RTL8192SE=m",
            "rtl8192de": "CONFIG_RTL8192DE=m",
            "rtl8188ee": "CONFIG_RTL8188EE=m",
            "rtl8723be": "CONFIG_RTL8723BE=m",
            "rtl8821ae": "CONFIG_RTL8821AE=m",
            "rtw88_8822be": "CONFIG_RTW88_8822BE=m",
            "rtw88_8822cu": "CONFIG_RTW88_8822CU=m",
            "rtw88_8723de": "CONFIG_RTW88_8723DE=m",
        }
        self.assertEqual(set(config_by_module), set(wifi["module_basenames"]))
        for module in wifi["module_basenames"]:
            self.assertIn(config_by_module[module], kernel)

    def test_hardware_extension_policy_prevents_silent_baseline_bloat(self):
        matrix = self.load_json(MATRIX)
        extension = matrix["extension_policy"]
        self.assertEqual(extension["strategy"], "small-baseline-plus-signed-hardware-packs")
        self.assertFalse(extension["activation_enabled"])
        self.assertTrue(extension["exact_modalias_match_required"])
        self.assertTrue(extension["exact_kernel_abi_match_required"])
        self.assertTrue(extension["signed_component_slot_required"])
        self.assertTrue(extension["known_good_and_rollback_required"])
        self.assertFalse(extension["driver_pack_presence_is_support_claim"])

    def test_stable_init_failure_policy_keeps_pid1_alive(self):
        text = INIT.read_text(encoding="utf-8")
        function = text.split("fail() {", 1)[1].split("\n}\n", 1)[0]
        self.assertNotIn("exit 1", function)
        self.assertIn("while :; do", function)
        self.assertIn("PID1 remains alive", function)
        self.assertIn("trap pid1_exit_guard EXIT", text)
        self.assertNotIn("exec /bin/busybox sh", function)

    @unittest.skipIf(os.name == "nt", "PID1 process simulation requires POSIX shell")
    def test_stable_init_pid1_survives_recovery_shell_exit(self):
        text = INIT.read_text(encoding="utf-8")
        function = text.split("fail() {", 1)[1].split("\n}\n", 1)[0]

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            busybox = root / "busybox"
            busybox.write_text(
                "#!/bin/sh\n"
                "case \"$1\" in\n"
                "  sleep) /bin/sleep \"$2\" ;;\n"
                "  sh) exit 0 ;;\n"
                "  *) exit 1 ;;\n"
                "esac\n",
                encoding="utf-8",
            )
            busybox.chmod(0o755)
            function = function.replace("/bin/busybox", str(busybox))
            harness = root / "stable-init-pid1-test.sh"
            harness_text = "\n".join(
                [
                    "#!/bin/sh",
                    "set -eu",
                    "fail() {",
                    function,
                    "}",
                    "fail 'test failure'",
                ]
            ) + "\n"
            harness.write_text(harness_text, encoding="utf-8")
            process = subprocess.Popen(
                ["/bin/sh", str(harness)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
            try:
                with self.assertRaises(subprocess.TimeoutExpired):
                    process.wait(timeout=2.5)
                self.assertIsNone(process.poll(), "Stable Init PID1 exited after recovery shell returned")
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                process.communicate(timeout=2)

    def test_stable_base_size_and_buildroot_only_source_remain_fail_closed(self):
        source = self.load_json(SOURCE)
        self.assertLessEqual(source["rootfs"]["maximum_unique_regular_bytes"], 256 * 1024 * 1024)
        self.assertEqual(source["base_producer"]["entrypoint"], "bootstrap/independent-base/build.py")
        self.assertEqual(source["base_producer"]["profile"], "stable-mvp")
        self.assertFalse(source["base_producer"]["package_manager_in_runtime_allowed"])
        self.assertFalse(source["base_producer"]["signed_release_equivalence_proven"])
        self.assertNotIn("apk_package_lock", source)


if __name__ == "__main__":
    unittest.main()

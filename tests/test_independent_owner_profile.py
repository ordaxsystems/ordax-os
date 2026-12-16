from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "bootstrap" / "independent-base"
SOURCE = BASE / "source.json"
FRAGMENT = BASE / "configs" / "owner-development.fragment"
WIFI_FRAGMENT = BASE / "configs" / "wifi-hardware.fragment"
OWNER_BUSYBOX_FRAGMENT = BASE / "configs" / "owner-development.busybox.fragment"
NETWORK_HELPER = ROOT / "bootstrap" / "dev-base" / "ordax-network"
POST_BUILD = BASE / "post-build.sh"
BUILD = BASE / "build.py"
OWNER_BUSYBOX_CONFIG = (
    'BR2_PACKAGE_BUSYBOX_CONFIG_FRAGMENT_FILES="$(BR2_EXTERNAL_ORDAX_MINIMAL_PATH)/configs/'
    'portable-handoff.busybox.fragment $(BR2_EXTERNAL_ORDAX_MINIMAL_PATH)/configs/'
    'owner-development.busybox.fragment"'
)


class IndependentOwnerDevelopmentProfileTests(unittest.TestCase):
    def test_profile_is_registered_under_single_independent_base_owner(self) -> None:
        source = json.loads(SOURCE.read_text(encoding="utf-8"))
        profiles = source.get("profiles")
        self.assertIsInstance(profiles, dict)
        self.assertEqual(set(profiles), {"minimal", "owner-development", "stable-mvp"})
        self.assertEqual(
            profiles["minimal"]["defconfig"],
            "bootstrap/independent-base/configs/ordax_minimal_defconfig",
        )
        owner = profiles["owner-development"]
        self.assertEqual(owner["defconfig"], profiles["minimal"]["defconfig"])
        self.assertEqual(
            owner["fragment"],
            "bootstrap/independent-base/configs/owner-development.fragment",
        )
        self.assertEqual(owner["purpose"], "owner-development-parity-without-alpine")
        self.assertEqual(owner["shared_fragment"], "bootstrap/independent-base/configs/wifi-hardware.fragment")
        stable = profiles["stable-mvp"]
        self.assertEqual(stable["defconfig"], profiles["minimal"]["defconfig"])
        self.assertEqual(stable["fragment"], owner["shared_fragment"])
        self.assertNotIn("shared_fragment", stable)

    def test_owner_profile_declares_userspace_busybox_and_firmware_provider(self) -> None:
        owner_lines = {
            line.strip() for line in FRAGMENT.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        wifi_lines = {
            line.strip() for line in WIFI_FRAGMENT.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        self.assertEqual(owner_lines, {
            "BR2_PACKAGE_GIT=y",
            # WireGuard owner tunnel closure (wg-quick needs bash,
            # bash needs SHOW_OTHERS, default-route mode needs iptables).
            "BR2_PACKAGE_BUSYBOX_SHOW_OTHERS=y",
            "BR2_PACKAGE_BASH=y",
            "BR2_PACKAGE_WIREGUARD_TOOLS=y",
            "BR2_PACKAGE_IPTABLES=y",
            # Boot splash userspace (owner-development only): zstd
            # decompresses the cinematic frames and aplay plays the
            # boot audio staged by boot-splash-stage.sh.
            "BR2_PACKAGE_ZSTD=y",
            "BR2_PACKAGE_ALSA_UTILS=y",
            "BR2_PACKAGE_ALSA_UTILS_APLAY=y",
            # Field hardware identification (lspci) for install-day and
            # support diagnosis; no hard dependency in this profile
            # (zlib arrives with Git). usbutils is unselectable here:
            # libudev has no provider under BR2_STATIC_LIBS.
            "BR2_PACKAGE_PCIUTILS=y",
            OWNER_BUSYBOX_CONFIG,
        })
        required_wifi = {
            "BR2_PACKAGE_CA_CERTIFICATES=y",
            "BR2_PACKAGE_IW=y",
            "BR2_PACKAGE_WIRELESS_REGDB=y",
            "BR2_PACKAGE_WPA_SUPPLICANT=y",
            "BR2_PACKAGE_WPA_SUPPLICANT_PASSPHRASE=y",
            "BR2_PACKAGE_WPA_SUPPLICANT_CLI=y",
            "BR2_PACKAGE_WPA_SUPPLICANT_WPA3=y",
        }
        self.assertTrue(required_wifi.issubset(wifi_lines))
        firmware = wifi_lines - required_wifi
        self.assertIn("BR2_PACKAGE_LINUX_FIRMWARE=y", firmware)
        self.assertGreater(len(firmware), 1)
        self.assertTrue(all(option.startswith("BR2_PACKAGE_LINUX_FIRMWARE") for option in firmware))
        self.assertFalse(owner_lines & wifi_lines, "hardware options must have one declaration")
        for fragment in (FRAGMENT, WIFI_FRAGMENT):
            content = fragment.read_text(encoding="utf-8").lower()
            self.assertNotIn("apk", content)
            self.assertNotIn("alpine", content)

    def test_stable_profile_reuses_hardware_authority_without_dev_git(self) -> None:
        spec = importlib.util.spec_from_file_location("ordax_stable_kconfig_under_test", BUILD)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = json.loads(SOURCE.read_text(encoding="utf-8"))
        stable = module.profile_inputs(source, "stable-mvp")
        self.assertEqual(stable["fragment"], WIFI_FRAGMENT)
        self.assertIsNone(stable["shared_fragment"])
        self.assertIsNone(stable["owner_busybox_fragment"])
        self.assertIn("BR2_PACKAGE_WPA_SUPPLICANT=y", stable["fragment_config"])
        self.assertNotIn("BR2_PACKAGE_GIT=y", stable["fragment_config"])

    def test_owner_busybox_fragment_adds_only_required_dev_transport_and_diagnostics(self) -> None:
        lines = [
            line.strip()
            for line in OWNER_BUSYBOX_FRAGMENT.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        # ntpd/wget/mv/rm are shared-profile applets (Surface, telemetry
        # and DHCP run on stable too) and live in the portable fragment.
        # Full Owner closure pinned explicitly; exact set is enforced
        # against the inventory in test_owner_rootfs_capabilities.
        self.assertTrue({"CONFIG_NSLOOKUP=y", "CONFIG_BLKID=y",
                         "CONFIG_FEATURE_VOLUMEID_EXFAT=y", "CONFIG_PRINTF=y",
                         "CONFIG_AWK=y", "CONFIG_READLINK=y", "CONFIG_RFKILL=y",
                         "CONFIG_BASE64=y", "CONFIG_RMDIR=y"}.issubset(lines))
        self.assertEqual(len(lines), len(set(lines)))
        self.assertNotIn("CONFIG_TIMEOUT=y", lines)
        self.assertNotIn("CONFIG_NTPD=y", lines)
        self.assertNotIn("CONFIG_WGET=y", lines)
        self.assertNotIn("CONFIG_IP=y", lines)

    def test_owner_busybox_clock_capability_has_a_real_runtime_consumer(self) -> None:
        helper = NETWORK_HELPER.read_text(encoding="utf-8")
        self.assertIn("/bin/busybox ntpd -q -n", helper)
        self.assertIn("CLOCK_SYNC_TIMEOUT", helper)
        self.assertIn("probe_dns() {", helper)
        self.assertIn("probe_https() {", helper)
        self.assertIn("probe_git_remote() {", helper)
        self.assertIn('write_network_status ready "$iface"', helper)
    def test_owner_wifi_cli_capability_has_a_real_runtime_consumer(self) -> None:
        helper = NETWORK_HELPER.read_text(encoding="utf-8")
        self.assertIn("for tool in iw wpa_supplicant wpa_cli wpa_passphrase", helper)
        fragment = WIFI_FRAGMENT.read_text(encoding="utf-8")
        self.assertIn("BR2_PACKAGE_WPA_SUPPLICANT_CLI=y", fragment)
        builder = BUILD.read_text(encoding="utf-8")
        self.assertIn('"usr/sbin/wpa_cli": None', builder)

    def test_owner_init_routes_printf_to_verified_busybox_applet(self) -> None:
        init = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(encoding="utf-8")
        self.assertNotIn('/bin/busybox printf "$@"', init)
        initramfs_builder = (ROOT / "bootstrap/initramfs/build.py").read_text(encoding="utf-8")
        self.assertIn('"CONFIG_ASH_PRINTF": "y"', initramfs_builder)
        builder = BUILD.read_text(encoding="utf-8")
        self.assertIn('run(busybox, "printf", "%s", "ordax-printf-proof")', builder)

    def test_owner_rootfs_slot_validation_accepts_only_in_tree_executable_symlinks(self) -> None:
        init = (ROOT / "bootstrap/dev-base/ordax-dev-init").read_text(encoding="utf-8")
        self.assertIn('link=$(/bin/busybox readlink "$path"', init)
        self.assertIn('bin/sh:busybox) path=$root/bin/busybox', init)
        # The init is stricter than a generic in-tree resolution: the only
        # allowed link is bin/sh -> busybox, rewritten to the in-tree
        # busybox path, and every required executable must then be a
        # regular, non-symlink, executable file.
        self.assertIn('if [ ! -f "$path" ] || [ -L "$path" ] || [ ! -x "$path" ]; then', init)
        self.assertIn('required rootfs executable has forbidden symlink', init)
        self.assertNotIn('readlink -f "$root/$required"', init)
        self.assertNotIn('[ -x "$root/$required" ] && [ ! -L "$root/$required" ]', init)

    def test_owner_target_verifies_runtime_busybox_command_closure(self) -> None:
        builder = BUILD.read_text(encoding="utf-8")
        for applet in (
            "awk", "date", "df", "dirname", "head", "killall", "mv", "ntpd",
            "pivot_root", "reboot", "rm", "sed", "setsid", "stty", "tail",
            "test", "touch", "wc", "flock", "nslookup", "wget", "blkid", "printf",
        ):
            self.assertIn(f'"{applet}"', builder)

    def test_builder_validates_fragment_without_second_firmware_family_list(self) -> None:
        text = BUILD.read_text(encoding="utf-8")
        self.assertIn('OWNER_FIRMWARE_CONFIG_PREFIX = "BR2_PACKAGE_LINUX_FIRMWARE"', text)
        self.assertIn("validate_owner_fragment", text)
        self.assertIn("validate_wifi_hardware_fragment", text)
        self.assertIn('selected["shared_fragment_config"]', text)
        self.assertIn('selected["fragment_config"]', text)
        self.assertIn('OWNER_BUSYBOX_SYMBOLS = ("CONFIG_NSLOOKUP=y",', text)
        self.assertIn('"CONFIG_BASE64=y"', text)
        self.assertIn('"CONFIG_RFKILL=y"', text)
        self.assertIn('"CONFIG_IFCONFIG=y", "CONFIG_ROUTE=y", "CONFIG_UNAME=y")', text)
        self.assertIn("OWNER_BUSYBOX_FRAGMENT_CONFIG", text)
        self.assertNotIn("OWNER_FIRMWARE_CONFIG = (", text)
        self.assertNotIn("IWLWIFI_22000", text)
        self.assertNotIn("ATHEROS_9271", text)

    def test_post_build_uses_explicit_profile_instead_of_capability_guessing(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        self.assertIn("PROFILE=${2:-}", script)
        self.assertIn("minimal|owner-development", script)
        self.assertIn('if test "$PROFILE" = owner-development; then', script)
        self.assertIn("Unknown Independent Base profile", script)
        self.assertNotIn(
            'if test -x "$TARGET_DIR/usr/bin/git" || test -x "$TARGET_DIR/usr/sbin/wpa_supplicant"; then',
            script,
        )

    def test_post_build_reuses_canonical_dev_helpers_instead_of_copying_logic(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        for helper in (
            "ordax-network",
            "ordax-pull",
            "ordax-rollback",
            "ordax-run",
            "ordax-diagnose",
        ):
            self.assertIn(f'cp "$ROOT/bootstrap/dev-base/$helper"', script)
        self.assertIn(
            'cp "$ROOT/bootstrap/dev-base/ordax-dev-init" "$TARGET_DIR/sbin/ordax-dev-init"',
            script,
        )
        self.assertIn(
            'cp "$ROOT/bootstrap/recovery/entrypoint" "$TARGET_DIR/ordax/bootstrap/recovery/entrypoint"',
            script,
        )
        self.assertNotIn("apk add", script)
        self.assertNotIn("alpine_core.py", script)

    def test_owner_native_helpers_use_same_static_buildroot_toolchain(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        builder = BUILD.read_text(encoding="utf-8")
        consumer = (ROOT / "system/entrypoint").read_text(encoding="utf-8")
        for source, executable in (
            ("ordax_checkout_exchange", "ordax-checkout-exchange"),
            ("ordax_usb_mountattr", "ordax-usb-mountattr"),
        ):
            self.assertTrue((ROOT / f"bootstrap/dev-base/{source}.c").is_file())
            self.assertIn(f"{source}:{executable}", script)
            self.assertIn(f'"usr/local/bin/{executable}": None', builder)
        self.assertIn("ordax-usb-mountattr", consumer)
        self.assertIn('native_source="$ROOT/bootstrap/dev-base/$source_name.c"', script)
        self.assertIn('HOST_DIR', script)
        self.assertIn('x86_64-buildroot-linux-musl-gcc', script)
        self.assertIn('"$native_compiler" -static', script)
        self.assertIn('ordax-checkout-exchange" --abi', script)
        self.assertIn('prototype-ordax.checkout-exchange/1', script)
        self.assertNotIn('musl-gcc -static', script)
        self.assertIn('run(str(exchange), "--abi")', builder)
        self.assertIn('target unexpectedly contains Owner native helper', builder)

    def test_owner_helpers_are_fail_closed_on_complete_capability_set(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        for target in (
            "$TARGET_DIR/usr/bin/git",
            "$TARGET_DIR/usr/sbin/iw",
            "$TARGET_DIR/usr/sbin/wpa_supplicant",
            "$TARGET_DIR/usr/sbin/wpa_passphrase",
            "$TARGET_DIR/usr/sbin/wpa_cli",
        ):
            self.assertIn(target, script)
        self.assertIn("Owner/Development or Stable/MVP CA trust store is missing", script)
        # The signed upstream regulatory policy is required on both Base
        # profiles, never guessed or installed at runtime.
        self.assertIn("for regulatory_file in regulatory.db regulatory.db.p7s; do", script)
        self.assertIn('test -s "$TARGET_DIR/lib/firmware/$regulatory_file"', script)
        self.assertIn('test -L "$TARGET_DIR/lib/firmware/$regulatory_file"', script)
        self.assertIn("Missing signed wireless regulatory database", script)
        self.assertIn("Incomplete Owner/Development or Stable/MVP target capability set", script)
        self.assertIn("ORDAX_OWNER_DEVELOPMENT_PROFILE=YES", script)

    def test_owner_profile_requires_verified_kernel_component_inputs(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        for variable in (
            "ORDAX_HOST_PYTHON",
            "ORDAX_KERNEL_MODULES_ARCHIVE",
            "ORDAX_KERNEL_MODULES_RECEIPT",
        ):
            self.assertIn(f"${{{variable}:?{variable} is required}}", script)
        self.assertIn('bootstrap/kernel/module_archive.py" install-wifi', script)
        self.assertIn('--archive "$ORDAX_KERNEL_MODULES_ARCHIVE"', script)
        self.assertIn('--receipt "$ORDAX_KERNEL_MODULES_RECEIPT"', script)
        self.assertNotIn("bootstrap/kernel/build.py", script)

    def test_owner_profile_fails_without_firmware_coverage(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        self.assertIn("firmware_action=check", script)
        self.assertIn(
            'if test "$PROFILE" = owner-development; then\n'
            '        firmware_action=prune\n'
            '    fi',
            script,
        )
        self.assertIn('bootstrap/base/firmware_policy.py" "$firmware_action"', script)
        self.assertIn('--rootfs "$TARGET_DIR"', script)
        self.assertIn("firmware-coverage.json", script)
        self.assertIn("ORDAX_INDEPENDENT_OWNER", script)

    def test_owner_hardware_receipts_are_embedded_exactly(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        self.assertIn(
            'cp "$ORDAX_KERNEL_MODULES_RECEIPT" "$TARGET_DIR/etc/ordax/kernel-module-selection.json"',
            script,
        )
        self.assertIn(
            'cmp -s "$ORDAX_KERNEL_MODULES_RECEIPT" "$TARGET_DIR/etc/ordax/kernel-module-selection.json"',
            script,
        )
        self.assertIn(
            'cp "$ORDAX_FIRMWARE_COVERAGE_RECEIPT" "$TARGET_DIR/etc/ordax/firmware-coverage.json"',
            script,
        )
        self.assertIn(
            'cmp -s "$ORDAX_FIRMWARE_COVERAGE_RECEIPT" "$TARGET_DIR/etc/ordax/firmware-coverage.json"',
            script,
        )

    def test_minimal_profile_rejects_owner_capability_leakage(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        self.assertIn("Owner/Development capability leaked into minimal profile", script)
        self.assertIn('$TARGET_DIR/etc/ordax/owner-development', script)

    def test_runtime_package_managers_remain_forbidden(self) -> None:
        script = POST_BUILD.read_text(encoding="utf-8")
        for forbidden in ("apk", "opkg", "dpkg", "apt-get", "rpm"):
            self.assertIn(forbidden, script)
        self.assertIn("Runtime package manager or Alpine dependency unexpectedly present", script)

    def test_builder_must_own_profile_selection(self) -> None:
        text = BUILD.read_text(encoding="utf-8")
        self.assertIn("--profile", text)
        self.assertIn("owner-development", text)
        self.assertIn("BR2_ROOTFS_POST_SCRIPT_ARGS", text)



class IndependentStaticElfClosureTests(unittest.TestCase):
    """Test the real Buildroot candidate ELF gate, not a duplicated parser."""

    @staticmethod
    def builder():
        spec = importlib.util.spec_from_file_location("ordax_independent_static_builder", BUILD)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    @staticmethod
    def elf(elf_type=2, machine=62):
        data = bytearray(20)
        data[:7] = bytes.fromhex("7f454c46020101")
        data[16:18] = elf_type.to_bytes(2, "little")
        data[18:20] = machine.to_bytes(2, "little")
        return bytes(data)

    def exercise(self, payload, segments, dynamic):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "bin").mkdir()
            (root / "bin" / "ordax-product-agent").write_bytes(payload)
            with patch.object(builder, "run", side_effect=[segments, dynamic]) as calls:
                result = builder.verify_static_userspace_elf_closure(root)
            self.assertEqual(calls.call_count, 2)
            self.assertEqual(result["linkage"], "static")
            self.assertEqual(result["userspace_elf_files_examined"], 1)
            self.assertEqual(result["program_interpreters"], [])
            self.assertEqual(result["needed_libraries"], [])
            self.assertRegex(result["elf_manifest_sha256"], r"^[a-f0-9]{64}$")

    def test_static_elf_closure_with_no_needed_libraries_is_valid(self):
        self.exercise(self.elf(), "Program Headers:\n  LOAD", "No dynamic section")

    def test_dynamic_loader_is_rejected_even_without_needed_libraries(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "agent").write_bytes(self.elf())
            with patch.object(builder, "run",
                              return_value="INTERP Requesting program interpreter: /lib/ld-musl-x86_64.so.1"):
                with self.assertRaisesRegex(builder.BaseError, "dynamic ELF interpreter forbidden"):
                    builder.verify_static_userspace_elf_closure(root)

    def test_shared_libc_or_zlib_is_rejected(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "agent").write_bytes(self.elf())
            with patch.object(builder, "run", side_effect=[
                "Program Headers: LOAD", "0x00000001 (NEEDED) Shared library: [libz.so.1]"
            ]):
                with self.assertRaisesRegex(builder.BaseError, "dynamic ELF dependencies forbidden"):
                    builder.verify_static_userspace_elf_closure(root)

    def test_aarch64_is_not_silently_accepted_in_x86_64_base(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "agent").write_bytes(self.elf(machine=183))
            with patch.object(builder, "run") as calls:
                with self.assertRaisesRegex(builder.BaseError, "unexpected Independent Base ELF machine"):
                    builder.verify_static_userspace_elf_closure(root)
            calls.assert_not_called()

    def test_kernel_module_relocatable_is_not_treated_as_userspace_executable(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "module.ko").write_bytes(self.elf(elf_type=1))
            with patch.object(builder, "run") as calls:
                with self.assertRaisesRegex(builder.BaseError, "no executables"):
                    builder.verify_static_userspace_elf_closure(root)
            calls.assert_not_called()

    @staticmethod
    def device_firmware_elf():
        # ELF32 LSB ET_DYN for a non-host processor: the shape of a device
        # firmware image such as the ath11k WCN6855 amss.bin, which the
        # kernel copies into the radio SoC and no userspace loader reads.
        data = bytearray(20)
        data[:7] = bytes.fromhex("7f454c46010101")
        data[16:18] = (3).to_bytes(2, "little")
        data[18:20] = (40).to_bytes(2, "little")
        return bytes(data)

    def test_device_firmware_elf_is_not_userspace(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "bin").mkdir()
            (root / "bin" / "ordax-product-agent").write_bytes(self.elf())
            firmware = root / "lib" / "firmware" / "ath11k" / "WCN6855" / "hw2.0"
            firmware.mkdir(parents=True)
            (firmware / "amss.bin").write_bytes(self.device_firmware_elf())
            (firmware / "board-2.bin").write_bytes(b"QCA-ATH11K-BOARD")
            with patch.object(builder, "run", side_effect=[
                "Program Headers:\n  LOAD", "No dynamic section",
            ]) as calls:
                result = builder.verify_static_userspace_elf_closure(root)
            self.assertEqual(calls.call_count, 2)
            self.assertEqual(result["userspace_elf_files_examined"], 1)

    def test_merged_usr_firmware_spelling_is_also_device_firmware(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "bin").mkdir()
            (root / "bin" / "ordax-product-agent").write_bytes(self.elf())
            firmware = root / "usr" / "lib" / "firmware" / "ath11k" / "WCN6855" / "hw2.0"
            firmware.mkdir(parents=True)
            (firmware / "amss.bin").write_bytes(self.device_firmware_elf())
            with patch.object(builder, "run", side_effect=[
                "Program Headers:\n  LOAD", "No dynamic section",
            ]) as calls:
                result = builder.verify_static_userspace_elf_closure(root)
            self.assertEqual(calls.call_count, 2)
            self.assertEqual(result["userspace_elf_files_examined"], 1)

    def test_foreign_elf_outside_firmware_tree_is_still_rejected(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / "usr" / "lib").mkdir(parents=True)
            (root / "usr" / "lib" / "libforeign.so").write_bytes(self.device_firmware_elf())
            with patch.object(builder, "run") as calls:
                with self.assertRaisesRegex(builder.BaseError, "unsupported Independent Base ELF architecture"):
                    builder.verify_static_userspace_elf_closure(root)
            calls.assert_not_called()

    def test_firmware_only_tree_proves_no_userspace_executables(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            firmware = root / "lib" / "firmware" / "ath11k" / "WCN6855" / "hw2.0"
            firmware.mkdir(parents=True)
            (firmware / "amss.bin").write_bytes(self.device_firmware_elf())
            with patch.object(builder, "run") as calls:
                with self.assertRaisesRegex(builder.BaseError, "no executables"):
                    builder.verify_static_userspace_elf_closure(root)
            calls.assert_not_called()

    def test_build_and_verify_pin_static_closure_receipt(self):
        source = BUILD.read_text(encoding="utf-8")
        self.assertIn("userspace_elf_closure = verify_static_userspace_elf_closure(target)", source)
        self.assertIn('"independent_userspace_elf_closure": userspace_elf_closure', source)
        self.assertIn('elf_closure = report.get("independent_userspace_elf_closure")', source)



class OwnerBuildInputPreflightTests(unittest.TestCase):
    @staticmethod
    def builder():
        spec = importlib.util.spec_from_file_location("ordax_owner_build_input_preflight", BUILD)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_missing_owner_kernel_inputs_fail_before_buildroot(self):
        builder = self.builder()
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(builder.BaseError, "ORDAX_HOST_PYTHON"):
                builder.validate_owner_payload_environment(
                    "owner-development", {"version": "6.6.158"}
                )
            builder.validate_owner_payload_environment("minimal", {"version": "6.6.158"})

    def test_owner_kernel_receipts_and_version_must_be_bound(self):
        builder = self.builder()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "kernel-modules-6.6.158.tar"
            archive.write_bytes(b"verified at the producer boundary")
            environment = {
                "ORDAX_HOST_PYTHON": "/usr/bin/python3",
                "ORDAX_KERNEL_MODULES_ARCHIVE": str(archive),
                "ORDAX_KERNEL_MODULES_RECEIPT": str(root / "kernel-module-selection.json"),
                "ORDAX_FIRMWARE_COVERAGE_RECEIPT": str(root / "firmware-coverage.json"),
            }
            with patch.dict("os.environ", environment, clear=True):
                builder.validate_owner_payload_environment(
                    "owner-development", {"version": "6.6.158"}
                )
                with self.assertRaisesRegex(builder.BaseError, "exact canonical kernel"):
                    builder.validate_owner_payload_environment(
                        "owner-development", {"version": "6.6.159"}
                    )


if __name__ == "__main__":
    unittest.main()

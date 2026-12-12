"""ARM64 phase-2 image builders: cross kernel/initramfs/ESP + GPT image.

No cross toolchain is assumed here: these tests pin the contracts
(profile constants, refusal without explicit opt-in, loader entries,
PE/kernel header verification, GPT geometry, honest receipt) that
the dispatch workflow exercises for real.
"""

from __future__ import annotations

import gzip
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bootstrap/arch"))
import arch_profiles as arch  # noqa: E402
import arm64_image  # noqa: E402


def load_module(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_pe(machine: int) -> bytes:
    data = bytearray(512)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<H", data, 0x84, machine)
    return bytes(data)


def fake_kernel() -> bytes:
    data = bytearray(1024)
    data[56:60] = b"ARM\x64"
    return bytes(data)


class Arm64ImageTest(unittest.TestCase):
    def setUp(self):
        self.profile = arch.get_profile("arm64")

    def test_planned_arch_build_requires_explicit_opt_in(self):
        with self.assertRaises(arch.ArchError):
            arch.require_buildable("arm64", what="test")
        profile = arch.require_buildable(
            "arm64", what="test", allow_planned=True)
        self.assertEqual(profile["status"], "planned")
        self.assertEqual(
            arch.require_buildable("x86_64", what="test")["status"],
            "implemented")
        # Consumers still refuse planned outright.
        with self.assertRaises(arch.ArchError):
            arch.require_implemented("arm64", what="test")

    def test_profile_cross_constants(self):
        p = self.profile
        self.assertEqual(p["kernelImagePath"], "arch/arm64/boot/Image")
        self.assertEqual(p["crossCompilePrefix"], "aarch64-linux-gnu-")
        self.assertEqual(p["efiFallbackName"], "BOOTAA64.EFI")
        self.assertEqual(p["systemdBootName"], "systemd-bootaa64.efi")
        self.assertEqual(p["serialConsole"], "ttyAMA0")
        self.assertEqual(p["uapiArch"], "arm64")

    def test_loader_entries_serial_first_ttyama0(self):
        entries = arm64_image.loader_entries(self.profile)
        normal = entries["loader/entries/ordax-arm64.conf"]
        self.assertIn("console=ttyAMA0,115200n8 console=tty0", normal)
        self.assertNotIn("ttyS0", normal)
        self.assertIn("BOOTAA64.EFI",
                      " ".join(arm64_image.esp_layout(self.profile)))

    def test_esp_directories_unique_shallowest_first(self):
        # Regression: assemble() ran plain `mmd ::EFI/BOOT` before
        # ::EFI existed and repeated loader/entries + ordax, so mmd
        # failed and the proof image never assembled in CI.
        directories = arm64_image.esp_directories(self.profile)
        self.assertEqual(len(directories), len(set(directories)))
        self.assertEqual(
            set(directories),
            {"EFI/BOOT", "EFI/systemd", "loader", "loader/entries",
             "ordax"})
        depths = [d.count("/") for d in directories]
        self.assertEqual(depths, sorted(depths))
        source = (ROOT / "bootstrap/arch/arm64_image.py").read_text(
            encoding="utf-8")
        self.assertIn('"mmd", "-p"', source)

    def test_pe_machine_out_of_bounds_is_named_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            boot = Path(tmp) / "systemd-bootaa64.efi"
            data = bytearray(512)
            data[:2] = b"MZ"
            struct.pack_into("<I", data, 0x3C, 0xFFFFFFF0)
            boot.write_bytes(bytes(data))
            with self.assertRaises(arm64_image.ImageError):
                arm64_image.pe_machine(boot)

    def test_verify_inputs_rejects_wrong_arch_bootloader(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kernel = root / "vmlinuz"
            kernel.write_bytes(fake_kernel())
            initrd = root / "initrd.gz"
            initrd.write_bytes(gzip.compress(b"cpio"))
            x64 = root / "systemd-bootaa64.efi"
            x64.write_bytes(fake_pe(0x8664))
            with self.assertRaises(arm64_image.ImageError):
                arm64_image.verify_inputs(
                    self.profile, kernel, initrd, x64)
            x64.write_bytes(fake_pe(0xAA64))
            inputs = arm64_image.verify_inputs(
                self.profile, kernel, initrd, x64)
            self.assertIn("systemd-bootaa64.efi", inputs)

    def test_verify_inputs_rejects_x86_kernel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kernel = root / "vmlinuz"
            kernel.write_bytes(b"\0" * 1024)
            initrd = root / "initrd.gz"
            initrd.write_bytes(gzip.compress(b"cpio"))
            boot = root / "systemd-bootaa64.efi"
            boot.write_bytes(fake_pe(0xAA64))
            with self.assertRaises(arm64_image.ImageError):
                arm64_image.verify_inputs(
                    self.profile, kernel, initrd, boot)

    def test_gpt_geometry_and_honest_receipt(self):
        # Build a minimal GPT by hand at the canonical geometry and
        # prove parse_gpt + verify reject overclaiming receipts.
        import uuid as uuidlib
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "img"
            with image.open("wb") as handle:
                handle.truncate(arm64_image.TOTAL_SECTORS * 512)
                header = bytearray(512)
                header[:8] = b"EFI PART"
                struct.pack_into("<QII", header, 72, 2, 128, 128)
                handle.seek(512)
                handle.write(header)
                entries = bytearray(128 * 128)
                for slot, (guid, first, sectors, name) in enumerate((
                        (arm64_image.EFI_GUID, arm64_image.ESP_START,
                         arm64_image.ESP_SECTORS, "ORDAX-ESP"),
                        (arm64_image.LINUX_GUID, arm64_image.ORDAX_START,
                         arm64_image.ORDAX_SECTORS, "ORDAX"))):
                    entry = bytearray(128)
                    entry[:16] = uuidlib.UUID(guid).bytes_le
                    struct.pack_into(
                        "<QQ", entry, 32, first, first + sectors - 1)
                    encoded = name.encode("utf-16-le")
                    entry[56:56 + len(encoded)] = encoded
                    entries[slot * 128:(slot + 1) * 128] = entry
                handle.seek(2 * 512)
                handle.write(entries)
            partitions = arm64_image.parse_gpt(image)
            self.assertEqual([p["name"] for p in partitions],
                             ["ORDAX-ESP", "ORDAX"])
            receipt = {
                "$schema": "ordax.arm64-proof-image/1",
                "arch_status": "planned", "boot_proven": False,
                "image_sha256": arm64_image.sha256_file(image),
            }
            receipt_path = Path(tmp) / "receipt.json"
            receipt_path.write_text(json.dumps(receipt))
            result = arm64_image.verify(image, receipt_path)
            self.assertEqual(result["status"], "verified")
            receipt["boot_proven"] = True
            receipt_path.write_text(json.dumps(receipt))
            with self.assertRaises(arm64_image.ImageError):
                arm64_image.verify(image, receipt_path)

    def test_kernel_builder_check_arm64_fragment(self):
        kernel = load_module("ordax_kernel_build_test",
                             "bootstrap/kernel/build.py")
        with self.assertRaises(kernel.BuildError):
            kernel._arch_profile("arm64")
        profile = kernel._arch_profile("arm64", allow_planned=True)
        result = kernel.check_contract(profile=profile)
        self.assertEqual(result["arch"], "arm64")
        self.assertEqual(
            result["fragment"],
            "bootstrap/kernel/config/ordax-arm64.fragment")
        self.assertFalse(result["pinned_environment_resolved"])
        self.assertFalse(result["physical_artifact_authorized"])
        x86 = kernel.check_contract()
        self.assertEqual(x86["arch"], "x86_64")

    def test_esp_cross_file_and_layout(self):
        esp = load_module("ordax_esp_build_test", "boot/esp/build.py")
        cross = esp.meson_cross_file(self.profile)
        self.assertIn("aarch64-linux-gnu-gcc", cross)
        self.assertIn("cpu_family = 'aarch64'", cross)
        esp.ARCH = self.profile
        try:
            layout = esp.check_contract()["target_layout"]
        finally:
            esp.ARCH = arch.get_profile("x86_64")
        self.assertEqual(layout[0], "EFI/BOOT/BOOTAA64.EFI")

    def test_initramfs_elf_machine_guard(self):
        initramfs = load_module("ordax_initramfs_build_test",
                               "bootstrap/initramfs/build.py")
        with tempfile.TemporaryDirectory() as tmp:
            elf = Path(tmp) / "busybox"
            data = bytearray(64)
            data[:4] = b"\x7fELF"
            struct.pack_into("<H", data, 18, 183)
            elf.write_bytes(bytes(data))
            initramfs.verify_elf_machine(elf, self.profile)
            with self.assertRaises(initramfs.BuildError):
                initramfs.verify_elf_machine(
                    elf, arch.get_profile("x86_64"))

    def test_workflow_dispatch_image_job(self):
        text = (ROOT / ".github/workflows/arm64-build.yml").read_text()
        for token in ("arm64-image:", "--allow-planned-arch",
                      "BOOTAA64.EFI", "systemd-bootaa64.efi",
                      "arm64_image.py build", "workflow_dispatch"):
            self.assertIn(token, text)


if __name__ == "__main__":
    unittest.main()

"""Fail-soft shim+MOK ESP layout: degrade, never brick, never claim."""

from __future__ import annotations

from contextlib import redirect_stderr
import hashlib
import importlib.util
import io
from unittest import mock
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sb = _load("ordax_esp_secure_boot_test", "boot/esp/secure_boot.py")
IMAGE = _load("ordax_owner_usb_dev_image_sb_test", "tools/owner-usb-dev-image/build.py")


def make_pe(path: Path, *, signed: bool, sbat: bool = True) -> Path:
    """Minimal PE32+ x86-64 image with optional cert table and .sbat."""
    opt_size = 240
    pe_off = 0x80
    section_off = pe_off + 24 + opt_size
    sbat_data = b"ordax,1,OrdaX,ordax-boot,1,https://example.invalid\n\x00"
    sbat_off = section_off + 40
    cert_off = (sbat_off + len(sbat_data) + 7) & ~7  # cert table is 8-aligned
    cert = struct.pack("<IHH", 16, 0x200, 0x2) + b"\x30\x06" + b"\x01" * 6 if signed else b""
    data = bytearray(cert_off + len(cert))
    data[0:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, pe_off)
    data[pe_off:pe_off + 4] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", data, pe_off + 4,
                     0x8664, 1 if sbat else 0, 0, 0, 0, opt_size, 0)
    opt = pe_off + 24
    struct.pack_into("<H", data, opt, 0x20B)
    struct.pack_into("<I", data, opt + 108, 16)  # NumberOfRvaAndSizes
    if signed:
        struct.pack_into("<II", data, opt + 112 + 4 * 8, cert_off, len(cert))
    if sbat:
        data[section_off:section_off + 5] = b".sbat"
        struct.pack_into("<II", data, section_off + 16, len(sbat_data), sbat_off)
        data[sbat_off:sbat_off + len(sbat_data)] = sbat_data
    if signed:
        data[cert_off:cert_off + len(cert)] = cert
    path.write_bytes(bytes(data))
    return path


def make_cert(path: Path) -> Path:
    body = b"\x01" * 32
    path.write_bytes(bytes([0x30, len(body)]) + body)
    return path


class SecureBootLayoutTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bootloader = make_pe(self.root / "systemd-bootx64.efi", signed=False)
        self.kernel = make_pe(self.root / "vmlinuz", signed=True, sbat=False)
        self.initramfs = self.root / "initrd.gz"
        self.initramfs.write_bytes(b"initrd")

    def tearDown(self):
        self.tmp.cleanup()

    def signed_inputs(self, **overrides):
        inputs = {
            "shim": make_pe(self.root / "shimx64.efi", signed=True),
            "mok_manager": make_pe(self.root / "mmx64.efi", signed=True, sbat=False),
            "second_stage": make_pe(self.root / "signed-boot.efi", signed=True),
            "mok_cert": make_cert(self.root / "ordax-mok.cer"),
        }
        inputs.update(overrides)
        return inputs

    def plan(self, **kwargs):
        return sb.plan_layout(
            bootloader=self.bootloader, kernel=self.kernel,
            initramfs=self.initramfs, **kwargs)

    def test_no_inputs_degrades_to_unsigned_without_claim(self):
        plan = self.plan()
        self.assertEqual(plan["mode"], "unsigned-fallback")
        self.assertIn("shim-mok-inputs-not-provided", plan["reasons"])
        self.assertFalse(plan["secureBootClaimReady"])
        self.assertFalse(plan["secureBootProven"])
        self.assertFalse(plan["blocksBoot"])
        self.assertFalse(plan["writesFirmwareVariables"])
        targets = [entry["target"] for entry in plan["files"]]
        self.assertEqual(targets[0], "EFI/BOOT/BOOTX64.EFI")

    def test_unsigned_shim_never_becomes_bootx64(self):
        plan = self.plan(**self.signed_inputs(
            shim=make_pe(self.root / "bad-shim.efi", signed=False)))
        self.assertEqual(plan["mode"], "unsigned-fallback")
        self.assertIn("shim:unsigned", plan["reasons"])
        sources = {entry["source"] for entry in plan["files"]}
        self.assertNotIn("shim", sources)

    def test_missing_mok_manager_degrades(self):
        plan = self.plan(**self.signed_inputs(
            mok_manager=self.root / "absent-mmx64.efi"))
        self.assertEqual(plan["mode"], "unsigned-fallback")
        self.assertTrue(any(r.startswith("mok_manager:") for r in plan["reasons"]))

    def test_cert_fingerprint_mismatch_degrades(self):
        plan = self.plan(expected_mok_sha256="0" * 64, **self.signed_inputs())
        self.assertEqual(plan["mode"], "unsigned-fallback")
        self.assertIn("mok_cert:mok-cert-fingerprint-mismatch", plan["reasons"])

    def test_complete_chain_without_uki_boots_but_does_not_claim(self):
        plan = self.plan(**self.signed_inputs())
        self.assertEqual(plan["mode"], "shim-mok")
        self.assertFalse(plan["secureBootClaimReady"])
        self.assertIn("uki-not-provided:initrd-and-cmdline-unverified",
                      plan["reasons"])
        targets = [entry["target"] for entry in plan["files"]]
        self.assertIn("EFI/BOOT/grubx64.efi", targets)
        self.assertIn("EFI/BOOT/mmx64.efi", targets)
        self.assertIn("EFI/BOOT/ordax-mok.cer", targets)

    def test_signed_uki_closes_chain_but_proof_still_physical(self):
        uki = make_pe(self.root / "ordax.efi", signed=True, sbat=False)
        plan = self.plan(uki=uki, **self.signed_inputs())
        self.assertEqual(plan["mode"], "shim-mok-uki")
        self.assertTrue(plan["secureBootClaimReady"])
        self.assertFalse(plan["secureBootProven"])

    def test_garbage_certificate_table_is_not_signed(self):
        # Appended bytes with a cert-table pointer are not a signature:
        # wrong WIN_CERTIFICATE type/revision, a lying length and a
        # zero payload must all degrade instead of claiming signed.
        for name, mutate in (
            ("type", lambda b: struct.pack_into("<HH", b, len(b) - 12, 0x9999, 0x9999)),
            ("length", lambda b: struct.pack_into("<I", b, len(b) - 16, 8)),
            ("payload", lambda b: b.__setitem__(slice(len(b) - 8, len(b)), b"\0" * 8)),
        ):
            shim = make_pe(self.root / f"fake-{name}.efi", signed=True)
            data = bytearray(shim.read_bytes())
            mutate(data)
            shim.write_bytes(bytes(data))
            info = sb.inspect_pe(shim)
            self.assertFalse(info["signed"], name)
            self.assertIn("malformed-certificate-table", info["reasons"], name)
            plan = self.plan(**self.signed_inputs(shim=shim))
            self.assertEqual(plan["mode"], "unsigned-fallback", name)
            self.assertFalse(plan["secureBootClaimReady"], name)

    def test_sbat_out_of_bounds_degrades(self):
        shim = make_pe(self.root / "sbat-oob.efi", signed=True)
        data = bytearray(shim.read_bytes())
        section_off = 0x80 + 24 + 240
        struct.pack_into("<II", data, section_off + 16, 9999, len(data) + 100)
        shim.write_bytes(bytes(data))
        plan = self.plan(**self.signed_inputs(shim=shim))
        self.assertEqual(plan["mode"], "unsigned-fallback")
        self.assertIn("shim:sbat-out-of-bounds", plan["reasons"])

    def test_wrong_arch_kernel_degrades_and_unsigned_uki_is_named(self):
        kernel = make_pe(self.root / "arm-kernel", signed=True, sbat=False)
        data = bytearray(kernel.read_bytes())
        struct.pack_into("<H", data, 0x80 + 4, 0xAA64)
        kernel.write_bytes(bytes(data))
        plan = sb.plan_layout(
            bootloader=self.bootloader, kernel=kernel,
            initramfs=self.initramfs, **self.signed_inputs())
        self.assertEqual(plan["mode"], "unsigned-fallback")
        self.assertIn("kernel:not-x86-64", plan["reasons"])
        uki = make_pe(self.root / "unsigned-uki.efi", signed=False, sbat=False)
        plan = self.plan(uki=uki, **self.signed_inputs())
        self.assertEqual(plan["mode"], "shim-mok")
        self.assertFalse(plan["secureBootClaimReady"])
        self.assertIn("uki-not-signed:initrd-and-cmdline-unverified",
                      plan["reasons"])
        self.assertIn("uki:unsigned", plan["reasons"])

    def test_install_shim_layout_and_rollback_on_failure(self):
        esp = self.root / "esp"
        (esp / "EFI/BOOT").mkdir(parents=True)
        (esp / "EFI/BOOT/BOOTX64.EFI").write_bytes(b"previous-bootable")
        plan = self.plan(**self.signed_inputs())
        result = sb.install_layout(esp, plan, epoch=0)
        self.assertEqual(result["mode"], "shim-mok")
        self.assertEqual(
            (esp / "EFI/BOOT/BOOTX64.EFI").read_bytes(),
            (self.root / "shimx64.efi").read_bytes())
        # A target that is a directory mid-layout must roll everything
        # back to the previous bootable files, not leave a half ESP.
        (esp / "EFI/BOOT/mmx64.efi").unlink()
        (esp / "EFI/BOOT/mmx64.efi").mkdir()
        with self.assertRaises(sb.SecureBootError):
            sb.install_layout(esp, plan, epoch=0)
        self.assertEqual(
            (esp / "EFI/BOOT/BOOTX64.EFI").read_bytes(),
            (self.root / "shimx64.efi").read_bytes())

    def test_install_loader_default_and_degraded_are_identical(self):
        esp_a, esp_b = self.root / "esp-a", self.root / "esp-b"
        self.assertIsNone(IMAGE.install_loader(
            esp_a, self.bootloader, self.kernel, self.initramfs, 0))
        plan = IMAGE.install_loader(
            esp_b, self.bootloader, self.kernel, self.initramfs, 0,
            secure_boot_inputs={"shim": self.root / "absent.efi"})
        self.assertEqual(plan["mode"], "unsigned-fallback")
        for relative in ("EFI/BOOT/BOOTX64.EFI", "ordax/vmlinuz",
                         "loader/entries/ordax-dev.conf"):
            self.assertEqual((esp_a / relative).read_bytes(),
                             (esp_b / relative).read_bytes(), relative)

    def test_install_loader_uki_entry_only_in_uki_mode(self):
        esp = self.root / "esp-uki"
        uki = make_pe(self.root / "ordax.efi", signed=True, sbat=False)
        inputs = self.signed_inputs()
        inputs["uki"] = uki
        plan = IMAGE.install_loader(
            esp, self.bootloader, self.kernel, self.initramfs, 0,
            secure_boot_inputs=inputs)
        self.assertEqual(plan["mode"], "shim-mok-uki")
        entry = (esp / "loader/entries/ordax-dev-uki.conf").read_text()
        self.assertIn("efi /EFI/Linux/ordax.efi", entry)
        self.assertTrue((esp / "EFI/Linux/ordax.efi").is_file())

    def test_mok_cert_der_validation(self):
        good = make_cert(self.root / "good.cer")
        info = sb.inspect_mok_cert(good, hashlib.sha256(good.read_bytes()).hexdigest())
        self.assertEqual(info["reasons"], [])
        bad = self.root / "bad.cer"
        bad.write_bytes(b"not a certificate")
        self.assertIn("not-der-certificate", sb.inspect_mok_cert(bad)["reasons"])

    def test_main_install_oserror_is_named_exit_1(self):
        # R2: raw OSError from install is named error, not traceback.
        esp = self.root / "esp-oserror"; esp.mkdir()
        err = io.StringIO()
        with mock.patch.object(
                sb, "install_layout",
                side_effect=PermissionError("read-only ESP")):
            with redirect_stderr(err):
                code = sb.main([
                    "--bootloader", str(self.bootloader),
                    "--kernel", str(self.kernel),
                    "--initramfs", str(self.initramfs),
                    "--install-esp", str(esp)])
        self.assertEqual(code, 1)
        self.assertIn("secure-boot: ERROR:", err.getvalue())
        self.assertIn("read-only ESP", err.getvalue())


if __name__ == "__main__":
    unittest.main()

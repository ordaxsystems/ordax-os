"""sbsign+ukify producer: degrade named, never brick, never claim."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def _load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sign = _load("ordax_esp_sign_test", "boot/esp/sign.py")
layout = _load("ordax_esp_secure_boot_sign_test", "boot/esp/secure_boot.py")
IMAGE = _load("ordax_owner_usb_dev_image_sign_test", "tools/owner-usb-dev-image/build.py")


def make_pe(path: Path, *, signed: bool, sbat: bool = True) -> Path:
    opt_size, pe_off = 240, 0x80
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


class SigningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.bootloader = make_pe(self.root / "systemd-bootx64.efi", signed=False)
        self.kernel = make_pe(self.root / "vmlinuz", signed=False, sbat=False)
        self.initramfs = self.root / "initrd.gz"
        self.initramfs.write_bytes(b"initrd")
        self.shim = make_pe(self.root / "shimx64.efi", signed=True)
        self.mm = make_pe(self.root / "mmx64.efi", signed=True, sbat=False)
        self.key = self.root / "mok.key"
        self.key.write_bytes(b"private")
        os.chmod(self.key, 0o600)
        self.cert = self.root / "mok.crt"
        self.cert.write_bytes(b"pem")
        self.out = self.root / "out"
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def fake_runner(self, argv):
        self.calls.append(argv)
        tool = argv[0]
        if tool == "sbsign":
            make_pe(Path(argv[argv.index("--output") + 1]), signed=True)
        elif tool == "ukify":
            make_pe(Path(argv[argv.index("--output") + 1]), signed=True, sbat=False)
        elif tool == "openssl":
            body = b"\x01" * 32
            Path(argv[argv.index("-out") + 1]).write_bytes(bytes([0x30, len(body)]) + body)
        return subprocess.CompletedProcess(argv, 0, "", "")

    def run_sign(self, **over):
        kw = dict(out_dir=self.out, bootloader=self.bootloader, kernel=self.kernel,
                  initramfs=self.initramfs, shim=self.shim, mok_manager=self.mm,
                  mok_key=self.key, mok_cert=self.cert,
                  which=lambda t: f"/usr/bin/{t}", runner=self.fake_runner)
        kw.update(over)
        return sign.sign_artifacts(**kw)

    def test_missing_inputs_degrade_named(self):
        r = self.run_sign(shim=None, mok_key=None)
        self.assertEqual(r["mode"], "unsigned-fallback")
        self.assertIn("shim:not-provided", r["reasons"])
        self.assertIn("mok_key:not-provided", r["reasons"])
        self.assertFalse(r["secureBootClaimReady"])
        self.assertEqual(self.calls, [])

    def test_missing_tools_degrade_named(self):
        r = self.run_sign(which=lambda t: None)
        self.assertEqual(r["mode"], "unsigned-fallback")
        for tool in sign.TOOLS:
            self.assertIn(f"tool-missing:{tool}", r["reasons"])

    def test_world_readable_key_refused(self):
        os.chmod(self.key, 0o644)
        r = self.run_sign()
        self.assertIn("mok_key:group-or-other-readable", r["reasons"])
        self.assertEqual(self.calls, [])

    def test_full_pipeline_claim_ready_not_proven(self):
        r = self.run_sign()
        self.assertEqual(r["mode"], "shim-mok-uki", r["reasons"])
        self.assertTrue(r["secureBootClaimReady"])
        self.assertFalse(r["secureBootProven"])
        self.assertFalse(r["writesFirmwareVariables"])
        self.assertEqual(set(r["artifacts"]),
                         {"grubx64.efi", "vmlinuz.signed", "ordax.efi", "ordax-mok.cer"})
        # Key material never lands in the output set or receipt.
        self.assertNotIn("private", str(r))
        for path in self.out.iterdir():
            self.assertNotIn(b"private", path.read_bytes())
        # ukify got the exact owner cmdline and sbsign as signtool.
        ukify = next(c for c in self.calls if c[0] == "ukify")
        self.assertEqual(ukify[ukify.index("--cmdline") + 1], sign.OWNER_CMDLINE)
        self.assertEqual(ukify[ukify.index("--signtool") + 1], "sbsign")
        # Every signed PE was sbverify-checked against the MOK cert.
        verified = [c[-1] for c in self.calls if c[0] == "sbverify"]
        self.assertEqual(len(verified), 3)
        # Inputs feed the planner unchanged.
        plan = layout.plan_layout(
            bootloader=self.bootloader, kernel=Path(r["inputs"]["signed_kernel"]),
            initramfs=self.initramfs,
            **{k: (Path(v) if k != "expected_mok_sha256" else v)
               for k, v in r["inputs"].items() if k != "signed_kernel"})
        self.assertEqual(plan["mode"], "shim-mok-uki")

    def test_sbverify_failure_removes_partial_outputs(self):
        def runner(argv):
            if argv[0] == "sbverify":
                return subprocess.CompletedProcess(argv, 1, "", "bad sig")
            return self.fake_runner(argv)
        r = self.run_sign(runner=runner)
        self.assertEqual(r["mode"], "unsigned-fallback")
        self.assertIn("second_stage:sbverify-failed", r["reasons"])
        self.assertEqual(list(self.out.iterdir()), [])

    def test_cmdline_matches_owner_entry(self):
        # The contract is the assembled entry that lands on the ESP, not
        # the source formatting of build.py: install the loader for real
        # and compare the written options line with the signed UKI
        # cmdline. The default (graphics probe off) must stay
        # byte-identical; the probe variant may only append its token.
        esp = self.root / "esp"
        self.assertIsNone(IMAGE.install_loader(
            esp, self.bootloader, self.kernel, self.initramfs, 0))
        entry = (esp / "loader/entries/ordax-dev.conf").read_text()
        options = next(
            line for line in entry.splitlines() if line.startswith("options "))
        self.assertEqual(options, f"options {sign.OWNER_CMDLINE}")
        esp_probe = self.root / "esp-probe"
        self.assertIsNone(IMAGE.install_loader(
            esp_probe, self.bootloader, self.kernel, self.initramfs, 0,
            graphics_probe="on"))
        probe_entry = (esp_probe / "loader/entries/ordax-dev.conf").read_text()
        probe_options = next(
            line for line in probe_entry.splitlines()
            if line.startswith("options "))
        self.assertEqual(
            probe_options,
            f"options {sign.OWNER_CMDLINE} {IMAGE.GRAPHICS_PROBE_TOKEN}")

    def test_real_openssl_der_export(self):
        if shutil.which("openssl") is None:
            self.skipTest("openssl absent")
        key, cert = self.root / "real.key", self.root / "real.crt"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048",
                        "-keyout", str(key), "-out", str(cert), "-days", "1",
                        "-nodes", "-subj", "/CN=OrdaX MOK test/"],
                       check=True, capture_output=True)
        os.chmod(key, 0o600)

        def runner(argv):
            if argv[0] == "openssl":
                return subprocess.run(argv, capture_output=True, text=True)
            return self.fake_runner(argv)
        r = self.run_sign(mok_key=key, mok_cert=cert, runner=runner)
        self.assertEqual(r["mode"], "shim-mok-uki", r["reasons"])
        der = layout.inspect_mok_cert(Path(r["inputs"]["mok_cert"]))
        self.assertEqual(der["reasons"], [])
        self.assertEqual(der["sha256"], r["mokCertSha256"])


if __name__ == "__main__":
    unittest.main()

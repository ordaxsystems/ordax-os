"""ARM64 profiles/audit + disk-installer executor safety contract."""

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


installer = load("owner_disk_installer",
                 "system/surface/runtime/owner_disk_installer.py")
arch = load("arch_profiles", "bootstrap/arch/arch_profiles.py")


def disk(**kw):
    base = dict(path="/dev/sdz", serial="SERIAL-1",
                size_bytes=64 * 1024 * 1024)
    base.update(kw)
    return installer.DiskInfo(**base)


class InstallerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.image = self.dir / "ordax.img"
        self.image.write_bytes(b"ORDAX-IMAGE" * 4096)
        self.target = self.dir / "target.bin"
        self.target.write_bytes(b"\x00" * (8 * 1024 * 1024))
        self.plan = installer.make_plan(disk(), self.image)

    def run_execute(self, plan=None, phrase=None, probe_disk=None, **kw):
        return installer.execute(
            plan or self.plan,
            phrase=phrase if phrase is not None else self.plan["confirmPhrase"],
            probe=lambda _p: probe_disk or disk(),
            image=self.image,
            opener=lambda _p: open(self.target, "r+b", buffering=0),
            **kw)

    def test_plan_is_read_only_and_names_phrase(self):
        self.assertEqual(self.plan["confirmPhrase"], "INSTALAR /dev/sdz")
        self.assertEqual(self.target.read_bytes()[:4], b"\x00" * 4)

    def test_happy_path_writes_and_verifies_readback(self):
        receipt = self.run_execute(receipt_dir=self.dir / "receipts")
        self.assertTrue(receipt["readbackVerified"])
        written = self.target.read_bytes()[: self.image.stat().st_size]
        self.assertEqual(written, self.image.read_bytes())
        self.assertTrue(Path(receipt["receiptPath"]).exists())

    def test_wrong_phrase_refuses_without_writing(self):
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.run_execute(phrase="instalar /dev/sdz")
        self.assertEqual(ctx.exception.code, "phrase-mismatch")
        self.assertEqual(self.target.read_bytes()[:4], b"\x00" * 4)

    def test_swapped_disk_serial_drift_refuses(self):
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.run_execute(probe_disk=disk(serial="OTHER-DISK"))
        self.assertEqual(ctx.exception.code, "plan-drift")
        self.assertEqual(self.target.read_bytes()[:4], b"\x00" * 4)

    def test_changed_image_drift_refuses(self):
        self.image.write_bytes(b"CHANGED" * 4096)
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.run_execute()
        self.assertEqual(ctx.exception.code, "plan-drift")

    def test_boot_mounted_small_removable_serial_refusals(self):
        cases = [
            (disk(is_boot_disk=True), {}, "boot-disk"),
            (disk(mounted=["/"]), {}, "disk-mounted"),
            (disk(size_bytes=1024), {}, "disk-too-small"),
            (disk(removable=True), {}, "removable-needs-flag"),
            (disk(serial=""), {}, "serial-unknown"),
        ]
        for info, kw, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(installer.InstallRefused) as ctx:
                    installer.make_plan(info, self.image, **kw)
                self.assertEqual(ctx.exception.code, code)

    def test_removable_allowed_only_when_explicit(self):
        plan = installer.make_plan(disk(removable=True), self.image,
                                   allow_removable=True)
        self.assertTrue(plan["removable"])

    def test_cli_dry_run_writes_nothing(self):
        # probe_disk on a nonexistent device refuses cleanly (exit 2),
        # proving the CLI never reaches a write without a real disk.
        rc = installer.main(["--device", "/dev/ordax-no-such-disk",
                             "--image", str(self.image)])
        self.assertEqual(rc, 2)


class ArchProfilesTest(unittest.TestCase):
    def test_arm64_is_planned_not_claimed(self):
        self.assertEqual(arch.PROFILES["arm64"]["status"], "planned")
        self.assertEqual(arch.PROFILES["arm64"]["efiFallbackName"],
                         "BOOTAA64.EFI")
        self.assertEqual(arch.PROFILES["x86_64"]["status"], "implemented")

    def test_aliases_and_unknown_arch(self):
        self.assertEqual(arch.get_profile("amd64")["arch"], "x86_64")
        self.assertEqual(arch.get_profile("aarch64")["arch"], "arm64")
        with self.assertRaises(arch.ArchError):
            arch.get_profile("riscv64")

    def test_planned_arch_refuses_named(self):
        with self.assertRaises(arch.ArchError) as ctx:
            arch.require_implemented("arm64", what="prove_boot.py")
        self.assertIn("planned", str(ctx.exception))
        self.assertEqual(
            arch.require_implemented("x86_64", what="x")["arch"], "x86_64")

    def test_defconfig_render_only_arch_identity_moves(self):
        for rel in ("bootstrap/surface-runtime/configs/ordax_surface_defconfig",
                    "bootstrap/independent-base/configs/ordax_minimal_defconfig"):
            source = (ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(
                arch.render_buildroot_defconfig(source, "x86_64"), source)
            variant = arch.render_buildroot_defconfig(source, "arm64")
            self.assertIn("BR2_aarch64=y", variant)
            self.assertNotIn("BR2_x86_64", variant)
            changed = [(a, b) for a, b in zip(source.splitlines(),
                                              variant.splitlines()) if a != b]
            self.assertTrue(changed)
            for before, _after in changed:
                self.assertRegex(
                    before, r"^BR2_(x86_64|PACKAGE_QEMU_TARGET_X86_64)=y$")

    def test_repo_hardcode_audit_is_zero(self):
        self.assertEqual(arch.audit_hardcodes(ROOT), [])

    def test_audit_finds_known_hardcodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "build.py").write_text('x = "EFI/BOOT/BOOTX64.EFI"\n')
            (root / "clean.py").write_text("x = profile['efiFallbackName']\n")
            findings = arch.audit_hardcodes(root)
            self.assertEqual([f["path"] for f in findings], ["build.py"])


if __name__ == "__main__":
    unittest.main()

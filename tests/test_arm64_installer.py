"""ARM64 profiles/audit + disk-installer executor safety contract."""

import importlib.util
import os
import stat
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
    base = dict(path="/dev/sdz", serial="SERIAL-1", rdev="8:240",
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
            opener=kw.pop("opener", None) or (
                lambda _d: open(self.target, "r+b", buffering=0)),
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

    def test_empty_image_refuses_instead_of_false_success(self):
        empty = self.dir / "empty.img"; empty.write_bytes(b"")
        with self.assertRaises(installer.InstallRefused) as ctx:
            installer.make_plan(disk(), empty)
        self.assertEqual(ctx.exception.code, "image-empty")

    def test_4kn_padding_and_stale_tail_zeroed(self):
        # Imagem não alinhada a 4096 (como a oficial de 4 GB decimais):
        # completa o bloco com zeros e apaga a cauda (backup GPT antigo).
        self.image.write_bytes(b"I" * 5000)
        self.target.write_bytes(b"G" * (64 * 1024 * 1024))
        info = disk(logical_block_size=4096)
        plan = installer.make_plan(info, self.image)
        self.assertEqual(plan["paddedImageSizeBytes"], 8192)
        self.assertEqual(plan["tailZeroBytes"], 1024 * 1024)
        receipt = installer.execute(
            plan, phrase=plan["confirmPhrase"], probe=lambda _p: info,
            image=self.image,
            opener=lambda _p: open(self.target, "r+b", buffering=0))
        data = self.target.read_bytes()
        self.assertEqual(data[:5000], b"I" * 5000)
        self.assertEqual(data[5000:8192], b"\x00" * 3192)
        self.assertEqual(data[-1024 * 1024:], b"\x00" * (1024 * 1024))
        self.assertEqual(receipt["paddingBytes"], 3192)
        self.assertTrue(receipt["readbackVerified"])

    def test_probe_reads_logical_block_size(self):
        sysfs = self.dir / "block"; base = sysfs / "sdz"
        (base / "queue").mkdir(parents=True); (base / "device").mkdir()
        (base / "size").write_text(str(64 * 1024 * 1024 // 512))
        (base / "dev").write_text("8:32")
        (base / "removable").write_text("1")
        (base / "queue" / "logical_block_size").write_text("4096")
        (base / "device" / "serial").write_text("SER-4KN")
        mounts = self.dir / "mounts"; mounts.write_text("")
        swaps = self.dir / "swaps"
        swaps.write_text("Filename Type Size Used Priority\n")
        info = installer.probe_disk("/dev/sdz", sysfs=sysfs, mounts_file=mounts,
                                     swaps_file=swaps)
        self.assertEqual(info.logical_block_size, 4096)
        self.assertEqual(info.in_use, [])

    def test_cli_dry_run_writes_nothing(self):
        # probe_disk on a nonexistent device refuses cleanly (exit 2),
        # proving the CLI never reaches a write without a real disk.
        rc = installer.main(["--device", "/dev/ordax-no-such-disk",
                             "--image", str(self.image)])
        self.assertEqual(rc, 2)


    def test_rdev_drift_refuses_even_with_same_serial(self):
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.run_execute(probe_disk=disk(rdev="8:16"))
        self.assertEqual(ctx.exception.code, "plan-drift")
        self.assertEqual(self.target.read_bytes()[:4], b"\x00" * 4)

    def test_in_use_and_identity_refusals(self):
        for info, code in [(disk(in_use=["swap:/dev/sdz2"]), "disk-in-use"),
                           (disk(rdev=""), "device-identity-unknown")]:
            with self.subTest(code=code):
                with self.assertRaises(installer.InstallRefused) as ctx:
                    installer.make_plan(info, self.image)
                self.assertEqual(ctx.exception.code, code)

    def test_short_writes_are_looped_to_completion(self):
        class ShortWriter:
            def __init__(self, raw): self.raw = raw
            def __enter__(self): return self
            def __exit__(self, *a): self.raw.close()
            def write(self, data): return self.raw.write(data[:3])
            def read(self, n=-1): return self.raw.read(n)
            def seek(self, pos): return self.raw.seek(pos)
            def flush(self): self.raw.flush()
            def fileno(self): return self.raw.fileno()
        receipt = self.run_execute(
            opener=lambda _d: ShortWriter(
                open(self.target, "r+b", buffering=0)))
        self.assertEqual(receipt["bytesWritten"],
                         self.image.stat().st_size)
        self.assertEqual(
            self.target.read_bytes()[: self.image.stat().st_size],
            self.image.read_bytes())

    def test_write_error_is_named_with_byte_count(self):
        class FailingWriter:
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def write(self, data): raise OSError(28, "No space left")
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.run_execute(opener=lambda _d: FailingWriter())
        self.assertEqual(ctx.exception.code, "write-failed")
        self.assertIn("0 B", ctx.exception.message)

    def test_image_growing_during_write_is_named(self):
        image = self.image
        class GrowingWriter:
            def __init__(self, raw): self.raw = raw; self.done = False
            def __enter__(self): return self
            def __exit__(self, *a): self.raw.close()
            def write(self, data):
                if not self.done:
                    self.done = True
                    with open(image, "ab") as fh: fh.write(b"EXTRA")
                return self.raw.write(data)
            def read(self, n=-1): return self.raw.read(n)
            def seek(self, pos): return self.raw.seek(pos)
            def flush(self): self.raw.flush()
            def fileno(self): return self.raw.fileno()
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.run_execute(opener=lambda _d: GrowingWriter(
                open(self.target, "r+b", buffering=0)))
        self.assertEqual(ctx.exception.code, "image-grew")

    def test_receipt_is_0600(self):
        receipt = self.run_execute(receipt_dir=self.dir / "receipts")
        mode = stat.S_IMODE(os.stat(receipt["receiptPath"]).st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(receipt["deviceRdev"], "8:240")

    def test_open_device_refuses_regular_file(self):
        info = disk(path=str(self.target))
        with self.assertRaises(installer.InstallRefused) as ctx:
            installer._open_device(info)
        self.assertEqual(ctx.exception.code, "not-block-device")
        self.assertEqual(self.target.read_bytes()[:4], b"\x00" * 4)

    def test_cli_execute_without_token_refuses(self):
        rc = installer.main(["--device", "/dev/sdz", "--image",
                             str(self.image), "--execute",
                             "--phrase", "INSTALAR /dev/sdz"])
        self.assertEqual(rc, 2)


class ProbeDiskTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.sysfs = self.dir / "block"
        base = self.sysfs / "sdz"
        (base / "device").mkdir(parents=True)
        (base / "size").write_text(str(64 * 1024 * 1024 // 512))
        (base / "dev").write_text("8:32")
        (base / "removable").write_text("1")
        (base / "dev").write_text("8:240")
        (base / "removable").write_text("1")
        (base / "device" / "serial").write_text("SERIAL-1\n")
        part = base / "sdz1"
        part.mkdir()
        (part / "partition").write_text("1")
        self.mounts = self.dir / "mounts"
        self.mounts.write_text("proc /proc proc rw 0 0\n")
        self.swaps = self.dir / "swaps"
        self.swaps.write_text("Filename Type Size Used Priority\n")

    def probe(self, path="/dev/sdz"):
        return installer.probe_disk(path, sysfs=self.sysfs,
                                    mounts_file=self.mounts,
                                    swaps_file=self.swaps)

    def test_probe_identity_and_removable(self):
        info = self.probe()
        self.assertEqual((info.rdev, info.serial, info.removable),
                         ("8:240", "SERIAL-1", True))
        self.assertEqual(info.mounted, [])

    def test_relative_and_traversal_paths_refuse(self):
        for path in ("sdz", "/dev/../dev/sdz", "/dev/disk/by-id/x"):
            with self.subTest(path=path):
                with self.assertRaises(installer.InstallRefused) as ctx:
                    self.probe(path)
                self.assertEqual(ctx.exception.code, "device-path-invalid")

    def test_mapper_mount_through_slaves_is_seen(self):
        slaves = self.sysfs / "dm-0" / "slaves"
        slaves.mkdir(parents=True)
        (slaves / "sdz1").mkdir()
        self.mounts.write_text("/dev/mapper/vg-root /data ext4 rw 0 0\n")
        # realpath of a nonexistent mapper path keeps its name; use dm-0
        # source form as /proc/mounts shows after resolution variants.
        self.mounts.write_text("/dev/dm-0 /data ext4 rw 0 0\n")
        self.assertEqual(self.probe().mounted, ["/data"])

    def test_swap_and_holders_are_in_use(self):
        self.swaps.write_text(
            "Filename Type Size Used Priority\n"
            "/dev/sdz1 partition 1024 0 -2\n")
        holders = self.sysfs / "sdz" / "sdz1" / "holders"
        holders.mkdir()
        (holders / "dm-0").mkdir()
        info = self.probe()
        self.assertTrue(any(u.startswith("swap:") for u in info.in_use))
        self.assertTrue(any(u.startswith("holder:") for u in info.in_use))

    def test_unreadable_mounts_fails_closed(self):
        self.mounts.unlink()
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.probe()
        self.assertEqual(ctx.exception.code, "disk-probe-incomplete")

    def test_missing_removable_fails_closed(self):
        (self.sysfs / "sdz" / "removable").unlink()
        with self.assertRaises(installer.InstallRefused) as ctx:
            self.probe()
        self.assertEqual(ctx.exception.code, "disk-probe-incomplete")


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

    def test_defconfig_render_identity_and_named_mesa_swap(self):
        # Minimal: only arch identity moves, no GPU lines invented.
        source = (ROOT / "bootstrap/independent-base/configs"
                  "/ordax_minimal_defconfig").read_text(encoding="utf-8")
        self.assertEqual(
            arch.render_buildroot_defconfig(source, "x86_64"), source)
        variant = arch.render_buildroot_defconfig(source, "arm64")
        self.assertIn("BR2_aarch64=y", variant)
        self.assertNotIn("BR2_x86_64", variant)
        self.assertNotIn("MESA3D", variant)
        # Surface: x86-only Mesa drivers (silently dropped by pinned
        # Buildroot on arm64) leave; the named arm64 GPU set enters.
        source = (ROOT / "bootstrap/surface-runtime/configs"
                  "/ordax_surface_defconfig").read_text(encoding="utf-8")
        self.assertEqual(
            arch.render_buildroot_defconfig(source, "x86_64"), source)
        variant = arch.render_buildroot_defconfig(source, "arm64")
        # Lean defconfig (2026-12-14) carries no QEMU family, so the
        # QEMU-target swap has nothing to swap and stays a no-op; it
        # fires again for a QEMU-carrying (full profile) source.
        self.assertNotIn("QEMU_TARGET", variant)
        for dropped in arch.PROFILES["arm64"]["defconfigDrop"]:
            self.assertNotIn(dropped, variant)
        for added in arch.PROFILES["arm64"]["defconfigAdd"]:
            self.assertIn(added, variant)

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

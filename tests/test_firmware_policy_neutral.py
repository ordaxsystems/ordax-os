from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "bootstrap/base/firmware_policy.py"
spec = importlib.util.spec_from_file_location("ordax_firmware_policy", POLICY_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("cannot load firmware policy")
POLICY = importlib.util.module_from_spec(spec)
spec.loader.exec_module(POLICY)


class NeutralFirmwarePolicyTests(unittest.TestCase):
    def test_shared_firmware_policy_has_one_canonical_owner(self) -> None:
        # Buildroot and both profiles call bootstrap/base/firmware_policy.py directly.
        compatibility_wrapper = ROOT / 'bootstrap/dev-base/firmware_policy.py'
        self.assertTrue(POLICY_PATH.is_file())
        self.assertFalse(compatibility_wrapper.exists())

    def make_rootfs(self, root: Path, *, with_firmware: bool) -> Path:
        module = root / "lib/modules/6.6.158/kernel/drivers/net/wireless/example.ko"
        module.parent.mkdir(parents=True)
        module.write_bytes(b"fixture\x00firmware=vendor/example.bin\x00")
        firmware = root / "lib/firmware/vendor/example.bin"
        firmware.parent.mkdir(parents=True)
        if with_firmware:
            firmware.write_bytes(b"firmware-fixture")
        return root

    def test_coverage_receipt_binds_declared_firmware_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=True)
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["$schema"], "prototype-ordax.firmware-coverage/1")
            self.assertEqual(receipt["status"], "kernel-declarations-covered")
            self.assertEqual(receipt["selected_firmware_count"], 1)
            self.assertEqual(receipt["files"][0]["name"], "vendor/example.bin")
            self.assertRegex(receipt["files"][0]["sha256"], r"^[0-9a-f]{64}$")
            self.assertFalse(receipt["firmware_downloaded_by_policy"])

    def test_missing_firmware_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=False)
            with self.assertRaises(POLICY.FirmwareSelectionError):
                POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")

    def test_optional_nouveau_firmware_is_named_not_silent(self) -> None:
        # Run 48956996686: nouveau.ko declares per-generation NVIDIA blobs
        # that are intentionally not shipped; coverage must name it in the
        # receipt instead of failing the build, while other modules stay
        # fail-closed (test_missing_firmware_fails_closed).
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=True)
            nouveau = root / "lib/modules/6.6.158/kernel/drivers/gpu/drm/nouveau/nouveau.ko"
            nouveau.parent.mkdir(parents=True)
            nouveau.write_bytes(
                b"fixture\x00firmware=nvidia/ga102/acr/ucode_asb.bin\x00"
            )
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(
                receipt["status"],
                "kernel-declarations-covered-with-optional-uncovered",
            )
            self.assertEqual(
                [item["module"] for item in receipt["optional_uncovered_modules"]],
                ["nouveau.ko"],
            )
            self.assertIn(
                "simpledrm", receipt["optional_uncovered_modules"][0]["reason"]
            )

    def test_unsafe_firmware_declaration_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            module = root / "lib/modules/6.6.158/example.ko"
            module.parent.mkdir(parents=True)
            module.write_bytes(b"fixture\x00firmware=../../escape.bin\x00")
            (root / "lib/firmware").mkdir(parents=True)
            with self.assertRaises(POLICY.FirmwareSelectionError):
                POLICY.module_firmware_declarations(root)

    def test_policy_is_distribution_neutral_and_does_not_acquire_firmware(self) -> None:
        text = POLICY_PATH.read_text(encoding="utf-8").lower()
        self.assertNotIn("alpine base", text)
        self.assertNotIn("apk add", text)
        self.assertNotIn("urlopen", text)
        self.assertIn("distribution-neutral", text)

    def test_owner_prune_keeps_every_available_declared_blob_and_required_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=True)
            firmware = root / "lib/firmware"
            (firmware / "unused" / "large.bin").parent.mkdir(parents=True)
            (firmware / "unused" / "large.bin").write_bytes(b"x" * 4096)
            (firmware / "regulatory.db").write_bytes(b"signed-regdb")
            (firmware / "regulatory.db.p7s").write_bytes(b"signature")
            (firmware / "LICENCE.vendor").write_text("license", encoding="ascii")
            # Built-in i915 has no .ko declaration; its GuC blob must
            # survive the prune as builtin firmware, not unreferenced.
            (firmware / "i915").mkdir()
            (firmware / "i915" / "skl_guc_70.1.1.bin").write_bytes(b"g" * 100)

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertEqual(result["removed_files"], 1)
            self.assertEqual(result["removed_bytes"], 4096)
            self.assertEqual(result["firmware_bytes_after"], 144)
            self.assertTrue((firmware / "i915/skl_guc_70.1.1.bin").is_file())
            self.assertFalse((firmware / "unused/large.bin").exists())
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["selected_firmware_count"], 1)
            self.assertTrue((firmware / "regulatory.db").is_file())
            self.assertTrue((firmware / "regulatory.db.p7s").is_file())
            self.assertTrue((firmware / "LICENCE.vendor").is_file())

    def test_owner_prune_preserves_compressed_symlink_target(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=False)
            firmware = root / "lib/firmware/vendor"
            compressed = firmware / "example.bin.zst"
            compressed.write_bytes(b"compressed-firmware")
            link = firmware / "example.bin"
            try:
                link.symlink_to("example.bin.zst")
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable: {exc}")
            (firmware / "unused.bin").write_bytes(b"unused")

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertEqual(result["removed_files"], 1)
            self.assertTrue(link.is_symlink())
            self.assertEqual(POLICY.resolve_firmware_source(root / "lib/firmware", "vendor/example.bin"), compressed)
            self.assertFalse((firmware / "unused.bin").exists())

    def test_owner_prune_removes_dangling_optional_firmware_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=True)
            firmware = root / "lib/firmware"
            dangling = firmware / "iwlwifi-100-5.ucode"
            try:
                dangling.symlink_to("iwlwifi-100-5-ucode-5.4.1.16.ucode")
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable: {exc}")

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertFalse(dangling.is_symlink())
            self.assertEqual(result["removed_files"], 1)
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["selected_firmware_count"], 1)
            self.assertTrue((firmware / "vendor/example.bin").is_file())

    def test_owner_prune_removes_alias_when_unselected_target_is_pruned(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=True)
            firmware = root / "lib/firmware"
            target = firmware / "optional-target.ucode"
            target.write_bytes(b"optional-firmware")
            alias = firmware / "iwlwifi-100-5.ucode"
            try:
                alias.symlink_to(target.name)
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable: {exc}")

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertFalse(alias.is_symlink())
            self.assertFalse(target.exists())
            self.assertEqual(result["removed_files"], 2)
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["selected_firmware_count"], 1)
            self.assertTrue((firmware / "vendor/example.bin").is_file())

    def test_owner_prune_keeps_matrix_firmware_reached_through_directory_alias(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=True)
            module = next((root / "lib/modules").rglob("*.ko"))
            module.write_bytes(b"fixture\x00firmware=matrix-vendor/example.bin\x00")
            firmware = root / "lib/firmware"
            (firmware / "vendor/unused.bin").write_bytes(b"not requested")
            try:
                (firmware / "matrix-vendor").symlink_to("vendor", target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable: {exc}")

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertTrue((firmware / "matrix-vendor").is_symlink())
            self.assertTrue((firmware / "vendor/example.bin").is_file())
            self.assertFalse((firmware / "vendor/unused.bin").exists())
            self.assertEqual(result["removed_files"], 1)
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["files"][0]["source"], "/lib/firmware/vendor/example.bin")

    def test_owner_prune_validates_coverage_before_removing_anything(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=False)
            unrelated = root / "lib/firmware/unrelated.bin"
            unrelated.write_bytes(b"keep-until-validated")

            with self.assertRaises(POLICY.FirmwareSelectionError):
                POLICY.prune_unreferenced_firmware(root)

            self.assertEqual(unrelated.read_bytes(), b"keep-until-validated")

    def test_owner_prune_metrics_count_hardlinked_payload_once(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_rootfs(Path(raw), with_firmware=True)
            firmware = root / "lib/firmware"
            os.link(firmware / "vendor/example.bin", firmware / "vendor/alias.bin")
            (firmware / "vendor/unused.bin").write_bytes(b"x" * 4096)

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertEqual(result["firmware_bytes_before"], 16 + 4096)
            self.assertEqual(result["firmware_bytes_after"], 16)
            self.assertEqual(result["removed_bytes"], 4096)

    def make_glob_rootfs(self, root: Path, *, with_firmware: bool) -> Path:
        # Kernel 6.6 ath11k_pci.ko declares per-chip directory patterns,
        # not exact files (drivers/net/wireless/ath/ath11k/pci.c
        # MODULE_FIRMWARE): the runtime file set varies by silicon, so
        # coverage must expand each pattern against the target tree.
        module = (
            root
            / "lib/modules/6.6.158/kernel/drivers/net/wireless/ath/ath11k/ath11k_pci.ko"
        )
        module.parent.mkdir(parents=True)
        module.write_bytes(
            b"fixture\x00"
            b"firmware=ath11k/QCA6390/hw2.0/*\x00"
            b"firmware=ath11k/QCN9074/hw1.0/*\x00"
            b"firmware=ath11k/WCN6855/hw2.0/*\x00"
            b"firmware=ath11k/WCN6855/hw2.1/*\x00"
        )
        firmware = root / "lib/firmware"
        firmware.mkdir(parents=True)
        if with_firmware:
            chip = firmware / "ath11k/WCN6855/hw2.0"
            chip.mkdir(parents=True)
            (chip / "amss.bin").write_bytes(b"wcn6855-amss")
            (chip / "board-2.bin").write_bytes(b"wcn6855-board")
        return root

    def test_ath11k_directory_pattern_coverage_uses_installed_chip_files(self) -> None:
        # Runs 49125782282/49125637982: the Buildroot WCN6855 selection
        # installs ath11k/WCN6855/hw2.0, but the policy looked for a
        # literal file named "*" and failed the build at target-finalize.
        # The pattern must cover the concrete files it reaches; the
        # unshipped chips (QCA6390/QCN9074) stay uncovered
        # alternatives of the same module, not a build failure.
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_glob_rootfs(Path(raw), with_firmware=True)
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["status"], "kernel-declarations-covered")
            self.assertEqual(
                sorted(entry["name"] for entry in receipt["files"]),
                [
                    "ath11k/WCN6855/hw2.0/amss.bin",
                    "ath11k/WCN6855/hw2.0/board-2.bin",
                ],
            )

    def test_ath11k_directory_pattern_fails_closed_without_chip_files(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_glob_rootfs(Path(raw), with_firmware=False)
            with self.assertRaises(POLICY.FirmwareSelectionError):
                POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")

    def test_owner_prune_keeps_glob_matched_firmware_only(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_glob_rootfs(Path(raw), with_firmware=True)
            firmware = root / "lib/firmware"
            (firmware / "unused.bin").write_bytes(b"unused")

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertEqual(result["removed_files"], 1)
            self.assertTrue((firmware / "ath11k/WCN6855/hw2.0/amss.bin").is_file())
            self.assertTrue((firmware / "ath11k/WCN6855/hw2.0/board-2.bin").is_file())
            self.assertFalse((firmware / "unused.bin").exists())

    def make_glob_rootfs_with_hw21_links(self, root: Path) -> Path:
        # WCN6855 hw2.1 ships no bytes of its own in the pinned
        # linux-firmware release: WHENCE declares every hw2.1 name a
        # relative Link: to the hw2.0 file, and the pinned Buildroot
        # package creates those links at install time because the hw2.0
        # targets are installed (linux-firmware.mk LINUX_FIRMWARE_
        # INSTALL_FW). Mirror that installed layout exactly.
        root = self.make_glob_rootfs(root, with_firmware=True)
        firmware = root / "lib/firmware"
        hw20 = firmware / "ath11k/WCN6855/hw2.0"
        (hw20 / "m3.bin").write_bytes(b"wcn6855-m3")
        (hw20 / "regdb.bin").write_bytes(b"wcn6855-regdb")
        (hw20 / "nfa765").mkdir()
        (hw20 / "nfa765/amss.bin").write_bytes(b"wcn6855-nfa765-amss")
        (hw20 / "nfa765/m3.bin").write_bytes(b"wcn6855-nfa765-m3")
        hw21 = firmware / "ath11k/WCN6855/hw2.1"
        (hw21 / "nfa765").mkdir(parents=True)
        os.symlink("../hw2.0/amss.bin", hw21 / "amss.bin")
        os.symlink("../hw2.0/board-2.bin", hw21 / "board-2.bin")
        os.symlink("../hw2.0/m3.bin", hw21 / "m3.bin")
        os.symlink("../hw2.0/regdb.bin", hw21 / "regdb.bin")
        os.symlink("../../hw2.0/nfa765/amss.bin", hw21 / "nfa765/amss.bin")
        os.symlink("../../hw2.0/nfa765/m3.bin", hw21 / "nfa765/m3.bin")
        return root

    def test_ath11k_hw21_whence_links_cover_directory_pattern(self) -> None:
        # The hw2.1 pattern must bind the six WHENCE link names as
        # concrete files, each with the sha256 of the hw2.0 bytes it
        # resolves to; only QCA6390/QCN9074 stay unavailable.
        import hashlib

        with tempfile.TemporaryDirectory() as raw:
            root = self.make_glob_rootfs_with_hw21_links(Path(raw))
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["status"], "kernel-declarations-covered")
            entries = {entry["name"]: entry for entry in receipt["files"]}
            self.assertEqual(len(entries), 12)
            hw20_bytes = {
                "amss.bin": b"wcn6855-amss",
                "board-2.bin": b"wcn6855-board",
                "m3.bin": b"wcn6855-m3",
                "regdb.bin": b"wcn6855-regdb",
                "nfa765/amss.bin": b"wcn6855-nfa765-amss",
                "nfa765/m3.bin": b"wcn6855-nfa765-m3",
            }
            for relative, payload in hw20_bytes.items():
                entry = entries[f"ath11k/WCN6855/hw2.1/{relative}"]
                self.assertEqual(
                    entry["sha256"], hashlib.sha256(payload).hexdigest()
                )
                self.assertEqual(
                    entry["source"], f"/lib/firmware/ath11k/WCN6855/hw2.0/{relative}"
                )

    def test_owner_prune_keeps_hw21_whence_links_and_targets(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = self.make_glob_rootfs_with_hw21_links(Path(raw))
            firmware = root / "lib/firmware"
            (firmware / "unused.bin").write_bytes(b"unused")

            result = POLICY.prune_unreferenced_firmware(root)

            self.assertEqual(result["removed_files"], 1)
            hw21 = firmware / "ath11k/WCN6855/hw2.1"
            for relative in (
                "amss.bin",
                "board-2.bin",
                "m3.bin",
                "regdb.bin",
                "nfa765/amss.bin",
                "nfa765/m3.bin",
            ):
                self.assertTrue((hw21 / relative).is_symlink(), relative)
                self.assertTrue((hw21 / relative).resolve().is_file(), relative)
            self.assertTrue((firmware / "ath11k/WCN6855/hw2.0/board-2.bin").is_file())
            self.assertFalse((firmware / "unused.bin").exists())

    def test_mt76x2u_coverage_uses_mediatek_mt76x2e_file_set(self) -> None:
        # Kernel 6.6 mt76x2u declares firmware=mt7662.bin and
        # firmware=mt7662_rom_patch.bin (usb.c MODULE_FIRMWARE). The
        # Buildroot MT76X2E option installs exactly those two files
        # under mediatek/, with top-level WHENCE aliases. Simulate
        # that layout: coverage must pass and name both files.
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            module = (
                root
                / "lib/modules/6.6.158/kernel/drivers/net/wireless/mediatek/mt76/mt76x2/mt76x2u.ko"
            )
            module.parent.mkdir(parents=True)
            module.write_bytes(
                b"fixture\x00firmware=mt7662.bin\x00firmware=mt7662_rom_patch.bin\x00"
            )
            firmware = root / "lib/firmware"
            (firmware / "mediatek").mkdir(parents=True)
            (firmware / "mediatek/mt7662.bin").write_bytes(b"mt7662-firmware")
            (firmware / "mediatek/mt7662_rom_patch.bin").write_bytes(b"mt7662-rom-patch")
            try:
                (firmware / "mt7662.bin").symlink_to("mediatek/mt7662.bin")
                (firmware / "mt7662_rom_patch.bin").symlink_to(
                    "mediatek/mt7662_rom_patch.bin"
                )
            except OSError as exc:
                self.skipTest(f"symlink creation is unavailable: {exc}")
            receipt = POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")
            self.assertEqual(receipt["selected_firmware_count"], 2)
            self.assertEqual(
                sorted(entry["name"] for entry in receipt["files"]),
                ["mt7662.bin", "mt7662_rom_patch.bin"],
            )
            self.assertTrue(
                all(
                    entry["source"].startswith("/lib/firmware/mediatek/")
                    for entry in receipt["files"]
                )
            )

    def test_mt76x2u_coverage_fails_without_top_level_firmware_alias(self) -> None:
        # Same module and mediatek/ payload, but no top-level WHENCE
        # aliases: the kernel requests the bare names, so coverage
        # must fail closed instead of silently covering the module.
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            module = (
                root
                / "lib/modules/6.6.158/kernel/drivers/net/wireless/mediatek/mt76/mt76x2/mt76x2u.ko"
            )
            module.parent.mkdir(parents=True)
            module.write_bytes(
                b"fixture\x00firmware=mt7662.bin\x00firmware=mt7662_rom_patch.bin\x00"
            )
            firmware = root / "lib/firmware"
            (firmware / "mediatek").mkdir(parents=True)
            (firmware / "mediatek/mt7662.bin").write_bytes(b"mt7662-firmware")
            (firmware / "mediatek/mt7662_rom_patch.bin").write_bytes(b"mt7662-rom-patch")
            with self.assertRaises(POLICY.FirmwareSelectionError):
                POLICY.coverage_receipt(root, log_prefix="ORDAX_TEST")


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "tools/owner-usb-dev-image/build.py"
SPEC = importlib.util.spec_from_file_location("ordax_owner_usb_dev_image_test", BUILDER_PATH)
assert SPEC is not None and SPEC.loader is not None
IMAGE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = IMAGE
SPEC.loader.exec_module(IMAGE)


class OwnerUsbDevImageContractTests(unittest.TestCase):
    def test_contract_is_internal_two_partition_git_first_image(self):
        contract = IMAGE.load_contract()
        self.assertEqual(contract["image_size_bytes"], 4_000_000_000)
        self.assertEqual([part["label"] for part in contract["partition_layout"]], ["ORDAX-ESP", "ORDAX"])
        self.assertEqual(contract["rootfs_profile"], "owner-development")
        self.assertEqual(contract["update_mechanism"], "ordax-pull-git-first")
        self.assertFalse(contract["physical_boot_authorized"])
        self.assertFalse(contract["physical_write_authorized"])
        self.assertFalse(contract["public_release"])
        self.assertFalse(contract["secure_boot_proven"])
        self.assertEqual(
            contract["surface_runtime_path"],
            "state/ordax/runtime/native-surface/offline/native-surface-runtime.erofs",
        )
        self.assertEqual(
            contract["surface_runtime_pin_path"],
            "state/ordax/runtime/native-surface/offline/owner-surface-runtime.sha256",
        )

    def test_layout_is_sector_aligned_and_fills_ordax_partition(self):
        layout = IMAGE.layout_for(4_000_000_000)
        self.assertEqual(layout["image_size_bytes"] % 512, 0)
        self.assertEqual(layout["esp_sectors"], 524288)
        self.assertEqual(layout["ordax_start_sector"], 526336)
        self.assertEqual(layout["total_sectors"] * 512, 4_000_000_000)
        self.assertGreater(layout["ordax_sectors"], 7_000_000)
        self.assertEqual(layout["ordax_sectors"], 7_286_131)
        with self.assertRaises(IMAGE.ImageError):
            IMAGE.layout_for(4_000_000_001)

    def test_partition_table_accepts_only_canonical_two_partition_layout(self):
        layout = IMAGE.layout_for(4_000_000_000)
        table = {
            "partitiontable": {
                "label": "gpt",
                "sectorsize": 512,
                "partitions": [
                    {"start": 2048, "size": 524288, "name": "ORDAX-ESP", "type": IMAGE.EFI_GUID},
                    {"start": 526336, "size": layout["ordax_sectors"], "name": "ORDAX", "type": IMAGE.LINUX_GUID},
                ],
            }
        }
        with mock.patch.object(IMAGE, "run", side_effect=["", json.dumps(table)]):
            result = IMAGE.verify_partition_table(Path("unused.img"), layout)
        self.assertEqual(result["partition_count"], 2)
        self.assertEqual(result["partitions"][1]["label"], "ORDAX")

        table["partitiontable"]["partitions"].append(
            {"start": 1, "size": 1, "name": "ORDAX-DATA", "type": IMAGE.LINUX_GUID}
        )
        with mock.patch.object(IMAGE, "run", side_effect=["", json.dumps(table)]):
            with self.assertRaises(IMAGE.ImageError):
                IMAGE.verify_partition_table(Path("unused.img"), layout)

    def test_canonical_rootfs_consumer_is_loaded_for_materialization(self):
        consumer = IMAGE.load_rootfs_consumer()
        self.assertTrue(callable(consumer._validate_rootfs_archive))
        self.assertTrue(callable(consumer.verify_rootfs_content))
        self.assertTrue(callable(consumer._extract_compressed_rootfs))
        self.assertTrue(callable(consumer._verify_materialized_tree))

    def test_base_candidate_commit_mismatch_fails_before_asset_use(self):
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary)
            (candidate / "dev-base.json").write_text(
                json.dumps({"source_commit": "1" * 40}), encoding="utf-8"
            )
            with mock.patch.object(IMAGE, "run", return_value=""):
                with self.assertRaisesRegex(IMAGE.ImageError, "requested source commit"):
                    IMAGE.candidate_inputs(candidate, "2" * 40)

    def test_surface_runtime_seed_writes_erofs_and_sha256sum_pin(self):
        import hashlib

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "native-surface-runtime.erofs"
            payload = b"erofs-fixture-bytes\n"
            source.write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            mountpoint = root / "mnt"
            mountpoint.mkdir()
            destination = IMAGE.install_surface_runtime(mountpoint, source, digest)
            self.assertEqual(destination.read_bytes(), payload)
            pin = mountpoint / IMAGE.SURFACE_RUNTIME_PIN_RELATIVE
            self.assertEqual(
                pin.read_text(encoding="ascii"),
                f"{digest}  /state/ordax/runtime/native-surface/offline/"
                "native-surface-runtime.erofs\n",
            )
            with self.assertRaises(IMAGE.ImageError):
                IMAGE.install_surface_runtime(mountpoint, source, "0" * 64)

    def test_first_run_seed_boots_straight_to_desktop(self):
        # The native host reads /var/lib/ordax/first-run.json, bind-mounted
        # from state/ordax/native-state; the seed must pass its real
        # validator as a completed local-only receipt (no PIN/password).
        host_path = ROOT / "system/surface/runtime/native_host_server.py"
        spec = importlib.util.spec_from_file_location("ordax_native_host_seed_test", host_path)
        assert spec is not None and spec.loader is not None
        host = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = host
        spec.loader.exec_module(host)
        with tempfile.TemporaryDirectory() as temporary:
            mountpoint = Path(temporary)
            destination = IMAGE.seed_first_run_complete(mountpoint)
            self.assertEqual(
                destination,
                mountpoint / "state/ordax/native-state/first-run.json",
            )
            payload = json.loads(destination.read_text(encoding="utf-8"))
            self.assertTrue(host.valid_first_run_state(payload))
            self.assertTrue(payload["completed"])
            self.assertEqual(payload["locale"], "pt-BR")
            self.assertEqual(payload["accountMode"], "local-only")
            self.assertNotIn("systemTerms", payload)
            self.assertEqual(destination.stat().st_mode & 0o777, 0o600)

    def test_first_run_seed_pending_variant_seeds_no_receipt(self):
        # apply_first_run_seed is the single point that decides the
        # variant: "pending" writes nothing (the stick boots into the
        # Welcome/OOBE flow prove_oobe.py exercises), "completed" is
        # the desktop seed above, and any other value is a build
        # error, never a silent default.
        with tempfile.TemporaryDirectory() as temporary:
            mountpoint = Path(temporary)
            receipt_path = mountpoint / "state/ordax/native-state/first-run.json"
            self.assertEqual(
                IMAGE.apply_first_run_seed(mountpoint, "pending"), "pending")
            self.assertFalse(receipt_path.exists())
            self.assertEqual(
                IMAGE.apply_first_run_seed(mountpoint, "completed"),
                "completed")
            self.assertTrue(receipt_path.is_file())
            with self.assertRaises(IMAGE.ImageError):
                IMAGE.apply_first_run_seed(mountpoint, "skipped")

    def test_graphics_probe_default_entry_is_byte_identical(self):
        # The probe-off default reproduces the historical dev entry
        # exactly: the #2613 token exists only in the "on" variant,
        # so the owner's stick image is unchanged by this axis.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp = root / "esp"
            sources = []
            for name in ("bootloader.efi", "vmlinuz", "initrd.gz"):
                source = root / name
                source.write_bytes(b"x")
                sources.append(source)
            IMAGE.install_loader(esp, sources[0], sources[1], sources[2], 0)
            normal = (esp / "loader/entries/ordax-dev.conf").read_text(
                encoding="utf-8")
            self.assertEqual(
                normal,
                "title OrdaX Owner Development\n"
                "linux /ordax/vmlinuz\n"
                "initrd /ordax/initrd.gz\n"
                "options console=ttyS0,115200n8 console=tty0 quiet "
                "loglevel=3 ordax.distribution_profile=owner-development "
                "ordax.base_slot=a\n")
            self.assertNotIn(IMAGE.GRAPHICS_PROBE_TOKEN, normal)

    def test_graphics_probe_on_arms_only_the_dev_entry(self):
        # "on" appends the token to the dev entry's cmdline -- the
        # single point the #2613 attribution consumers read -- and
        # nowhere else: the recovery entry stays the diagnostic path
        # without Surface instrumentation. An unknown state is a
        # build error, never a silent default.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp = root / "esp"
            sources = []
            for name in ("bootloader.efi", "vmlinuz", "initrd.gz"):
                source = root / name
                source.write_bytes(b"x")
                sources.append(source)
            IMAGE.install_loader(esp, sources[0], sources[1], sources[2], 0,
                                 graphics_probe="on")
            normal = (esp / "loader/entries/ordax-dev.conf").read_text(
                encoding="utf-8")
            self.assertIn(
                "ordax.base_slot=a " + IMAGE.GRAPHICS_PROBE_TOKEN + "\n",
                normal)
            recovery = (esp / "loader/entries/ordax-dev-recovery.conf").read_text(
                encoding="utf-8")
            self.assertNotIn(IMAGE.GRAPHICS_PROBE_TOKEN, recovery)
            with self.assertRaises(IMAGE.ImageError):
                IMAGE.install_loader(esp, sources[0], sources[1], sources[2], 0,
                                     graphics_probe="armed")

    def test_receipt_graphics_probe_is_validated(self):
        # The build receipt records the variant so a #2613 matrix
        # cell can trust the pairing; an unknown value must fail
        # verification instead of letting an attribution claim ride
        # an image that was never armed.
        build = (ROOT / "tools/owner-usb-dev-image/build.py").read_text()
        self.assertIn('"graphics_probe": graphics_probe', build)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / "img"
            image.write_bytes(b"x")
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps({"graphics_probe": "armed"}))
            with self.assertRaises(IMAGE.ImageError):
                IMAGE.verify_image(image, receipt, "0" * 40)

    def test_receipt_first_run_seed_is_validated(self):
        # The build receipt records the variant so a proof can trust
        # the pairing; an unknown value must fail verification instead
        # of letting an OOBE claim ride a desktop image (or the
        # reverse).
        build = (ROOT / "tools/owner-usb-dev-image/build.py").read_text()
        self.assertIn('"first_run_seed": first_run_seed', build)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / "img"
            image.write_bytes(b"x")
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps({"first_run_seed": "skipped"}))
            with self.assertRaises(IMAGE.ImageError):
                IMAGE.verify_image(image, receipt, "0" * 40)

    def test_github_token_seed_like_mcp_key(self):
        # Same pattern as seed_mcp_key: env secret -> 0600 file under
        # state/ordax/mcp/, absent/short secret -> no file, fail-soft.
        token = "ghp_" + "x" * 36
        with tempfile.TemporaryDirectory() as temporary:
            mountpoint = Path(temporary)
            with mock.patch.dict(os.environ, {"ORDAX_STICK_GITHUB_TOKEN": token}):
                self.assertTrue(IMAGE.seed_github_token(mountpoint))
            destination = mountpoint / "state/ordax/mcp/github-token"
            self.assertEqual(destination.read_text(encoding="ascii"), token + "\n")
            self.assertEqual(destination.stat().st_mode & 0o777, 0o600)
            self.assertEqual(destination.parent.stat().st_mode & 0o777, 0o700)
        with tempfile.TemporaryDirectory() as temporary:
            mountpoint = Path(temporary)
            with mock.patch.dict(os.environ, {"ORDAX_STICK_GITHUB_TOKEN": ""}):
                self.assertFalse(IMAGE.seed_github_token(mountpoint))
            with mock.patch.dict(os.environ, {"ORDAX_STICK_GITHUB_TOKEN": "short"}):
                self.assertFalse(IMAGE.seed_github_token(mountpoint))
            self.assertFalse(
                (mountpoint / "state/ordax/mcp/github-token").exists()
            )

    def test_github_token_with_embedded_whitespace_is_not_seeded(self):
        # Paste accident (newline/space inside) would corrupt the
        # Authorization header; refuse instead of shipping broken push.
        for bad in ("github_pat_abc def1234567890", "github_pat_abc\ndef1234567890"):
            with tempfile.TemporaryDirectory() as temporary:
                mountpoint = Path(temporary)
                with mock.patch.dict(os.environ, {"ORDAX_STICK_GITHUB_TOKEN": bad}):
                    self.assertFalse(IMAGE.seed_github_token(mountpoint))
                self.assertFalse(
                    (mountpoint / "state/ordax/mcp/github-token").exists())

    def test_receipt_seeded_credentials_are_booleans_only(self):
        # Absent provisioning must be visible in the receipt; a value
        # smuggled into seeded_credentials must fail verification.
        build = (ROOT / "tools/owner-usb-dev-image/build.py").read_text()
        self.assertIn('"seeded_credentials"', build)
        self.assertIn('"github_token": github_token_seeded', build)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image = root / "img"
            image.write_bytes(b"x")
            receipt = root / "receipt.json"
            receipt.write_text(json.dumps(
                {"seeded_credentials": {"mcp_key": True,
                                        "github_token": "leaked"}}))
            with self.assertRaises(IMAGE.ImageError):
                IMAGE.verify_image(image, receipt, "0" * 40)

    def test_loader_is_fast_and_normal_boot_is_quiet_recovery_verbose(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            esp = root / "esp"
            sources = []
            for name in ("bootloader.efi", "vmlinuz", "initrd.gz"):
                source = root / name
                source.write_bytes(b"x")
                sources.append(source)
            IMAGE.install_loader(esp, sources[0], sources[1], sources[2], 0)
            loader = (esp / "loader/loader.conf").read_text(encoding="utf-8")
            self.assertIn("timeout 1", loader.splitlines())
            normal = (esp / "loader/entries/ordax-dev.conf").read_text(encoding="utf-8")
            # Serial first (diagnostics/QEMU markers), physical console
            # last, kernel quiet with errors only on the normal path.
            self.assertIn("console=ttyS0,115200n8 console=tty0 quiet loglevel=3", normal)
            recovery = (esp / "loader/entries/ordax-dev-recovery.conf").read_text(encoding="utf-8")
            self.assertIn("console=ttyS0,115200n8 console=tty0 loglevel=7", recovery)
            self.assertNotIn("quiet", recovery)
            self.assertIn("title OrdaX Owner Development - Recuperacao", recovery)

    def test_partition_and_disk_guids_are_stable_per_commit(self):
        commit = "a" * 40
        self.assertEqual(IMAGE.deterministic_uuid(commit, "disk"), IMAGE.deterministic_uuid(commit, "disk"))
        self.assertNotEqual(IMAGE.deterministic_uuid(commit, "disk"), IMAGE.deterministic_uuid(commit, "partition-1"))
        with self.assertRaises(IMAGE.ImageError):
            IMAGE.deterministic_uuid("A" * 40, "disk")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Regressions for read-only OrdaX ESP discovery."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "system/services/base-update/esp_discovery.py"


def load_module():
    spec = spec_from_file_location("ordax_esp_discovery_test", MODULE)
    module = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


esp = load_module()


class EspDiscoveryTests(unittest.TestCase):
    def fixture(self, root: Path):
        dev = root / "dev"
        by_label = dev / "disk/by-label"
        sys_class = root / "sys/class/block"
        sys_devices = root / "sys/devices/platform/fake/block"

        dev.mkdir(parents=True)
        by_label.mkdir(parents=True)
        sys_class.mkdir(parents=True)

        for name in ("sda", "sdb"):
            disk = sys_devices / name
            disk.mkdir(parents=True)
            (disk / "removable").write_text("1\n" if name == "sda" else "0\n")
            (sys_class / name).symlink_to(disk)

        for disk_name, partitions in (("sda", ("sda1", "sda2", "sda3")), ("sdb", ("sdb1",))):
            disk = sys_devices / disk_name
            for name in partitions:
                partition = disk / name
                partition.mkdir()
                (partition / "partition").write_text(name[-1] + "\n", encoding="ascii")
                (sys_class / name).symlink_to(partition)
                (dev / name).write_bytes(b"fixture")

        (by_label / "ORDAX-ESP").symlink_to(Path("../../sda1"))
        (by_label / "ORDAX-DATA").symlink_to(Path("../../sda3"))
        return dev, by_label, sys_class

    def test_identifies_same_disk_esp_without_authorizing_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                result = esp.discover_esp(
                    root_source=dev / "sda2",
                    dev_root=dev,
                    by_label_root=by_label,
                    sys_class_block=sys_class,
                )

            self.assertEqual(result["$schema"], "prototype-ordax.esp-discovery/1")
            self.assertEqual(result["status"], "identified")
            self.assertEqual(result["filesystem_label"], "ORDAX-ESP")
            self.assertTrue(result["same_parent_disk"])
            self.assertEqual(result["parent_disk"], "sda")
            self.assertTrue(result["direct_partition_nodes"])
            self.assertFalse(result["mount_performed"])
            self.assertFalse(result["write_authorized"])
            self.assertFalse(result["activation_authorized"])
            self.assertEqual(Path(result["root_device"]), dev / "sda2")
            self.assertEqual(Path(result["esp_device"]), dev / "sda1")
            self.assertEqual(result["identity_source"], "by-label")

    def test_identifies_esp_without_udev_label_link(self):
        # Minimal Base boots devtmpfs without udev: no by-label link even
        # with a healthy ESP. Sysfs partition 1 on the root disk is the
        # physical identity, mirroring the owner-data partition 3 fallback.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-ESP").unlink()
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                result = esp.discover_esp(
                    root_source=dev / "sda2",
                    dev_root=dev,
                    by_label_root=by_label,
                    sys_class_block=sys_class,
                )
            self.assertEqual(Path(result["esp_device"]), dev / "sda1")
            self.assertEqual(result["identity_source"], "sysfs-partition-1")
            self.assertFalse(result["write_authorized"])

    def test_sysfs_fallback_rejects_foreign_partition_one_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-ESP").unlink()
            uevent = root / "sys/devices/platform/fake/block/sda/sda1/uevent"
            uevent.write_text("PARTNAME=EFI system partition\n", encoding="ascii")
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(
                    esp.EspDiscoveryError, "not named ORDAX-ESP"
                ):
                    esp.discover_esp(
                        root_source=dev / "sda2",
                        dev_root=dev,
                        by_label_root=by_label,
                        sys_class_block=sys_class,
                    )

    def test_label_link_to_non_first_partition_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-ESP").unlink()
            (by_label / "ORDAX-ESP").symlink_to(Path("../../sda3"))
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(
                    esp.EspDiscoveryError, "not partition 1"
                ):
                    esp.discover_esp(
                        root_source=dev / "sda2",
                        dev_root=dev,
                        by_label_root=by_label,
                        sys_class_block=sys_class,
                    )

    def test_owner_data_requires_same_removable_usb_partition_three(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                result = esp.discover_owner_data(
                    root_source=dev / "sda2", dev_root=dev,
                    by_label_root=by_label, sys_class_block=sys_class,
                )
            self.assertEqual(Path(result["data_device"]), dev / "sda3")
            self.assertTrue(result["same_parent_disk"])
            self.assertFalse(result["write_authorized"])
            self.assertFalse(result["activation_authorized"])

    def test_owner_data_rejects_other_disk_and_nonremovable_root(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-DATA").unlink()
            (by_label / "ORDAX-DATA").symlink_to(Path("../../sdb1"))
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(esp.EspDiscoveryError, "label points outside"):
                    esp.discover_owner_data(
                        root_source=dev / "sda2", dev_root=dev,
                        by_label_root=by_label, sys_class_block=sys_class,
                    )
            (by_label / "ORDAX-DATA").unlink()
            (by_label / "ORDAX-DATA").symlink_to(Path("../../sda3"))
            (root / "sys/devices/platform/fake/block/sda/removable").write_text("0\n")
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(esp.EspDiscoveryError, "not on a removable disk"):
                    esp.discover_owner_data(
                        root_source=dev / "sda2", dev_root=dev,
                        by_label_root=by_label, sys_class_block=sys_class,
                    )

    def test_owner_data_detects_partition_three_without_udev_label_link(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-DATA").unlink()
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                result = esp.discover_owner_data(
                    root_source=dev / "sda2", dev_root=dev,
                    by_label_root=by_label, sys_class_block=sys_class,
                )
            self.assertEqual(result["data_device"], str(dev / "sda3"))
            self.assertFalse(result["mount_performed"])

    def test_owner_data_requires_unique_real_partition_three(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (sys_class / "sda3").unlink()
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(esp.EspDiscoveryError, "missing or ambiguous"):
                    esp.discover_owner_data(
                        root_source=dev / "sda2", dev_root=dev,
                        by_label_root=by_label, sys_class_block=sys_class,
                    )

    def test_owner_data_rejects_nonlink_udev_label(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-DATA").unlink()
            (by_label / "ORDAX-DATA").write_text("untrusted", encoding="ascii")
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(esp.EspDiscoveryError, "not a safe symlink"):
                    esp.discover_owner_data(
                        root_source=dev / "sda2", dev_root=dev,
                        by_label_root=by_label, sys_class_block=sys_class,
                    )

    def test_owner_data_skips_sibling_with_unreadable_partition_file(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (root / "sys/devices/platform/fake/block/sda/sda1/partition").write_bytes(b"\xff\xfe\n")
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                result = esp.discover_owner_data(
                    root_source=dev / "sda2", dev_root=dev,
                    by_label_root=by_label, sys_class_block=sys_class,
                )
            self.assertEqual(Path(result["data_device"]), dev / "sda3")

    def test_owner_data_names_unreadable_own_sysfs_values(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (root / "sys/devices/platform/fake/block/sda/removable").write_bytes(b"\xff\n")
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(esp.EspDiscoveryError, "sysfs value is unreadable"):
                    esp.discover_owner_data(
                        root_source=dev / "sda2", dev_root=dev,
                        by_label_root=by_label, sys_class_block=sys_class,
                    )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (root / "sys/devices/platform/fake/block/sda/sda2/partition").write_bytes(b"\xff\n")
            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(esp.EspDiscoveryError, "sysfs value is unreadable"):
                    esp.discover_owner_data(
                        root_source=dev / "sda2", dev_root=dev,
                        by_label_root=by_label, sys_class_block=sys_class,
                    )

    def test_rejects_same_label_on_another_disk(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-ESP").unlink()
            (by_label / "ORDAX-ESP").symlink_to(Path("../../sdb1"))

            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(
                    esp.EspDiscoveryError,
                    "not on the running root disk",
                ):
                    esp.discover_esp(
                        root_source=dev / "sda2",
                        dev_root=dev,
                        by_label_root=by_label,
                        sys_class_block=sys_class,
                    )

    def test_rejects_non_symlink_label_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            (by_label / "ORDAX-ESP").unlink()
            (by_label / "ORDAX-ESP").write_text("sda1\n", encoding="ascii")

            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(
                    esp.EspDiscoveryError,
                    "label link is missing or unsafe",
                ):
                    esp.discover_esp(
                        root_source=dev / "sda2",
                        dev_root=dev,
                        by_label_root=by_label,
                        sys_class_block=sys_class,
                    )

    def test_rejects_nested_or_mapper_style_root_device(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            dev, by_label, sys_class = self.fixture(root)
            mapper = dev / "mapper"
            mapper.mkdir()
            (mapper / "ordax-root").write_bytes(b"fixture")

            with mock.patch.object(esp, "_is_block_device", return_value=True):
                with self.assertRaisesRegex(
                    esp.EspDiscoveryError,
                    "direct /dev block node",
                ):
                    esp.discover_esp(
                        root_source=mapper / "ordax-root",
                        dev_root=dev,
                        by_label_root=by_label,
                        sys_class_block=sys_class,
                    )


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Regress the read-only ESP preflight against escaped mountinfo records.

The kernel escapes spaces, tabs, newlines and backslashes in mountinfo
path fields (``\\040`` etc.). The efivarfs preflight in the same directory
already decodes those escapes; the ESP preflight compared the raw field,
so a mountpoint whose path contains a space was invisible to it: a good
mount was reported "not observable" and, inversely, the post-unmount
check could certify ``mount_released`` while the ESP was still mounted.
"""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import stat
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "system/services/base-update/esp_readonly.py"


def load_module():
    spec = spec_from_file_location("ordax_esp_readonly_test", MODULE)
    module = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


readonly = load_module()

DISCOVERY = {
    "filesystem_label": "ORDAX-ESP",
    "root_device": "/dev/sda2",
    "esp_device": "/dev/sda1",
    "parent_disk": "sda",
}


def mountinfo_line(mountpoint: Path, source: str = "/dev/sda1") -> str:
    escaped = (
        str(mountpoint)
        .replace("\\", r"\134")
        .replace(" ", r"\040")
        .replace("\t", r"\011")
        .replace("\n", r"\012")
    )
    return f"36 25 8:1 / {escaped} ro,nosuid,nodev,noexec - vfat {source} ro\n"


class MountRecordEscapesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="esp-readonly-"))
        self.mountinfo = self.tmp / "mountinfo"

    def test_record_with_escaped_mountpoint_is_found(self):
        mountpoint = self.tmp / "esp mount"
        self.mountinfo.write_text(mountinfo_line(mountpoint), encoding="utf-8")
        record = readonly._mount_record(self.mountinfo, mountpoint)
        self.assertIsNotNone(record)
        self.assertEqual(record["mountpoint"], str(mountpoint))
        self.assertEqual(record["root"], "/")
        self.assertEqual(record["filesystem"], "vfat")
        self.assertEqual(record["source"], "/dev/sda1")
        self.assertTrue(
            readonly.REQUIRED_MOUNT_OPTIONS.issubset(record["options"])
        )

    def test_record_with_escaped_source_is_decoded(self):
        mountpoint = self.tmp / "esp"
        self.mountinfo.write_text(
            mountinfo_line(mountpoint, source=r"/dev/disk/by-label/ORDAX\040ESP"),
            encoding="utf-8",
        )
        record = readonly._mount_record(self.mountinfo, mountpoint)
        self.assertIsNotNone(record)
        self.assertEqual(record["source"], "/dev/disk/by-label/ORDAX ESP")

    def test_unescaped_record_still_found(self):
        mountpoint = self.tmp / "esp"
        self.mountinfo.write_text(mountinfo_line(mountpoint), encoding="utf-8")
        self.assertIsNotNone(readonly._mount_record(self.mountinfo, mountpoint))


class PreflightEscapedMountpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="esp-preflight-"))
        self.mount_root = self.tmp / "esp mount"
        self.mountinfo = self.tmp / "mountinfo"
        self.mountinfo.write_text("", encoding="utf-8")
        self.line = mountinfo_line(self.mount_root)
        self._orig_discover = readonly._discovery.discover_esp
        self._orig_layout = readonly._layout.inspect_layout
        readonly._discovery.discover_esp = lambda **kw: dict(DISCOVERY)
        readonly._layout.inspect_layout = lambda root: {"status": "valid"}

    def tearDown(self):
        readonly._discovery.discover_esp = self._orig_discover
        readonly._layout.inspect_layout = self._orig_layout

    def _script(self, name: str, body: str) -> Path:
        path = self.tmp / name
        path.write_text(body, encoding="utf-8")
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return path

    def _mount_command(self) -> Path:
        return self._script(
            "fake-mount",
            f"#!/bin/sh\nprintf '%s\\n' '{self.line.strip()}' >> '{self.mountinfo}'\n",
        )

    def _umount_command(self, *, removes: bool = True) -> Path:
        if removes:
            body = (
                "#!/bin/sh\n"
                f"grep -v 'esp' '{self.mountinfo}' > '{self.mountinfo}.tmp' || true\n"
                f"mv '{self.mountinfo}.tmp' '{self.mountinfo}'\n"
            )
        else:
            body = "#!/bin/sh\nexit 0\n"
        return self._script("fake-umount" if removes else "fake-umount-noop", body)

    def _run(self, **overrides):
        kwargs = {
            "root_source": Path("/dev/sda2"),
            "mount_root": self.mount_root,
            "mountinfo": self.mountinfo,
            "mount_command": self._mount_command(),
            "umount_command": self._umount_command(),
        }
        kwargs.update(overrides)
        return readonly.readonly_preflight(**kwargs)

    def test_preflight_succeeds_with_spaced_mount_root(self):
        result = self._run()
        self.assertEqual(result["status"], "valid")
        self.assertTrue(result["mount_released"])
        self.assertNotIn("esp", self.mountinfo.read_text(encoding="utf-8"))

    def test_mount_remaining_after_unmount_is_not_certified_released(self):
        with self.assertRaises(readonly.EspReadonlyPreflightError) as ctx:
            self._run(umount_command=self._umount_command(removes=False))
        self.assertIn("remained active after unmount", str(ctx.exception))

    def test_already_occupied_escaped_mountpoint_is_rejected(self):
        self.mountinfo.write_text(self.line, encoding="utf-8")
        with self.assertRaises(readonly.EspReadonlyPreflightError) as ctx:
            self._run()
        self.assertIn("already occupied", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

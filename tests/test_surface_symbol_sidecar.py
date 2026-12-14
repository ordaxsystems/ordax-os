#!/usr/bin/env python3
"""Symbol sidecar: unstripped libraries retained host-side, build-id bound.

The shipped Surface EROFS keeps the Buildroot default stripped bytes.
These tests pin the opt-in sidecar contract: collection mirrors the
shipped libraries with unstripped staging copies whose GNU build-id
matches, a counterpart from another build (or a stripped one) fails by
name before anything is written, and a component without a sidecar
keeps exactly its historical cache shape.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "bootstrap/surface-runtime/build.py"
CACHE = ROOT / "tools/ci/independent_surface_component_cache.py"
COMMIT = "a" * 40
ROOTFS_SHA = "c" * 64


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def elf_bytes(build_id: bytes | None, *, symtab: bool) -> bytes:
    """Minimal ELF64 shared object with a GNU build-id note section."""
    section_defs: list[tuple[str, int, bytes]] = [("", 0, b"")]
    if build_id is not None:
        note = struct.pack("<III", 4, len(build_id), 3) + b"GNU\0" + build_id
        note += b"\0" * (-len(build_id) % 4)
        section_defs.append((".note.gnu.build-id", 7, note))
    if symtab:
        section_defs.append((".symtab", 2, b"\0" * 24))
    shstr = b"\0"
    offsets: dict[str, int] = {}
    for name, _type, _data in section_defs[1:]:
        offsets[name] = len(shstr)
        shstr += name.encode() + b"\0"
    offsets[".shstrtab"] = len(shstr)
    shstr += b".shstrtab\0"
    section_defs.append((".shstrtab", 3, shstr))
    body = bytearray(b"\0" * 64)
    headers = []
    for name, sh_type, data in section_defs:
        offset = len(body) if data else 0
        body += data
        headers.append((offsets.get(name, 0), sh_type, offset, len(data)))
    shoff = len(body)
    for name_offset, sh_type, offset, size in headers:
        body += struct.pack(
            "<IIQQQQIIQQ", name_offset, sh_type, 0, 0, offset, size, 0, 0, 1, 0)
    ident = b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\0" * 8
    body[:64] = ident + struct.pack(
        "<HHIQQQIHHHHHH", 3, 0x3E, 1, 0, 0, shoff, 0, 64, 0, 0, 64,
        len(headers), len(headers) - 1)
    return bytes(body)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class SymbolSidecarBuildTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = load_module("surface_build_sidecar", BUILDER)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ordax-sidecar-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.target = base / "target"
        self.staging = base / "staging"
        self.out = base / "out"
        self.out.mkdir(parents=True)

    def plant(self, relative: str, build_id: bytes, *, staging_id: bytes | None = None,
              staging_symtab: bool = True, staging: bool = True) -> None:
        target_path = self.target / relative
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(elf_bytes(build_id, symtab=False))
        if staging:
            staging_path = self.staging / relative
            staging_path.parent.mkdir(parents=True, exist_ok=True)
            staging_path.write_bytes(
                elf_bytes(build_id if staging_id is None else staging_id,
                          symtab=staging_symtab))

    def collect(self) -> dict:
        return self.build.collect_symbol_sidecar(
            target_root=self.target,
            staging_root=self.staging,
            out_dir=self.out,
            rootfs_tar_sha256=ROOTFS_SHA,
            image={"name": "native-surface-runtime.erofs",
                   "sha256": "d" * 64, "uuid": "image-uuid"},
            resolved_config_sha256="e" * 64,
        )

    def test_collect_matches_by_build_id(self):
        webkit = bytes.fromhex("aa" * 20)
        libegl = bytes.fromhex("bb" * 20)
        dri = bytes.fromhex("cc" * 20)
        self.plant("usr/lib/libwebkit2gtk-4.1.so.0", webkit)
        self.plant("usr/lib/libEGL.so.1", libegl)
        self.plant("usr/lib/dri/iris_dri.so", dri)
        # Not a sidecar library: never mirrored, never required.
        self.plant("usr/lib/libc.so.6", bytes.fromhex("dd" * 20), staging=False)
        # A soname symlink to a collected file is not a second member.
        link = self.target / "usr/lib/libwebkit2gtk-4.1.so"
        link.symlink_to("libwebkit2gtk-4.1.so.0")

        manifest = self.collect()
        self.assertEqual(manifest["rootfs_tar_sha256"], ROOTFS_SHA)
        libraries = {entry["path"]: entry for entry in manifest["libraries"]}
        self.assertEqual(sorted(libraries), [
            "usr/lib/dri/iris_dri.so",
            "usr/lib/libEGL.so.1",
            "usr/lib/libwebkit2gtk-4.1.so.0",
        ])
        self.assertEqual(libraries["usr/lib/libwebkit2gtk-4.1.so.0"]["build_id"],
                         webkit.hex())
        archive_path = self.out / self.build.SYMBOL_SIDECAR_ARCHIVE
        with tarfile.open(archive_path, "r:") as archive:
            member = archive.getmember("usr/lib/libEGL.so.1")
            stream = archive.extractfile(member)
            assert stream is not None
            self.assertEqual(stream.read(),
                             (self.staging / "usr/lib/libEGL.so.1").read_bytes())
        provenance = {
            "rootfs_tar_sha256": ROOTFS_SHA,
            "image": {"name": "native-surface-runtime.erofs", "sha256": "d" * 64},
        }
        self.assertEqual(
            self.build.validate_symbol_sidecar(self.out, provenance), manifest)

    def test_sidecar_from_another_build_is_rejected(self):
        self.plant("usr/lib/libjavascriptcoregtk-4.1.so.0",
                   bytes.fromhex("aa" * 20), staging_id=bytes.fromhex("ff" * 20))
        with self.assertRaisesRegex(self.build.SurfaceBuildError,
                                    "build-id mismatch"):
            self.collect()
        # Validation precedes publication: nothing was written.
        self.assertFalse((self.out / self.build.SYMBOL_SIDECAR_MANIFEST).exists())
        self.assertFalse((self.out / self.build.SYMBOL_SIDECAR_ARCHIVE).exists())

    def test_stripped_counterpart_is_rejected(self):
        self.plant("usr/lib/libstdc++.so.6", bytes.fromhex("aa" * 20),
                   staging_symtab=False)
        with self.assertRaisesRegex(self.build.SurfaceBuildError,
                                    "counterpart is stripped"):
            self.collect()

    def test_missing_counterpart_is_rejected(self):
        self.plant("usr/lib/libgbm.so.1", bytes.fromhex("aa" * 20), staging=False)
        with self.assertRaisesRegex(self.build.SurfaceBuildError,
                                    "lacks an unstripped counterpart"):
            self.collect()

    def test_absent_sidecar_validates_as_none(self):
        provenance = {"rootfs_tar_sha256": ROOTFS_SHA, "image": {}}
        self.assertIsNone(
            self.build.validate_symbol_sidecar(self.out, provenance))

    def test_sidecar_keyed_to_another_rootfs_is_rejected(self):
        self.plant("usr/lib/libEGL.so.1", bytes.fromhex("aa" * 20))
        self.collect()
        provenance = {
            "rootfs_tar_sha256": "0" * 64,
            "image": {"name": "native-surface-runtime.erofs", "sha256": "d" * 64},
        }
        with self.assertRaisesRegex(self.build.SurfaceBuildError,
                                    "keyed to another rootfs"):
            self.build.validate_symbol_sidecar(self.out, provenance)


class SymbolSidecarCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module("independent_surface_component_cache_sidecar", CACHE)

    def setUp(self):
        self.old_env = os.environ.get("ORDAX_COMPONENT_CACHE_ENVIRONMENT")
        os.environ["ORDAX_COMPONENT_CACHE_ENVIRONMENT"] = "Linux/X64/ubuntu24/image-v1"
        self.temp = tempfile.TemporaryDirectory(prefix="ordax-sidecar-cache-")
        self.addCleanup(self.temp.cleanup)
        self.root = self.make_root(Path(self.temp.name) / "root")
        self.out = self.make_output(Path(self.temp.name) / "out")

    def tearDown(self):
        if self.old_env is None:
            os.environ.pop("ORDAX_COMPONENT_CACHE_ENVIRONMENT", None)
        else:
            os.environ["ORDAX_COMPONENT_CACHE_ENVIRONMENT"] = self.old_env

    def make_root(self, base: Path) -> Path:
        for relative in self.mod.INPUTS:
            path = base / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(relative + "\n", encoding="utf-8")
        external = base / "bootstrap/surface-runtime/external/external.desc"
        external.parent.mkdir(parents=True, exist_ok=True)
        external.write_text("name: ORDAX_SURFACE\n", encoding="utf-8")
        for relative, value in (
            (self.mod.BUILDROOT_CONTRACT, {
                "$schema": "prototype-ordax.independent-base-experiment/1",
                "buildroot": {
                    "version": "2026.08",
                    "url": "https://buildroot.org/downloads/buildroot-2026.08.tar.xz",
                    "sha256": "a" * 64,
                },
            }),
            (self.mod.KERNEL_CONTRACT, {
                "$schema": "prototype-ordax.kernel-source/1",
                "version": "6.6.158",
            }),
        ):
            path = base / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value) + "\n", encoding="utf-8")
        return base

    def make_output(self, base: Path) -> Path:
        base.mkdir(parents=True)
        (base / "native-surface-runtime.erofs").write_bytes(b"erofs-bytes")
        (base / "provenance.json").write_text(json.dumps({
            "$schema": "prototype-ordax.surface-runtime-provenance/1",
            "source_commit": COMMIT,
            "rootfs_tar_sha256": ROOTFS_SHA,
        }) + "\n", encoding="utf-8")
        return base

    def plant_sidecar(self, rootfs_sha: str = ROOTFS_SHA) -> None:
        archive_bytes = b"sidecar-archive-bytes"
        (self.out / self.mod.SIDECAR_ARCHIVE).write_bytes(archive_bytes)
        (self.out / self.mod.SIDECAR_MANIFEST).write_text(json.dumps({
            "$schema": self.mod.SIDECAR_SCHEMA,
            "rootfs_tar_sha256": rootfs_sha,
            "archive": {
                "name": self.mod.SIDECAR_ARCHIVE,
                "sha256": sha256_bytes(archive_bytes),
                "size": len(archive_bytes),
            },
            "libraries": [],
        }) + "\n", encoding="utf-8")

    def verify(self) -> dict:
        return self.mod.verify(
            self.out, COMMIT, Path(self.temp.name) / "receipt.json",
            cache_hit=True, root=self.root)

    def test_record_without_sidecar_keeps_historical_shape(self):
        manifest = self.mod.record(self.out, COMMIT, root=self.root)
        self.assertNotIn("symbol_sidecar", manifest)
        self.assertEqual(set(manifest["artifacts"]),
                         {"provenance.json", "native-surface-runtime.erofs"})
        receipt = self.verify()
        self.assertNotIn("symbol_sidecar", receipt)

    def test_record_binds_sidecar_and_verify_checks_it(self):
        self.plant_sidecar()
        manifest = self.mod.record(self.out, COMMIT, root=self.root)
        self.assertEqual(manifest["symbol_sidecar"]["rootfs_tar_sha256"], ROOTFS_SHA)
        receipt = self.verify()
        self.assertEqual(receipt["symbol_sidecar"], manifest["symbol_sidecar"])
        (self.out / self.mod.SIDECAR_ARCHIVE).write_bytes(b"tampered")
        with self.assertRaises(self.mod.CacheError):
            self.verify()

    def test_sidecar_from_another_build_is_rejected_at_record(self):
        self.plant_sidecar(rootfs_sha="0" * 64)
        with self.assertRaisesRegex(self.mod.CacheError, "keyed to another rootfs"):
            self.mod.record(self.out, COMMIT, root=self.root)


if __name__ == "__main__":
    unittest.main()

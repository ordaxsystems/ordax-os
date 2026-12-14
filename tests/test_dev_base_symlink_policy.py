from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import gzip
import hashlib
import json
import os
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONSUMER = ROOT / "system" / "services" / "base-update" / "dev_channel.py"
SOURCE = "1" * 40


def load_module(path: Path, name: str):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


consumer = load_module(CONSUMER, "ordax_dev_base_symlink_policy_test")


def add_dir(archive: tarfile.TarFile, name: str) -> None:
    info = tarfile.TarInfo(name)
    info.type = tarfile.DIRTYPE
    info.mode = 0o755
    info.size = 0
    archive.addfile(info)


def add_file(archive: tarfile.TarFile, name: str, payload: bytes, mode: int = 0o755) -> None:
    info = tarfile.TarInfo(name)
    info.type = tarfile.REGTYPE
    info.mode = mode
    info.size = len(payload)
    import io
    archive.addfile(info, io.BytesIO(payload))


def add_symlink(archive: tarfile.TarFile, name: str, target: str, mode: int = 0o777) -> None:
    info = tarfile.TarInfo(name)
    info.type = tarfile.SYMTYPE
    info.mode = mode
    info.linkname = target
    info.size = 0
    archive.addfile(info)


def write_candidate(root: Path, *, sh_target: str = "busybox", extra_link: tuple[str, str] | None = None) -> Path:
    candidate = root / "candidate"
    candidate.mkdir()
    rootfs = candidate / "rootfs.tar"
    required_dirs = set(consumer.REQUIRED_ROOTFS_DIRS)
    for relative in consumer.REQUIRED_ROOTFS_PATHS:
        parent = Path(relative).parent
        while parent != Path("."):
            required_dirs.add(parent.as_posix())
            parent = parent.parent

    with tarfile.open(rootfs, "w", format=tarfile.GNU_FORMAT) as archive:
        for directory in sorted(required_dirs):
            add_dir(archive, directory)
        for relative in sorted(consumer.REQUIRED_ROOTFS_PATHS):
            if relative == "bin/sh":
                add_symlink(archive, relative, sh_target)
            else:
                add_file(archive, relative, f"fixture:{relative}\n".encode())
        if extra_link is not None:
            name, target = extra_link
            parent = Path(name).parent.as_posix()
            if parent not in required_dirs:
                add_dir(archive, parent)
            add_symlink(archive, name, target)

    kernel = b"kernel\n"
    initramfs = b"initramfs\n"
    (candidate / "vmlinuz").write_bytes(kernel)
    (candidate / "initrd.gz").write_bytes(initramfs)
    tag = consumer.candidate_tag(SOURCE)
    prefix = f"https://github.com/{consumer.REPOSITORY}/releases/download/{tag}"
    manifest = {
        "$schema": consumer.LEGACY_SCHEMA,
        "status": "development-candidate",
        "source_repository": consumer.REPOSITORY,
        "source_commit": SOURCE,
        "tag": tag,
        "activation": "inactive-slot-next-boot",
        "rootfs_activation": "slot-coupled-one-shot-health-gated",
        "manual_usb_rewrite_required": False,
        "kernel": {
            "name": "vmlinuz",
            "url": f"{prefix}/vmlinuz",
            "sha256": hashlib.sha256(kernel).hexdigest(),
            "size": len(kernel),
        },
        "initramfs": {
            "name": "initrd.gz",
            "url": f"{prefix}/initrd.gz",
            "sha256": hashlib.sha256(initramfs).hexdigest(),
            "size": len(initramfs),
        },
        "rootfs": {
            "name": "rootfs.tar",
            "url": f"{prefix}/rootfs.tar",
            "sha256": hashlib.sha256(rootfs.read_bytes()).hexdigest(),
            "size": rootfs.stat().st_size,
        },
    }
    (candidate / "dev-base.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return candidate


class DevBaseSymlinkPolicyTests(unittest.TestCase):
    def test_relative_internal_busybox_links_are_confined(self):
        self.assertEqual(
            consumer._confined_symlink_target("bin/sh", "busybox"),
            "bin/busybox",
        )
        self.assertEqual(
            consumer._confined_symlink_target("usr/bin/awk", "../../bin/busybox"),
            "bin/busybox",
        )

    def test_absolute_targets_are_confined_to_the_archive_root(self):
        # Absolute targets are root-relative inside the self-contained
        # archive (the pinned Buildroot linux-firmware directory copies
        # ship such links); they are never host-absolute.
        self.assertEqual(
            consumer._confined_symlink_target("bin/sh", "/bin/busybox"),
            "bin/busybox",
        )
        self.assertEqual(
            consumer._confined_symlink_target(
                "lib/firmware/amdgpu/example.bin", "/lib/firmware/amdgpu/real.bin"
            ),
            "lib/firmware/amdgpu/real.bin",
        )
        self.assertEqual(
            consumer._confined_symlink_target(
                "lib/firmware/amdgpu/example.bin", "/lib/firmware/../firmware/x.bin"
            ),
            "lib/firmware/x.bin",
        )

    def test_escaping_symlinks_are_rejected(self):
        for name, target in (
            ("bin/sh", "../../escape"),
            ("usr/bin/awk", "../../../escape"),
            ("bin/sh", "/../escape"),
            ("lib/firmware/amdgpu/example.bin", "/../../escape"),
            ("bin/sh", "/"),
            ("bin/sh", ""),
            ("bin/sh", "..\\escape"),
        ):
            with self.subTest(name=name, target=target):
                with self.assertRaisesRegex(
                    consumer.DevBaseChannelError, "unsafe symlink"
                ):
                    consumer._confined_symlink_target(name, target)

    @unittest.skipUnless(os.name == "posix", "symlink materialization requires POSIX")
    def test_materializes_absolute_link_confined_to_the_slot(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = write_candidate(
                root,
                extra_link=(
                    "lib/firmware/example.bin",
                    "/bin/busybox",
                ),
            )
            members = consumer._validate_rootfs_archive(candidate / "rootfs.tar")
            self.assertGreaterEqual(sum(member.issym() for member in members), 2)

            # The whole chain accepts the confined absolute link end to
            # end: archive validation confines the target to the archive
            # root, extraction keeps the link verbatim, and the
            # materialized-tree verification re-resolves it against the
            # slot root instead of the host root.
            materialized, reused = consumer.materialize_versioned_rootfs(
                candidate, SOURCE, root / "versions"
            )
            self.assertFalse(reused)
            link = materialized / "lib/firmware/example.bin"
            self.assertTrue(link.is_symlink())
            self.assertEqual(os.readlink(link), "/bin/busybox")
            consumer.verify_versioned_rootfs(materialized, SOURCE)

            # The reuse path re-verifies the same tree and accepts it too.
            same, reused = consumer.materialize_versioned_rootfs(
                candidate, SOURCE, root / "versions"
            )
            self.assertTrue(reused)
            self.assertEqual(same, materialized)

    @unittest.skipUnless(os.name == "posix", "symlink materialization requires POSIX")
    def test_compressed_transport_materializes_absolute_link(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = write_candidate(
                root,
                extra_link=(
                    "lib/firmware/example.bin",
                    "/bin/busybox",
                ),
            )
            raw = (candidate / "rootfs.tar").read_bytes()
            transport = root / "rootfs.tar.gz"
            transport.write_bytes(gzip.compress(raw, compresslevel=6, mtime=0))
            expected = {
                "size": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
            }

            consumer._validate_rootfs_archive(transport, compressed=True)
            installed = root / "installed"
            installed.mkdir()
            consumer._extract_compressed_rootfs(transport, installed, expected)
            link = installed / "lib/firmware/example.bin"
            self.assertTrue(link.is_symlink())
            self.assertEqual(os.readlink(link), "/bin/busybox")
            consumer._verify_materialized_tree(installed)

    @unittest.skipUnless(os.name == "posix", "symlink materialization requires POSIX")
    def test_compressed_extraction_rejects_absolute_escape_without_prevalidation(self):
        # The extraction filter itself is fail-closed: even when a caller
        # extracts an archive that was not validated first, an escaping
        # absolute target is refused instead of being written verbatim.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive_path = root / "evil.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                add_file(archive, "bin/busybox", b"busybox\n")
                add_symlink(archive, "lib/firmware/evil.bin", "/../../escape")
            raw_size = 0
            installed = root / "installed"
            installed.mkdir()
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError, "unsafe symlink escape"
            ):
                consumer._extract_compressed_rootfs(
                    archive_path,
                    installed,
                    {"size": raw_size, "sha256": "0" * 64},
                )

    @unittest.skipUnless(os.name == "posix", "symlink materialization requires POSIX")
    def test_materialized_tree_resolution_is_rerooted_and_fail_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)

            def build_tree(name: str, links: dict[str, str], files: tuple[str, ...] = ()) -> Path:
                tree = root / name
                tree.mkdir()
                for relative in files:
                    target = tree / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(b"payload\n")
                for relative, target in links.items():
                    link = tree / relative
                    link.parent.mkdir(parents=True, exist_ok=True)
                    link.symlink_to(target)
                return tree

            # Absolute chains, including a hop through an absolute
            # intermediate directory symlink, resolve inside the tree.
            confined = build_tree(
                "confined",
                {
                    "lib/firmware": "/usr/lib/firmware",
                    "lib/direct.bin": "/usr/lib/firmware/real.bin",
                    "etc/chain": "/lib/firmware/real.bin",
                },
                files=("usr/lib/firmware/real.bin",),
            )
            consumer._verify_materialized_tree(confined)

            # Every unsafe form still fails closed in this layer.
            for name, links in (
                ("dangling-absolute", {"lib/dead.bin": "/lib/not-there.bin"}),
                ("loop", {"a": "b", "b": "a"}),
                ("root-target", {"x": "/"}),
                ("absolute-escape", {"x": "/../../escape"}),
                ("relative-escape", {"x": "../../escape"}),
                ("chain-to-escape", {"a": "b", "b": "/../escape"}),
            ):
                with self.subTest(name=name):
                    tree = build_tree(name, links)
                    with self.assertRaisesRegex(
                        consumer.DevBaseChannelError, "unsafe symlink"
                    ):
                        consumer._verify_materialized_tree(tree)

    @unittest.skipUnless(os.name == "posix", "symlink materialization requires POSIX")
    def test_independent_materialize_accepts_absolute_link(self):
        proof = load_module(
            Path(__file__).resolve().parents[1]
            / "tools" / "dev-base-channel" / "prove_independent_rootfs.py",
            "ordax_f227_independent_proof",
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = write_candidate(
                root,
                extra_link=(
                    "lib/firmware/example.bin",
                    "/bin/busybox",
                ),
            )
            rootfs = candidate / "rootfs.tar"
            provenance = root / "provenance.json"
            provenance.write_text(
                json.dumps(
                    {
                        "$schema": "prototype-ordax.independent-base-provenance/1",
                        "status": "candidate-build-only",
                        "source_commit": SOURCE,
                        "profile": "owner-development",
                        "owner_development_capabilities_verified": True,
                        "artifacts": {
                            "rootfs.tar": hashlib.sha256(
                                rootfs.read_bytes()
                            ).hexdigest(),
                        },
                        "physical_artifact_authorized": False,
                        "signed_release_equivalence_proven": False,
                    }
                ),
                encoding="utf-8",
            )
            destination_parent = root / "materialized"
            destination_parent.mkdir()
            destination = destination_parent / "rootfs"

            result = proof.policy.materialize(
                rootfs=rootfs,
                provenance_path=provenance,
                expected_commit=SOURCE,
                destination=destination,
            )
            self.assertEqual(result["destination"], destination)
            link = destination / "lib/firmware/example.bin"
            self.assertTrue(link.is_symlink())
            self.assertEqual(os.readlink(link), "/bin/busybox")

    @unittest.skipUnless(os.name == "posix", "symlink materialization requires POSIX")
    def test_independent_materialize_rejects_absolute_escape(self):
        proof = load_module(
            Path(__file__).resolve().parents[1]
            / "tools" / "dev-base-channel" / "prove_independent_rootfs.py",
            "ordax_f227_independent_proof_escape",
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = write_candidate(
                root,
                extra_link=(
                    "lib/firmware/evil.bin",
                    "/../../escape",
                ),
            )
            rootfs = candidate / "rootfs.tar"
            provenance = root / "provenance.json"
            provenance.write_text(
                json.dumps(
                    {
                        "$schema": "prototype-ordax.independent-base-provenance/1",
                        "status": "candidate-build-only",
                        "source_commit": SOURCE,
                        "profile": "owner-development",
                        "owner_development_capabilities_verified": True,
                        "artifacts": {
                            "rootfs.tar": hashlib.sha256(
                                rootfs.read_bytes()
                            ).hexdigest(),
                        },
                        "physical_artifact_authorized": False,
                        "signed_release_equivalence_proven": False,
                    }
                ),
                encoding="utf-8",
            )
            destination_parent = root / "materialized"
            destination_parent.mkdir()
            with self.assertRaisesRegex(
                proof.policy.IndependentRootfsError, "unsafe symlink escape"
            ):
                proof.policy.materialize(
                    rootfs=rootfs,
                    provenance_path=provenance,
                    expected_commit=SOURCE,
                    destination=destination_parent / "rootfs",
                )

    @unittest.skipUnless(os.name == "posix", "symlink materialization requires POSIX")
    def test_materializes_safe_relative_symlinks_without_flattening(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = write_candidate(
                root,
                extra_link=("usr/bin/busybox-peer", "../../bin/busybox"),
            )
            members = consumer._validate_rootfs_archive(candidate / "rootfs.tar")
            self.assertGreaterEqual(sum(member.issym() for member in members), 2)

            materialized, reused = consumer.materialize_versioned_rootfs(
                candidate, SOURCE, root / "versions"
            )
            self.assertFalse(reused)
            self.assertTrue((materialized / "bin/sh").is_symlink())
            self.assertEqual(os.readlink(materialized / "bin/sh"), "busybox")
            self.assertTrue((materialized / "usr/bin/busybox-peer").is_symlink())
            self.assertEqual(
                (materialized / "bin/sh").resolve(strict=True),
                (materialized / "bin/busybox").resolve(strict=True),
            )
            consumer.verify_versioned_rootfs(materialized, SOURCE)

    def test_archive_rejects_dangling_internal_symlink(self):
        with tempfile.TemporaryDirectory() as temporary:
            candidate = write_candidate(
                Path(temporary),
                extra_link=("usr/bin/broken", "../../bin/not-present"),
            )
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError, "dangling symlink"
            ):
                consumer._validate_rootfs_archive(candidate / "rootfs.tar")

    @unittest.skipUnless(os.name == "posix", "symlink tamper test requires POSIX")
    def test_reuse_rejects_symlink_tampering_after_materialization(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = write_candidate(root)
            materialized, _ = consumer.materialize_versioned_rootfs(
                candidate, SOURCE, root / "versions"
            )
            link = materialized / "bin/sh"
            link.unlink()
            link.symlink_to("../../escape")
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError, "unsafe symlink"
            ):
                consumer.verify_versioned_rootfs(materialized, SOURCE)


if __name__ == "__main__":
    unittest.main()

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import hashlib
import gzip
import io
import os
import tarfile
import json
import tempfile
import subprocess
import shutil
import sys
import textwrap
import unittest
from unittest.mock import patch
import urllib.error


ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "tools" / "dev-base-channel" / "build.py"
CONSUMER = ROOT / "system" / "services" / "base-update" / "dev_channel.py"
SOURCE = "1" * 40


def load_module(path: Path, name: str):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


builder = load_module(BUILDER, "ordax_dev_base_builder_test")
consumer = load_module(CONSUMER, "ordax_dev_base_consumer_test")


class FakeResponse:
    def __init__(self, url: str, payload: bytes, status: int = 200):
        self._url = url
        self._payload = payload
        self._offset = 0
        self.status = status

    def geturl(self):
        return self._url

    def read(self, limit: int):
        chunk = self._payload[self._offset : self._offset + limit]
        self._offset += len(chunk)
        return chunk

    def close(self):
        pass


def write_test_rootfs_tar(
    path: Path,
    *,
    omit: set[str] | None = None,
    hardlinks: tuple[tuple[str, str], ...] = (),
) -> None:
    """Test-only archive fixture; production never repacks the canonical rootfs."""
    omit = omit or set()
    directories = set(builder.REQUIRED_ROOTFS_DIRS)
    for relative in builder.REQUIRED_ROOTFS_PATHS:
        parent = Path(relative).parent
        while parent != Path("."):
            directories.add(parent.as_posix())
            parent = parent.parent
    for name, _target in hardlinks:
        parent = Path(name).parent
        while parent != Path("."):
            directories.add(parent.as_posix())
            parent = parent.parent

    with tarfile.open(path, "w", format=tarfile.GNU_FORMAT) as archive:
        for directory in sorted(directories):
            if directory in omit:
                continue
            info = tarfile.TarInfo(directory)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            info.uid = 0
            info.gid = 0
            info.mtime = 0
            archive.addfile(info)
        for relative in sorted(builder.REQUIRED_ROOTFS_PATHS):
            if relative in omit:
                continue
            payload = f"fixture:{relative}\n".encode("utf-8")
            info = tarfile.TarInfo(relative)
            info.type = tarfile.REGTYPE
            info.mode = 0o755
            info.uid = 0
            info.gid = 0
            info.mtime = 0
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
        for name, target in hardlinks:
            info = tarfile.TarInfo(name)
            info.type = tarfile.LNKTYPE
            info.mode = 0o755
            info.uid = 0
            info.gid = 0
            info.mtime = 0
            info.linkname = target
            info.size = 0
            archive.addfile(info)


def write_rootfs_fixture(root: Path, source_commit: str = SOURCE) -> Path:
    rootfs_dir = root / "dev-rootfs"
    rootfs_dir.mkdir(parents=True)
    rootfs_tar = rootfs_dir / "rootfs.tar"
    write_test_rootfs_tar(rootfs_tar)
    (rootfs_dir / "provenance.json").write_text(
        json.dumps(
            {
                "$schema": "prototype-ordax.independent-base-provenance/1",
                "status": "candidate-build-only",
                "source_commit": source_commit,
                "profile": "owner-development",
                "owner_development_capabilities_verified": True,
                "physical_artifact_authorized": False,
                "signed_release_equivalence_proven": False,
                "artifacts": {
                    "rootfs.tar": hashlib.sha256(rootfs_tar.read_bytes()).hexdigest(),
                },
            }
        ),
        encoding="utf-8",
    )
    return rootfs_dir

def write_provenance_fixture(root: Path, source_commit: str = SOURCE):
    kernel_dir = root / "kernel"
    initramfs_dir = root / "initramfs"
    kernel_dir.mkdir()
    initramfs_dir.mkdir()

    kernel_name = "vmlinuz-6.6.52"
    kernel = b"kernel-candidate-bytes\n"
    initramfs = b"initramfs-candidate-bytes\n"
    (kernel_dir / kernel_name).write_bytes(kernel)
    (initramfs_dir / "initramfs.cpio.gz").write_bytes(initramfs)

    (kernel_dir / "kernel-provenance.json").write_text(
        json.dumps(
            {
                "$schema": "prototype-ordax.kernel-provenance/1",
                "source_commit": source_commit,
                "artifacts": {
                    kernel_name: hashlib.sha256(kernel).hexdigest(),
                    "kernel-modules-6.6.52.tar": "a" * 64,
                },
            }
        ),
        encoding="utf-8",
    )
    (initramfs_dir / "initramfs-provenance.json").write_text(
        json.dumps(
            {
                "$schema": "prototype-ordax.initramfs-provenance/1",
                "source_commit": source_commit,
                "artifacts": {
                    "initramfs.cpio.gz": hashlib.sha256(initramfs).hexdigest(),
                    "busybox.config": "b" * 64,
                },
            }
        ),
        encoding="utf-8",
    )
    rootfs_dir = write_rootfs_fixture(root, source_commit)
    surface_dir = root / "surface-runtime"
    surface_dir.mkdir()
    surface = b"surface-runtime-erofs-bytes\n"
    (surface_dir / "native-surface-runtime.erofs").write_bytes(surface)
    (surface_dir / "provenance.json").write_text(
        json.dumps(
            {
                "$schema": "prototype-ordax.surface-runtime-provenance/1",
                "status": "candidate-not-promotable",
                "source_commit": source_commit,
                "image": {
                    "name": "native-surface-runtime.erofs",
                    "filesystem": "erofs",
                    "sha256": hashlib.sha256(surface).hexdigest(),
                    "size": len(surface),
                },
            }
        ),
        encoding="utf-8",
    )
    return kernel_dir, initramfs_dir, rootfs_dir, kernel, initramfs


class DevBaseProducerTests(unittest.TestCase):
    def test_measurement_uses_compressed_download_and_canonical_install_consumer(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _kernel, _initramfs, rootfs_dir, _kernel_bytes, _initrd = (
                write_provenance_fixture(root)
            )
            receipt = root / "measurements.json"

            measured = builder.measure_rootfs_transport(
                rootfs_dir=rootfs_dir,
                source_commit=SOURCE,
                receipt_path=receipt,
            )

            raw = (rootfs_dir / "rootfs.tar").stat().st_size
            self.assertEqual(measured["raw_archive_bytes"], raw)
            self.assertLess(measured["download_bytes"], raw)
            self.assertGreater(measured["installed_logical_bytes"], 0)
            self.assertGreater(measured["installed_allocated_bytes"], 0)
            self.assertEqual(
                measured["peak_candidate_bytes_with_rollback_preserved"],
                measured["download_bytes"] + measured["installed_allocated_bytes"],
            )
            self.assertFalse(measured["previous_rollback_slot_included"])
            self.assertEqual(json.loads(receipt.read_text(encoding="utf-8")), measured)

    def test_authenticated_independent_rootfs_is_published_as_verified_gzip(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            kernel_dir, initramfs_dir, rootfs_dir, _, _ = write_provenance_fixture(root)
            original_tar = rootfs_dir / "rootfs.tar"
            provenance_path = rootfs_dir / "provenance.json"
            provenance = json.loads(provenance_path.read_text(encoding="utf-8"))

            self.assertEqual(
                builder.validate_rootfs_source(rootfs_dir, SOURCE),
                original_tar,
            )
            output = root / "candidate"
            builder.build(
                source_commit=SOURCE,
                kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir,
                rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime",
                out_dir=output,
            )
            compressed = output / "rootfs.tar.gz"
            self.assertEqual(gzip.decompress(compressed.read_bytes()), original_tar.read_bytes())
            self.assertFalse((output / "rootfs.tar").exists())
            self.assertEqual(builder.verify(output)["source_commit"], SOURCE)

            for mutation in (
                {"profile": "minimal"},
                {"physical_artifact_authorized": True},
                {"source_commit": "2" * 40},
                {"artifacts": {"rootfs.tar": "0" * 64}},
            ):
                with self.subTest(mutation=mutation):
                    provenance_path.write_text(
                        json.dumps({**provenance, **mutation}),
                        encoding="utf-8",
                    )
                    with self.assertRaises(builder.CandidateError):
                        builder.validate_rootfs_source(rootfs_dir, SOURCE)
            provenance_path.write_text(json.dumps(provenance), encoding="utf-8")

    @unittest.skipUnless(shutil.which("awk"), "requires canonical awk interpreter")
    def test_complete_main_push_range_gates_producer_before_queue(self):
        workflow = (ROOT / ".github/workflows/dev-base-channel.yml").read_text(encoding="utf-8")
        verify, publish = workflow.split("\n  surface-1:\n", 1)
        self.assertIn("publish: ${{ steps.scope.outputs.publish == 'true' || steps.debt.outputs.publish == 'true' }}", verify)
        self.assertIn("fetch-depth: 2", verify)
        self.assertIn("needs.verify.outputs.publish == 'true'", publish)
        # Direct dispatch: no PR number and no actor allowlist gate the
        # image; integrity gates (hash/receipt) stay.
        self.assertNotIn("github.actor ==", workflow)
        self.assertNotIn("inputs.owner_validation_pr != ''", workflow)
        self.assertIn("continue-on-error: true", workflow)
        self.assertIn("timeout-minutes: 30", workflow)
        self.assertIn("DEV_BASE_OWNER_VALIDATION_EXACT_HEAD=PASS", publish)
        self.assertNotIn("HEAD^ HEAD", workflow)
        self.assertIn("compare/{before}...{head}", verify)
        self.assertIn('data.get("merge_base_commit", {}).get("sha") != before', verify)
        self.assertIn('data.get("status") != "ahead"', verify)
        for path in ("bootstrap/independent-base/**", "bootstrap/base/firmware_policy.py",
                     "docs/contracts/hardware-support-matrix.json"):
            self.assertEqual(workflow.count("'" + path + "'"), 2)

        marker = "          python3 - <<'PY'\n"
        self.assertEqual(verify.count(marker), 1)
        script = textwrap.dedent(verify.split(marker, 1)[1].split("\n          PY", 1)[0])
        with tempfile.TemporaryDirectory(prefix="ordax-dev-base-impact-") as tmp:
            repo = Path(tmp)
            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(repo), *args],
                    stderr=subprocess.PIPE, text=True,
                ).strip()
            for args in (
                ("init", "-q"), ("config", "user.name", "CI"),
                ("config", "user.email", "ci@example.invalid")
            ):
                git(*args)
            paths = [
                "bootstrap/kernel/source.json",
                "tests/test_dev_base_channel.py",
                "bootstrap/dev-base/ordax-pull",
                "bootstrap/independent-base/configs/minimal",
                "bootstrap/base/firmware_policy.py",
                "docs/contracts/hardware-support-matrix.json",
            ]
            for name in paths:
                file = repo / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("initial\n", encoding="utf-8")
            helper_manifest = "system/services/base-update/dev-helper-manifest.tsv"
            manifest_file = repo / helper_manifest
            manifest_file.parent.mkdir(parents=True, exist_ok=True)
            manifest_file.write_bytes((ROOT / helper_manifest).read_bytes())
            policy_file = repo / "system/services/base-update/dev-impact.awk"
            policy_file.write_bytes((ROOT / "system/services/base-update/dev-impact.awk").read_bytes())
            watcher = repo / "bootstrap/dev-base/ordax-main-watch"
            watcher.write_text("initial\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "base")
            base = git("rev-parse", "HEAD")

            def change(name):
                (repo / name).write_text("changed\n", encoding="utf-8")
                git("add", "-A")
                git("commit", "-qm", "change")
                return git("rev-parse", "HEAD")

            def classify(before, head):
                output = repo / "scope.out"
                output.write_text("", encoding="utf-8")
                env = {**os.environ, "ORDAX_BEFORE_SHA": before,
                       "ORDAX_HEAD_SHA": head,
                       "GITHUB_REPOSITORY": "ordaxsystems/ordax-os",
                       "GITHUB_OUTPUT": str(output)}
                done = subprocess.run(
                    [sys.executable, "-c", script], cwd=repo, env=env,
                    capture_output=True, text=True, timeout=20, check=True,
                )
                self.assertIn("DEV_BASE_BYTES_CHANGED=", done.stdout)
                return output.read_text(encoding="utf-8").strip()

            kernel = change(paths[0])
            test_only = change(paths[1])
            # A two-commit push must not ignore the earlier kernel change.
            self.assertEqual(classify(base, test_only), "publish=true")
            self.assertEqual(classify(kernel, test_only), "publish=false")
            self.assertEqual(classify("0" * 40, test_only), "publish=true")
            self.assertEqual(classify(test_only, test_only), "publish=true")
            excluded = change(paths[2])
            self.assertEqual(classify(test_only, excluded), "publish=false")
            watcher_update = change("bootstrap/dev-base/ordax-main-watch")
            self.assertEqual(classify(excluded, watcher_update), "publish=false")
            owner = change(paths[3])
            self.assertEqual(classify(watcher_update, owner), "publish=true")
            firmware = change(paths[4])
            self.assertEqual(classify(owner, firmware), "publish=true")
            hardware = change(paths[5])
            self.assertEqual(classify(firmware, hardware), "publish=true")
            self.assertIn("system/services/base-update/dev-impact.awk", script)
            # The OS must not request a Base for update machinery that the
            # producer does not package.
            for name in ("bootstrap/kernel/update_engine.py",
                         "bootstrap/base-update/promote.py",
                         "boot/esp/EFI/BOOT/BOOTX64.EFI"):
                other = repo / name
                other.parent.mkdir(parents=True, exist_ok=True)
                other.write_text("separate owner\n", encoding="utf-8")
                git("add", str(other))
                git("commit", "-qm", "separate owner")
                new_head = git("rev-parse", "HEAD")
                self.assertEqual(classify(hardware, new_head), "publish=false")

            # Force the GitHub API fallback with an actual shallow checkout.
            # The fake API response stays local: no network or credentials.
            (repo / paths[1]).write_text("only tests after hardware\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "test-only final")
            final_head = git("rev-parse", "HEAD")
            bare = repo / "remote.git"
            shallow = repo / "shallow"
            subprocess.run(["git", "init", "--bare", "-q", str(bare)],
                           capture_output=True, check=True)
            git("remote", "add", "origin", str(bare))
            git("push", "-q", "origin", f"{final_head}:refs/heads/main")
            subprocess.run(
                ["git", "clone", "-q", "--depth=1", "--branch=main",
                 bare.as_uri(), str(shallow)], capture_output=True, check=True,
            )
            missing = subprocess.run(
                ["git", "-C", str(shallow), "cat-file", "-e", hardware + "^{commit}"],
                capture_output=True,
            )
            self.assertNotEqual(missing.returncode, 0)

            def api_fallback(data):
                output = repo / "api.out"
                output.write_text("", encoding="utf-8")
                # Intercept only the GitHub CLI read; every Git call remains real.
                replacement = json.dumps(data).encode("utf-8")
                prefix = (
                    "import subprocess\n"
                    "_real_check_output = subprocess.check_output\n"
                    f"_answer = {replacement!r}\n"
                    "def _check_output(args, *a, **k):\n"
                    "    if args[:2] == ['gh', 'api']: return _answer\n"
                    "    return _real_check_output(args, *a, **k)\n"
                    "subprocess.check_output = _check_output\n"
                )
                env = {**os.environ, "ORDAX_BEFORE_SHA": hardware,
                       "ORDAX_HEAD_SHA": final_head,
                       "GITHUB_REPOSITORY": "ordaxsystems/ordax-os",
                       "GITHUB_OUTPUT": str(output)}
                subprocess.run(
                    [sys.executable, "-c", prefix + script], cwd=shallow,
                    env=env, capture_output=True, text=True,
                    check=True, timeout=20,
                )
                return output.read_text(encoding="utf-8").strip()

            comparison = {
                "status": "ahead", "total_commits": 1,
                "base_commit": {"sha": hardware},
                "head_commit": {"sha": final_head},
                "merge_base_commit": {"sha": hardware},
                "files": [{"filename": paths[1]}],
            }
            self.assertEqual(api_fallback(comparison), "publish=false")
            divergent = {**comparison, "merge_base_commit": {"sha": base}}
            self.assertEqual(api_fallback(divergent), "publish=true")
            truncated = {**comparison, "files": comparison["files"] * 300}
            self.assertEqual(api_fallback(truncated), "publish=true")

    def test_development_base_workflow_consumes_one_buildroot_owner(self):
        workflow = (ROOT / ".github/workflows/dev-base-channel.yml").read_text()
        self.assertIn("bootstrap/independent-base/build.py build", workflow)
        self.assertIn("--profile owner-development", workflow)
        self.assertIn("prove_independent_rootfs.py", workflow)
        self.assertIn("ORDAX_KERNEL_MODULES_ARCHIVE", workflow)
        self.assertNotIn("python bootstrap/dev-base/build.py", workflow)
        self.assertNotIn("util-linux proot", workflow)
        self.assertIn("tools/dev-base-channel/build.py build", workflow)

    def test_speed_caches_prefix_fallback_and_image_retention(self):
        workflow = (ROOT / ".github/workflows/dev-base-channel.yml").read_text()
        surface = (ROOT / ".github/workflows/independent-surface-runtime.yml").read_text()
        # Runner patch level must not invalidate component fingerprints.
        self.assertNotIn("${ImageVersion}", workflow)
        self.assertNotIn("${ImageVersion}", surface)
        self.assertIn("${ImageOS}", workflow)
        # Seed caches (ccache/downloads) fall back by prefix; the Surface
        # seed keys are shared verbatim with the canonical producer.
        attempt = (ROOT / ".github/workflows/surface-compile-attempt.yml").read_text()
        for key in ("ordax-independent-surface-ccache-v3-",
                    "ordax-independent-surface-dl-v1-"):
            self.assertIn(key, attempt)
            self.assertIn(key, surface)
        self.assertIn("ordax-owner-buildroot-seed-v1-", workflow)
        self.assertEqual(workflow.count("restore-keys:"), 2)
        self.assertEqual(attempt.count("restore-keys:"), 2)
        # Verified component caches stay exact: no restore-keys on them.
        for step in ("Restore verified kernel component",
                     "Restore verified Owner Buildroot for Development Base",
                     "Restore verified Independent Surface EROFS component"):
            block = workflow.split(f"- name: {step}", 1)[1].split("- name:", 1)[0]
            self.assertNotIn("restore-keys:", block, step)
        # One producer queue across both workflows, never cancelling.
        group = "ordax-surface-producer-${{ github.event.pull_request.number || github.ref }}"
        self.assertIn(group, workflow)
        self.assertIn(group, surface)
        self.assertIn(group, attempt)
        self.assertIn("queue: max", workflow)
        self.assertIn("queue: max", attempt)
        image = workflow.split("- name: Upload Owner USB Dev image", 1)[1]
        self.assertIn("retention-days: 1", image.split("- name:", 1)[0])
        # A public repository's artifact is public: no credential in it.
        self.assertNotIn("ORDAX_STICK_", workflow)

    @unittest.skipUnless(os.name == "posix", "requires POSIX executable bits")
    def test_reused_kernel_is_allowed_only_with_fresh_exact_integration_proof(self):
        cache = load_module(
            ROOT / "tools" / "ci" / "portable_component_cache.py",
            "ordax_kernel_reuse_fixture",
        )
        original_build = "2" * 40
        with tempfile.TemporaryDirectory() as temporary, patch.dict(
            os.environ,
            {"ORDAX_COMPONENT_CACHE_ENVIRONMENT": "Linux/X64/ubuntu24/owner-proof"},
        ):
            root = Path(temporary)
            kernel_dir, initramfs_dir, rootfs_dir, _kernel, _initramfs = (
                write_provenance_fixture(root)
            )
            provenance_path = kernel_dir / "kernel-provenance.json"
            provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
            provenance["source_commit"] = original_build
            provenance_path.write_text(json.dumps(provenance), encoding="utf-8")

            with self.assertRaisesRegex(
                builder.CandidateError, "reused kernel requires",
            ):
                builder.build(
                    source_commit=SOURCE,
                    kernel_dir=kernel_dir,
                    initramfs_dir=initramfs_dir,
                    rootfs_dir=rootfs_dir,
                    surface_dir=root / "surface-runtime",
                    out_dir=root / "without-receipt",
                )

            cache.record_component("kernel", kernel_dir, original_build, root=ROOT)
            receipt_path = root / "kernel-reuse.json"
            cache.verify_component(
                "kernel", kernel_dir, SOURCE, receipt_path,
                cache_hit=True, root=ROOT,
            )
            builder.build(
                source_commit=SOURCE,
                kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir,
                rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime",
                kernel_reuse_receipt=receipt_path,
                out_dir=root / "verified",
            )
            self.assertEqual(
                builder.verify(root / "verified")["source_commit"], SOURCE,
            )
            self.assertEqual(
                json.loads(provenance_path.read_text(encoding="utf-8"))["source_commit"],
                original_build,
            )

            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["integration_source_commit"] = "3" * 40
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            with self.assertRaisesRegex(
                builder.CandidateError, "receipt identity is invalid",
            ):
                builder.build(
                    source_commit=SOURCE,
                    kernel_dir=kernel_dir,
                    initramfs_dir=initramfs_dir,
                    rootfs_dir=rootfs_dir,
                    surface_dir=root / "surface-runtime",
                    kernel_reuse_receipt=receipt_path,
                    out_dir=root / "wrong-receipt",
                )

            receipt["integration_source_commit"] = SOURCE
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            (kernel_dir / "vmlinuz-6.6.52").write_bytes(b"tampered-kernel")
            with self.assertRaisesRegex(
                builder.CandidateError, "receipt validation failed",
            ):
                builder.build(
                    source_commit=SOURCE,
                    kernel_dir=kernel_dir,
                    initramfs_dir=initramfs_dir,
                    rootfs_dir=rootfs_dir,
                    surface_dir=root / "surface-runtime",
                    kernel_reuse_receipt=receipt_path,
                    out_dir=root / "tampered-kernel",
                )

    def test_builder_and_consumer_agree_on_native_atomic_exchange_base_requirement(self):
        native = "usr/local/bin/ordax-checkout-exchange"
        manifest = (ROOT / "system/services/base-update/dev-helper-manifest.tsv").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            "bootstrap/dev-base/ordax-pull\tusr/local/bin/ordax-pull\t"
            "usr/local/bin/ordax-checkout-exchange@prototype-ordax.checkout-exchange/1",
            manifest,
        )
        self.assertEqual(builder.REQUIRED_ROOTFS_PATHS, consumer.REQUIRED_ROOTFS_PATHS)
        self.assertIn(native, builder.REQUIRED_ROOTFS_PATHS)

    def test_missing_native_exchange_helper_cannot_enter_signed_base_consumer(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "unsigned-malformed-rootfs.tar"
            write_test_rootfs_tar(
                archive,
                omit={"usr/local/bin/ordax-checkout-exchange"},
            )
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError,
                "missing required files.*usr/local/bin/ordax-checkout-exchange",
            ):
                consumer._validate_rootfs_archive(archive)

    def test_large_hardlink_fanout_is_verified_by_canonical_consumer(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "rootfs.tar"
            hardlinks = tuple(
                (f"usr/lib/alias-{index:04d}.bin", "bin/busybox")
                for index in range(390)
            )
            write_test_rootfs_tar(archive, hardlinks=hardlinks)
            consumer._validate_rootfs_archive(archive)
            members = consumer._validate_rootfs_archive(archive)
            self.assertEqual(sum(member.islnk() for member in members), 390)

    def test_rejects_unsafe_or_forward_hardlinks(self):
        for target in ("../../escape", "future/not-yet-seen"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as temporary:
                archive = Path(temporary) / "rootfs.tar"
                write_test_rootfs_tar(
                    archive,
                    hardlinks=(("zzz-unsafe", target),),
                )
                with self.assertRaisesRegex(
                    consumer.DevBaseChannelError,
                    "unsafe hardlink",
                ):
                    consumer._validate_rootfs_archive(archive)

    @unittest.skipUnless(os.name == "posix", "hardlink materialization requires POSIX fsync")
    def test_materialize_safe_internal_hardlinks_preserves_inode(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            kernel_dir, initramfs_dir, rootfs_dir, _kernel, _initramfs = (
                write_provenance_fixture(root)
            )
            rootfs_tar = rootfs_dir / "rootfs.tar"
            write_test_rootfs_tar(
                rootfs_tar,
                hardlinks=(("bin/busybox-peer", "bin/busybox"),),
            )
            provenance_path = rootfs_dir / "provenance.json"
            provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
            provenance["artifacts"]["rootfs.tar"] = hashlib.sha256(
                rootfs_tar.read_bytes()
            ).hexdigest()
            provenance_path.write_text(json.dumps(provenance), encoding="utf-8")

            candidate = root / "candidate"
            builder.build(
                source_commit=SOURCE,
                kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir,
                rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime",
                out_dir=candidate,
            )
            materialized, reused = consumer.materialize_versioned_rootfs(
                candidate, SOURCE, root / "versions"
            )
            self.assertFalse(reused)
            self.assertEqual(
                (materialized / "bin/busybox").stat().st_ino,
                (materialized / "bin/busybox-peer").stat().st_ino,
            )

    def test_build_binds_exact_commit_and_standard_asset_names(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            kernel_dir, initramfs_dir, rootfs_dir, kernel, initramfs = (
                write_provenance_fixture(root)
            )
            out = root / "out"

            descriptor = builder.build(
                source_commit=SOURCE,
                kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir,
                rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime",
                out_dir=out,
            )

            self.assertEqual(
                descriptor["$schema"],
                "prototype-ordax.dev-base-candidate/5",
            )
            self.assertEqual(descriptor["source_commit"], SOURCE)
            self.assertEqual(descriptor["tag"], f"ordax-dev-base-{SOURCE}")
            self.assertEqual(descriptor["activation"], "inactive-slot-next-boot")
            self.assertEqual(
                descriptor["rootfs_activation"],
                "slot-coupled-one-shot-health-gated",
            )
            self.assertFalse(descriptor["manual_usb_rewrite_required"])
            self.assertEqual(descriptor["kernel"]["name"], "vmlinuz")
            self.assertEqual(descriptor["initramfs"]["name"], "initrd.gz")
            self.assertEqual(descriptor["rootfs"]["name"], "rootfs.tar")
            self.assertEqual(descriptor["rootfs_transport"]["name"], "rootfs.tar.gz")
            self.assertEqual(
                descriptor["surface_runtime"]["name"], "native-surface-runtime.erofs"
            )
            self.assertTrue((out / "native-surface-runtime.erofs").is_file())
            self.assertEqual((out / "vmlinuz").read_bytes(), kernel)
            self.assertEqual((out / "initrd.gz").read_bytes(), initramfs)
            self.assertTrue((out / "rootfs.tar.gz").is_file())
            self.assertEqual(builder.verify(out), descriptor)

    def test_rootfs_tar_is_byte_deterministic(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            kernel_dir, initramfs_dir, rootfs_dir, _kernel, _initramfs = (
                write_provenance_fixture(root)
            )
            first = root / "first"
            second = root / "second"

            builder.build(
                source_commit=SOURCE,
                kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir,
                rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime",
                out_dir=first,
            )
            builder.build(
                source_commit=SOURCE,
                kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir,
                rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime",
                out_dir=second,
            )

            self.assertEqual(
                (first / "rootfs.tar.gz").read_bytes(),
                (second / "rootfs.tar.gz").read_bytes(),
            )

    def test_build_rejects_rootfs_provenance_from_another_commit(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            kernel_dir, initramfs_dir, _rootfs_dir, _kernel, _initramfs = (
                write_provenance_fixture(root)
            )
            wrong_rootfs = root / "wrong-rootfs-source"
            write_rootfs_fixture(wrong_rootfs, source_commit="2" * 40)

            with self.assertRaisesRegex(
                builder.CandidateError,
                "Independent Base source commit differs",
            ):
                builder.build(
                    source_commit=SOURCE,
                    kernel_dir=kernel_dir,
                    initramfs_dir=initramfs_dir,
                    rootfs_dir=wrong_rootfs / "dev-rootfs",
                    surface_dir=root / "surface-runtime",
                    out_dir=root / "out",
                )


class DevBaseConsumerTests(unittest.TestCase):
    def descriptor(
        self,
        kernel: bytes,
        initramfs: bytes,
        rootfs: bytes,
        source_commit: str = SOURCE,
        surface: bytes = b"surface-runtime-erofs\n",
    ):
        tag = f"ordax-dev-base-{source_commit}"
        prefix = (
            "https://github.com/ordaxsystems/ordax-os/"
            f"releases/download/{tag}"
        )
        return {
            "$schema": consumer.SCHEMA,
            "status": "development-candidate",
            "source_repository": consumer.REPOSITORY,
            "source_commit": source_commit,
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
                "sha256": hashlib.sha256(rootfs).hexdigest(),
                "size": len(rootfs),
            },
            "rootfs_transport": {
                "name": "rootfs.tar.gz",
                "url": f"{prefix}/rootfs.tar.gz",
                "sha256": hashlib.sha256(gzip.compress(rootfs, compresslevel=6, mtime=0)).hexdigest(),
                "size": len(gzip.compress(rootfs, compresslevel=6, mtime=0)),
            },
            "surface_runtime": {
                "name": "native-surface-runtime.erofs",
                "url": f"{prefix}/native-surface-runtime.erofs",
                "sha256": hashlib.sha256(surface).hexdigest(),
                "size": len(surface),
            },
        }

    def opener_for(
        self,
        manifest: dict,
        kernel: bytes,
        initramfs: bytes,
        rootfs: bytes,
    ):
        manifest_bytes = (
            json.dumps(manifest, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
        transport = consumer.rootfs_transport_binding(manifest)
        rootfs_payload = (
            gzip.compress(rootfs, compresslevel=6, mtime=0)
            if consumer.rootfs_is_compressed(manifest) else rootfs
        )
        payloads = {
            consumer.manifest_url(SOURCE): manifest_bytes,
            manifest["kernel"]["url"]: kernel,
            manifest["initramfs"]["url"]: initramfs,
            transport["url"]: rootfs_payload,
        }
        if manifest.get("$schema") == consumer.SCHEMA:
            payloads[manifest["surface_runtime"]["url"]] = b"surface-runtime-erofs\n"

        def open_url(url, timeout):
            if url == transport["url"]:
                expected_timeout = consumer.ROOTFS_DOWNLOAD_TIMEOUT_SECONDS
            elif manifest.get("surface_runtime", {}).get("url") == url:
                expected_timeout = consumer.SURFACE_RUNTIME_DOWNLOAD_TIMEOUT_SECONDS
            else:
                expected_timeout = consumer.DOWNLOAD_TIMEOUT_SECONDS
            self.assertEqual(timeout, expected_timeout)
            return FakeResponse(url, payloads[url])

        return open_url

    def test_verified_candidate_can_be_transport_copied_without_activation(self):
        kernel = b"transport-kernel\n"
        initrd = b"transport-initrd\n"
        rootfs = b"transport-rootfs\n"
        manifest = self.descriptor(kernel, initrd, rootfs)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            original, _ = consumer.acquire(
                SOURCE, root / "local",
                opener=self.opener_for(manifest, kernel, initrd, rootfs),
            )
            destination, reused = consumer.import_verified_candidate(
                original, SOURCE, root / "usb",
            )
            self.assertFalse(reused)
            self.assertEqual(consumer.verify_materialized(destination, SOURCE), manifest)
            self.assertTrue(original.is_dir(), "import must preserve the canonical local cache")
            destination2, reused = consumer.import_verified_candidate(
                original, SOURCE, root / "usb",
            )
            self.assertTrue(reused)
            self.assertEqual(destination, destination2)
            (original / "rootfs.tar.gz").write_bytes(b"corrupted")
            with self.assertRaises(consumer.DevBaseChannelError):
                consumer.import_verified_candidate(original, SOURCE, root / "other")
            self.assertFalse((root / "other" / SOURCE).exists())
            (destination / "initrd.gz").write_bytes(b"corrupted")
            with self.assertRaises(consumer.DevBaseChannelError):
                consumer.import_verified_candidate(original, SOURCE, root / "usb")

    @unittest.skipUnless(os.name == "nt", "Windows native acquisition only")
    def test_windows_acquire_reuses_os_authority_without_unix_directory_fsync(self):
        kernel = b"kernel-windows"
        initramfs = b"initrd-windows"
        rootfs = b"rootfs-windows"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target, reused = consumer.acquire(
                SOURCE, root,
                opener=self.opener_for(manifest, kernel, initramfs, rootfs),
            )
            self.assertFalse(reused)
            self.assertEqual(consumer.verify_materialized(target, SOURCE), manifest)
            self.assertEqual(
                gzip.decompress((target / "rootfs.tar.gz").read_bytes()), rootfs,
            )
            again, reused = consumer.acquire(
                SOURCE, root,
                opener=lambda *_args, **_kwargs: self.fail("Windows acquired twice"),
            )
            self.assertTrue(reused)
            self.assertEqual(again, target)

    def test_published_media_import_reuses_exact_verified_usb_bytes(self):
        kernel = b"real-base-kernel\x00\n".replace(b"\x00", b"\x00")
        initrd = b"published-initrd"
        rootfs = b"rootfs-payload"
        manifest = self.descriptor(kernel, initrd, rootfs)
        authority = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            usb, _ = consumer.acquire(
                SOURCE, root / "usb",
                opener=self.opener_for(manifest, kernel, initrd, rootfs),
            )
            local, reused = consumer.adopt_published_media(
                usb, SOURCE, root / "private",
                published_manifest_bytes=authority,
            )
            self.assertFalse(reused)
            self.assertEqual(consumer.verify_materialized(local, SOURCE), manifest)
            self.assertEqual((local / "vmlinuz").read_bytes(), kernel)
            again, reused = consumer.adopt_published_media(
                usb, SOURCE, root / "private", published_manifest_bytes=authority,
            )
            self.assertTrue(reused)
            self.assertEqual(local, again)

    def test_media_manifest_self_authentication_is_rejected(self):
        kernel, initrd, rootfs = b"k", b"i", b"r"
        manifest = self.descriptor(kernel, initrd, rootfs)
        authority = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            usb, _ = consumer.acquire(
                SOURCE, root / "usb",
                opener=self.opener_for(manifest, kernel, initrd, rootfs),
            )
            forged = self.descriptor(b"bad", initrd, rootfs)
            (usb / "vmlinuz").write_bytes(b"bad")
            (usb / "dev-base.json").write_text(
                json.dumps(forged, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(consumer.verify_materialized(usb, SOURCE), forged)
            with self.assertRaisesRegex(consumer.DevBaseChannelError, "published authority"):
                consumer.adopt_published_media(
                    usb, SOURCE, root / "private",
                    published_manifest_bytes=authority,
                )
            self.assertFalse((root / "private" / SOURCE).exists())

    def test_acquire_materializes_exact_candidate_and_reuses_it_offline(self):
        kernel = b"kernel-dev-channel\n"
        initramfs = b"initramfs-dev-channel\n"
        rootfs = b"rootfs-tar-dev-channel\n"
        manifest = self.descriptor(kernel, initramfs, rootfs)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            target, reused = consumer.acquire(
                SOURCE,
                root,
                opener=self.opener_for(manifest, kernel, initramfs, rootfs),
            )
            self.assertFalse(reused)
            self.assertEqual(target, root / SOURCE)
            self.assertEqual((target / "vmlinuz").read_bytes(), kernel)
            self.assertEqual((target / "initrd.gz").read_bytes(), initramfs)
            self.assertEqual(
                gzip.decompress((target / "rootfs.tar.gz").read_bytes()), rootfs,
            )
            self.assertEqual(
                consumer.verify_materialized(target, SOURCE)["source_commit"],
                SOURCE,
            )

            def no_network(*_args, **_kwargs):
                raise AssertionError("reused candidate unexpectedly used network")

            same, reused = consumer.acquire(SOURCE, root, opener=no_network)
            self.assertTrue(reused)
            self.assertEqual(same, target)

    def test_publish_candidate_directory_reports_existing_target_as_file_exists(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / ".staging"
            source.mkdir()
            (source / "dev-base.json").write_bytes(b"{}\n")
            target = root / SOURCE
            target.mkdir()
            (target / "dev-base.json").write_bytes(b"{}\n")
            with self.assertRaises(FileExistsError):
                consumer._publish_candidate_directory(source, target)
            self.assertTrue(source.is_dir(), "losing staging must survive for cleanup")

    def test_acquire_concurrent_winner_publishes_first(self):
        kernel = b"kernel-race\n"
        initramfs = b"initramfs-race\n"
        rootfs = b"rootfs-race\n"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        real_write_synced = consumer._write_synced

        def winner_write_synced(path, payload, mode=0o600):
            real_write_synced(path, payload, mode)
            if path.name == "dev-base.json" and path.parent.name.startswith(".staging-"):
                target = path.parent.parent / SOURCE
                if not target.exists():
                    shutil.copytree(path.parent, target)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(consumer, "_write_synced", winner_write_synced):
                target, reused = consumer.acquire(
                    SOURCE, root,
                    opener=self.opener_for(manifest, kernel, initramfs, rootfs),
                )
            self.assertFalse(reused)
            self.assertEqual(target, root / SOURCE)
            self.assertEqual(
                consumer.verify_materialized(target, SOURCE)["source_commit"], SOURCE,
            )
            self.assertEqual(
                [entry.name for entry in root.iterdir()], [SOURCE],
                "losing staging directory must be cleaned after the race",
            )

    def test_import_verified_candidate_concurrent_winner_publishes_first(self):
        kernel = b"kernel-import-race\n"
        initramfs = b"initramfs-import-race\n"
        rootfs = b"rootfs-import-race\n"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        real_fsync_dir = consumer._fsync_dir

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            original, _ = consumer.acquire(
                SOURCE, root / "local",
                opener=self.opener_for(manifest, kernel, initramfs, rootfs),
            )
            destination_root = root / "usb"

            def winner_fsync_dir(path):
                if path.name.startswith(".staging-"):
                    target = destination_root / SOURCE
                    if not target.exists():
                        shutil.copytree(path, target)
                return real_fsync_dir(path)

            with patch.object(consumer, "_fsync_dir", winner_fsync_dir):
                destination, reused = consumer.import_verified_candidate(
                    original, SOURCE, destination_root,
                )
            self.assertFalse(reused)
            self.assertEqual(destination, destination_root / SOURCE)
            self.assertEqual(consumer.verify_materialized(destination, SOURCE), manifest)
            self.assertEqual(
                [entry.name for entry in destination_root.iterdir()], [SOURCE],
                "losing staging directory must be cleaned after the race",
            )

    def test_legacy_uncompressed_v3_candidate_remains_readable(self):
        kernel, initramfs, rootfs = b"kernel-v3", b"initrd-v3", b"legacy-rootfs-tar"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        prefix = f"https://github.com/{consumer.REPOSITORY}/releases/download/{manifest['tag']}"
        manifest["$schema"] = consumer.LEGACY_SCHEMA
        manifest["rootfs"] = {
            "name": "rootfs.tar", "url": f"{prefix}/rootfs.tar",
            "sha256": hashlib.sha256(rootfs).hexdigest(), "size": len(rootfs),
        }
        manifest.pop("rootfs_transport")
        manifest.pop("surface_runtime")

        with tempfile.TemporaryDirectory() as temporary:
            target, reused = consumer.acquire(
                SOURCE, Path(temporary),
                opener=self.opener_for(manifest, kernel, initramfs, rootfs),
            )
            self.assertFalse(reused)
            self.assertEqual((target / "rootfs.tar").read_bytes(), rootfs)
            self.assertEqual(consumer.verify_materialized(target, SOURCE), manifest)

    def test_interrupted_upgrade_keeps_prior_candidate_and_cleans_staging(self):
        kernel, initramfs, old_rootfs = b"kernel", b"initrd", b"old-rootfs"
        prior_manifest = self.descriptor(kernel, initramfs, old_rootfs)
        new_commit, new_rootfs = "4" * 40, b"new-rootfs"
        next_manifest = self.descriptor(kernel, initramfs, new_rootfs, new_commit)
        compressed = gzip.compress(new_rootfs, compresslevel=6, mtime=0)

        class InterruptedResponse(FakeResponse):
            def __init__(self, url, payload):
                super().__init__(url, payload)
                self.calls = 0

            def read(self, limit):
                self.calls += 1
                if self.calls == 1:
                    return self._payload[:max(1, len(self._payload) // 2)]
                raise OSError("connection reset after partial gzip body")

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            prior, _ = consumer.acquire(
                SOURCE, root,
                opener=self.opener_for(prior_manifest, kernel, initramfs, old_rootfs),
            )
            next_bytes = (json.dumps(next_manifest, indent=2, sort_keys=True) + "\n").encode()
            payloads = {
                consumer.manifest_url(new_commit): next_bytes,
                next_manifest["kernel"]["url"]: kernel,
                next_manifest["initramfs"]["url"]: initramfs,
            }

            def opener(url, timeout):
                if url == next_manifest["rootfs_transport"]["url"]:
                    return InterruptedResponse(url, compressed)
                return FakeResponse(url, payloads[url])

            with self.assertRaises(consumer.DevBaseCandidateUnavailable):
                consumer.acquire(new_commit, root, opener=opener)
            self.assertEqual(consumer.verify_materialized(prior, SOURCE), prior_manifest)
            self.assertFalse((root / new_commit).exists())
            self.assertEqual(list(root.glob(f".staging-{new_commit}-*")), [])

    def test_streamed_download_dribbling_past_total_budget_fails_named(self):
        payload = b"x" * 4096
        binding = {
            "url": "https://example.invalid/rootfs",
            "name": "rootfs.tar.gz",
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
        now = [0.0]

        class DribbleResponse(FakeResponse):
            def read(self, limit):
                now[0] += consumer.ROOTFS_DOWNLOAD_TIMEOUT_SECONDS - 1
                return super().read(1)

        def opener(url, timeout):
            return DribbleResponse(url, payload)

        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "rootfs.tar.gz"
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError, "download deadline exceeded",
            ):
                consumer._download_binding_to_path(
                    binding,
                    destination,
                    consumer.MAX_ROOTFS_BYTES,
                    opener=opener,
                    timeout_seconds=consumer.ROOTFS_DOWNLOAD_TIMEOUT_SECONDS,
                    clock=lambda: now[0],
                )
            self.assertFalse(destination.exists())

    def test_streamed_download_inside_total_budget_succeeds(self):
        payload = b"y" * 4096
        binding = {
            "url": "https://example.invalid/rootfs",
            "name": "rootfs.tar.gz",
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }
        now = [0.0]

        class SlowChunkResponse(FakeResponse):
            def read(self, limit):
                now[0] += 1.0
                return super().read(min(limit, 512))

        def opener(url, timeout):
            return SlowChunkResponse(url, payload)

        with tempfile.TemporaryDirectory() as temporary:
            destination = Path(temporary) / "rootfs.tar.gz"
            consumer._download_binding_to_path(
                binding,
                destination,
                consumer.MAX_ROOTFS_BYTES,
                opener=opener,
                timeout_seconds=consumer.ROOTFS_DOWNLOAD_TIMEOUT_SECONDS,
                clock=lambda: now[0],
            )
            self.assertEqual(destination.read_bytes(), payload)

    def test_fetch_bytes_dribbling_past_total_budget_fails_named(self):
        payload = b"z" * 2048
        now = [0.0]

        class DribbleResponse(FakeResponse):
            def read(self, limit):
                now[0] += consumer.DOWNLOAD_TIMEOUT_SECONDS - 1
                return super().read(1)

        def opener(url, timeout):
            return DribbleResponse(url, payload)

        with self.assertRaisesRegex(
            consumer.DevBaseChannelError, "download deadline exceeded",
        ):
            consumer._fetch_bytes(
                "https://example.invalid/vmlinuz",
                consumer.MAX_KERNEL_BYTES,
                opener=opener,
                clock=lambda: now[0],
            )

    def test_compressed_content_hash_is_verified_before_candidate_publish(self):
        kernel, initramfs, rootfs = b"kernel", b"initrd", b"rootfs-content"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        manifest["rootfs"]["sha256"] = "0" * 64
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError, "rootfs content SHA-256 mismatch",
            ):
                consumer.acquire(
                    SOURCE, root,
                    opener=self.opener_for(manifest, kernel, initramfs, rootfs),
                )
            self.assertFalse((root / SOURCE).exists())
            self.assertEqual(list(root.glob(f".staging-{SOURCE}-*")), [])

    def test_acquire_reuses_exact_assets_across_commits(self):
        kernel = b"same kernel"
        initramfs = b"same initramfs"
        old_rootfs, new_rootfs = b"old rootfs", b"new rootfs"
        second = "2" * 40
        first_manifest = self.descriptor(kernel, initramfs, old_rootfs)
        next_manifest = self.descriptor(kernel, initramfs, new_rootfs, second)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            donor, _ = consumer.acquire(
                SOURCE, root,
                opener=self.opener_for(first_manifest, kernel, initramfs, old_rootfs),
            )
            requests = []
            payloads = {
                consumer.manifest_url(second): json.dumps(next_manifest).encode(),
                next_manifest["rootfs_transport"]["url"]: gzip.compress(new_rootfs, compresslevel=6, mtime=0),
            }

            def opener(url, timeout):
                requests.append(url)
                return FakeResponse(url, payloads[url])

            target, reused = consumer.acquire(second, root, opener=opener)
            self.assertFalse(reused)
            self.assertEqual(requests, list(payloads))
            self.assertEqual(consumer.verify_materialized(target, second), next_manifest)
            # A copy, not a hardlink into the new immutable candidate.
            (donor / "vmlinuz").write_bytes(b"bad kernel!")
            self.assertEqual((target / "vmlinuz").read_bytes(), kernel)

    def test_corrupt_same_size_donor_is_never_reused(self):
        kernel, initramfs, rootfs = b"kernel", b"initrd", b"rootfs"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            donor = root / ("3" * 40)
            donor.mkdir()
            (donor / "vmlinuz").write_bytes(b"broken")
            (donor / "initrd.gz").write_bytes(initramfs)
            (donor / "rootfs.tar.gz").write_bytes(gzip.compress(rootfs, compresslevel=6, mtime=0))
            requests = []
            payloads = {
                consumer.manifest_url(SOURCE): json.dumps(manifest).encode(),
                manifest["kernel"]["url"]: kernel,
                manifest["surface_runtime"]["url"]: b"surface-runtime-erofs\n",
            }

            def opener(url, timeout):
                requests.append(url)
                return FakeResponse(url, payloads[url])

            target, _ = consumer.acquire(SOURCE, root, opener=opener)
            self.assertEqual(requests, list(payloads))
            self.assertEqual(consumer.verify_materialized(target, SOURCE), manifest)


    @unittest.skipUnless(shutil.which("awk"), "requires canonical awk interpreter")
    def test_release_tag_discovery_peels_annotated_refs_and_rejects_ambiguity(self):
        artifact = "a" * 40
        annotated = "b" * 40
        forged = "c" * 40
        tag_object = "d" * 40

        def stream(*, with_conflict=False):
            records = [
                f"{artifact}\trefs/tags/ordax-dev-base-{artifact}",
                f"{tag_object}\trefs/tags/ordax-dev-base-{annotated}",
                f"{annotated}\trefs/tags/ordax-dev-base-{annotated}^{{}}",
                f"{forged}\trefs/tags/ordax-dev-base-{artifact}^{{}}",
                f"{forged}\trefs/tags/ordax-dev-base-{forged}^{{}}",
            ]
            if with_conflict:
                records.append(f"{forged}\trefs/tags/ordax-dev-base-{annotated}^{{}}")
            return ("\n".join(records) + "\n").encode("ascii")

        def read_git(_worktree, *args, git_bin):
            if args[:2] == ("remote", "get-url"):
                return b"https://github.com/ordaxsystems/ordax-os.git\n"
            self.assertEqual(args[:3], ("ls-remote", "--tags", "origin"))
            self.assertNotIn("--refs", args)
            return stream()

        with patch.object(consumer, "_git_bytes", side_effect=read_git):
            self.assertEqual(
                consumer._published_source_commits(Path("."), git_bin="git"),
                {artifact, annotated},
            )

        def conflict(_worktree, *args, git_bin):
            if args[:2] == ("remote", "get-url"):
                return b"https://github.com/ordaxsystems/ordax-os.git\n"
            return stream(with_conflict=True)
        with patch.object(consumer, "_git_bytes", side_effect=conflict):
            with self.assertRaisesRegex(consumer.DevBaseChannelError, "ambiguous"):
                consumer._published_source_commits(Path("."), git_bin="git")

    @unittest.skipUnless(shutil.which("awk"), "requires canonical awk interpreter")
    def test_resolution_uses_published_first_parent_and_preserves_artifact_identity(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary) / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(repo), *args],
                    stderr=subprocess.PIPE, text=True,
                ).strip()

            git("init", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            policy = repo / consumer.IMPACT_POLICY_REPO_PATH
            policy.parent.mkdir(parents=True)
            policy.write_bytes(consumer.IMPACT_POLICY.read_bytes())
            manifest = repo / consumer.HELPER_MANIFEST_REPO_PATH
            manifest.write_bytes((ROOT / consumer.HELPER_MANIFEST_REPO_PATH).read_bytes())

            def commit(path, content):
                file = repo / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(content, encoding="utf-8")
                git("add", "-A")
                git("commit", "-m", content)
                return git("rev-parse", "HEAD")

            older = commit("bootstrap/kernel/source.json", "old kernel")
            published = commit("bootstrap/kernel/source.json", "new kernel")
            git("switch", "-c", "unrelated")
            foreign = commit("README.md", "unrelated")
            git("switch", "main")
            requested = commit("README.md", "runtime-only")
            self.assertFalse(consumer.prove_compatible_source(repo, older, requested))
            self.assertFalse(consumer.prove_compatible_source(repo, foreign, requested))
            self.assertTrue(consumer.prove_compatible_source(repo, published, requested))

            # On Windows core.autocrlf the worktree policy is CRLF, but Git's
            # source-of-truth blob is LF. Accept only that encoding difference,
            # and always execute the immutable Git blob rather than a worktree
            # script which may have been modified.
            if os.name == "nt":
                policy_override = Path(temporary) / "windows-impact.awk"
                worktree_policy = consumer.IMPACT_POLICY.read_bytes()
                policy_override.write_bytes(
                    worktree_policy.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
                )
                with patch.object(consumer, "IMPACT_POLICY", policy_override):
                    self.assertTrue(
                        consumer.prove_compatible_source(repo, published, requested)
                    )
                    policy_override.write_bytes(
                        policy_override.read_bytes() + b"\r\n# unauthorized alteration\r\n"
                    )
                    with self.assertRaisesRegex(
                        consumer.DevBaseChannelError, "impact policy differs"
                    ):
                        consumer.prove_compatible_source(repo, published, requested)

            kernel, initramfs, rootfs = b"kernel", b"initrd", b"rootfs"
            descriptor = self.descriptor(kernel, initramfs, rootfs, published)
            payloads = {
                consumer.manifest_url(published): json.dumps(descriptor).encode(),
                descriptor["kernel"]["url"]: kernel,
                descriptor["initramfs"]["url"]: initramfs,
                descriptor["rootfs_transport"]["url"]: gzip.compress(
                    rootfs, compresslevel=6, mtime=0,
                ),
                descriptor["surface_runtime"]["url"]: b"surface-runtime-erofs\n",
            }
            requests = []

            def opener(url, timeout):
                requests.append(url)
                if url not in payloads:
                    raise urllib.error.HTTPError(url, 404, "missing", {}, None)
                return FakeResponse(url, payloads[url])

            with patch.object(consumer, "_published_source_commits",
                              return_value={older, published, foreign}):
                identity, payload = consumer.resolve_published_source(requested, repo, opener=opener)
                self.assertEqual(identity, published)
                self.assertEqual(requests, [consumer.manifest_url(requested),
                                            consumer.manifest_url(published)])
                candidate, _ = consumer.acquire(
                    identity, Path(temporary) / "cache", opener=opener,
                    _manifest_bytes=payload,
                )
                self.assertEqual(candidate.name, published)
                self.assertEqual(consumer.verify_materialized(candidate, published), descriptor)
                self.assertFalse((candidate.parent / requested).exists())
                self.assertEqual(requests.count(consumer.manifest_url(published)), 1)
                newer = commit("bootstrap/kernel/source.json", "unpublished kernel")
                # No compatible ancestor and no published descendant: the
                # request resolves to the most recent published candidate
                # instead of staying armed forever for an exact SHA CI
                # never published. Identity is preserved, never relabeled.
                identity, _payload = consumer.resolve_published_source(
                    newer, repo, opener=opener,
                )
                self.assertEqual(identity, published)
                detailed = consumer.resolve_published_source_detailed(
                    newer, repo, opener=opener,
                )
                self.assertEqual(detailed["relation"], "latest-published")
                self.assertEqual(detailed["requested_source_commit"], newer)


    @unittest.skipUnless(shutil.which("awk"), "requires canonical awk interpreter")
    def test_resolution_prefers_nearest_published_descendant(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo = Path(temporary) / "repo"
            repo.mkdir()
            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(repo), *args],
                    stderr=subprocess.PIPE, text=True,
                ).strip()
            git("init", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            policy = repo / consumer.IMPACT_POLICY_REPO_PATH
            policy.parent.mkdir(parents=True)
            policy.write_bytes(consumer.IMPACT_POLICY.read_bytes())
            manifest = repo / consumer.HELPER_MANIFEST_REPO_PATH
            manifest.write_bytes((ROOT / consumer.HELPER_MANIFEST_REPO_PATH).read_bytes())
            def commit(path, content):
                file = repo / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(content, encoding="utf-8")
                git("add", "-A")
                git("commit", "-m", content)
                return git("rev-parse", "HEAD")
            commit("bootstrap/kernel/source.json", "old kernel")
            requested = commit("bootstrap/kernel/source.json", "requested kernel")
            nearer = commit("README.md", "nearer descendant")
            farther = commit("README.md", "farther descendant")
            descriptors = {
                sha: self.descriptor(b"kernel", b"initrd", b"rootfs", sha)
                for sha in (nearer, farther)
            }
            def opener(url, timeout):
                for sha, descriptor in descriptors.items():
                    if url == consumer.manifest_url(sha):
                        return FakeResponse(url, json.dumps(descriptor).encode())
                raise urllib.error.HTTPError(url, 404, "missing", {}, None)
            with patch.object(consumer, "_published_source_commits",
                              return_value={nearer, farther}):
                detailed = consumer.resolve_published_source_detailed(
                    requested, repo, opener=opener,
                )
            self.assertEqual(detailed["source_commit"], nearer)
            self.assertEqual(detailed["relation"], "newer-published")
            self.assertEqual(detailed["requested_source_commit"], requested)

    def test_resolution_state_preserves_waiting_age_and_reason(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary) / "base-update" / "dev-candidates"
            first = consumer.write_resolution_state(
                cache, requested_source_commit=SOURCE, source_commit=None,
                relation="waiting", reason="no-published-candidate-known",
                now_epoch=1000,
            )
            self.assertTrue(first["waiting"])
            self.assertEqual(first["age_seconds"], 0)
            later = consumer.write_resolution_state(
                cache, requested_source_commit=SOURCE, source_commit=None,
                relation="waiting", reason="no-published-candidate-known",
                now_epoch=4600,
            )
            self.assertEqual(later["first_seen_epoch"], 1000)
            self.assertEqual(later["age_seconds"], 3600)
            resolved = consumer.write_resolution_state(
                cache, requested_source_commit=SOURCE,
                source_commit="2" * 40, relation="latest-published",
                reason="exact-unpublished-latest-published", now_epoch=4700,
            )
            self.assertFalse(resolved["waiting"])
            self.assertEqual(resolved["age_seconds"], 3700)
            on_disk = json.loads(
                consumer.resolution_state_path(cache).read_text(encoding="utf-8")
            )
            self.assertEqual(on_disk["relation"], "latest-published")
            self.assertEqual(on_disk["reason"],
                             "exact-unpublished-latest-published")

    def test_install_surface_runtime_writes_verified_image_and_pin(self):
        kernel, initrd, rootfs = b"kernel\n", b"initrd\n", b"rootfs\n"
        manifest = self.descriptor(kernel, initrd, rootfs)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate, _ = consumer.acquire(
                SOURCE, root / "cache",
                opener=self.opener_for(manifest, kernel, initrd, rootfs),
            )
            state = root / "state" / "ordax"
            # Stale seeded runtime must be replaced, not kept forever.
            offline = state / consumer.SURFACE_RUNTIME_OFFLINE_RELATIVE.parent
            offline.mkdir(parents=True)
            (offline / "native-surface-runtime.erofs").write_bytes(b"stale")
            (offline / "owner-surface-runtime.sha256").write_text("stale\n")
            result = consumer.install_surface_runtime(candidate, SOURCE, state)
            self.assertTrue(result["installed"])
            self.assertFalse(result["reused"])
            installed = state / consumer.SURFACE_RUNTIME_OFFLINE_RELATIVE
            self.assertEqual(installed.read_bytes(), b"surface-runtime-erofs\n")
            pin = (state / consumer.SURFACE_RUNTIME_PIN_RELATIVE).read_text(
                encoding="ascii",
            )
            self.assertEqual(
                pin,
                f"{manifest['surface_runtime']['sha256']}  "
                f"{consumer.SURFACE_RUNTIME_DEVICE_PATH}\n",
            )
            offline = state / consumer.SURFACE_RUNTIME_OFFLINE_RELATIVE
            # The initramfs refuses an image with two names; one left by an
            # older version is replaced by a copy of its own.
            self.assertEqual(offline.stat().st_nlink, 1)
            offline.unlink()
            os.link(candidate / "native-surface-runtime.erofs", offline)
            self.assertFalse(consumer.install_surface_runtime(candidate, SOURCE, state)["reused"])
            self.assertEqual(offline.stat().st_nlink, 1)
            # Without room the runtime in use stays.
            offline.write_bytes(b"in use")
            with patch.object(consumer.os, "fsync", side_effect=OSError(28, "no space")), self.assertRaises(OSError):
                consumer.install_surface_runtime(candidate, SOURCE, state)
            self.assertEqual(offline.read_bytes(), b"in use")
            self.assertEqual([p.name for p in offline.parent.iterdir() if ".tmp-" in p.name], [])
            consumer.install_surface_runtime(candidate, SOURCE, state)
            again = consumer.install_surface_runtime(candidate, SOURCE, state)
            self.assertTrue(again["reused"])
            # Tampered candidate bytes are never installed.
            (candidate / "native-surface-runtime.erofs").write_bytes(b"tampered")
            with self.assertRaises(consumer.DevBaseChannelError):
                consumer.install_surface_runtime(candidate, SOURCE, root / "other")
            self.assertFalse(
                (root / "other" / consumer.SURFACE_RUNTIME_OFFLINE_RELATIVE).exists()
            )

    def test_ready_pair_reports_real_artifact_and_requested_revision(self):
        requested = "2" * 40
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with patch.object(sys, "argv", [
                str(CONSUMER), "--source-commit", requested,
                "--compatible-worktree", str(root / "repo"),
                "--destination-root", str(root / "cache"),
                "--version-root", str(root / "versions"), "--ready-pair",
            ]), patch.object(consumer, "resolve_published_source_detailed",
                           return_value={
                               "requested_source_commit": requested,
                               "source_commit": SOURCE,
                               "relation": "compatible-ancestor",
                               "reason": "exact-unpublished-compatible-ancestor",
                               "manifest_bytes": b"verified manifest",
                           }) as resolve, \
                 patch.object(consumer, "acquire",
                              return_value=(root / "cache" / SOURCE, False)) as acquire, \
                 patch.object(consumer, "materialize_versioned_rootfs",
                              return_value=(root / "versions" / SOURCE, False)) as materialize, \
                 patch.object(sys, "stdout", new_callable=io.StringIO) as output:
                self.assertEqual(consumer.main(), 0)
                self.assertEqual(output.getvalue().splitlines(), [SOURCE, requested])
                resolve.assert_called_once()
                self.assertEqual(acquire.call_args.args[0], SOURCE)
                self.assertEqual(materialize.call_args.args[1], SOURCE)

    def test_resolution_never_substitutes_on_transport_or_invalid_manifest_failure(self):
        def unavailable(url, timeout):
            raise urllib.error.URLError("network down")

        def invalid(url, timeout):
            return FakeResponse(url, b"{}")

        for opener in (unavailable, invalid):
            with self.subTest(opener=opener), patch.object(
                consumer, "_published_source_commits"
            ) as discovery:
                with self.assertRaises(consumer.DevBaseChannelError):
                    consumer.resolve_published_source(SOURCE, Path("."), opener=opener)
                discovery.assert_not_called()

    def test_acquire_rejects_manifest_for_another_commit(self):
        kernel = b"kernel\n"
        initramfs = b"initramfs\n"
        rootfs = b"rootfs\n"
        wrong = self.descriptor(
            kernel,
            initramfs,
            rootfs,
            source_commit="2" * 40,
        )
        manifest_bytes = json.dumps(wrong).encode("utf-8")

        def opener(url, timeout):
            return FakeResponse(url, manifest_bytes)

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError,
                "commit does not match",
            ):
                consumer.acquire(SOURCE, Path(temporary), opener=opener)

    def test_acquire_rejects_tampered_kernel(self):
        kernel = b"expected-kernel\n"
        initramfs = b"expected-initramfs\n"
        rootfs = b"expected-rootfs\n"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        manifest_bytes = json.dumps(manifest).encode("utf-8")
        payloads = {
            consumer.manifest_url(SOURCE): manifest_bytes,
            manifest["kernel"]["url"]: b"tampered-kernel\n",
            manifest["initramfs"]["url"]: initramfs,
            manifest["rootfs_transport"]["url"]: gzip.compress(rootfs, compresslevel=6, mtime=0),
        }

        def opener(url, timeout):
            return FakeResponse(url, payloads[url])

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError,
                "kernel (size|SHA-256) mismatch",
            ):
                consumer.acquire(SOURCE, Path(temporary), opener=opener)

    def test_acquire_rejects_tampered_rootfs(self):
        kernel = b"expected-kernel\n"
        initramfs = b"expected-initramfs\n"
        rootfs = b"expected-rootfs\n"
        manifest = self.descriptor(kernel, initramfs, rootfs)
        manifest_bytes = json.dumps(manifest).encode("utf-8")
        payloads = {
            consumer.manifest_url(SOURCE): manifest_bytes,
            manifest["kernel"]["url"]: kernel,
            manifest["initramfs"]["url"]: initramfs,
            manifest["rootfs_transport"]["url"]: b"tampered-rootfs\n",
        }

        def opener(url, timeout):
            return FakeResponse(url, payloads[url])

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(
                consumer.DevBaseChannelError,
                "rootfs (size|SHA-256) mismatch",
            ):
                consumer.acquire(SOURCE, Path(temporary), opener=opener)

    @unittest.skipUnless(os.name == "posix", "requires POSIX executable mode preservation")
    def test_materialize_versioned_rootfs_is_atomic_and_reusable(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            kernel_dir, initramfs_dir, rootfs_dir, _kernel, _initramfs = (
                write_provenance_fixture(root)
            )
            candidate = root / "candidate"
            builder.build(
                source_commit=SOURCE,
                kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir,
                rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime",
                out_dir=candidate,
            )

            versions = root / "versions"
            target, reused = consumer.materialize_versioned_rootfs(
                candidate,
                SOURCE,
                versions,
            )
            self.assertFalse(reused)
            self.assertEqual(target, versions / SOURCE)
            self.assertEqual(
                (target / consumer.ROOTFS_MARKER).read_text(encoding="ascii").strip(),
                SOURCE,
            )
            for relative in consumer.REQUIRED_ROOTFS_PATHS:
                self.assertTrue((target / relative).is_file())
            self.assertTrue((target / ".ordax-base").is_dir())

            same, reused = consumer.materialize_versioned_rootfs(
                candidate,
                SOURCE,
                versions,
            )
            self.assertTrue(reused)
            self.assertEqual(same, target)

    def test_interrupted_compressed_materialization_preserves_previous_versioned_rootfs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            versions = root / "versions"
            prior = versions / SOURCE
            prior.mkdir(parents=True)
            (prior / consumer.ROOTFS_MARKER).write_text(SOURCE + "\n", encoding="ascii")
            (prior / "active-state").write_bytes(b"previous rootfs remains active")
            old_marker = (prior / consumer.ROOTFS_MARKER).read_bytes()

            newer = "5" * 40
            kernel_dir, initramfs_dir, rootfs_dir, _kernel, _initrd = (
                write_provenance_fixture(root, newer)
            )
            next_candidate = root / "next-candidate"
            builder.build(
                source_commit=newer, kernel_dir=kernel_dir,
                initramfs_dir=initramfs_dir, rootfs_dir=rootfs_dir,
                surface_dir=root / "surface-runtime", out_dir=next_candidate,
            )

            def interrupt_after_partial_extract(_archive, destination, _expected):
                (destination / "partial-file").write_bytes(b"incomplete candidate")
                raise consumer.DevBaseChannelError("simulated rootfs extraction interruption")

            with self.assertRaisesRegex(
                consumer.DevBaseChannelError, "extraction interruption",
            ), patch.object(
                consumer, "_extract_compressed_rootfs", side_effect=interrupt_after_partial_extract,
            ):
                consumer.materialize_versioned_rootfs(next_candidate, newer, versions)

            self.assertEqual((prior / consumer.ROOTFS_MARKER).read_bytes(), old_marker)
            self.assertEqual((prior / "active-state").read_bytes(), b"previous rootfs remains active")
            self.assertFalse((versions / newer).exists())
            self.assertEqual([entry.name for entry in versions.iterdir()], [SOURCE])
            self.assertEqual(list(versions.glob(f".rootfs-{newer}-*")), [])

    def test_missing_exact_commit_candidate_is_retryable(self):
        def opener(url, timeout):
            raise urllib.error.HTTPError(url, 404, "missing", {}, None)

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(consumer.DevBaseCandidateUnavailable):
                consumer.acquire(SOURCE, Path(temporary), opener=opener)


if __name__ == "__main__":
    unittest.main()

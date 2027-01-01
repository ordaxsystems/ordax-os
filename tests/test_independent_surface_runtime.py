import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BUILDER_PATH = ROOT / "bootstrap/surface-runtime/build.py"
SOURCE_PATH = ROOT / "bootstrap/surface-runtime/source.json"
CONFIG_PATH = ROOT / "bootstrap/surface-runtime/configs/ordax_surface_defconfig"
WORKFLOW_PATH = ROOT / ".github/workflows/independent-surface-runtime.yml"
PYTHON_HASHLIB_EXTENSION = "usr/lib/python3.14/lib-dynload/_hashlib.cpython-314-x86_64-linux-musl.so"
MESA_MEGADRIVER = "usr/lib/libgallium-26.1.8.so"


def load_builder():
    spec = importlib.util.spec_from_file_location("independent_surface_runtime_build", BUILDER_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class IndependentSurfaceRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.builder = load_builder()
        cls.source = json.loads(SOURCE_PATH.read_text(encoding="utf-8"))

    def make_tar(self, paths, *, empty=(), nonexec=(), symlinks=None):
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "rootfs.tar"
        symlinks = symlinks or {}
        with tarfile.open(path, "w") as archive:
            for name in sorted(paths):
                info = tarfile.TarInfo(name)
                info.mode = 0o755 if "/bin/" in f"/{name}" or name.startswith(("bin/", "sbin/", "usr/bin/", "usr/sbin/")) else 0o644
                if name in nonexec:
                    info.mode = 0o644
                if name in symlinks:
                    info.type = tarfile.SYMTYPE
                    info.linkname = symlinks[name]
                    archive.addfile(info)
                else:
                    data = b"" if name in empty else b"x"
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))
        self.addCleanup(tmp.cleanup)
        return path

    def buildroot_like_paths(self, *, omit=(), extra=()):
        required = set(self.source["required_runtime_paths"])
        required.discard("bin/udevadm")
        required.discard("usr/lib/udev/rules.d/60-input-id.rules")
        required.add("usr/bin/udevadm")
        required.add("lib/udev/rules.d/60-input-id.rules")
        required.add(PYTHON_HASHLIB_EXTENSION)
        required.add(MESA_MEGADRIVER)
        required.difference_update(omit)
        required.update(extra)
        return required

    def test_bounded_build_streams_progress_and_retains_only_failure_tail(self):
        output = io.StringIO()
        program = (
            "import sys;"
            "print('BEGIN_TOOLCHAIN', flush=True);"
            "print('x' * 30000, flush=True);"
            "print('END_TOOLCHAIN', flush=True)"
        )
        with contextlib.redirect_stdout(output):
            tail = self.builder.run([sys.executable, "-c", program], bounded=True)
        self.assertIn("BEGIN_TOOLCHAIN", output.getvalue())
        self.assertIn("END_TOOLCHAIN", output.getvalue())
        self.assertLessEqual(len(tail.encode("utf-8")), 20000)
        self.assertNotIn("BEGIN_TOOLCHAIN", tail)
        self.assertIn("END_TOOLCHAIN", tail)

        failure = io.StringIO()
        with contextlib.redirect_stdout(failure):
            with self.assertRaisesRegex(self.builder.SurfaceBuildError, r"failed \(7\)") as raised:
                self.builder.run(
                    [sys.executable, "-c",
                     "import sys;print('COMPILER_FAILED', flush=True);sys.exit(7)"],
                    bounded=True,
                )
        self.assertIn("COMPILER_FAILED", failure.getvalue())
        self.assertIn("COMPILER_FAILED", str(raised.exception))

    def test_persistent_buildroot_workspace_resume_uses_exact_native_inputs(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "native-buildroot"
            # Production creates the dedicated directory under its flock.
            work.mkdir(mode=0o700)
            archive = Path(td) / "fake-pinned-source.tar.xz"
            archive.write_bytes(b"test-only")
            _, base = builder.contracts()
            extraction_count = []

            def fake_extract(_archive, where, version):
                extraction_count.append(1)
                path = where / f"buildroot-{version}"
                path.mkdir()
                (path / "Makefile").write_text("all:\n\t@true\n", encoding="utf-8")
                return path

            with mock.patch.object(builder, "safe_unpack", side_effect=fake_extract):
                first = builder.materialize_surface_workspace(archive, base, work)
                self.assertTrue((first / "Makefile").exists())
                self.assertEqual(
                    builder.materialize_surface_workspace(archive, base, work), first
                )
                self.assertEqual(len(extraction_count), 1)
                with mock.patch.object(builder, "workspace_identity", return_value={"modified": True}):
                    with self.assertRaisesRegex(builder.SurfaceBuildError, "inputs changed"):
                        builder.materialize_surface_workspace(archive, base, work)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Buildroot producer runs on Linux")
    def test_build_rejects_symlinked_persistent_workspace_parent(self):
        # A fingerprint child of a linked directory must not redirect the
        # resumable Buildroot O= tree to a different disk.
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            real = temp / "real-root"
            real.mkdir()
            alias = temp / "linked-root"
            alias.symlink_to(real, target_is_directory=True)
            with mock.patch.object(builder.shutil, "which", return_value="/usr/bin/true"):
                with self.assertRaisesRegex(
                    builder.SurfaceBuildError, "workspace cannot be a symlink"
                ):
                    builder.build(
                        temp / "artifacts", temp / "downloads", 1,
                        persistent_work_dir=alias / "fingerprint",
                    )
            self.assertFalse((real / "fingerprint").exists())

    @unittest.skipUnless(sys.platform.startswith("linux"), "Buildroot producer runs on Linux")
    def test_build_rejects_redirected_output_and_cache_before_any_write(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            real = temp / "real"
            real.mkdir()
            sentinel = real / "keep"
            sentinel.write_text("unchanged", encoding="utf-8")
            for kind in ("output", "download cache"):
                for linked_parent in (False, True):
                    with self.subTest(kind=kind, linked_parent=linked_parent):
                        alias = temp / ("linked-parent" if linked_parent else "linked-root")
                        alias.symlink_to(real, target_is_directory=True)
                        redirect = alias / "nested" if linked_parent else alias
                        out = redirect if kind == "output" else temp / "artifacts"
                        cache = redirect if kind == "download cache" else temp / "downloads"
                        with mock.patch.object(builder.shutil, "which", return_value="/usr/bin/true"), \
                                mock.patch.object(builder, "source_archive", side_effect=AssertionError("download attempted")):
                            with self.assertRaisesRegex(
                                builder.SurfaceBuildError, f"Surface {kind} path cannot be a symlink"
                            ):
                                builder.build(out, cache, 1)
                        alias.unlink()
                        self.assertEqual(sentinel.read_text(encoding="utf-8"), "unchanged")
                        self.assertEqual(sorted(p.name for p in real.iterdir()), ["keep"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "Buildroot producer runs on Linux")
    def test_build_requires_disjoint_output_and_download_roots(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            for out, cache in (
                (temp / "shared", temp / "shared"),
                (temp / "parent", temp / "parent/child"),
                (temp / "parent/child", temp / "parent"),
            ):
                with self.subTest(out=str(out), cache=str(cache)):
                    with mock.patch.object(builder.shutil, "which", return_value="/usr/bin/true"), \
                            mock.patch.object(builder, "source_archive", side_effect=AssertionError("download attempted")):
                        with self.assertRaisesRegex(builder.SurfaceBuildError, "must be separate"):
                            builder.build(out, cache, 1)
                    self.assertFalse(out.exists())
                    self.assertFalse(cache.exists())

    def test_transient_work_allocation_waits_for_output_and_cache(self):
        # An unsuccessful mkdir must not leave a new temporary Buildroot tree.
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            actual_mkdir = Path.mkdir
            for rejected in ("output", "cache"):
                base = root / rejected
                out = base / "artifacts"
                cache = base / "downloads"
                target = out if rejected == "output" else cache

                def fail_one_mkdir(path, *args, **kwargs):
                    if path == target:
                        raise PermissionError("simulated directory creation failure")
                    return actual_mkdir(path, *args, **kwargs)

                with self.subTest(rejected=rejected), \
                        mock.patch.object(builder.platform, "system", return_value="Linux"), \
                        mock.patch.object(builder.platform, "machine", return_value="x86_64"), \
                        mock.patch.object(builder.shutil, "which", return_value="/usr/bin/true"), \
                        mock.patch.object(builder.Path, "mkdir", new=fail_one_mkdir), \
                        mock.patch.object(builder.tempfile, "mkdtemp",
                                          side_effect=AssertionError("scratch allocated before mkdir")) as scratch:
                    with self.assertRaisesRegex(PermissionError, "simulated directory creation failure"):
                        builder.build(out, cache, 1)
                    scratch.assert_not_called()

    def test_persistent_build_rejects_nested_roots_before_creating_directories(self):
        # Production may retain this O= workspace for many hours. A mistaken
        # artifact/download root inside it must fail before touching any path:
        # otherwise the next run sees an unsealed workspace and cannot resume.
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cases = (
                ("output-inside-work", root / "work/out", root / "cache", root / "work"),
                ("cache-inside-work", root / "out", root / "work/cache", root / "work"),
                ("work-inside-output", root / "out", root / "cache", root / "out/work"),
                ("work-inside-cache", root / "out", root / "cache", root / "cache/work"),
                ("work-is-output", root / "work", root / "cache", root / "work"),
                ("work-is-cache", root / "out", root / "work", root / "work"),
            )
            for name, out, cache, work in cases:
                with self.subTest(name=name), \
                        mock.patch.object(builder.platform, "system", return_value="Linux"), \
                        mock.patch.object(builder.platform, "machine", return_value="x86_64"), \
                        mock.patch.object(builder.shutil, "which", return_value="/usr/bin/true"), \
                        mock.patch.object(builder, "source_archive", side_effect=AssertionError("download attempted")):
                    with self.assertRaisesRegex(builder.SurfaceBuildError, "must be separate"):
                        builder.build(out, cache, 1, persistent_work_dir=work)
                    self.assertFalse(out.exists(), "artifact root created before preflight")
                    self.assertFalse(cache.exists(), "download root created before preflight")
                    self.assertFalse(work.exists(), "persistent workspace poisoned before preflight")

    def test_incomplete_or_symlinked_workspace_is_rejected_without_cleanup(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "incomplete"
            work.mkdir()
            (work / "incomplete-build").write_text("preserve", encoding="utf-8")
            _, base = builder.contracts()
            with self.assertRaisesRegex(builder.SurfaceBuildError, "unsealed"):
                builder.materialize_surface_workspace(root / "dummy", base, work)
            self.assertTrue((work / "incomplete-build").exists())
            marker = work / ".ordax-surface-workspace.json"
            marker.symlink_to(work / "incomplete-build")
            with self.assertRaisesRegex(builder.SurfaceBuildError, "unsafe"):
                builder.materialize_surface_workspace(root / "dummy", base, work)

    def test_sealed_workspace_rejects_redirected_buildroot_makefile(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "work"
            work.mkdir()
            _, base = builder.contracts()
            source = work / f'buildroot-{base["buildroot"]["version"]}'
            source.mkdir()
            external = root / "outside-Makefile"
            external.write_text("all:\n\t@false\n", encoding="utf-8")
            (source / "Makefile").symlink_to(external)
            (work / ".ordax-surface-workspace.json").write_text(
                json.dumps(builder.workspace_identity(base)), encoding="utf-8"
            )
            with self.assertRaisesRegex(builder.SurfaceBuildError, "redirected"):
                builder.materialize_surface_workspace(None, base, work)
            self.assertTrue(external.is_file())

    def test_persistent_config_rejects_redirected_paths_without_make(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "work"
            work.mkdir()
            tree = root / "buildroot"
            tree.mkdir()
            source = root / "original.defconfig"
            source.write_text("BR2_x86_64=y\n", encoding="utf-8")
            external = root / "external-build"
            external.mkdir()
            sentinel = external / "sentinel"
            sentinel.write_text("keep", encoding="utf-8")
            build_dir = work / "build"
            build_dir.symlink_to(external, target_is_directory=True)
            with mock.patch.object(builder, "run", side_effect=AssertionError("make was called")):
                with self.assertRaisesRegex(builder.SurfaceBuildError, "redirected"):
                    builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)
                build_dir.unlink()
                build_dir.mkdir()
                linked_defconfig = work / "ordax-surface-resolved.defconfig"
                linked_defconfig.symlink_to(source)
                with self.assertRaisesRegex(builder.SurfaceBuildError, "redirected"):
                    builder.prepare_surface_config(
                        tree, build_dir, linked_defconfig, work, persistent=True
                    )
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
            self.assertEqual(source.read_text(encoding="utf-8"), "BR2_x86_64=y\n")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Buildroot producer runs on Linux")
    def test_persistent_producer_rejects_redirected_children_before_network(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "trusted-work"
            work.mkdir()
            outside = root / "outside"
            outside.mkdir()
            for name in ("build", "ordax-surface-resolved.defconfig"):
                redirected = work / name
                redirected.symlink_to(outside, target_is_directory=True)
                with mock.patch.object(builder.shutil, "which", return_value="/usr/bin/true"), \
                        mock.patch.object(builder, "source_archive", side_effect=AssertionError("download attempted")):
                    with self.assertRaisesRegex(builder.SurfaceBuildError, "build paths are redirected"):
                        builder.build(root / "artifact-out", root / "downloads", 1, persistent_work_dir=work)
                redirected.unlink()
            self.assertEqual(list(outside.iterdir()), [])

    def test_verified_workspace_can_resume_without_reopening_buildroot_upstream(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            work = Path(td) / "work"
            work.mkdir()
            _, base = builder.contracts()
            version = base["buildroot"]["version"]
            source = work / f"buildroot-{version}"
            source.mkdir()
            (source / "Makefile").write_text("all:\n\t@true\n", encoding="utf-8")
            receipt = work / ".ordax-surface-workspace.json"
            receipt.write_text(json.dumps(builder.workspace_identity(base)), encoding="utf-8")
            with mock.patch.object(builder, "source_archive", side_effect=AssertionError("network download forbidden")):
                self.assertEqual(builder.materialize_surface_workspace(None, base, work), source)
            build_code = (ROOT / "bootstrap/surface-runtime/build.py").read_text(encoding="utf-8")
            self.assertIn(
                "archive = None if receipt.exists() or receipt.is_symlink() else source_archive(base, cache_dir)",
                build_code,
            )
            receipt.unlink()
            with self.assertRaisesRegex(builder.SurfaceBuildError, "unsealed"):
                builder.materialize_surface_workspace(None, base, work)
        # First extraction still requires an archive whose SHA-256 was verified
        # by source_archive, regardless of whether a persistent root was set.
        with tempfile.TemporaryDirectory() as td:
            work = Path(td)
            with self.assertRaisesRegex(builder.SurfaceBuildError, "requires a pinned archive"):
                builder.materialize_surface_workspace(None, base, work)

    def test_resumed_surface_config_skips_defconfig_and_keeps_build_stamps(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            work = root / "trusted-work"
            work.mkdir()
            tree = root / "buildroot"
            tree.mkdir()
            build_dir = work / "build"
            build_dir.mkdir()
            source = root / "source.defconfig"
            source.write_text("BR2_x86_64=y\n", encoding="utf-8")
            config = build_dir / ".config"
            # Isolate the generated Buildroot content from the runner itself.
            with mock.patch.object(builder, "run") as make, mock.patch.object(
                builder, "verify_build_config", side_effect=lambda _: builder.sha256_file(config)
            ):
                make.side_effect = lambda *_: config.write_text("BR2_x86_64=y\n", encoding="utf-8")
                first = builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)
                stamp = build_dir / "build/host-webkit/.stamp_built"
                stamp.parent.mkdir(parents=True)
                stamp.write_text("keep", encoding="utf-8")
                second = builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)
                self.assertEqual(first, second)
                make.assert_called_once()
                self.assertEqual(stamp.read_text(encoding="utf-8"), "keep")
                source.write_text("BR2_x86_64=y\nBR2_PACKAGE_WEBKITGTK=y\n", encoding="utf-8")
                with self.assertRaisesRegex(builder.SurfaceBuildError, "defconfig changed"):
                    builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)
                self.assertEqual(make.call_count, 1)

    def test_resumed_surface_config_rejects_tampering_and_unsealed_state(self):
        builder = self.builder
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "source.defconfig"
            source.write_text("BR2_x86_64=y\n", encoding="utf-8")
            tree, work, build_dir = root / "src", root / "work", root / "work/build"
            tree.mkdir()
            work.mkdir()
            build_dir.mkdir()
            config = build_dir / ".config"
            config.write_text("BR2_x86_64=y\n", encoding="utf-8")
            with self.assertRaisesRegex(builder.SurfaceBuildError, "unsealed"):
                builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)
            config.unlink()
            with mock.patch.object(builder, "run") as make, mock.patch.object(
                builder, "verify_build_config", side_effect=lambda _: builder.sha256_file(config)
            ):
                make.side_effect = lambda *_: config.write_text("BR2_x86_64=y\n", encoding="utf-8")
                builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)
                config.write_text("BR2_x86_64=y\nBR2_PACKAGE_CAGE=y\n", encoding="utf-8")
                with self.assertRaisesRegex(builder.SurfaceBuildError, "bytes changed"):
                    builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)
                config.unlink()
                with self.assertRaisesRegex(builder.SurfaceBuildError, "missing"):
                    builder.prepare_surface_config(tree, build_dir, source, work, persistent=True)

    def test_surface_producer_build_step_has_one_environment_mapping(self):
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        build_step = workflow.split(
            "      - name: Build Buildroot/musl Surface runtime on durable artifact miss", 1
        )[1].split("      - name: Verify exact Independent Surface EROFS bytes", 1)[0]
        self.assertEqual(build_step.count("\n        env:\n"), 1)
        self.assertIn("ORDAX_SOURCE_COMMIT:", build_step)
        self.assertIn("ORDAX_SURFACE_BUILD_JOBS:", build_step)
        self.assertIn('export MAKEFLAGS="BR2_JLEVEL=$jobs"', build_step)
        self.assertIn('mem_jobs=$(( (mem_kib - 2097152) / 2621440 ))', build_step)
        self.assertIn('ORDAX_SURFACE_TRANSIENT_WORK_DIR:', build_step)
        self.assertIn('CCACHE_MAXSIZE=', build_step)
        self.assertIn("work_args", build_step)
        self.assertIn("ORDAX_SURFACE_BUILD_JOBS", build_step)
        self.assertIn('ORDAX_SURFACE_RESOLVED_BUILD_WORK_ROOT', build_step)
        self.assertIn('--work-dir "$ORDAX_SURFACE_RESOLVED_BUILD_WORK_ROOT/', build_step)
        self.assertNotIn('--work-dir "$ORDAX_SURFACE_PERSISTENT_WORK_ROOT/', build_step)

    def test_fast_gate_reports_producer_variable_presence_without_exposing_values(self):
        gate = (ROOT / ".github/workflows/independent-surface-runtime.yml").read_text(encoding="utf-8")
        self.assertIn("Diagnose durable Surface producer configuration without building", gate)
        diagnostic = gate.split("      - name: Diagnose durable Surface producer configuration without building", 1)[1].split("      - name: Prove authenticated runner context reaches Shell", 1)[0]
        for variable in (
            "ORDAX_SURFACE_RUNNER_LABEL",
            "ORDAX_SURFACE_PERSISTENT_WORK_ROOT",
            "ORDAX_SURFACE_BUILD_WORK_ROOT",
            "ORDAX_SURFACE_PRODUCER_ENVIRONMENT",
        ):
            self.assertIn("vars." + variable + " != ''", diagnostic)
        self.assertIn("ORDAX_SURFACE_PRODUCER_VARS=INCOMPLETE", diagnostic)
        self.assertIn("ORDAX_SURFACE_PRODUCER_VARS=CONFIGURED_NOT_ATTESTED", diagnostic)
        self.assertIn('case "${!config}" in', diagnostic)
        self.assertNotIn("secrets.", diagnostic)
        self.assertNotIn("bootstrap/surface-runtime/build.py build", diagnostic)
        self.assertNotIn("actions/runner", diagnostic)

    def test_free_github_runner_can_build_after_exact_verified_cache_miss(self):
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.assertIn("|| 'ubuntu-24.04'", workflow)
        self.assertNotIn("Require persistent producer on verified Surface artifact miss", workflow)
        restore = workflow.index("Restore verified Independent Surface EROFS component")
        github = workflow.index("Restore verified Independent Surface from canonical GitHub producer artifact")
        build = workflow.index("Build Buildroot/musl Surface runtime on durable artifact miss")
        verify = workflow.index("Verify exact Independent Surface EROFS bytes")
        self.assertLess(restore, github)
        self.assertLess(github, build)
        self.assertLess(build, verify)
        for hit in ("surface-artifact-cache", "surface-r2", "surface-github-artifact"):
            self.assertIn("steps." + hit + ".outputs.", workflow[build:verify])


    def test_persistent_graphical_cache_is_same_for_kconfig_and_make_and_not_uploaded(self):
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        resolver = workflow.split(
            "      - name: Resolve exact Surface artifact fingerprint", 1
        )[1].split("      - name: Restore verified Independent Surface EROFS component", 1)[0]
        self.assertIn('echo "BR2_CCACHE_DIR=$cache_root/ccache"', resolver)
        self.assertIn('echo "BR2_DL_DIR=$cache_root/downloads"', resolver)
        self.assertIn('echo "BR2_CCACHE_DIR=$cache_root/ordax-independent-surface-ccache"', resolver)
        self.assertIn('echo "BR2_DL_DIR=$cache_root/ordax-independent-surface-dl"', resolver)
        self.assertIn("ORDAX_VERIFIED_RUNNER_ENVIRONMENT: ${{ runner.environment }}", resolver)
        self.assertEqual(resolver.count('if [ "${ORDAX_VERIFIED_RUNNER_ENVIRONMENT:-}" != "self-hosted" ]; then'), 1)
        producer_identity = resolver.split('if [ -n "${ORDAX_SURFACE_PRODUCER_ENVIRONMENT:-}" ]; then', 1)[1].split('else', 1)[0]
        self.assertNotIn('ORDAX_VERIFIED_RUNNER_ENVIRONMENT', producer_identity)
        self.assertIn('export ORDAX_COMPONENT_CACHE_ENVIRONMENT="$ORDAX_SURFACE_PRODUCER_ENVIRONMENT"', producer_identity)
        self.assertNotIn('${RUNNER_ENVIRONMENT:-}', resolver)
        # Hosted consumers may read a pinned producer identity to verify exact
        # cached bytes; only persistent compilation requires self-hosted trust.
        self.assertIn('if [ -n "${ORDAX_SURFACE_PRODUCER_ENVIRONMENT:-}" ]; then', resolver)
        self.assertIn('if [ -n "${ORDAX_SURFACE_PERSISTENT_WORK_ROOT:-}" ]; then', resolver)
        self.assertIn('if [ -z "${ORDAX_SURFACE_PRODUCER_ENVIRONMENT:-}" ]; then', resolver)
        self.assertIn('cache_root="$(realpath -m -- "$ORDAX_SURFACE_PERSISTENT_WORK_ROOT")"', resolver)
        self.assertIn('build_work_root="$(realpath -m -- "$ORDAX_SURFACE_BUILD_WORK_ROOT")"', resolver)
        self.assertIn("Surface persistent cache must be outside workspace and runner temp", resolver)
        self.assertIn("Surface build workspace must be outside checkout and runner temp", resolver)
        self.assertIn("Surface build workspace requires at least 50 GiB free before Buildroot starts", resolver)
        self.assertIn('echo "ORDAX_SURFACE_RESOLVED_BUILD_WORK_ROOT=$build_work_root"', resolver)
        config = workflow.split(
            "      - name: Resolve exact Kconfig before expensive graphical build", 1
        )[1].split("      - name: Build Buildroot/musl Surface runtime on durable artifact miss", 1)[0]
        build = workflow.split(
            "      - name: Build Buildroot/musl Surface runtime on durable artifact miss", 1
        )[1].split("      - name: Verify exact Independent Surface EROFS bytes", 1)[0]
        self.assertNotIn('BR2_CCACHE_DIR: ${{ runner.temp }}', config + build)
        self.assertNotIn('BR2_DL_DIR: ${{ runner.temp }}', config + build)
        for name in (
            "Restore exact Surface compiler cache on durable artifact miss",
            "Restore Surface Buildroot source downloads on durable artifact miss",
            "Save Surface Buildroot source download cache",
            "Save exact Surface compiler cache",
        ):
            section = workflow.split("      - name: " + name, 1)[1].split("\n      - name:", 1)[0]
            self.assertIn("env.ORDAX_SURFACE_PERSISTENT_WORK_ROOT == ''", section)
        self.assertIn('find "${BR2_DL_DIR:-$RUNNER_TEMP/ordax-independent-surface-dl}"', workflow)

    def test_free_hosted_default_and_main_only_private_runner(self):
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        build = workflow.split("  buildroot-surface:", 1)[1].split("\n  portable-qemu:", 1)[0]
        trusted = "(github.event_name == 'workflow_dispatch' || github.event_name == 'push') && github.ref == 'refs/heads/main' && vars.ORDAX_SURFACE_RUNNER_LABEL != ''"
        self.assertIn("runs-on: ${{ " + trusted + " && vars.ORDAX_SURFACE_RUNNER_LABEL || 'ubuntu-24.04' }}", build)
        self.assertIn("ORDAX_SURFACE_PERSISTENT_WORK_ROOT: ${{ " + trusted + " && vars.ORDAX_SURFACE_PERSISTENT_WORK_ROOT || '' }}", build)
        self.assertIn("ORDAX_SURFACE_BUILD_WORK_ROOT: ${{ " + trusted + " && vars.ORDAX_SURFACE_BUILD_WORK_ROOT || '' }}", build)
        self.assertIn("timeout-minutes: ${{ " + trusted + " && vars.ORDAX_SURFACE_PERSISTENT_WORK_ROOT != ''", build)
        self.assertNotIn("Require persistent producer on verified Surface artifact miss", build)
        self.assertIn("  push:\n    branches: [main]\n    paths: *independent_surface_inputs", workflow)


    def test_builder_exposes_opt_in_persistent_workspace_without_changing_ephemeral_default(self):
        source = BUILDER_PATH.read_text(encoding="utf-8")
        self.assertIn('build_parser.add_argument("--work-dir"', source)
        self.assertIn('persistent_work_dir=args.work_dir', source)
        self.assertIn('if transient:', source)
        self.assertIn('if lock_fd is not None:', source)
        self.assertIn('fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)', source)
        # Exercise the cleanup on a failed transient build instead of pinning
        # the spelling of its guard. Lazy allocation leaves work=None until
        # artifact and download roots are ready.
        with tempfile.TemporaryDirectory() as td:
            scratch = Path(td) / "scratch"

            def allocate(*, prefix):
                self.assertEqual(prefix, "ordax-independent-surface-")
                scratch.mkdir()
                return str(scratch)

            with mock.patch.object(self.builder.platform, "system", return_value="Linux"), \
                    mock.patch.object(self.builder.platform, "machine", return_value="x86_64"), \
                    mock.patch.object(self.builder.shutil, "which", return_value="/usr/bin/true"), \
                    mock.patch.object(self.builder.tempfile, "mkdtemp", side_effect=allocate), \
                    mock.patch.object(
                        self.builder, "source_archive",
                        side_effect=self.builder.SurfaceBuildError("simulated upstream failure"),
                    ):
                with self.assertRaisesRegex(
                    self.builder.SurfaceBuildError, "simulated upstream failure",
                ):
                    self.builder.build(Path(td) / "artifacts", Path(td) / "downloads", 1)
            self.assertFalse(scratch.exists(), "failed ephemeral build left a workspace")

    def test_buildroot_has_mode_specific_group_timeout_before_ci_job_deadline(self):
        source = BUILDER_PATH.read_text(encoding="utf-8")
        workflow = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.assertEqual(self.builder.surface_make_timeout_minutes(persistent=False), 330)
        self.assertEqual(self.builder.surface_make_timeout_minutes(persistent=True), 690)
        self.assertIn('surface_make_timeout_minutes(persistent=not transient)', source)
        self.assertIn('"timeout", "--signal=TERM", "--kill-after=60s", f"{make_timeout_minutes}m"', source)
        self.assertIn('for program in ("make", "timeout",', source)
        self.assertNotIn('process.stdout.read(65536)', source)
        self.assertIn("vars.ORDAX_SURFACE_RUNNER_LABEL != ''", workflow)
        self.assertIn("vars.ORDAX_SURFACE_PERSISTENT_WORK_ROOT != ''", workflow)
        self.assertIn("vars.ORDAX_SURFACE_BUILD_WORK_ROOT != ''", workflow)
        self.assertIn("vars.ORDAX_SURFACE_PRODUCER_ENVIRONMENT != ''", workflow)
        self.assertIn('&& 720 || 360', workflow)
        self.assertEqual(720 - self.builder.surface_make_timeout_minutes(persistent=True), 30)
        self.assertEqual(360 - self.builder.surface_make_timeout_minutes(persistent=False), 30)

    def test_contract_is_buildroot_musl_and_non_promotable(self):
        source, base = self.builder.contracts()
        self.assertEqual(source["libc"], "musl")
        self.assertEqual(source["buildroot_source_contract"], "bootstrap/independent-base/source.json")
        self.assertEqual(base["buildroot"]["version"], "2026.08")
        self.assertFalse(source["artifact"]["physical_artifact_authorized"])
        self.assertFalse(source["artifact"]["stable_promotion_authorized"])
        self.assertFalse(source["package_manager_in_runtime_allowed"])
        self.assertIn("bin/udevadm", source["required_runtime_paths"])
        self.assertIn("usr/lib/udev/rules.d/60-input-id.rules", source["required_runtime_paths"])
        self.assertTrue({"usr/share/X11/xkb/rules/evdev", "usr/share/X11/xkb/symbols/br",
                         "usr/share/X11/xkb/symbols/us"}.issubset(source["required_runtime_paths"]))

    def test_ssot_paths_remain_posix_when_host_paths_are_windows_style(self):
        # Signed contracts use slash-separated paths on Linux and Windows.
        from pathlib import PureWindowsPath
        from unittest import mock

        with mock.patch.object(
            Path, "relative_to",
            return_value=PureWindowsPath(r"bootstrap\independent-base\source.json"),
        ):
            source, _ = self.builder.contracts()
        self.assertEqual(
            source["buildroot_source_contract"],
            "bootstrap/independent-base/source.json",
        )

        config_path = ROOT / "bootstrap/surface-runtime/prepare_config.py"
        spec = importlib.util.spec_from_file_location("surface_ssot_config", config_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with mock.patch.object(
            Path, "relative_to",
            return_value=PureWindowsPath(r"bootstrap\kernel\source.json"),
        ):
            self.assertRegex(module.kernel_version(), r"^\d+\.\d+\.\d+$")

    def test_every_surface_defconfig_resolution_loads_vendored_external(self):
        # Run 48985751898: prepare_config preflight resolved the defconfig
        # without BR2_EXTERNAL, so Kconfig silently dropped every vendored
        # ordax-* symbol and the image build died before compiling. Every
        # make-defconfig site for the Surface must load the external tree.
        for relative in (
            "bootstrap/surface-runtime/build.py",
            "bootstrap/surface-runtime/prepare_config.py",
        ):
            text = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("BR2_EXTERNAL=", text, relative)
            self.assertIn("'external'", text, relative)
        prepare = (ROOT / "bootstrap/surface-runtime/prepare_config.py").read_text(
            encoding="utf-8"
        )
        preflight = prepare.split("def preflight", 1)[1]
        self.assertLess(
            preflight.index("BR2_EXTERNAL="),
            preflight.index('"defconfig"'),
        )

    def test_profile_selects_lean_graphical_core_without_package_manager(self):
        text = CONFIG_PATH.read_text(encoding="utf-8")
        for marker in (
            "BR2_TOOLCHAIN_BUILDROOT_MUSL=y",
            "BR2_SHARED_LIBS=y",
            "BR2_CCACHE=y",
            "BR2_PACKAGE_EUDEV=y",
            "BR2_PACKAGE_CAGE=y",
            "BR2_PACKAGE_WEBKITGTK=y",
            "BR2_PACKAGE_WEBKITGTK_WAYLAND=y",
            "BR2_PACKAGE_WEBKITGTK_HTTPS=y",
            "BR2_PACKAGE_WEBKITGTK_SANDBOX=y",
            "BR2_PACKAGE_LIBGTK3=y",
            "BR2_PACKAGE_LIBGTK3_WAYLAND=y",
            "BR2_PACKAGE_PYTHON_GOBJECT=y",
            "BR2_PACKAGE_XKEYBOARD_CONFIG=y",
            "BR2_PACKAGE_MESA3D_LLVM=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_I915=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_CROCUS=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_IRIS=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_SOFTPIPE=y",
            "BR2_PACKAGE_SEATD=y",
            "BR2_PACKAGE_PIPEWIRE=y",
            "BR2_PACKAGE_LUA=y",
            "BR2_PACKAGE_LUA_5_4=y",
            "BR2_PACKAGE_WIREPLUMBER=y",
            "BR2_PACKAGE_DBUS=y",
        ):
            self.assertIn(marker, text)
        # Lean trim locks (owner decision 2026-12-14): the breadth blocks
        # live in ordax_surface_full_defconfig.txt as a future layer and
        # must not creep back into the boot-critical build.
        for dropped in (
            "BR2_PACKAGE_QEMU=Y",
            "BR2_PACKAGE_PODMAN=Y",
            "BR2_PACKAGE_SDL2=Y",
            "BR2_PACKAGE_SDL3=Y",
            "BR2_PACKAGE_GUTENPRINT=Y",
            "BR2_PACKAGE_AVAHI=Y",
            "BR2_PACKAGE_XWAYLAND=Y",
            "BR2_PACKAGE_XORG7=Y",
            "BR2_PACKAGE_MESA3D_OPENGL_GLX=Y",
            "BR2_PACKAGE_VULKAN_LOADER=Y",
            "BR2_PACKAGE_FFMPEG_GPL=Y",
            "BR2_PACKAGE_INTEL_MEDIADRIVER=Y",
        ):
            self.assertNotIn(dropped, text.upper())
        upper = text.upper()
        self.assertNotIn("BR2_ROOTFS_MERGED_USR=Y", upper)
        self.assertNotIn("BR2_PACKAGE_OPKG", upper)
        self.assertNotIn("BR2_PACKAGE_RPM", upper)
        self.assertNotIn("BR2_STATIC_LIBS=Y", upper)

    def test_buildroot_runtime_preserves_lean_media_probe_dependencies(self):
        # Lean profile (2026-12-14): the MCP screen tools and the basic
        # PipeWire/WirePlumber audio path stay in the immutable Buildroot
        # Surface artifact. Browser video (owner request 2026-12-27) adds
        # back WebKit multimedia with its GStreamer codec/sink closure.
        expected = {
            "usr/bin/pipewire",
            "usr/bin/wireplumber",
            "usr/bin/grim",
            "usr/bin/wlrctl",
            "usr/bin/wtype",
            "usr/libexec/gstreamer-1.0/gst-plugin-scanner",
        } | {
            f"usr/lib/gstreamer-1.0/libgst{plugin}.so"
            for plugin in (
                "app", "playback", "opengl", "matroska", "isomp4", "vpx",
                "opus", "opusparse", "audioparsers", "videoparsersbad",
                "libav", "autodetect", "pulseaudio", "gio", "interleave",
                # Camera (WebKit crashes without videorate), ogg and ID3.
                "video4linux2", "videorate", "jpeg", "ogg", "vorbis", "id3demux",
            )
        }
        self.assertTrue(expected.issubset(self.source["required_runtime_paths"]))
        config = CONFIG_PATH.read_text(encoding="utf-8")
        # WEBKITGTK_MULTIMEDIA does not select these: without them the
        # build passes but MediaSource reports H.264/AAC/Opus unsupported
        # or the video plays without sound.
        for symbol in (
            "BR2_PACKAGE_WEBKITGTK_MULTIMEDIA=y",
            "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_GIO=y",
            "BR2_PACKAGE_GST1_PLUGINS_BASE_PLUGIN_OPUS=y",
            "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_AUDIOPARSERS=y",
            "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_INTERLEAVE=y",
            "BR2_PACKAGE_GST1_PLUGINS_GOOD_PLUGIN_PULSE=y",
            "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_OPUS=y",
            "BR2_PACKAGE_GST1_PLUGINS_BAD_PLUGIN_VIDEOPARSERS=y",
        ):
            self.assertIn(symbol, config.splitlines())
            self.assertIn(symbol, self.builder.GRAPHICAL_KCONFIG_REQUIRED)
        self.assertIn(
            "BR2_PACKAGE_WEBKITGTK_USE_GSTREAMER_GL=y",
            self.builder.GRAPHICAL_KCONFIG_REQUIRED,
        )
        # Buildroot's python-gobject Kconfig selects GObject Introspection;
        # its derived symbol belongs in the resolved-Kconfig verifier, not
        # necessarily in the source defconfig.
        self.assertIn("BR2_PACKAGE_PYTHON_GOBJECT=y", config)
        self.assertIn(
            "BR2_PACKAGE_GOBJECT_INTROSPECTION=y",
            self.builder.GRAPHICAL_KCONFIG_REQUIRED,
        )
        self.assertNotIn("BR2_PACKAGE_PULSEAUDIO_DAEMON=y", config)

    def test_builder_preserves_existing_surface_eudev_path_abi(self):
        tar_path = self.make_tar(self.buildroot_like_paths())
        links = self.builder.ensure_surface_runtime_path_compatibility(tar_path)
        self.assertEqual(links, self.builder.SURFACE_COMPAT_LINKS)
        with tarfile.open(tar_path, "r:") as archive:
            by_name = {
                self.builder.normalized_member_name(member.name): member
                for member in archive.getmembers()
            }
        self.assertTrue(by_name["usr/bin/udevadm"].isfile())
        self.assertTrue(by_name["lib/udev/rules.d/60-input-id.rules"].isfile())
        self.assertTrue(by_name["bin/udevadm"].issym())
        self.assertEqual(by_name["bin/udevadm"].linkname, "../usr/bin/udevadm")
        self.assertTrue(by_name["usr/lib/udev/rules.d/60-input-id.rules"].issym())
        self.assertEqual(
            by_name["usr/lib/udev/rules.d/60-input-id.rules"].linkname,
            "../../../../lib/udev/rules.d/60-input-id.rules",
        )

    def test_eudev_compatibility_is_idempotent_on_persistent_build_resume(self):
        # A resumable Buildroot O= tree can preserve rootfs.tar after the
        # compatibility append and before mkfs.erofs finishes. Retrying must
        # not fail, duplicate a tar entry, or change verified input bytes.
        tar_path = self.make_tar(self.buildroot_like_paths())
        expected = self.builder.SURFACE_COMPAT_LINKS
        self.assertEqual(self.builder.ensure_surface_runtime_path_compatibility(tar_path), expected)
        before = self.builder.sha256_file(tar_path)
        self.assertEqual(self.builder.ensure_surface_runtime_path_compatibility(tar_path), expected)
        self.assertEqual(self.builder.sha256_file(tar_path), before)
        with tarfile.open(tar_path, "r:") as archive:
            names = [self.builder.normalized_member_name(member.name) for member in archive.getmembers()]
        for exposed in expected:
            self.assertEqual(names.count(exposed), 1)

    def test_eudev_compatibility_completes_partial_append_without_duplicates(self):
        tar_path = self.make_tar(self.buildroot_like_paths())
        first = next(iter(self.builder.SURFACE_COMPAT_LINKS.items()))
        exposed, target = first
        with tarfile.open(tar_path, "a:") as archive:
            archive.addfile(self.builder._compat_symlink(exposed, target))
        self.assertEqual(
            self.builder.ensure_surface_runtime_path_compatibility(tar_path),
            self.builder.SURFACE_COMPAT_LINKS,
        )
        with tarfile.open(tar_path, "r:") as archive:
            names = [self.builder.normalized_member_name(member.name) for member in archive.getmembers()]
        for exposed in self.builder.SURFACE_COMPAT_LINKS:
            self.assertEqual(names.count(exposed), 1)
        self.assertEqual(self.builder.inspect_rootfs_tar(tar_path, self.source)["compatibility_links"],
                         self.builder.SURFACE_COMPAT_LINKS)

    def test_eudev_compatibility_rejects_conflicting_existing_binding(self):
        exposed, target = next(iter(self.builder.SURFACE_COMPAT_LINKS.items()))
        tar_path = self.make_tar(
            self.buildroot_like_paths(extra={exposed}),
            symlinks={exposed: target + ".wrong"},
        )
        before = self.builder.sha256_file(tar_path)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "review compatibility binding"):
            self.builder.ensure_surface_runtime_path_compatibility(tar_path)
        self.assertEqual(self.builder.sha256_file(tar_path), before)

    def test_rootfs_inventory_accepts_required_paths_and_rejects_apk(self):
        required = set(self.source["required_runtime_paths"])
        good = self.make_tar(self.buildroot_like_paths(extra={"etc/os-release"}))
        self.builder.ensure_surface_runtime_path_compatibility(good)
        result = self.builder.inspect_rootfs_tar(good, self.source)
        self.assertTrue(result["apk_runtime_absent"])
        self.assertEqual(result["required_runtime_paths"], sorted(required))
        self.assertEqual(result["compatibility_links"], self.builder.SURFACE_COMPAT_LINKS)
        # Size inventory must account for every regular-file byte once.
        self.assertGreater(result["rootfs_file_bytes"], 0)
        self.assertEqual(sum(result["top_level_bytes"].values()),
                         result["rootfs_file_bytes"])
        sizes = [entry["bytes"] for entry in result["largest_files"]]
        self.assertEqual(sizes, sorted(sizes, reverse=True))
        self.assertLessEqual(len(sizes), 25)

        bad = self.make_tar(self.buildroot_like_paths(extra={"sbin/apk", "lib/apk/db/installed"}))
        self.builder.ensure_surface_runtime_path_compatibility(bad)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "Alpine/APK payload leaked"):
            self.builder.inspect_rootfs_tar(bad, self.source)

    def test_rootfs_inventory_fails_when_surface_dependency_is_missing(self):
        tar_path = self.make_tar(self.buildroot_like_paths(omit={"usr/bin/cage"}))
        self.builder.ensure_surface_runtime_path_compatibility(tar_path)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "missing required paths"):
            self.builder.inspect_rootfs_tar(tar_path, self.source)

    def test_rootfs_inventory_resolves_tzdata_directory_symlinks(self):
        # Buildroot 2026.08's tzdata package installs the compiled zones
        # under usr/share/zoneinfo/posix/ (and right/) and exposes each
        # top-level zone directory through ONE symlink
        # (usr/share/zoneinfo/America -> posix/America). The canonical
        # zone paths in the contract therefore have no tar member of
        # their own, yet resolve to real files in the image -- the exact
        # layout the first lean build produced when the verifier
        # rejected America/Sao_Paulo and America/New_York as "missing".
        zones = {
            "usr/share/zoneinfo/America/Sao_Paulo",
            "usr/share/zoneinfo/America/New_York",
        }
        paths = self.buildroot_like_paths() - zones
        paths |= {
            "usr/share/zoneinfo/posix/America/Sao_Paulo",
            "usr/share/zoneinfo/posix/America/New_York",
            "usr/share/zoneinfo/posix/Etc/UTC",
            "usr/share/zoneinfo/right/America/Sao_Paulo",
            "usr/share/zoneinfo/right/America/New_York",
            "usr/share/zoneinfo/America",
            "usr/share/zoneinfo/Etc",
        }
        symlinks = {
            "usr/share/zoneinfo/America": "posix/America",
            "usr/share/zoneinfo/Etc": "posix/Etc",
        }
        tar_path = self.make_tar(paths, symlinks=symlinks)
        self.builder.ensure_surface_runtime_path_compatibility(tar_path)
        result = self.builder.inspect_rootfs_tar(tar_path, self.source)
        self.assertEqual(result["required_runtime_paths"],
                         sorted(self.source["required_runtime_paths"]))

        # A zone absent even under posix/ stays missing, reported under
        # its canonical contract path.
        paths.discard("usr/share/zoneinfo/posix/America/Sao_Paulo")
        absent = self.make_tar(paths, symlinks=symlinks)
        self.builder.ensure_surface_runtime_path_compatibility(absent)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "missing required paths"):
            self.builder.inspect_rootfs_tar(absent, self.source)

    def test_rootfs_inventory_rejects_cyclic_directory_symlink(self):
        # Directory-level resolution must stay fail-closed: a zone
        # directory symlink that loops back onto itself is rejected,
        # never followed forever or treated as present.
        zones = {
            "usr/share/zoneinfo/America/Sao_Paulo",
            "usr/share/zoneinfo/America/New_York",
        }
        paths = self.buildroot_like_paths() - zones
        paths.add("usr/share/zoneinfo/America")
        tar_path = self.make_tar(
            paths, symlinks={"usr/share/zoneinfo/America": "../zoneinfo/America"})
        self.builder.ensure_surface_runtime_path_compatibility(tar_path)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "cyclic or overlong"):
            self.builder.inspect_rootfs_tar(tar_path, self.source)

    def test_buildroot_xkb_database_missing_or_empty_rejects_surface_image(self):
        # A linked libxkbcommon alone is not enough for Cage. Missing
        # /usr/share/X11/xkb caused a real QEMU SIGSEGV before WebKit.
        required = self.buildroot_like_paths()
        for missing in ("usr/share/X11/xkb/rules/evdev",
                        "usr/share/X11/xkb/keycodes/evdev",
                        "usr/share/X11/xkb/symbols/br",
                        "usr/share/X11/xkb/symbols/us"):
            with self.subTest(missing=missing):
                bad = self.make_tar(required - {missing})
                self.builder.ensure_surface_runtime_path_compatibility(bad)
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "missing required paths"):
                    self.builder.inspect_rootfs_tar(bad, self.source)
                empty = self.make_tar(required, empty={missing})
                self.builder.ensure_surface_runtime_path_compatibility(empty)
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "empty"):
                    self.builder.inspect_rootfs_tar(empty, self.source)

    def test_buildroot_opengl_runtime_missing_or_empty_rejects_surface_image(self):
        # QEMU proved libepoxy abort(134) when the Mesa GL stack was
        # incomplete (EGL/GLES present, libGL.so.1 absent in the GLX
        # composition). The lean profile has no GLX/libGL at all: the
        # Wayland stack is EGL/GLES, and softpipe is the supported
        # virtio fallback -- those are the paths guarded now.
        required = self.buildroot_like_paths()
        for missing in ("usr/lib/libEGL.so.1", "usr/lib/libGLESv2.so.2",
                        "usr/lib/gbm/dri_gbm.so"):
            with self.subTest(missing=missing):
                absent = self.make_tar(required - {missing})
                self.builder.ensure_surface_runtime_path_compatibility(absent)
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "missing required paths"):
                    self.builder.inspect_rootfs_tar(absent, self.source)
                empty = self.make_tar(required, empty={missing})
                self.builder.ensure_surface_runtime_path_compatibility(empty)
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "empty"):
                    self.builder.inspect_rootfs_tar(empty, self.source)
        # The drivers themselves live in the versioned Mesa megadriver
        # (see the Intel test below): absent, empty or duplicated
        # megadrivers all reject the image.
        absent = self.make_tar(required - {MESA_MEGADRIVER})
        self.builder.ensure_surface_runtime_path_compatibility(absent)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "Mesa Gallium megadriver"):
            self.builder.inspect_rootfs_tar(absent, self.source)
        empty = self.make_tar(required, empty={MESA_MEGADRIVER})
        self.builder.ensure_surface_runtime_path_compatibility(empty)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "empty"):
            self.builder.inspect_rootfs_tar(empty, self.source)
        doubled = self.make_tar(required | {"usr/lib/libgallium-99.0.0.so"})
        self.builder.ensure_surface_runtime_path_compatibility(doubled)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "Mesa Gallium megadriver"):
            self.builder.inspect_rootfs_tar(doubled, self.source)

    def test_intel_i915_drm_requires_mesa26_builtin_megadriver(self):
        # On the physical Intel notebook, /dev/dri/card0 (i915) exists but
        # Cage EGL fails with EGL_NOT_INITIALIZED / DRI2 screen creation.
        # A softpipe-only Mesa package passes the VirtIO/Pixman QEMU proof
        # yet cannot provide native Intel GPU EGL. Guard all generations.
        #
        # Mesa 26 changed the on-disk form of that guard: the Gallium
        # drivers are compiled into the single versioned megadriver
        # usr/lib/libgallium-<version>.so, which libEGL links directly
        # (src/egl/meson.build: link_for_egl += libgallium_dri) and the
        # GBM DRI backend usr/lib/gbm/dri_gbm.so does the same. The
        # legacy usr/lib/dri/*_dri.so names are only materialized by
        # the dril install script for GLX/X11 consumers (upstream
        # src/meson.build gates targets/dril on glx=dri, x11 or xcb);
        # this Wayland-only profile has none, so the names never
        # exist -- the run-49250442096 verification failure proved the
        # old contract demanded files Mesa 26 does not produce here.
        legacy_names = (
            "usr/lib/dri/i915_dri.so",
            "usr/lib/dri/crocus_dri.so",
            "usr/lib/dri/iris_dri.so",
            "usr/lib/dri/swrast_dri.so",
            "usr/lib/dri/virgl_dri.so",
            "usr/lib/dri/radeonsi_dri.so",
            "usr/lib/dri/nouveau_dri.so",
        )
        required = set(self.source["required_runtime_paths"])
        for name in legacy_names:
            self.assertNotIn(name, required)
        # The EGL/GLES/GBM ABI the megadriver plugs into stays guarded
        # path by path, including the GBM DRI backend that links it.
        for path in (
            "usr/lib/libEGL.so.1",
            "usr/lib/libGLESv2.so.2",
            "usr/lib/libgbm.so.1",
            "usr/lib/gbm/dri_gbm.so",
        ):
            self.assertIn(path, required)
            with self.subTest(path=path):
                absent = self.make_tar(self.buildroot_like_paths(omit={path}))
                self.builder.ensure_surface_runtime_path_compatibility(absent)
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "missing required paths"):
                    self.builder.inspect_rootfs_tar(absent, self.source)
                empty = self.make_tar(self.buildroot_like_paths(), empty={path})
                self.builder.ensure_surface_runtime_path_compatibility(empty)
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "empty"):
                    self.builder.inspect_rootfs_tar(empty, self.source)
        # And the megadriver itself: exactly one, nonempty (the
        # absent/empty/duplicated cases are covered in the OpenGL
        # runtime test above; here the positive form must resolve).
        good = self.make_tar(self.buildroot_like_paths())
        self.builder.ensure_surface_runtime_path_compatibility(good)
        inventory = self.builder.inspect_rootfs_tar(good, self.source)
        self.assertTrue(inventory["forbidden_runtime_paths_absent"])
        self.assertGreater(inventory["member_count"], 0)

        # Kernel i915 alone is not proof of EGL userspace capability:
        # the Gallium drivers must stay selected so they are compiled
        # into the megadriver. AMD Gallium (radeonsi) moved to the
        # full profile in the lean trim (2026-12-14);
        # softpipe covers that hardware here.
        profile = CONFIG_PATH.read_text(encoding="utf-8")
        for setting in (
            "BR2_PACKAGE_MESA3D_LLVM=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_I915=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_CROCUS=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_IRIS=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_NOUVEAU=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_SOFTPIPE=y",
            "BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_VIRGL=y",
        ):
            self.assertEqual(profile.splitlines().count(setting), 1)
            self.assertIn(setting, self.builder.GRAPHICAL_KCONFIG_REQUIRED)

    def test_eudev_abi_fails_closed_if_native_targets_are_missing(self):
        for missing in ("usr/bin/udevadm", "lib/udev/rules.d/60-input-id.rules"):
            with self.subTest(missing=missing):
                tar_path = self.make_tar(self.buildroot_like_paths(omit={missing}))
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "Buildroot eudev did not provide"):
                    self.builder.ensure_surface_runtime_path_compatibility(tar_path)

    def test_surface_runtime_requires_python_openssl_for_native_wifi(self):
        config = "BR2_PACKAGE_PYTHON3_SSL=y"
        self.assertIn(config, CONFIG_PATH.read_text(encoding="utf-8").splitlines())
        self.assertIn(config, self.builder.GRAPHICAL_KCONFIG_REQUIRED)

        tar_path = self.make_tar(self.buildroot_like_paths(omit={PYTHON_HASHLIB_EXTENSION}))
        self.builder.ensure_surface_runtime_path_compatibility(tar_path)
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "Python OpenSSL _hashlib extension"):
            self.builder.inspect_rootfs_tar(tar_path, self.source)

    def test_runtime_rejects_empty_or_nonexecutable_graphical_dependencies(self):
        required = self.buildroot_like_paths()
        cases = (
            ({"usr/lib/girepository-1.0/WebKit2-4.1.typelib"}, (), "empty"),
            ({"usr/bin/cage"}, (), "empty"),
            ((), {"usr/bin/cage"}, "not executable"),
        )
        for empty, nonexec, reason in cases:
            with self.subTest(empty=empty, nonexec=nonexec):
                tar_path = self.make_tar(required, empty=empty, nonexec=nonexec)
                self.builder.ensure_surface_runtime_path_compatibility(tar_path)
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, reason):
                    self.builder.inspect_rootfs_tar(tar_path, self.source)

    def test_runtime_rejects_dangling_symlink_and_tar_shadowing(self):
        required = self.buildroot_like_paths()
        tar_path = self.make_tar(required, symlinks={"usr/bin/cage": "../../../../outside"})
        self.builder.ensure_surface_runtime_path_compatibility(tar_path)
        with self.assertRaises(self.builder.SurfaceBuildError):
            self.builder.inspect_rootfs_tar(tar_path, self.source)

        tar_path = self.make_tar(required)
        with tarfile.open(tar_path, "a:") as archive:
            info = tarfile.TarInfo("usr/bin/cage")
            data = b"replacement"
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
        with self.assertRaisesRegex(self.builder.SurfaceBuildError, "duplicate Surface runtime tar member"):
            self.builder.ensure_surface_runtime_path_compatibility(tar_path)

    def test_runtime_rejects_unsafe_absolute_and_parent_tar_paths(self):
        for injected in ("/etc/alpine-release", "../outside"):
            with self.subTest(injected=injected):
                tar_path = self.make_tar(self.buildroot_like_paths())
                with tarfile.open(tar_path, "a:") as archive:
                    data = b"unexpected"
                    entry = tarfile.TarInfo(injected)
                    entry.size = len(data)
                    archive.addfile(entry, io.BytesIO(data))
                with self.assertRaisesRegex(self.builder.SurfaceBuildError, "unsafe Surface runtime tar member"):
                    self.builder.ensure_surface_runtime_path_compatibility(tar_path)

    def test_resolved_kconfig_only_counts_exact_active_unique_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".config"
            path.write_text(
                "# BR2_PACKAGE_CAGE=y\n"
                "BR2_PACKAGE_CAGE=n\n"
                "BR2_PACKAGE_WEBKITGTK=y\n",
                encoding="utf-8",
            )
            settings = self.builder.resolved_kconfig(path)
            self.assertEqual(settings["BR2_PACKAGE_CAGE"], "n")
            self.assertEqual(settings["BR2_PACKAGE_WEBKITGTK"], "y")
            path.write_text(
                "BR2_PACKAGE_CAGE=y\nBR2_PACKAGE_CAGE=n\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(self.builder.SurfaceBuildError, "duplicate resolved Buildroot option"):
                self.builder.resolved_kconfig(path)

    def test_workflow_reuses_buildroot_downloads_and_compiler_outputs(self):
        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        for marker in (
            "Restore exact Surface compiler cache on durable artifact miss",
            "ordax-independent-surface-ccache-v3-",
            "Restore Surface Buildroot source downloads on durable artifact miss",
            "ordax-independent-surface-dl-v1-",
            'echo "BR2_CCACHE_DIR=$cache_root/ccache"',
            'echo "BR2_DL_DIR=$cache_root/downloads"',
            "Save Surface Buildroot source download cache",
            "Sanitize reusable Surface download cache",
        ):
            self.assertIn(marker, text)
        self.assertIn("restore-keys:", text)
        # The pinned upstream Buildroot tarball and ordinary Buildroot downloads
        # must survive on the same already configured persistent disk.
        self.assertEqual(text.count('--cache "${BR2_DL_DIR:?}"'), 2)
        self.assertNotIn('--cache "$RUNNER_TEMP/ordax-independent-surface-cache"', text)
        self.assertIn("-name '*.tmp'", text)
        self.assertIn("-name '*.part'", text)
        self.assertIn("-name '*.lock'", text)

    def test_long_build_is_not_cancelled_by_noncausal_pr_updates(self):
        workflow = (ROOT / ".github/workflows/independent-surface-runtime.yml").read_text()
        self.assertIn("  cancel-in-progress: false", workflow)
        self.assertIn("needs: buildroot-surface", workflow)
        self.assertIn("Verify Surface reuse against current integration commit", workflow)

    def test_workflow_reuses_canonical_qemu_with_same_buildroot_artifact(self):
        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        self.assertIn("if-no-files-found: error", text)
        self.assertIn("portable-qemu:", text)
        self.assertIn("needs: buildroot-surface", text)
        self.assertIn("uses: ./.github/workflows/portable-v2-qemu-boot-proof.yml", text)
        self.assertIn("base_source: independent", text)
        self.assertIn("surface_source: independent", text)
        self.assertIn("force_run: true", text)
        self.assertIn("actions: read", text)
        self.assertNotIn("qemu-system-x86_64", text)

    def test_verified_erofs_provenance_binds_uuid_and_refuses_symlinked_inputs(self):
        builder = self.builder
        artifact = self.source["artifact"]
        rootfs_digest = "a" * 64
        expected_uuid = str(builder.uuid.uuid5(builder.UUID_NAMESPACE, rootfs_digest))
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            output = base / "candidate"
            output.mkdir()
            image = output / artifact["name"]
            image.write_bytes(b"isolated-test-image")
            provenance_file = output / "provenance.json"
            candidate = {
                "$schema": "prototype-ordax.surface-runtime-provenance/1",
                "status": "candidate-not-promotable",
                "package_manager_present": False,
                "alpine_present": False,
                "physical_artifact_authorized": False,
                "stable_promotion_authorized": False,
                "runtime_inventory": {
                    "compatibility_links": builder.SURFACE_COMPAT_LINKS,
                    "apk_runtime_absent": True,
                    "forbidden_runtime_paths_absent": True,
                },
                "rootfs_tar_sha256": rootfs_digest,
                "image": {
                    "name": artifact["name"],
                    "filesystem": "erofs",
                    "compression": artifact["compression"],
                    "max_pcluster_bytes": artifact["max_pcluster_bytes"],
                    "label": artifact["label"],
                    "uuid": expected_uuid,
                    "sha256": builder.sha256_file(image),
                    "size": image.stat().st_size,
                },
            }

            def persist():
                provenance_file.write_text(json.dumps(candidate), encoding="utf-8")

            identity = {"TYPE": "erofs", "LABEL": artifact["label"], "UUID": expected_uuid}
            persist()
            # Mock only the external filesystem probes; verified input policy
            # is exercised without treating the fixture as a built EROFS.
            with mock.patch.object(builder, "run") as fsck, \
                    mock.patch.object(builder, "erofs_identity", return_value=identity):
                self.assertEqual(builder.verify(output), candidate)
                fsck.assert_called_once_with(["fsck.erofs", str(image)])

                candidate["image"]["uuid"] = str(builder.uuid.uuid4())
                persist()
                with self.assertRaisesRegex(builder.SurfaceBuildError, "deterministic image metadata"):
                    builder.verify(output)
                candidate["image"]["uuid"] = expected_uuid
                persist()

                identity["UUID"] = str(builder.uuid.uuid4())
                with self.assertRaisesRegex(builder.SurfaceBuildError, "identity/UUID"):
                    builder.verify(output)
                identity["UUID"] = expected_uuid

                candidate["rootfs_tar_sha256"] = "not-a-digest"
                persist()
                with self.assertRaisesRegex(builder.SurfaceBuildError, "deterministic image provenance"):
                    builder.verify(output)
                candidate["rootfs_tar_sha256"] = rootfs_digest
                persist()

                external = base / "external-image"
                external.write_bytes(image.read_bytes())
                image.unlink()
                image.symlink_to(external)
                with self.assertRaisesRegex(builder.SurfaceBuildError, "digest or source"):
                    builder.verify(output)
                image.unlink()
                image.write_bytes(external.read_bytes())

                trusted = base / "trusted-provenance.json"
                trusted.write_text(provenance_file.read_text(encoding="utf-8"), encoding="utf-8")
                provenance_file.unlink()
                provenance_file.symlink_to(trusted)
                with self.assertRaisesRegex(builder.SurfaceBuildError, "provenance is missing or unsafe"):
                    builder.verify(output)
                provenance_file.unlink()
                persist()

                redirected = base / "candidate-alias"
                redirected.symlink_to(output, target_is_directory=True)
                with self.assertRaisesRegex(builder.SurfaceBuildError, "output directory is missing or unsafe"):
                    builder.verify(redirected)

    def test_check_is_side_effect_free(self):
        self.builder.check()


if __name__ == "__main__":
    unittest.main()

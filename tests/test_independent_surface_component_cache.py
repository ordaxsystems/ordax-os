import importlib.util
import hashlib
import subprocess
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools/ci/independent_surface_component_cache.py"
WORKFLOW = ROOT / ".github/workflows/independent-surface-runtime.yml"
R2_SCRIPT = ROOT / "tools/ci/independent_surface_r2.sh"
GITHUB_ARTIFACT_SCRIPT = ROOT / "tools/ci/independent_surface_github_artifact.sh"


def load_module():
    name = "independent_surface_component_cache"
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class IndependentSurfaceComponentCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def setUp(self):
        self.old_env = os.environ.get("ORDAX_COMPONENT_CACHE_ENVIRONMENT")
        os.environ["ORDAX_COMPONENT_CACHE_ENVIRONMENT"] = "Linux/X64/ubuntu24/image-v1"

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
                "profiles": {"minimal": {"purpose": "unrelated-to-Surface"}},
            }),
            (self.mod.KERNEL_CONTRACT, {
                "$schema": "prototype-ordax.kernel-source/1",
                "version": "6.6.158",
                "archive_sha256": "b" * 64,
                "upstream_signature": {"algorithm": "openpgp"},
            }),
        ):
            path = base / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value) + "\n", encoding="utf-8")
        return base

    def make_output(self, base: Path, commit: str) -> Path:
        base.mkdir(parents=True)
        (base / "native-surface-runtime.erofs").write_bytes(b"erofs-bytes")
        (base / "provenance.json").write_text(json.dumps({
            "$schema": "prototype-ordax.surface-runtime-provenance/1",
            "source_commit": commit,
        }) + "\n", encoding="utf-8")
        return base

    def test_runner_cache_environment_requires_complete_image_identity(self):
        # A GitHub env.ImageOS/env.ImageVersion expression is empty unless
        # declared in the env context; shell ImageOS/ImageVersion are correct.
        invalid = (
            "Linux/X64//",
            "Linux/X64/ubuntu24/",
            "Linux//ubuntu24/20261023.334.3",
            "Linux/X64//20261023.334.3",
        )
        for value in invalid:
            with self.subTest(value=value), self.assertRaisesRegex(
                self.mod.CacheError, "incomplete runner image identity"
            ):
                self.mod.validated_environment(value)
        self.assertEqual(
            self.mod.validated_environment("Linux/X64/ubuntu24/20261023.334.3"),
            "Linux/X64/ubuntu24/20261023.334.3",
        )
        # The workflow deliberately mints OS/arch/ImageOS without
        # ImageVersion; that 3-part identity is complete (run 48979489717).
        self.assertEqual(
            self.mod.validated_environment("Linux/X64/ubuntu24"),
            "Linux/X64/ubuntu24",
        )

    def test_ci_rejects_non_runner_cache_environment_even_when_nonempty(self):
        # An environment bypassed the old Linux/X64// guard by declaring a
        # non-runner prefix. CI must never record or accept that identity.
        invalid = ("local-unpinned", "test/linux-x86_64/image-v1", "Other/X64/ubuntu24/version")
        for value in invalid:
            with self.subTest(value=value), mock.patch.dict(os.environ, {
                "GITHUB_ACTIONS": "true",
                "ORDAX_COMPONENT_CACHE_ENVIRONMENT": value,
            }), self.assertRaisesRegex(self.mod.CacheError, "incomplete runner image identity"):
                self.mod.environment()
        with mock.patch.dict(os.environ, {
            "GITHUB_ACTIONS": "true",
            "ORDAX_COMPONENT_CACHE_ENVIRONMENT": "Linux/X64/ubuntu24/20261023.334.3",
        }):
            # ImageVersion is not part of the canonical Surface identity.
            self.assertEqual(self.mod.environment(), "Linux/X64/ubuntu24")

    def test_portable_four_part_mint_resolves_producer_fingerprint(self):
        # Portable QEMU mints OS/arch/ImageOS/ImageVersion for its own
        # kernel/base component caches; the Surface producer mints the
        # 3-part identity. Both must resolve the same canonical EROFS
        # fingerprint, or the consumer fails "EROFS unavailable" forever.
        fingerprints = []
        for value in ("Linux/X64/ubuntu24", "Linux/X64/ubuntu24/20261201.1"):
            with mock.patch.dict(os.environ, {
                "GITHUB_ACTIONS": "true",
                "ORDAX_COMPONENT_CACHE_ENVIRONMENT": value,
                "ORDAX_SURFACE_PRODUCER_ENVIRONMENT": "",
            }):
                fingerprints.append(self.mod.fingerprint())
        self.assertEqual(fingerprints[0], fingerprints[1])
        # A pinned producer suffix is a real producer distinction and is
        # never normalized away.
        with mock.patch.dict(os.environ, {
            "RUNNER_OS": "Linux",
            "RUNNER_ARCH": "X64",
            "GITHUB_ACTIONS": "true",
            "ORDAX_SURFACE_PRODUCER_ENVIRONMENT": "Linux/X64/ordax-builder/v2",
        }):
            self.assertEqual(
                self.mod.environment(), "Linux/X64/ordax-builder/v2"
            )

    def test_pinned_persistent_surface_producer_identity_is_shared_across_runners(self):
        # A standalone producer can have its own image while QEMU/OS consumers use
        # GitHub-hosted runner versions. Consumers verify provenance and bytes
        # independently rather than pretending their runner built the EROFS.
        with mock.patch.dict(os.environ, {
            "RUNNER_OS": "Linux",
            "RUNNER_ARCH": "X64",
            "GITHUB_ACTIONS": "true",
            "ORDAX_COMPONENT_CACHE_ENVIRONMENT": "Linux/X64/ubuntu24/20261023.334.3",
            "ORDAX_SURFACE_PRODUCER_ENVIRONMENT": "Linux/X64/ordax-builder/v1",
        }):
            self.assertEqual(self.mod.environment(), "Linux/X64/ordax-builder/v1")
            with mock.patch.dict(os.environ, {
                "ORDAX_SURFACE_PRODUCER_ENVIRONMENT": "Windows/X64/ordax-builder/v1"
            }), self.assertRaisesRegex(self.mod.CacheError, "OS/architecture"):
                self.mod.environment()
            with mock.patch.dict(os.environ, {
                "ORDAX_SURFACE_PRODUCER_ENVIRONMENT": "Linux/X64//"
            }), self.assertRaisesRegex(self.mod.CacheError, "incomplete runner image"):
                self.mod.environment()

    def test_fingerprint_tracks_only_build_inputs(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.make_root(Path(td) / "repo")
            first = self.mod.fingerprint(root)
            (root / "README.md").write_text("docs\n", encoding="utf-8")
            self.assertEqual(first, self.mod.fingerprint(root))
            target = root / self.mod.INPUTS[0]
            target.write_text("changed\n", encoding="utf-8")
            self.assertNotEqual(first, self.mod.fingerprint(root))

    def test_unrelated_base_and_kernel_metadata_preserve_webkit_cache(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.make_root(Path(td) / "repo")
            first = self.mod.fingerprint(root)
            for relative, field, value in (
                (self.mod.BUILDROOT_CONTRACT, "profiles", {"wifi": "new"}),
                (self.mod.KERNEL_CONTRACT, "archive_sha256", "f" * 64),
            ):
                path = root / relative
                payload = json.loads(path.read_text(encoding="utf-8"))
                payload[field] = value
                path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
                self.assertEqual(first, self.mod.fingerprint(root))

    def test_byte_affecting_buildroot_and_kernel_headers_invalidate_cache(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.make_root(Path(td) / "repo")
            first = self.mod.fingerprint(root)
            path = root / self.mod.BUILDROOT_CONTRACT
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["buildroot"]["sha256"] = "f" * 64
            path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
            self.assertNotEqual(first, self.mod.fingerprint(root))
            self.make_root(root)
            path = root / self.mod.KERNEL_CONTRACT
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["version"] = "6.6.159"
            path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
            self.assertNotEqual(first, self.mod.fingerprint(root))

    def test_invalid_semantic_source_does_not_authorize_cache_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.make_root(Path(td) / "repo")
            path = root / self.mod.BUILDROOT_CONTRACT
            original = path.read_text(encoding="utf-8")
            cases = (
                "{not-json",
                '{"$schema":"wrong"}',
                json.dumps({"$schema": "prototype-ordax.independent-base-experiment/1",
                            "buildroot": {"version": "2026.08",
                                          "url": "https://evil.example/a",
                                          "sha256": "a"*64}}),
            )
            for invalid in cases:
                path.write_text(invalid, encoding="utf-8")
                with self.assertRaises(self.mod.CacheError):
                    self.mod.fingerprint(root)
            path.write_text(original, encoding="utf-8")

    def test_github_preflight_excludes_unrelated_metadata_but_checks_semantics(self):
        self.assertNotIn(self.mod.BUILDROOT_CONTRACT, self.mod.INPUTS)
        self.assertNotIn(self.mod.KERNEL_CONTRACT, self.mod.INPUTS)
        with tempfile.TemporaryDirectory() as td:
            root = self.make_root(Path(td) / "repo")
            self.assertEqual(self.mod.semantic_build_sources(root)["kernel_headers_version"], "6.6.158")

    def test_reuse_preserves_original_provenance_and_binds_new_commit(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            original = (out / "provenance.json").read_bytes()
            receipt = self.mod.verify(
                out,
                "2" * 40,
                temp / "receipt.json",
                cache_hit=True,
                root=root,
            )
            self.assertTrue(receipt["reused"])
            self.assertEqual(receipt["build_source_commit"], "1" * 40)
            self.assertEqual(receipt["integration_source_commit"], "2" * 40)
            self.assertFalse(receipt["provenance_rewritten"])
            self.assertEqual((out / "provenance.json").read_bytes(), original)

    def test_uninspectable_path_is_rejected_without_leaking_oserror(self):
        untrusted = Path("uninspectable-artifact-output")
        with mock.patch.object(Path, "is_symlink", side_effect=OSError("unsafe mount")):
            self.assertTrue(self.mod.redirected_path(untrusted))
            with self.assertRaisesRegex(self.mod.CacheError, "output directory is missing or unsafe"):
                self.mod.verified_output_dir(untrusted)

    def test_linked_artifact_directory_fails_closed_before_resolve(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            actual = self.make_output(temp / "real-artifacts", "1" * 40)
            self.mod.record(actual, "1" * 40, root)
            manifest = (actual / self.mod.MANIFEST).read_bytes()
            alias = temp / "linked-artifacts"
            if os.name == "nt":
                # Directory junctions do not need Windows developer-mode
                # symlink privileges but redirect resolve() just the same.
                linked = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(alias), str(actual)],
                    capture_output=True, text=True, errors="replace",
                )
                self.assertEqual(linked.returncode, 0, linked.stderr)
                self.assertTrue(alias.is_junction())
            else:
                alias.symlink_to(actual, target_is_directory=True)
                self.assertTrue(alias.is_symlink())
            with self.assertRaisesRegex(self.mod.CacheError, "output directory is missing or unsafe"):
                self.mod.record(alias, "1" * 40, root)
            receipt = temp / "receipt.json"
            with self.assertRaisesRegex(self.mod.CacheError, "output directory is missing or unsafe"):
                self.mod.verify(
                    alias, "2" * 40, receipt, cache_hit=True, root=root
                )
            self.assertEqual((actual / self.mod.MANIFEST).read_bytes(), manifest)
            self.assertFalse(receipt.exists())

    def test_linked_parent_cannot_redirect_artifact_or_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            parent = temp / "real-parent"
            out = self.make_output(parent / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            linked_parent = temp / "linked-parent"
            if os.name == "nt":
                link = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(linked_parent), str(parent)],
                    capture_output=True, text=True, errors="replace",
                )
                self.assertEqual(link.returncode, 0, link.stderr)
                self.assertTrue(linked_parent.is_junction())
            else:
                linked_parent.symlink_to(parent, target_is_directory=True)
                self.assertTrue(linked_parent.is_symlink())
            with self.assertRaisesRegex(self.mod.CacheError, "output directory is missing or unsafe"):
                self.mod.verify(
                    linked_parent / "out", "2" * 40, temp / "blocked.json",
                    cache_hit=True, root=root,
                )
            receipt = linked_parent / "receipt.json"
            with self.assertRaisesRegex(self.mod.CacheError, "receipt destination is unsafe"):
                self.mod.verify(
                    out, "2" * 40, receipt, cache_hit=True, root=root,
                )
            self.assertFalse((parent / "receipt.json").exists())
            self.assertFalse((temp / "blocked.json").exists())

    @unittest.skipIf(os.name == "nt", "symlink creation needs Windows developer mode")
    def test_linked_receipt_cannot_overwrite_external_file(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            outside = temp / "external.txt"
            outside.write_text("preserve-me\n", encoding="utf-8")
            linked = temp / "receipt-link.json"
            linked.symlink_to(outside)
            with self.assertRaisesRegex(self.mod.CacheError, "receipt destination is unsafe"):
                self.mod.verify(
                    out, "2" * 40, linked, cache_hit=True, root=root
                )
            self.assertEqual(outside.read_text(encoding="utf-8"), "preserve-me\n")

    def test_fresh_build_must_match_current_commit(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            with self.assertRaisesRegex(self.mod.CacheError, "integration commit"):
                self.mod.verify(
                    out,
                    "2" * 40,
                    temp / "receipt.json",
                    cache_hit=False,
                    root=root,
                )

    def test_consumer_verifies_build_environment_without_requiring_same_runner(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            # A different ImageOS is a different environment; a different
            # ImageVersion alone is not (it is excluded from the identity).
            os.environ["ORDAX_COMPONENT_CACHE_ENVIRONMENT"] = "Linux/X64/ubuntu22/image-v2"
            with self.assertRaisesRegex(self.mod.CacheError, "execution environment changed"):
                self.mod.verify(
                    out,
                    "2" * 40,
                    temp / "strict.json",
                    cache_hit=True,
                    root=root,
                )
            receipt = self.mod.verify(
                out,
                "2" * 40,
                temp / "consumer.json",
                cache_hit=True,
                consumer=True,
                root=root,
            )
            self.assertTrue(receipt["consumer_verification"])
            self.assertEqual(receipt["execution_environment"], "Linux/X64/ubuntu24")
            self.assertEqual(receipt["verification_environment"], "Linux/X64/ubuntu22")

    def test_candidate_compatibility_rejects_stale_inputs_without_authorizing_bytes(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            self.assertTrue(self.mod.compatible_input_identity(out, root))
            (out / "native-surface-runtime.erofs").write_bytes(b"tampered")
            self.assertTrue(self.mod.compatible_input_identity(out, root))
            with self.assertRaisesRegex(self.mod.CacheError, "cached Surface bytes changed"):
                self.mod.verify(out, "2" * 40, temp / "receipt.json",
                                cache_hit=True, consumer=True, root=root)
            (root / self.mod.INPUTS[0]).write_text("different", encoding="utf-8")
            self.assertFalse(self.mod.compatible_input_identity(out, root))

    def test_older_generation_candidate_is_skipped_not_fatal(self):
        # Run 48984195946: a producer artifact from an older fingerprint
        # generation (schema/version mismatch) aborted the image build /
        # publish instead of being skipped (exit 3 via
        # compatible_input_identity False) so the next candidate (or a
        # fresh build) could proceed. Selection must report incompatible;
        # byte verification stays fail-closed.
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            manifest_path = out / self.mod.MANIFEST
            original = json.loads(manifest_path.read_text(encoding="utf-8"))
            for field, value in (
                ("fingerprint_version", "independent-surface-inputs-v2"),
                ("$schema", "prototype-ordax.independent-surface-component-cache/0"),
                ("execution_environment", "Linux/X64//"),
                ("input_fingerprint", "not-a-digest"),
            ):
                with self.subTest(field=field):
                    manifest = dict(original, **{field: value})
                    manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
                    self.assertFalse(self.mod.compatible_input_identity(out, root))
                    # Schema/version fields keep the exact named cause.
                    raises = (
                        self.assertRaisesRegex(
                            self.mod.CacheError, "schema/version mismatch")
                        if field in ("fingerprint_version", "$schema")
                        else self.assertRaises(self.mod.CacheError)
                    )
                    with raises:
                        self.mod.verify(
                            out, "2" * 40, temp / "receipt.json",
                            cache_hit=True, consumer=True, root=root,
                        )
            manifest_path.write_text(json.dumps(original) + "\n", encoding="utf-8")
            self.assertTrue(self.mod.compatible_input_identity(out, root))

    def test_pinned_producer_identity_remains_required_for_consumer(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            with mock.patch.dict(os.environ, {
                "ORDAX_SURFACE_PRODUCER_ENVIRONMENT": "Linux/X64/ubuntu24/other-producer",
            }):
                self.assertFalse(self.mod.compatible_input_identity(out, root))
                with self.assertRaisesRegex(self.mod.CacheError, "execution environment changed"):
                    self.mod.verify(out, "2" * 40, temp / "receipt.json",
                                    cache_hit=True, consumer=True, root=root)

    def test_retired_materialized_fingerprint_is_rejected_without_rewrite(self):
        # A rendered Kconfig must never substitute for the checked-in source
        # fingerprint. Cache misses require the canonical producer, not a
        # historical alternate hash of mutable build outputs.
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            manifest_path = out / self.mod.MANIFEST
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["input_fingerprint"] = "f" * 64
            manifest_path.write_text(json.dumps(manifest) + "\n", encoding="utf-8")
            original = manifest_path.read_bytes()
            receipt = temp / "receipt.json"
            with self.assertRaisesRegex(self.mod.CacheError, "build inputs changed"):
                self.mod.verify(
                    out,
                    "2" * 40,
                    receipt,
                    cache_hit=True,
                    root=root,
                )
            self.assertEqual(manifest_path.read_bytes(), original)
            self.assertFalse(receipt.exists())
            self.assertFalse(hasattr(self.mod, "legacy_materialized_fingerprint"))

    def test_tampering_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            root = self.make_root(temp / "repo")
            out = self.make_output(temp / "out", "1" * 40)
            self.mod.record(out, "1" * 40, root)
            (out / "native-surface-runtime.erofs").write_bytes(b"tampered")
            with self.assertRaisesRegex(self.mod.CacheError, "bytes changed"):
                self.mod.verify(
                    out,
                    "2" * 40,
                    temp / "receipt.json",
                    cache_hit=True,
                    root=root,
                )

    def test_workflow_uses_one_durable_content_addressed_surface_store(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        script = R2_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("ORDAX_R2_BUCKET: 'ordax-device-artifacts'", workflow)
        self.assertIn("prefix='ci/surface-runtime/v1'", script)
        self.assertIn("from tools.ci.independent_surface_component_cache import FINGERPRINT_VERSION", script)
        self.assertIn('manifest.get("fingerprint_version") != FINGERPRINT_VERSION', script)
        self.assertNotIn('!= "independent-surface-inputs-v1"', script)
        self.assertIn("/manifests/${ORDAX_SURFACE_FINGERPRINT}.json", script)
        self.assertIn("/blobs/sha256/${digest}", script)
        self.assertNotIn("r2.dev", script)

    def test_free_runner_builds_only_after_verified_cache_artifact_and_r2_miss(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        steps = [
            "Resolve exact Surface artifact fingerprint",
            "Restore verified Independent Surface EROFS component",
            "Restore verified Independent Surface EROFS from durable R2 store",
            "Restore verified Independent Surface from canonical GitHub producer artifact",
            "Install Surface verification dependencies",
            "Build Buildroot/musl Surface runtime on durable artifact miss",
            "Verify exact Independent Surface EROFS bytes",
        ]
        locations = [workflow.index("      - name: " + name) for name in steps]
        self.assertEqual(locations, sorted(locations))
        self.assertNotIn("Require persistent producer on verified Surface artifact miss", workflow)
        build = workflow[locations[-2]:locations[-1]]
        for hit in ("surface-artifact-cache", "surface-r2", "surface-github-artifact"):
            self.assertIn("steps." + hit + ".outputs.", build)
        evidence = workflow[workflow.index("      - name: Upload candidate evidence"):]
        self.assertIn("if: always() && steps.surface-reuse-state.outputs.source != ''",
                      evidence.split("      - name: Create manual-only", 1)[0])


    def test_durable_cache_root_rejects_runner_temp_descendants(self):
        # A nested path under RUNNER_TEMP is disposable even when absolute.
        # Accepting it as "persistent" discards build state across jobs.
        workflow = WORKFLOW.read_text(encoding="utf-8")
        resolver = workflow.split(
            "      - name: Resolve exact Surface artifact fingerprint", 1
        )[1].split("      - name: Restore verified Independent Surface", 1)[0]
        self.assertIn(
            '/|"$RUNNER_TEMP"|"$RUNNER_TEMP"/*|"$GITHUB_WORKSPACE"|"$GITHUB_WORKSPACE"/*)',
            resolver,
        )
        self.assertIn('cache_root="$(realpath -m -- "$ORDAX_SURFACE_PERSISTENT_WORK_ROOT")"', resolver)
        self.assertIn("Surface persistent cache must be outside workspace and runner temp", resolver)
        self.assertIn('if [ -L "$ORDAX_SURFACE_PERSISTENT_WORK_ROOT" ]; then', resolver)

    def test_workflow_keeps_github_cache_fast_but_r2_durable(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("Restore verified Independent Surface EROFS component", workflow)
        self.assertIn("Restore verified Independent Surface EROFS from durable R2 store", workflow)
        self.assertIn("Save verified Independent Surface EROFS component in fast GitHub cache", workflow)
        self.assertIn("Ensure verified Surface exists in durable R2 store", workflow)
        self.assertIn("if: steps.surface-reuse-state.outputs.source != 'r2'", workflow)
        self.assertIn("artifact_reused: ${{ steps.surface-reuse-state.outputs.reused }}", workflow)
        self.assertIn("if: ${{ !cancelled() && needs.buildroot-surface.result == 'success' }}", workflow)
        self.assertIn("Restore immutable Surface source defconfig before cache identity record", workflow)
        self.assertIn("git checkout -- bootstrap/surface-runtime/configs/ordax_surface_defconfig", workflow)
        self.assertIn("include-hidden-files: true", workflow)

    def test_hosted_producer_republishes_handoff_using_verified_producer_fingerprint(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        verify = workflow.split("      - name: Verify Surface reuse against current integration commit\n", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("if [ '${{ steps.surface-github-artifact.outputs.hit }}' = true ]; then\n            verification_mode=(--consumer)", verify)
        self.assertIn('--cache-hit "$reused" "${verification_mode[@]}"', verify)
        self.assertIn('["input_fingerprint"]', verify)
        save = workflow.split("      - name: Save verified Independent Surface EROFS component in fast GitHub cache\n", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("steps.verified-surface.outputs.fingerprint == steps.surface-artifact-fingerprint.outputs.fingerprint", save)
        publish = workflow.split("      - name: Ensure verified Surface exists in durable R2 store\n", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("ORDAX_SURFACE_FINGERPRINT: ${{ steps.verified-surface.outputs.fingerprint }}", publish)

    def test_expensive_surface_build_requires_both_fast_and_durable_miss(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        marker = "      - name: Build Buildroot/musl Surface runtime on durable artifact miss\n"
        start = workflow.index(marker)
        end = workflow.find("\n      - name: ", start + len(marker))
        block = workflow[start:end]
        self.assertIn("steps.surface-artifact-cache.outputs.cache-hit != 'true'", block)
        self.assertIn("steps.surface-r2.outputs.hit != 'true'", block)

    @unittest.skipIf(os.name == "nt", "R2 Bash curl mocks require POSIX execution")
    def test_r2_publish_rejects_corrupt_manifest_or_blobs_before_any_network_write(self):
        # Offline, mocked network: a bad manifest must not poison the immutable
        # content-addressed namespace even if a caller bypasses the producer.
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            out = temp / "ordax-independent-surface"
            out.mkdir()
            payloads = {
                "provenance.json": b'{"source_commit":"test"}',
                "native-surface-runtime.erofs": b"verified-image",
            }
            for name, data in payloads.items():
                (out / name).write_bytes(data)
            good = {
                "$schema": self.mod.SCHEMA,
                "fingerprint_version": self.mod.FINGERPRINT_VERSION,
                "input_fingerprint": "a" * 64,
                "artifacts": {
                    name: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
                    for name, data in payloads.items()
                },
            }
            bin_dir = temp / "bin"
            bin_dir.mkdir()
            curl_log = temp / "curl-called"
            fake_curl = bin_dir / "curl"
            fake_curl.write_text(
                '''#!/bin/sh
echo called >> "$SURFACE_MOCK_CURL_LOG"
printf 404
''',
                encoding="utf-8",
            )
            fake_curl.chmod(0o755)
            env = dict(os.environ, **{
                "RUNNER_TEMP": str(temp),
                "ORDAX_R2_ACCOUNT_ID": "0" * 32,
                "ORDAX_R2_BUCKET": "test-bucket",
                "ORDAX_R2_ACCESS_KEY_ID": "test-only",
                "ORDAX_R2_SECRET_ACCESS_KEY": "test-only",
                "ORDAX_SURFACE_FINGERPRINT": "a" * 64,
                "SURFACE_MOCK_CURL_LOG": str(curl_log),
                "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            })
            variants = {
                "broken-schema": {"$schema": "wrong"},
                "wrong-fingerprint": {"input_fingerprint": "b" * 64},
                "bad-digest": {"artifacts": {
                    **good["artifacts"],
                    "provenance.json": {"sha256": "z" * 64, "size": len(payloads["provenance.json"])},
                }},
                "missing-artifact": {"artifacts": {
                    "provenance.json": good["artifacts"]["provenance.json"],
                }},
                "changed-bytes": {},
            }
            for case, fields in variants.items():
                with self.subTest(case=case):
                    manifest = dict(good, **fields)
                    (out / self.mod.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
                    if case == "changed-bytes":
                        (out / "native-surface-runtime.erofs").write_bytes(b"tampered-image")
                    else:
                        (out / "native-surface-runtime.erofs").write_bytes(payloads["native-surface-runtime.erofs"])
                    curl_log.unlink(missing_ok=True)
                    proc = subprocess.run(
                        ["bash", str(R2_SCRIPT), "publish"],
                        cwd=ROOT, env=env, text=True, capture_output=True, check=False,
                    )
                    self.assertNotEqual(proc.returncode, 0, proc.stdout)
                    self.assertIn("Refusing durable Surface publication", proc.stderr)
                    self.assertFalse(curl_log.exists(), "invalid Surface reached R2 network")
            self.assertNotIn("mapfile -t artifact_rows < <(", R2_SCRIPT.read_text(encoding="utf-8"))

    @unittest.skipIf(os.name == "nt", "R2 Bash curl mocks require POSIX execution")
    def test_r2_restore_preserves_fail_closed_status_on_invalid_remote_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            bin_dir = temp / "bin"
            bin_dir.mkdir()
            fake_curl = bin_dir / "curl"
            # One mocked R2 GET returns HTTP 200 with an invalid manifest.
            # The operation must stop before it downloads any blob or marks a hit.
            fake_curl.write_text(
                '''#!/bin/sh
echo request >> "$SURFACE_MOCK_CURL_LOG"
while [ "$#" -gt 0 ]; do
  if [ "$1" = --output ]; then
    shift
    printf '%s' '{"$schema":"invalid"}' > "$1"
    printf 200
    exit 0
  fi
  shift
done
exit 2
''',
                encoding="utf-8",
            )
            fake_curl.chmod(0o755)
            output = temp / "github-output"
            curl_log = temp / "curl-called"
            env = dict(os.environ, **{
                "RUNNER_TEMP": str(temp),
                "GITHUB_OUTPUT": str(output),
                "ORDAX_SOURCE_COMMIT": "1" * 40,
                "ORDAX_R2_ACCOUNT_ID": "0" * 32,
                "ORDAX_R2_BUCKET": "test-bucket",
                "ORDAX_R2_ACCESS_KEY_ID": "test-only",
                "ORDAX_R2_SECRET_ACCESS_KEY": "test-only",
                "ORDAX_SURFACE_FINGERPRINT": "a" * 64,
                "SURFACE_MOCK_CURL_LOG": str(curl_log),
                "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            })
            proc = subprocess.run(
                ["bash", str(R2_SCRIPT), "restore"],
                cwd=ROOT, env=env, text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(proc.returncode, 0, proc.stdout)
            self.assertIn("Rejecting unverified durable Surface manifest", proc.stderr)
            self.assertEqual(output.read_text(encoding="utf-8"), "hit=false\n")
            self.assertEqual(curl_log.read_text(encoding="utf-8").count("request"), 1)

    @unittest.skipIf(os.name == "nt", "R2 Bash curl mocks require POSIX execution")
    def test_r2_immutable_manifest_race_requires_identical_winning_bytes(self):
        # An R2 412 on manifest PUT can hide a different already-published
        # manifest. Do not claim success unless a subsequent GET matches.
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            out = temp / "ordax-independent-surface"
            out.mkdir()
            files = {
                "provenance.json": b'{"source_commit":"test"}',
                "native-surface-runtime.erofs": b"verified-image",
            }
            for name, data in files.items():
                (out / name).write_bytes(data)
            manifest = {
                "$schema": self.mod.SCHEMA,
                "fingerprint_version": self.mod.FINGERPRINT_VERSION,
                "input_fingerprint": "a" * 64,
                "artifacts": {
                    name: {"sha256": hashlib.sha256(data).hexdigest(), "size": len(data)}
                    for name, data in files.items()
                },
            }
            (out / self.mod.MANIFEST).write_text(json.dumps(manifest), encoding="utf-8")
            bin_dir = temp / "bin"
            bin_dir.mkdir()
            fake_curl = bin_dir / "curl"
            fake_curl.write_text(
                '''#!/usr/bin/env python3
import os
import sys
from pathlib import Path
args = sys.argv[1:]
url = args[-1]
with Path(os.environ["SURFACE_MOCK_CURL_LOG"]).open("a") as log:
    if "--head" in args:
        log.write("HEAD\\n")
        sys.stdout.write("404")
    elif "--upload-file" in args:
        log.write("PUT\\n")
        sys.stdout.write("412" if "/manifests/" in url and os.environ.get("SURFACE_MOCK_RACE") == "1" else "201")
    elif "--output" in args:
        log.write("GET\\n")
        dest = Path(args[args.index("--output") + 1])
        dest.write_text('{"conflicting":"manifest"}')
        sys.stdout.write("200")
    else:
        raise SystemExit("unexpected mocked R2 call")
''',
                encoding="utf-8",
            )
            fake_curl.chmod(0o755)
            curl_log = temp / "curl-called"
            env = dict(os.environ, **{
                "RUNNER_TEMP": str(temp),
                "ORDAX_R2_ACCOUNT_ID": "0" * 32,
                "ORDAX_R2_BUCKET": "test-bucket",
                "ORDAX_R2_ACCESS_KEY_ID": "test-only",
                "ORDAX_R2_SECRET_ACCESS_KEY": "test-only",
                "ORDAX_SURFACE_FINGERPRINT": "a" * 64,
                "SURFACE_MOCK_CURL_LOG": str(curl_log),
                "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            })
            for race in ("0", "1"):
                with self.subTest(manifest_race=race):
                    curl_log.unlink(missing_ok=True)
                    env["SURFACE_MOCK_RACE"] = race
                    proc = subprocess.run(
                        ["bash", str(R2_SCRIPT), "publish"], cwd=ROOT,
                        env=env, text=True, capture_output=True, check=False,
                    )
                    if not curl_log.is_file():
                        self.fail(
                            f"R2 mocked curl was not reached: exit={proc.returncode}, "
                            f"stdout={proc.stdout!r}, stderr={proc.stderr!r}"
                        )
                    requests = curl_log.read_text(encoding="utf-8").splitlines()
                    self.assertEqual(requests.count("PUT"), 3, requests)
                    if race == "0":
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        self.assertIn("Verified Surface ensured", proc.stdout)
                        self.assertNotIn("GET", requests)
                    else:
                        self.assertNotEqual(proc.returncode, 0)
                        self.assertIn("refusing overwrite", proc.stderr)
                        self.assertEqual(requests.count("GET"), 1)
                        self.assertNotIn("Verified Surface ensured", proc.stdout)

    @unittest.skipIf(os.name == "nt", "R2 Bash curl mocks require POSIX execution")
    def test_r2_existing_or_racing_blob_must_match_sha_before_manifest_publish(self):
        # HEAD 200 and PUT 412 are not evidence of immutable blob identity.
        # A poisoned content-addressed key must never get a new manifest.
        with tempfile.TemporaryDirectory() as td:
            temp = Path(td)
            out = temp / "ordax-independent-surface"
            out.mkdir()
            contents = {
                "provenance.json": b'{"source_commit":"test"}',
                "native-surface-runtime.erofs": b"verified-image",
            }
            for name, content in contents.items():
                (out / name).write_bytes(content)
            digests = {
                name: hashlib.sha256(content).hexdigest()
                for name, content in contents.items()
            }
            (out / self.mod.MANIFEST).write_text(json.dumps({
                "$schema": self.mod.SCHEMA,
                "fingerprint_version": self.mod.FINGERPRINT_VERSION,
                "input_fingerprint": "a" * 64,
                "artifacts": {
                    name: {"sha256": digests[name], "size": len(content)}
                    for name, content in contents.items()
                },
            }), encoding="utf-8")

            bin_dir = temp / "bin"
            bin_dir.mkdir()
            mock = bin_dir / "curl"
            mock.write_text(
                '''#!/usr/bin/env python3
import os
import sys
from pathlib import Path
args = sys.argv[1:]
url = args[-1]
blob = "/blobs/sha256/" in url
mode = os.environ["SURFACE_MOCK_MODE"]
with Path(os.environ["SURFACE_MOCK_CURL_LOG"]).open("a") as log:
    if "--head" in args:
        log.write("HEAD_BLOB\\n" if blob else "HEAD_MANIFEST\\n")
        sys.stdout.write("200" if blob and mode == "already" else "404")
    elif "--upload-file" in args:
        log.write("PUT_BLOB\\n" if blob else "PUT_MANIFEST\\n")
        sys.stdout.write("412" if blob and mode == "race" else "201")
    elif blob:
        log.write("GET_BLOB\\n")
        digest = url.rsplit("/", 1)[-1]
        if digest == os.environ["SURFACE_MOCK_PROVENANCE_DIGEST"]:
            data = b'{"source_commit":"test"}'
        elif digest == os.environ["SURFACE_MOCK_IMAGE_DIGEST"]:
            data = b"verified-image"
        else:
            raise SystemExit("unknown content-addressed blob")
        if os.environ["SURFACE_MOCK_CORRUPT"] == "1":
            data = b"poisoned-" + data
        sys.stdout.buffer.write(data)
    else:
        raise SystemExit("unexpected R2 mock operation")
''',
                encoding="utf-8",
            )
            mock.chmod(0o755)
            curl_log = temp / "requests"
            env = dict(os.environ, **{
                "RUNNER_TEMP": str(temp),
                "ORDAX_R2_ACCOUNT_ID": "0" * 32,
                "ORDAX_R2_BUCKET": "test-bucket",
                "ORDAX_R2_ACCESS_KEY_ID": "test-only",
                "ORDAX_R2_SECRET_ACCESS_KEY": "test-only",
                "ORDAX_SURFACE_FINGERPRINT": "a" * 64,
                "SURFACE_MOCK_CURL_LOG": str(curl_log),
                "SURFACE_MOCK_PROVENANCE_DIGEST": digests["provenance.json"],
                "SURFACE_MOCK_IMAGE_DIGEST": digests["native-surface-runtime.erofs"],
                "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
            })
            for mode in ("already", "race"):
                for corrupt in ("1", "0"):
                    with self.subTest(mode=mode, poisoned=(corrupt == "1")):
                        env["SURFACE_MOCK_MODE"] = mode
                        env["SURFACE_MOCK_CORRUPT"] = corrupt
                        curl_log.unlink(missing_ok=True)
                        result = subprocess.run(
                            ["bash", str(R2_SCRIPT), "publish"], cwd=ROOT,
                            env=env, text=True, capture_output=True, check=False,
                        )
                        if not curl_log.is_file():
                            self.fail(
                                f"R2 mocked curl was not reached: exit={result.returncode}, "
                                f"stdout={result.stdout!r}, stderr={result.stderr!r}"
                            )
                        requests = curl_log.read_text(encoding="utf-8").splitlines()
                        self.assertIn("GET_BLOB", requests)
                        if corrupt == "1":
                            self.assertNotEqual(result.returncode, 0)
                            self.assertIn("SHA-256 differs", result.stderr)
                            self.assertNotIn("PUT_MANIFEST", requests)
                        else:
                            self.assertEqual(result.returncode, 0, result.stderr)
                            self.assertEqual(requests.count("GET_BLOB"), 2)
                            self.assertEqual(requests.count("PUT_MANIFEST"), 1)
                            self.assertIn("Verified Surface ensured", result.stdout)

    def test_surface_producer_checkout_is_shallow_and_reuse_stays_verified(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        build_job = workflow.split("  buildroot-surface:", 1)[1].split("\n  portable-qemu:", 1)[0]
        checkout = build_job.split("      - name: Checkout exact source\n", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("fetch-depth: 1", checkout)
        self.assertNotIn("fetch-depth: 0", checkout)
        reuse = GITHUB_ARTIFACT_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("if git cat-file -e", reuse)
        self.assertIn("compatible-inputs --out", reuse)
        self.assertIn("independent_surface_component_cache.py verify", reuse)
        self.assertIn("--cache-hit true --consumer", reuse)

    def test_github_artifact_reuse_is_content_addressed_across_squash_merges(self):
        script = GITHUB_ARTIFACT_SCRIPT.read_text(encoding="utf-8")
        self.assertIn('event not in ("workflow_dispatch", "push")', script)
        self.assertIn('event == "push" and item.get("head_branch") != "main"', script)
        self.assertIn('event=push -f per_page=100', script)
        self.assertIn('event=workflow_dispatch -f per_page=100', script)
        self.assertNotIn('event=pull_request', script)
        self.assertIn('failed_qemu = (main_push or event == "workflow_dispatch") and status == "completed" and conclusion == "failure"', script)
        self.assertIn('job.get("name") == "buildroot-surface"', script)
        self.assertIn('job.get("conclusion") == "success"', script)
        self.assertIn('independent_surface_component_cache.py verify', script)
        self.assertIn('(item.get("head_repository") or {}).get("full_name") != repo', script)
        self.assertNotIn('item.get("head_branch") != branch', script)
        self.assertNotIn('merge-base', script)
        self.assertNotIn('-f branch="$branch"', script)
        self.assertIn('item.get("head_branch") == preferred_branch', script)
        self.assertIn('independent_surface_component_cache.py verify', script)
        self.assertIn('--cache-hit true --consumer', script)
        self.assertIn("independent_surface_component_cache.py list-inputs", script)
        self.assertIn('git diff --quiet "$producer_sha" "$commit"', script)
        self.assertIn('compatible-inputs --out "$stage"', script)
        self.assertLess(script.index("git diff --quiet"),
                        script.index('gh run download'))
        self.assertLess(script.index("compatible-inputs --out"),
                        script.index("independent_surface_component_cache.py verify"))

    def test_durable_publication_is_immutable_and_credentials_are_not_hardcoded(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("--header 'If-None-Match: *'", R2_SCRIPT.read_text(encoding="utf-8"))
        self.assertIn("secrets.ORDAX_R2_ACCESS_KEY_ID", workflow)
        self.assertIn("secrets.ORDAX_R2_SECRET_ACCESS_KEY", workflow)
        self.assertNotRegex(workflow, r"ORDAX_R2_(ACCESS_KEY_ID|SECRET_ACCESS_KEY): '[^']+'")
        self.assertIn("refusing overwrite", R2_SCRIPT.read_text(encoding="utf-8"))
        # A missing R2 credential must never be a silent green step: both
        # no-credential branches (restore and publish) emit a named warning.
        r2_script = R2_SCRIPT.read_text(encoding="utf-8")
        self.assertIn("::warning::Durable R2 restore skipped:", r2_script)
        self.assertIn("::warning::Durable R2 publication skipped:", r2_script)
        # Credentials must not transit curl argv (visible in the process
        # list); they go through a 0600 curl config file instead.
        # Anchor on the argument form so a comment citing --user does not
        # break this, and count so all five curl sites stay covered.
        self.assertNotIn('--user "', r2_script)
        self.assertNotIn("--user $", r2_script)
        self.assertEqual(r2_script.count('--config "$r2_curl_config"'), 5)
        self.assertIn('chmod 600 "$r2_curl_config"', r2_script)


if __name__ == "__main__":
    unittest.main()

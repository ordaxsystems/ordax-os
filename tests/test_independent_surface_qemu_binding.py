from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
PORTABLE = (ROOT / ".github/workflows/portable-v2-qemu-boot-proof.yml").read_text(encoding="utf-8")
SURFACE = (ROOT / ".github/workflows/independent-surface-runtime.yml").read_text(encoding="utf-8")


class IndependentSurfaceQemuBindingTests(unittest.TestCase):
    def test_surface_workflow_calls_canonical_portable_proof_for_verified_bytes(self):
        for marker in (
            "portable-qemu:",
            "needs: buildroot-surface",
            "if: ${{ !cancelled() && needs.buildroot-surface.result == 'success' }}",
            "artifact_reused: ${{ steps.surface-reuse-state.outputs.reused }}",
            "uses: ./.github/workflows/portable-v2-qemu-boot-proof.yml",
            "base_source: independent",
            "surface_source: independent",
            "force_run: true",
            "if-no-files-found: error",
        ):
            self.assertIn(marker, SURFACE)
        self.assertNotIn("qemu-system-x86_64", SURFACE)

    def test_surface_workflow_reuses_verified_erofs_before_rebuilding(self):
        for marker in (
            "Resolve exact Surface artifact fingerprint",
            "Restore verified Independent Surface EROFS component",
            "Restore verified Independent Surface EROFS from durable R2 store",
            "ordax-independent-surface-artifact-v1-",
            "Build Buildroot/musl Surface runtime on durable artifact miss",
            "steps.surface-artifact-cache.outputs.cache-hit != 'true'",
            "steps.surface-r2.outputs.hit != 'true'",
            "Verify exact Independent Surface EROFS bytes",
            "Record fresh Independent Surface component cache",
            "Verify Surface reuse against current integration commit",
            "independent-surface-component-reuse.json",
        ):
            self.assertIn(marker, SURFACE)

    def test_canonical_workflow_consumes_same_run_fresh_buildroot_artifact(self):
        for marker in (
            "surface_source:",
            "same-run verified independent Buildroot Surface artifact",
            "Download same-run independent Surface runtime",
            "actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333",
            "ordax-independent-surface-runtime-${{ github.run_id }}",
            "bootstrap/surface-runtime/build.py verify",
            "tools/ci/independent_surface_component_cache.py verify",
            "--consumer",
            'assert re.fullmatch(r\'[0-9a-f]{40}\', provenance[\'source_commit\'])',
            "independent-surface-component-binding.json",
            "ORDAX_INDEPENDENT_SURFACE_PROVENANCE=VERIFIED",
            "ORDAX_INDEPENDENT_SURFACE_ARTIFACT_BINDING=VERIFIED",
            'artifact_root="$work/independent-surface-runtime"',
            'independent="$artifact_root/ordax-independent-surface"',
            'test ! -e "$artifact_root/provenance.json"',
            "native-surface-runtime.erofs",
            'target="$work/surface-runtime/native-surface-runtime.erofs"',
            'test "$source_sha" = "$target_sha"',
            'test "$source_sha" = "$provenance_sha"',
        ):
            self.assertIn(marker, PORTABLE)

    def test_independent_binding_does_not_rebuild_alpine_surface(self):
        independent = PORTABLE.split(
            "      - name: Download same-run independent Surface runtime", 1
        )[1].split("      - name: Restore verified release-agent component", 1)[0]
        self.assertNotIn("bootstrap/surface-runtime/build.py build", independent)
        self.assertNotIn('find "$work/independent-surface-runtime"', independent)
        self.assertNotIn("actions/cache/restore", independent)
        self.assertIn("bootstrap/surface-runtime/build.py verify", independent)
        self.assertIn("native-surface-runtime.erofs", independent)
        self.assertIn("native-surface-runtime.erofs", independent)

    def test_stable_surface_path_consumes_only_the_canonical_producer(self):
        self.assertIn("default: stable", PORTABLE)
        self.assertIn("Resolve canonical Surface artifact fingerprint for QEMU", PORTABLE)
        self.assertIn("Restore verified canonical Surface EROFS for QEMU", PORTABLE)
        self.assertIn("Restore verified canonical Surface from durable R2 for QEMU", PORTABLE)
        self.assertIn("Verify and bind canonical Surface EROFS for QEMU", PORTABLE)
        self.assertIn("independent_surface_component_cache.py fingerprint", PORTABLE)
        self.assertIn("ordax-independent-surface-artifact-v1-", PORTABLE)
        self.assertIn("independent_surface_component_cache.py verify", PORTABLE)
        self.assertIn("bootstrap/surface-runtime/build.py verify", PORTABLE)
        self.assertIn("surface-component-reuse.json", PORTABLE)
        self.assertIn("Never compile Surface inside the QEMU consumer", PORTABLE)
        self.assertNotIn("bootstrap/surface-runtime/build.py build", PORTABLE)
        self.assertIn("(inputs.surface_source || 'stable') == 'stable'", PORTABLE)

    def test_portable_qemu_serializes_same_surface_across_base_choices(self):
        # The verified Surface fingerprint is independent of base_source.
        # Distinct stable/independent base callers must never start two
        # concurrent Buildroot Surface compilers on the same PR.
        concurrency = PORTABLE.split("\nconcurrency:\n", 1)[1].split("\npermissions:", 1)[0]
        self.assertIn(
            "group: canonical-portable-v2-${{ inputs.surface_source || 'stable' }}-",
            concurrency,
        )
        self.assertNotIn("inputs.base_source", concurrency)
        self.assertIn("cancel-in-progress: false", concurrency)
        self.assertIn("github.event.pull_request.number || github.ref", concurrency)
        self.assertIn("github.event_name == 'workflow_dispatch' && github.run_id", concurrency)
        self.assertIn("ordax-portable-component-v1-", PORTABLE)
        self.assertIn("steps.surface-artifact-fingerprint.outputs.fingerprint", PORTABLE)

    def test_invalid_cross_mode_combination_fails_closed(self):
        self.assertIn(
            "independent Surface proof currently requires the independent base candidate",
            PORTABLE,
        )
        self.assertIn("unsupported Surface proof source", PORTABLE)


if __name__ == "__main__":
    unittest.main()

"""CI release-candidate gating: cheap PR checks, full proof at ready-for-review.

These tests deliberately constrain only known expensive workflows.
If a new heavy workflow appears, include it explicitly rather than weakening
the Owner release gate. Draft means 'development'; ready means candidate.
"""
from pathlib import Path
import re
import unittest
try:
    from area_workflow import workflow_text, workflow_or_area_text
except ImportError:  # run as tests.<module>
    from tests.area_workflow import workflow_text, workflow_or_area_text

ROOT = Path(__file__).resolve().parents[1] / ".github" / "workflows"
TARGETS = {
    "independent-surface-runtime.yml": ("buildroot-surface:", "if: ${{ !cancelled() && needs.surface-1.result != 'failure' && needs.surface-2.result != 'failure' && needs.contract.result == 'success' && needs.impact.outputs.required == 'true' && (github.event_name != 'pull_request' || !github.event.pull_request.draft) }}"),
    "portable-v2-qemu-boot-proof.yml": ("qemu-portable-v2:", "if: needs.impact.outputs.required == 'true' && (github.event_name != 'pull_request' || !github.event.pull_request.draft)"),
    "independent-base-experiment.yml": ("buildroot-qemu:", "if: " + chr(36) + "{{ github.event_name == 'workflow_dispatch' || (github.event_name == 'pull_request' && !github.event.pull_request.draft) }}"),
    "independent-portable-v2-integration.yml": ("independent-real-portable-qemu:", "if: " + chr(36) + "{{ github.event_name == 'workflow_dispatch' }}"),
    "kernel-candidate.yml": ("kernel:", "if: github.event_name != 'pull_request' || !github.event.pull_request.draft"),
    "kernel-pinned-environment.yml": ("kernel-pinned-environment:", "if: github.event_name != 'pull_request' || !github.event.pull_request.draft"),
    "kernel-tpm2-staged-candidate.yml": ("kernel-tpm2-staged-candidate:", "if: github.event_name != 'pull_request' || !github.event.pull_request.draft"),
    "kernel-lts-candidate.yml": ("proposed-kernel-build:", "if: needs.proposed-kernel-contract.outputs.available == 'true' && (github.event_name != 'pull_request' || !github.event.pull_request.draft)"),
    "local-ai-runtime-candidate.yml": ("candidate:", "if: github.event_name != 'pull_request' || !github.event.pull_request.draft"),
    "native-initramfs-candidate.yml": ("native-initramfs-candidate:", "if: github.event_name != 'pull_request' || !github.event.pull_request.draft"),
    "native-initramfs-environment.yml": ("native-initramfs-environment:", "if: github.event_name != 'pull_request' || !github.event.pull_request.draft"),
}


class ReleaseCandidateGateTests(unittest.TestCase):
    def test_every_heavy_workflow_runs_on_ready_and_manual_dispatch(self):
        for filename, (job, guard) in TARGETS.items():
            with self.subTest(filename=filename):
                text = workflow_or_area_text(f".github/workflows/{filename}")
                events = text.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
                self.assertIn("pull_request:", events)
                self.assertIn("ready_for_review", events)
                self.assertIn("workflow_dispatch:", events)
                # Match actual two-space job headers; four-space properties must
                # not be mistaken for the next job (e.g. '    if:').
                jobs_text = "\n" + text.split("\njobs:\n", 1)[1]
                marker = "\n  " + job + "\n"
                self.assertIn(marker, jobs_text, filename)
                section = jobs_text.split(marker, 1)[1]
                first = "\n" + re.split(r"(?m)^  [A-Za-z][\w-]*:\s*$", section, maxsplit=1)[0]
                # Job-level guard (kept workflows) or step-level guard (merged areas).
                self.assertIn(guard, first)
                self.assertNotIn("cancel-in-progress: true", text)

    def test_tpm2_draft_checks_overlay_before_any_kernel_build(self):
        # Merged area: cheap contract steps run first (also on drafts);
        # heavy staged steps carry the draft gate as their step if:.
        text = workflow_text("kernel-tpm2-staged-candidate")
        contract, heavy = text.split("Install kernel candidate build dependencies", 1)
        self.assertIn("python bootstrap/kernel/build.py check --config-overlay", contract)
        self.assertIn("test_kernel_tpm2_staged_overlay.py", contract)
        self.assertNotIn("bootstrap/kernel/build.py build", contract)
        self.assertNotIn("sudo apt-get", contract)
        self.assertIn(
            "if: github.event_name != 'pull_request' || !github.event.pull_request.draft",
            heavy,
        )
        self.assertIn("bootstrap/kernel/build.py build", heavy)
        self.assertIn("ORDAX_SOURCE_COMMIT:", heavy)
        self.assertIn("physical_artifact_authorized", heavy)

    def test_lts_source_selection_is_unique_and_heavy_requires_available_candidate(self):
        text = (ROOT / "kernel-lts-candidate.yml").read_text(encoding="utf-8")
        contract = text.split("\n  proposed-kernel-contract:\n", 1)[1].split(
            "\n  proposed-kernel-build:\n", 1
        )[0]
        heavy = text.split("\n  proposed-kernel-build:\n", 1)[1]
        self.assertEqual(text.count("candidate_pipeline.py select --github-output"), 1)
        self.assertIn("available: ${{ steps.candidate.outputs.available }}", contract)
        self.assertIn("source_contract: ${{ steps.candidate.outputs.source_contract }}", contract)
        for test in ("test_kernel_candidate_pipeline.py", "test_kernel_update_engine.py",
                     "test_kernel_candidate_ci_scope.py"):
            self.assertIn(test, contract)
            self.assertNotIn(test, heavy)
        self.assertNotIn("bootstrap/kernel/build.py build", contract)
        self.assertNotIn("sudo apt-get", contract)
        self.assertIn("needs: proposed-kernel-contract", heavy)
        self.assertIn("needs.proposed-kernel-contract.outputs.available == 'true'", heavy)
        self.assertIn("needs.proposed-kernel-contract.outputs.source_contract", heavy)
        self.assertIn("needs.proposed-kernel-contract.outputs.version", heavy)
        self.assertNotIn("steps.candidate.outputs", heavy)
        self.assertIn("candidate_pipeline.py prove", heavy)

    def test_independent_base_contract_remains_mandatory_in_draft(self):
        text = (ROOT / "independent-base-experiment.yml").read_text(encoding="utf-8")
        jobs = "\n" + text.split("\njobs:\n", 1)[1]
        self.assertIn("\n  independent-base-contract:\n", jobs)
        contract = jobs.split("\n  independent-base-contract:\n", 1)[1].split("\n  buildroot-qemu:\n", 1)[0]
        heavy = jobs.split("\n  buildroot-qemu:\n", 1)[1]
        self.assertIn("Verify isolated contract and regressions", contract)
        self.assertIn("tests.test_independent_owner_profile", contract)
        self.assertIn("outputs:\n      profile: ${{ steps.profile.outputs.profile }}", contract)
        self.assertNotIn("pull_request.draft", contract)
        self.assertIn("needs: independent-base-contract", heavy)
        self.assertIn("needs.independent-base-contract.outputs.profile", heavy)
        self.assertEqual(text.count("Verify isolated contract and regressions"), 1)

    def test_surface_contract_and_impact_run_while_draft(self):
        text = (ROOT / "independent-surface-runtime.yml").read_text(encoding="utf-8")
        for job in ("contract:", "impact:"):
            job_text = text.split("\n  " + job, 1)[1]
            job_text = re.split(r"(?m)^  [A-Za-z][\w-]*:\s*$", job_text, maxsplit=1)[0]
            self.assertNotIn("pull_request.draft", job_text)

    def test_portable_impact_is_always_checked_before_qemu(self):
        text = (ROOT / "portable-v2-qemu-boot-proof.yml").read_text(encoding="utf-8")
        self.assertIn("needs: impact", text)
        self.assertIn("needs.impact.outputs.required == 'true'", text)

    def test_surface_cache_environment_matches_qemu_consumers(self):
        # For hosted default every workflow resolves the actual image. A
        # trusted persistent producer can declare its exact four-part image
        # explicitly; Portable QEMU uses that producer identity only when
        # finding/verifying the independent Surface EROFS.
        source = (ROOT.parent.parent / "tools/ci/independent_surface_component_cache.py").read_text()
        self.assertIn('os.environ.get("ORDAX_SURFACE_PRODUCER_ENVIRONMENT"', source)
        for filename in (
            "independent-surface-runtime.yml",
            "portable-v2-qemu-boot-proof.yml",
        ):
            with self.subTest(filename=filename):
                text = workflow_or_area_text(f".github/workflows/{filename}")
                self.assertIn("vars.ORDAX_SURFACE_PRODUCER_ENVIRONMENT", text)
                self.assertIn('test -n "${ImageOS:-}"', text)
                self.assertNotIn("env.ImageOS", text)
                self.assertNotIn("env.ImageVersion", text)
        # Producer fingerprint excludes the runner patch level so an image
        # bump does not cold-rebuild the Surface; consumers verify against
        # the producer environment recorded in the manifest.
        producer_text = (ROOT / "independent-surface-runtime.yml").read_text(encoding="utf-8")
        self.assertNotIn("${ImageVersion}", producer_text)
        producer = (ROOT / "independent-surface-runtime.yml").read_text(encoding="utf-8")
        self.assertIn("ORDAX_VERIFIED_RUNNER_ENVIRONMENT: " + chr(36) + "{{ runner.environment }}", producer)
        self.assertIn('if [ "${ORDAX_VERIFIED_RUNNER_ENVIRONMENT:-}" != "self-hosted" ]; then', producer)
        self.assertIn('export ORDAX_COMPONENT_CACHE_ENVIRONMENT="$ORDAX_SURFACE_PRODUCER_ENVIRONMENT"', producer)
        self.assertIn('export ORDAX_COMPONENT_CACHE_ENVIRONMENT="${RUNNER_OS:?}/${RUNNER_ARCH:?}/${ImageOS}"', producer)
        self.assertIn("ORDAX_SURFACE_RUNNER_LABEL", producer)

    def test_release_surface_qemu_follows_exact_surface_producer(self):
        text = (ROOT / "independent-surface-runtime.yml").read_text(encoding="utf-8")
        dependent = text.split("\n  portable-qemu:\n", 1)[1]
        for marker in (
            "needs: buildroot-surface",
            "if: ${{ !cancelled() && needs.buildroot-surface.result == 'success' }}",
            "uses: ./.github/workflows/portable-v2-qemu-boot-proof.yml",
            "base_source: independent",
            "surface_source: independent",
            "force_run: true",
        ):
            self.assertIn(marker, dependent)

    def test_independent_portable_qemu_preserves_running_proofs(self):
        text = (ROOT / "independent-portable-v2-integration.yml").read_text(encoding="utf-8")
        concurrency = text.split("\nconcurrency:\n", 1)[1].split("\njobs:\n", 1)[0]
        self.assertIn("cancel-in-progress: false", concurrency)
        self.assertNotIn("github.event_name == 'pull_request'", concurrency)
        self.assertIn("independent-real-portable-qemu:", text)
        self.assertIn("if: ${{ github.event_name == 'workflow_dispatch' }}", text)
        self.assertNotIn("github.event_name == 'pull_request' && !github.event.pull_request.draft", text)

    def test_foundation_installs_the_declared_go_toolchain(self):
        # The full Foundation suite shells out to `go build` (runtime
        # component release v2 CLI e2e) and every go.mod declares
        # go 1.27.0. Without a setup-go step the job depends on the
        # runner image's Go and GOTOOLCHAIN=auto downloads the declared
        # toolchain inside the test's subprocess timeout, failing
        # intermittently. Pin the install to the module's go.mod, the
        # same treatment area-tests already gives this test.
        foundation = (ROOT / "foundation.yml").read_text(encoding="utf-8")
        self.assertIn(
            "actions/setup-go@b7ad1dad31e06c5925ef5d2fc7ad053ef454303e",
            foundation,
        )
        self.assertIn(
            "go-version-file: tools/runtime-component-channel/go.mod",
            foundation,
        )

    def test_test_only_deltas_do_not_queue_media_esp_or_local_ai_builds(self):
        # A test-only change never changes the physical-media, ESP or AI
        # producer inputs. Foundation must still validate those exact tests.
        foundation = (ROOT / "foundation.yml").read_text(encoding="utf-8")
        self.assertIn("  pull_request:\n", foundation)
        self.assertIn("  push:\n    branches: [main]", foundation)
        self.assertIn("python -m unittest discover -s tests -p 'test_*.py' -v", foundation)
        self.assertIn("if: steps.impact.outputs.mode == 'full'", foundation)
        self.assertIn("if: steps.impact.outputs.mode == 'tests'", foundation)
        for workflow, excluded_tests, required_sources in (
            (
                "local-ai-runtime-candidate.yml",
                ("tests/test_portable_v4_real_materialization_contract.py",
                 "tests/test_local_ai_contract.py",
                 "tests/test_local_ai_runtime_builder.py"),
                ("bootstrap/local-ai-runtime/**",
                 "system/services/local-ai/source-lock.json",
                 "docs/contracts/local-ai.json"),
            ),
        ):
            text = (ROOT / workflow).read_text(encoding="utf-8")
            triggers = text.split("\njobs:\n", 1)[0]
            with self.subTest(workflow=workflow):
                for file in excluded_tests:
                    self.assertNotIn(file, triggers)
                    self.assertTrue((ROOT.parents[1] / file).is_file(), file)
                for source in required_sources:
                    self.assertIn(source, triggers)
                self.assertIn("workflow_dispatch:", triggers)
                self.assertIn("github.event_name != 'pull_request' || !github.event.pull_request.draft", text)
                self.assertIn("actions/checkout@", text)

    def test_lts_and_independent_base_test_only_deltas_stay_in_foundation(self):
        foundation = (ROOT / "foundation.yml").read_text(encoding="utf-8")
        self.assertIn("  push:\n    branches: [main]", foundation)
        self.assertIn("  pull_request:\n", foundation)
        self.assertIn("python -m unittest discover -s tests -p 'test_*.py' -v", foundation)
        self.assertIn("if: steps.impact.outputs.mode == 'full'", foundation)
        self.assertIn("if: steps.impact.outputs.mode == 'tests'", foundation)
        # Source and unclassified paths stay on the conservative full tier.
        selector = (ROOT.parents[1] / "tools/ci/foundation_impact.py").read_text(encoding="utf-8")
        self.assertIn('reason="empty-diff-fails-closed"', selector)
        self.assertIn('reason="source-or-unknown-change"', selector)
        for workflow, tests, producer in (
            (
                "kernel-lts-candidate.yml",
                ("test_kernel_build_authentication_gate.py",
                 "test_kernel_upstream_signature.py",
                 "test_kernel_module_release_abi.py",
                 "test_kernel_candidate_pipeline.py",
                 "test_kernel_update_engine.py",
                 "test_kernel_candidate_ci_scope.py"),
                "bootstrap/kernel/candidate_pipeline.py",
            ),
            (
                "independent-base-experiment.yml",
                ("test_dev_base_symlink_policy.py",
                 "test_independent_dev_channel_compatibility.py",
                 "test_independent_rootfs_export.py"),
                "bootstrap/independent-base/**",
            ),
        ):
            source = (ROOT / workflow).read_text(encoding="utf-8")
            events = source.split("\njobs:\n", 1)[0]
            with self.subTest(workflow=workflow):
                for name in tests:
                    self.assertTrue((ROOT.parents[1] / "tests" / name).is_file(), name)
                    self.assertNotIn("      - 'tests/" + name + "'", events)
                self.assertIn(producer, events)
                self.assertIn(".github/workflows/" + workflow, events)
                self.assertIn("ready_for_review", events)
                self.assertIn("workflow_dispatch:", events)
                self.assertIn("github.event.pull_request.draft", source)
                self.assertIn("actions/checkout@", source)

    def test_surface_compilation_accepts_free_github_runner_without_private_producer(self):
        workflow = (ROOT / "independent-surface-runtime.yml").read_text(encoding="utf-8")
        build = workflow.split("  buildroot-surface:", 1)[1].split("\n  portable-qemu:", 1)[0]
        self.assertIn("needs: [contract, impact, surface-1, surface-2]", build)
        self.assertIn("needs.contract.result == 'success'", build)
        self.assertIn("needs.impact.outputs.required == 'true'", build)
        self.assertIn("|| 'ubuntu-24.04'", build)
        self.assertNotIn("producer-availability:", workflow)
        self.assertNotIn("needs.producer-availability.result", workflow)
        self.assertNotIn("Require persistent producer on verified Surface artifact miss", build)
        self.assertIn("Restore verified Independent Surface EROFS component", build)
        self.assertIn("Build Buildroot/musl Surface runtime on durable artifact miss", build)
        self.assertIn("Verify exact Independent Surface EROFS bytes", build)
        self.assertIn("push:\n    branches: [main]\n    paths: *independent_surface_inputs", workflow)


    def test_no_heavy_test_waiver_for_release(self):
        for filename, (_, guard) in TARGETS.items():
            with self.subTest(filename=filename):
                text = workflow_or_area_text(f".github/workflows/{filename}")
                self.assertIn(guard, text)
                self.assertIn("ready_for_review", text)


if __name__ == "__main__":
    unittest.main()

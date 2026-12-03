#!/usr/bin/env python3
"""Regress the portable-v2 direct-kernel QEMU proof boundary."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads(
    (ROOT / "docs/contracts/portable-v2-qemu-boot-proof.json").read_text(
        encoding="utf-8"
    )
)
SCRIPT = ROOT / "bootstrap/portable-v2/qemu_boot.py"
INITRAMFS_BUILD = ROOT / "bootstrap/initramfs/build.py"
INITRAMFS_SOURCE = ROOT / "bootstrap/initramfs/source.json"
WORKFLOW = (
    ROOT / ".github/workflows/portable-v2-qemu-boot-proof.yml"
).read_text(encoding="utf-8")


class PortableV2QEMUBootProofTests(unittest.TestCase):
    def test_contract_records_direct_kernel_proof_without_overclaiming_physical_boot(self):
        self.assertEqual(
            CONTRACT["$schema"],
            "prototype-ordax.portable-v2-qemu-boot-proof/1",
        )
        self.assertEqual(CONTRACT["status"], "runtime-v4-qemu-direct-kernel-proof-pass")
        self.assertEqual(CONTRACT["boot_mode"], "direct-kernel-candidate-only")
        self.assertEqual(
            CONTRACT["release_manifest_schema"],
            "prototype-ordax.release-manifest/4",
        )
        self.assertEqual(CONTRACT["last_proven_source_commit"], "7edc5c0693222d43a40dbf3538df8b9f91803042")
        self.assertEqual(CONTRACT["last_proven_workflow_run_id"], 47006293142)
        self.assertEqual(CONTRACT["proof_artifact_id"], 15674752399)
        self.assertTrue(CONTRACT["last_proven_local_ai_runtime_required"])
        self.assertTrue(CONTRACT["last_proven_checks_all_passed"])
        self.assertTrue(CONTRACT["last_proven_workflow_run_url"].endswith("/47006293142"))
        self.assertEqual(
            CONTRACT["last_proven_local_ai_runtime_sha256"],
            "6fc19f2a61b67c104019681f15926c59e8b2a8d31b62ce065a9f286484f318e5",
        )
        self.assertFalse(CONTRACT["uefi_boot_proven"])
        self.assertTrue(CONTRACT["qemu_direct_kernel_boot_proven"])
        self.assertFalse(CONTRACT["physical_boot_proven"])
        self.assertFalse(CONTRACT["physical_write_authorized"])
        self.assertFalse(CONTRACT["physical_target_device_touched"])
        self.assertEqual(CONTRACT["last_proven_source_commit"], "7edc5c0693222d43a40dbf3538df8b9f91803042")
        self.assertEqual(CONTRACT["proof_artifact_sha256"], "c949e03aeea3082e1fc0da884fa83520b4b3404af9fa9c98065fd70da9c4ce65")
        self.assertEqual(
            CONTRACT["last_proven_surface_runtime_sha256"],
            "021101527124ab5569c7ad3d9c138aa0a191a91d8b98cf5fa56d67c887484603",
        )
        self.assertFalse(CONTRACT["last_proven_network_required_for_first_boot"])
        self.assertFalse(CONTRACT["last_proven_physical_target_device_touched"])
        self.assertFalse(CONTRACT["last_proven_guest_disk_retained"])
        self.assertEqual(CONTRACT["activation_transaction_scope"], "baseline-current-boot-only")
        self.assertFalse(CONTRACT["armed_candidate_one_shot_proven"])
        self.assertIn("unarmed-candidate-is-not-boot-authority", CONTRACT["required_checks"])
        self.assertIn("signed-portable-release-v4", CONTRACT["required_real_artifacts"])
        self.assertIn("content-addressed-local-ai-runtime-erofs", CONTRACT["required_real_artifacts"])
        self.assertIn("ORDAX_PORTABLE_RELEASE_MANIFEST_SCHEMA=4", CONTRACT["required_serial_markers"])
        self.assertIn("ORDAX_LOCAL_AI_BACKEND=STARTED", CONTRACT["required_serial_markers"])
        self.assertFalse(CONTRACT["promotion_effect"]["uefi_gate_still_required"])
        self.assertTrue(
            CONTRACT["promotion_effect"]["uefi_gate_satisfied_by_separate_contract"]
        )

    def test_harness_uses_final_two_partition_layout_and_candidate_rdinit(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("f\"--change-name=1:{esp_spec['name']}\"", text)
        self.assertIn("f\"--change-name={data_index}:{data_spec['name']}\"", text)
        self.assertIn('data_index = data_spec["index"]', text)
        self.assertIn('data_spec = partitions[-1]', text)
        self.assertIn("rdinit=/sbin/ordax-portable-init", text)
        self.assertIn("if=ide,index=0", text)
        self.assertNotIn("if=virtio", text)
        self.assertIn('"system.erofs"', text)
        self.assertIn('"base" / "sha256" / sha256_file(inputs["stable_base"])', text)
        self.assertIn('"stable-base.erofs"', text)
        self.assertIn('expected_base_path = f"/ordax-data/.ordax/base/sha256/{base_digest}/stable-base.erofs"', text)
        self.assertIn('"state/persistent-state.img"', text)
        self.assertIn('"ordax/bootstrap/trust/release-ed25519.json"', text)
        self.assertIn('"surface-runtime.sha256"', text)
        self.assertIn('"runtimes"', text)
        self.assertIn('"native-surface-runtime.erofs"', text)
        self.assertIn('"local-ai-runtime.sha256"', text)
        self.assertIn('"ai-runtimes"', text)
        self.assertIn('"local-ai-runtime.erofs"', text)

    def test_qemu_uses_only_the_canonical_portable_v2_contract(self):
        spec = importlib.util.spec_from_file_location("portable_qemu_layout_probe", SCRIPT)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        disk_bytes, esp_bytes, owner_bytes, parts = module.qemu_media_layout()
        self.assertEqual((disk_bytes, esp_bytes, owner_bytes), (3 * 1024**3, 512 * 1024**2, 0))
        self.assertEqual([p["name"] for p in parts], ["ORDAX-ESP", "ORDAX-DATA"])
        self.assertEqual([p["index"] for p in parts], [1, 2])
        source = json.loads(module.PORTABLE_MEDIA_CONTRACT.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            altered = Path(tmp) / "portable-media.json"
            source["partitions"][1]["filesystem"] = "ext4"
            altered.write_text(json.dumps(source), encoding="utf-8")
            with patch.object(module, "PORTABLE_MEDIA_CONTRACT", altered):
                with self.assertRaisesRegex(module.ProofError, "identity or filesystem drift"):
                    module.qemu_media_layout()

    def test_qemu_partition_writes_follow_only_the_portable_contract(self):
        text = SCRIPT.read_text(encoding="utf-8")
        stage = text.split("def stage_disk(", 1)[1].split("def boot_qemu_expected", 1)[0]
        self.assertIn("qemu_media_layout()", stage)
        self.assertIn('f"--typecode=1:{esp_spec[\'gpt_type_guid\']}"', stage)
        self.assertIn('f"--typecode={data_index}:{data_spec[\'gpt_type_guid\']}"', stage)
        self.assertIn('esp_spec["filesystem_label"]', stage)
        self.assertIn('data_spec["filesystem_label"]', stage)
        self.assertNotIn("owner_spec", stage)
        self.assertNotIn('run(["mkfs.ext4"', stage)
        self.assertNotIn("PhysicalDrive", text)

    def test_qemu_has_no_retired_transitional_geometry_or_creator_writer(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("--dev-transitional-geometry", text)
        self.assertNotIn("OWNER_MEDIA_CONTRACT", text)
        self.assertNotIn("DEV_GEOMETRY_DISK_BYTES", text)
        self.assertNotIn("tools/creator", text)
        self.assertNotIn("--dev-transitional-geometry", WORKFLOW)
        self.assertNotIn("Boot signed Portable v4 on transitional Dev geometry in QEMU", WORKFLOW)

    def test_loop_partition_wait_requires_stable_identity_before_formatting(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("stable_for: float = 0.75", text)
        self.assertIn("stable_rdev != info.st_rdev", text)
        self.assertIn("stat.S_ISBLK(info.st_mode)", text)
        self.assertIn("loop partition did not become stable", text)

        stage = text.split("def stage_disk", 1)[1].split("def boot_qemu_expected", 1)[0]
        self.assertGreaterEqual(stage.count("wait_block(esp)"), 2)
        self.assertGreaterEqual(stage.count("wait_block(data)"), 2)
        self.assertLess(
            stage.rindex("wait_block(esp)"),
            stage.index('run(["mkfs.vfat"'),
        )
        self.assertLess(
            stage.rindex("wait_block(data)"),
            stage.index('run(["mkfs.exfat"'),
        )

    def test_harness_requires_both_handoff_markers_and_disables_network(self):
        text = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("ORDAX_PORTABLE_V2_HANDOFF=VERIFIED", text)
        self.assertIn("ORDAX_STABLE_INIT_HANDOFF=VERIFIED", text)
        self.assertIn('"ORDAX_PORTABLE_V2_SLOT=" + expected_slot', text)
        self.assertIn('expected_slot="candidate"', text)
        self.assertIn('expected_slot="current"', text)
        self.assertIn("ORDAX_PORTABLE_V2_SOURCE_SHA=", text)
        self.assertIn("ORDAX_STABLE_INIT_SOURCE_SHA=", text)
        self.assertIn("ORDAX_PORTABLE_RELEASE_MANIFEST_SCHEMA=", text)
        self.assertIn("prototype-ordax.release-manifest/4", text)
        self.assertIn("ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED", text)
        self.assertIn("ORDAX_SURFACE_RUNTIME_SHA256=", text)
        self.assertIn("ORDAX_LOCAL_AI_RUNTIME_HANDOFF=VERIFIED", text)
        self.assertIn("ORDAX_LOCAL_AI_RUNTIME_SHA256=", text)
        self.assertIn("ORDAX_LOCAL_AI_BACKEND=STARTED", text)
        self.assertIn('"-net", "none"', text)
        self.assertIn('"qemu_direct_kernel_boot_proven": True', text)
        self.assertIn('"qemu_uefi_boot_proven": False', text)
        self.assertIn('"physical_usb_boot_proven": False', text)


    def test_runner_waits_for_durable_activation_state_before_terminating_guest(self):
        text = SCRIPT.read_text(encoding="utf-8")
        marker = "ORDAX_PORTABLE_ACTIVATION_STATE_DURABLE=YES"
        self.assertIn(marker, text)
        self.assertIn('"activation_state_durable_marker": ACTIVATION_DURABLE in text', text)
        boot = text.split("def boot_qemu_expected", 1)[1].split("def boot_qemu(", 1)[0]
        self.assertLess(
            boot.index('"activation_state_durable_marker": ACTIVATION_DURABLE in text'),
            boot.index("def finish_success"),
        )
        self.assertIn(
            'checks["activation_state_durable_marker"]',
            boot,
        )

        runner = CONTRACT["current_runner_invariants"]
        self.assertTrue(runner["activation_state_outer_sync_before_handoff"])
        self.assertEqual(runner["activation_state_durable_serial_marker"], marker)
        self.assertTrue(runner["qemu_termination_requires_durable_state_marker"])
        self.assertTrue(runner["applies_to_future_proof_runs"])
        self.assertFalse(runner["historical_last_proven_artifact_rewritten"])


    def test_runner_reobserves_exact_marker_predicate_once_at_deadline(self):
        text = SCRIPT.read_text(encoding="utf-8")
        boot = text.split("def boot_qemu_expected", 1)[1].split("def boot_qemu(", 1)[0]
        self.assertIn("def observe(text: str)", boot)
        self.assertIn("ready, checks = observe(text)", boot)
        self.assertIn("final_ready, final_checks = observe(final_text)", boot)
        self.assertIn("if final_ready:", boot)
        self.assertIn("return finish_success(final_text, final_checks)", boot)
        self.assertIn("missing_checks = sorted", boot)
        self.assertNotIn("time.sleep(1", boot)
        self.assertNotIn("deadline +=", boot)
        self.assertIn("DIRECT_KERNEL_BOOT_TIMEOUT_SECONDS = 210.0", text)
        self.assertIn("GRAPHICAL_BOOT_TIMEOUT_SECONDS = 300.0", text)
        self.assertIn("DIRECT_KERNEL_BOOT_TIMEOUT_SECONDS", boot)
        self.assertNotIn("150.0", boot)
        final_observation = boot.split(
            "final_ready, final_checks = observe(final_text)",
            1,
        )[1]
        self.assertLess(
            final_observation.index("if final_ready:"),
            final_observation.index("raise ProofError("),
        )

    def test_initramfs_mount_understands_security_flags_before_vfat_handoff(self):
        build = INITRAMFS_BUILD.read_text(encoding="utf-8")
        source = json.loads(INITRAMFS_SOURCE.read_text(encoding="utf-8"))
        self.assertIn('"CONFIG_FEATURE_MOUNT_FLAGS": "y"', build)
        self.assertIn('"CONFIG_FEATURE_VOLUMEID_FAT": "y"', build)
        self.assertTrue(source["portable_v2_prerequisites"]["mount_security_flags"])
        self.assertEqual(
            source["portable_v2_prerequisites"]["mount_security_flags_busybox_selector"],
            "CONFIG_FEATURE_MOUNT_FLAGS=y",
        )


    def test_initramfs_has_posix_test_and_bracket_for_candidate_pid1(self):
        build = INITRAMFS_BUILD.read_text(encoding="utf-8")
        source = json.loads(INITRAMFS_SOURCE.read_text(encoding="utf-8"))
        for selector in (
            '"CONFIG_TEST": "y"',
            '"CONFIG_TEST1": "y"',
            '"CONFIG_FEATURE_TEST_64": "y"',
        ):
            self.assertIn(selector, build)
        self.assertIn('"test"', build)
        self.assertIn('"["', build)
        prereq = source["portable_v2_prerequisites"]
        self.assertTrue(prereq["posix_test_applet"])
        self.assertTrue(prereq["posix_bracket_applet"])
        self.assertTrue(prereq["test_64_bit_comparisons"])
        self.assertEqual(
            prereq["posix_test_busybox_selectors"],
            [
                "CONFIG_TEST=y",
                "CONFIG_TEST1=y",
                "CONFIG_FEATURE_TEST_64=y",
            ],
        )

    def test_local_ai_build_isolated_before_broad_qemu_dependencies(self):
        minimal = "Install bounded local AI build dependencies"
        ai = "Build and verify exact local AI runtime"
        broad = "Install remaining portable-v2 build and QEMU proof dependencies"
        kernel = "Build exact kernel and kernel modules"
        for marker in (minimal, ai, broad, kernel):
            self.assertIn(marker, WORKFLOW)
        self.assertLess(WORKFLOW.index(minimal), WORKFLOW.index(ai))
        self.assertLess(WORKFLOW.index(ai), WORKFLOW.index(broad))
        self.assertLess(WORKFLOW.index(broad), WORKFLOW.index(kernel))
        before_ai = WORKFLOW[: WORKFLOW.index(ai)]
        self.assertNotIn("libcap-dev", before_ai)
        self.assertNotIn("libmount-dev", before_ai)
        self.assertNotIn("libblkid-dev", before_ai)
        self.assertNotIn("liblzma-dev", before_ai)

    def test_independent_base_path_binds_verified_kernel_module_inputs(self):
        # The independent branch contains its own nested profile case. The
        # previous broad "*)" split stopped at that inner case and silently
        # omitted the real module-binding and Buildroot-verification commands.
        independent = WORKFLOW.split("            independent)\n", 1)[1].split(
            "            *)\n", 1
        )[0]
        for marker in (
            'module_archive="$work/kernel/kernel-modules-$ORDAX_KERNEL_VERSION.tar"',
            'base_out="$work/independent-base"',
            'base_out="$RUNNER_TEMP/ordax-independent"',
            'test -f "$module_archive"',
            'test ! -L "$module_archive"',
            'export ORDAX_HOST_PYTHON="$(command -v python3)"',
            'export ORDAX_KERNEL_MODULES_ARCHIVE="$module_archive"',
            'export ORDAX_KERNEL_MODULES_RECEIPT="$base_out/kernel-module-selection.json"',
            '--out "$base_out"',
            'python3 bootstrap/independent-base/build.py verify',
            'portable_component_cache.py verify',
        ):
            self.assertIn(marker, independent)
        self.assertNotIn("bootstrap/kernel/build.py build", independent)
        self.assertLess(
            independent.index('export ORDAX_KERNEL_MODULES_ARCHIVE="$module_archive"'),
            independent.index("bootstrap/independent-base/build.py build"),
        )

    def test_workflow_binds_canonical_surface_blobs_to_same_os_commit(self):
        surface = json.loads(
            (ROOT / "docs/contracts/surface-source.json").read_text(encoding="utf-8")
        )
        self.assertEqual(surface["status"], "canonical")
        self.assertEqual(surface["source_repository"], "ordaxsystems/ordax-os")
        self.assertEqual(surface["source_ref"], "same-commit")
        self.assertEqual(surface["source_policy"], "tracked-git-blobs-only")
        self.assertEqual(
            surface["visual_source_paths"],
            ["system/surface/ui", "system/surface/workspace"],
        )
        tracked = __import__("subprocess").check_output(
            [
                "git", "ls-files", "--",
                *surface["visual_source_paths"],
            ],
            cwd=ROOT,
            text=True,
        ).splitlines()
        self.assertTrue(tracked)
        self.assertTrue(
            all(
                any(path.startswith(prefix + "/") for prefix in surface["visual_source_paths"])
                for path in tracked
            )
        )
        self.assertIn("The canonical Surface source is committed in the OS repository.", WORKFLOW)
        self.assertIn('visual_paths = pin["visual_source_paths"]', WORKFLOW)
        self.assertIn('"git", "ls-tree", "-r", "--name-only", "HEAD", "--",', WORKFLOW)
        self.assertIn('assert receipt["os_commit"] == subprocess.check_output(', WORKFLOW)
        self.assertIn('assert receipt["visual_paths"] == visual_paths', WORKFLOW)
        self.assertIn('assert receipt["visual_file_count"] == len(tracked)', WORKFLOW)
        self.assertIn("for visual in tracked:", WORKFLOW)
        self.assertIn('assert names.count(visual) == 1, visual', WORKFLOW)
        self.assertIn("QEMU_OS_VISUAL_SOURCE_SAME_COMMIT=PASS", WORKFLOW)
        self.assertNotIn("QEMU_OS_VISUAL_TRACKED_BLOBS=ZERO", WORKFLOW)

    def test_latest_stable_mvp_qemu_proof_reproves_canonical_system_bundle(self):
        self.assertEqual(CONTRACT["last_proven_base_profile"], "independent/stable-mvp")
        self.assertEqual(CONTRACT["last_proven_stable_base_sha256"], "38d1f015cb8e1cadf960fa91bd3f715e0bb215e324d7c5ce1abb6aa067d53e34")
        self.assertEqual(CONTRACT["last_proven_initramfs_sha256"], "9455b587f036631fc8de85acbe44e40157732df384bd60f9258545fda20e90a0")
        self.assertEqual(CONTRACT["last_proven_system_erofs_sha256"], "50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727")
        alignment = CONTRACT["current_system_bundle_alignment"]
        self.assertEqual(alignment["status"], "same-commit-byte-identical-qemu-and-canonical-portable-release-image")
        self.assertEqual(alignment["source_commit"], "7edc5c0693222d43a40dbf3538df8b9f91803042")
        self.assertEqual(alignment["qemu_profile"], "independent/stable-mvp")
        self.assertTrue(alignment["matching_bundle_proven"])
        self.assertTrue(alignment["canonical_alignment_reproven_after_remediation"])
        self.assertEqual(alignment["qemu_proof"]["workflow_run_id"], 47006293142)
        self.assertEqual(alignment["qemu_proof"]["artifact_id"], 15674752399)
        self.assertEqual(alignment["qemu_proof"]["system_tar_sha256"], "8bbfc9ace4af6e3917ce67968db28453882e176228dd9eab4217fe4ea926fdee")
        self.assertEqual(alignment["qemu_proof"]["system_erofs_sha256"], "50a21d6221c7d449909a504837f287e82742c902e698ee4eddf3421e95d1c727")
        self.assertEqual(alignment["canonical_portable_release_image"]["workflow_run_id"], 47002184331)
        self.assertFalse(alignment["canonical_portable_release_image_publication_enabled"])
        self.assertFalse(CONTRACT["physical_write_authorized"])
        self.assertFalse(CONTRACT["physical_boot_proven"])
        self.assertFalse(CONTRACT["armed_candidate_one_shot_proven"])

    def test_historical_bundle_divergence_is_explicit_and_not_represented_as_aligned(self):
        alignment = CONTRACT["historical_system_bundle_alignment"]
        self.assertEqual(alignment["status"], "historical-qemu-bundle-pre-intelligence-provenance-alignment")
        self.assertFalse(alignment["matches"])
        self.assertEqual(alignment["canonical_portable_release_image_scope"], "mvp-portable-usb-v2-candidate-proof-only")
        self.assertFalse(alignment["canonical_portable_release_image_handoff_connected"])
        self.assertFalse(alignment["canonical_portable_release_image_publication_enabled"])
        self.assertEqual(alignment["qemu_proof"]["system_tar_sha256"], "5b2c066860a78c928f461a0c6a723a3513aa5b36e50520436ce744fce07f8198")
        self.assertEqual(alignment["canonical_portable_release_image"]["system_tar_sha256"], "b23dd4f4649ac027a49e7685e71f5046fe4d901b2d35a64b52d4f7347ffdef91")
        self.assertEqual(alignment["exact_difference"]["missing_entry_bytes"], 548)
        self.assertFalse(alignment["canonical_alignment_reproven_after_remediation"])
        self.assertTrue(alignment["qemu_workflow_remediation"]["in_bundle_receipt_must_be_verified"])

    def test_qemu_uses_the_same_intelligence_composition_as_portable_release_image(self):
        self.assertGreaterEqual(WORKFLOW.count(".github/actions/assemble-intelligence/**"), 2)
        self.assertGreaterEqual(WORKFLOW.count("tools/intelligence/**"), 2)
        self.assertGreaterEqual(WORKFLOW.count("docs/contracts/intelligence-source.json"), 2)
        self.assertGreaterEqual(WORKFLOW.count("docs/contracts/portable-release-image.json"), 2)
        self.assertGreaterEqual(WORKFLOW.count("tests/test_portable_release_image_contract.py"), 2)
        self.assertIn("uses: ./.github/actions/assemble-intelligence", WORKFLOW)
        self.assertIn("source-root: ${{ runner.temp }}/portable-v2-qemu/assembled-source", WORKFLOW)
        self.assertIn("out-root: ${{ runner.temp }}/portable-v2-qemu/assembled-intelligence", WORKFLOW)
        build = WORKFLOW.split("Build candidate v4 with local AI", 1)[1].split("Build pinned systemd-boot", 1)[0]
        self.assertIn('--root "$work/assembled-intelligence"', build)
        self.assertNotIn('--root "$work/assembled-source"', build)
        self.assertIn('system/intelligence/source-provenance.json', build)
        self.assertIn('assert names.count(intelligence_path) == 1', build)
        self.assertIn('QEMU_INTELLIGENCE_SOURCE_SAME_COMMIT=PASS', build)

    def test_workflow_builds_signed_release_real_base_capsule_and_pinned_initramfs(self):
        for marker in (
            "bootstrap/kernel/build.py build",
            "bootstrap/independent-base/build.py build",
            "bootstrap/portable-v2/capsule/build.py build",
            "tools/portable-release-image/build.py build",
            "uses: ./.github/actions/prepare-verified-surface",
            "uses: ./.github/actions/assemble-intelligence",
            "independent_surface_component_cache.py verify",
            "--manifest-schema 4",
            "--runtime-artifact",
            "--runtime-artifact-url",
            "--local-ai-artifact",
            "--local-ai-source-lock",
            "--local-ai-artifact-url",
            "verify-portable-v4-exact",
            "verify-portable-v3-exact",
            "release-signing",
            "--portable-bootstrap-capsule",
            "--portable-stable-base",
            "bootstrap/portable-v2/qemu_boot.py",
        ):
            self.assertIn(marker, WORKFLOW)
        self.assertNotIn("bootstrap/stable-base/build.py", WORKFLOW)
        self.assertIn("default: independent", WORKFLOW)
        self.assertIn("case \"$ORDAX_BASE_PROOF_SOURCE\" in independent) ;; *)", WORKFLOW)
        self.assertIn("Build and verify canonical independent Buildroot base", WORKFLOW)
        self.assertIn("Stable/MVP portable proof requires explicit dispatch", WORKFLOW)
        self.assertIn("Prove invalid Ed25519 candidate, durable rollback and read-only rescue in QEMU", WORKFLOW)
        self.assertIn("inputs.independent_base_profile == 'stable-mvp'", WORKFLOW)
        direct = SCRIPT.read_text(encoding="utf-8")
        self.assertNotIn("OVMF", direct)
        self.assertIn("Boot portable-v2 candidate PID1 in QEMU", WORKFLOW)
        self.assertIn("Build pinned systemd-boot for portable UEFI proof", WORKFLOW)
        self.assertIn("Boot same portable-v2 disk through OVMF and systemd-boot", WORKFLOW)
        self.assertIn("bootstrap/portable-v2/uefi_boot.py", WORKFLOW)
        self.assertNotIn("/dev/sd", WORKFLOW)
        self.assertNotIn("PhysicalDrive", WORKFLOW)


if __name__ == "__main__":
    unittest.main()

"""Owner USB causal classification: no boot/provenance bypass on unknown deltas."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from tools.ci import creator_owner_impact as impact

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/creator-owner-dev-git.yml"
VISUAL = {
    "$schema": "prototype-ordax.surface-source/2", "status": "canonical",
    "source_repository": "ordaxsystems/ordax-os", "source_ref": "same-commit",
    "source_policy": "tracked-git-blobs-only",
    "visual_source_paths": ["system/surface/ui", "system/surface/workspace"],
    "os_host_paths": ["system/surface/entrypoint"],
}

class CreatorOwnerImpactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for cmd in (["init", "-q"], ["config", "user.email", "ci@example.invalid"],
                    ["config", "user.name", "CI"]):
            subprocess.run(["git", "-C", str(self.root), *cmd], check=True, capture_output=True)

    def commit(self, workflow=None, lock=None, path=None,
               intelligence_workflow=None, delete_path=None):
        if workflow is not None:
            f = self.root / impact.WORKFLOW
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(workflow, encoding="utf-8")
        if intelligence_workflow is not None:
            f = self.root / impact.INTELLIGENCE_WORKFLOW
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(intelligence_workflow, encoding="utf-8")
        if delete_path is not None:
            f = self.root / delete_path
            if not f.is_file():
                raise AssertionError("delete fixture path must exist")
            f.unlink()
        if lock is not None:
            f = self.root / impact.SURFACE_LOCK
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(lock) + "\n", encoding="utf-8")
        if path is not None:
            f = self.root / path
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("changed\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.root), "commit", "-qm", "test"], check=True)
        return subprocess.check_output(["git", "-C", str(self.root), "rev-parse", "HEAD"], text=True).strip()

    def test_real_current_workflow_keeps_full_usb_on_push_or_unknown_changes(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("needs: [owner-dev-contract, impact]", text)
        self.assertIn("if: needs.impact.outputs.required == 'true'", text)
        self.assertIn("CREATOR_OWNER_USB_REQUIRED=", (ROOT / "tools/ci/creator_owner_impact.py").read_text())
        self.assertIn("github.event_name", text)
        self.assertIn("Publish verified OS media for independent Creator owner", text)
        self.assertIn("tag='creator-owner-media'", text)
        self.assertIn('gh release upload "$tag"', text)
        self.assertIn("OWNER_CREATOR_WINDOWS_RELEASE_OWNED_BY=ordaxsystems/ordax-os", text)
        self.assertNotIn("OrdaX-Creator.exe", text)
        self.assertEqual(text.count("build-and-publish:"), 1)

    def test_canonical_visual_and_ci_only_changes_skip_real_usb(self):
        base_source = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(impact.EXPECTED_IMPACT_JOB, base_source)
        # Simulate the exact previous Creator workflow: remove the added gate
        # and reinstate only the three preexisting presentation triggers.
        before_source = base_source.replace(impact.EXPECTED_IMPACT_JOB, "\n")
        before_source = before_source.replace(
            impact.BUILD_GUARD_NEW, impact.BUILD_GUARD_OLD,
        )
        old_pr = before_source.index("  pull_request:\n")
        pre, post = before_source[:old_pr], before_source[old_pr:]
        for selector in impact.PR_ADDED:
            post = post.replace(f"      - '{selector}'\n", "")
        for selector in impact.PR_REMOVED:
            post = post.replace("  pull_request:\n    paths:\n", f"  pull_request:\n    paths:\n      - '{selector}'\n", 1)
        before_source = pre + post
        for selector in impact.PUSH_EXCLUDES:
            before_source = before_source.replace(f"      - '{selector}'\n", "")
        base = self.commit(before_source, VISUAL)
        after = self.commit(base_source, VISUAL,
                            "system/adapters/desktop/local-ai-host.mjs")
        self.assertTrue(impact.workflow_trigger_only(base, after, root=self.root))
        self.assertEqual(impact.classify(base, after, root=self.root), (False, "nonproducer-contract-only"))

    def test_creator_artifact_reader_permissions_cannot_be_widened_as_ci_only(self):
        original = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn(impact.CREATOR_ARTIFACT_READ_PERMISSION_BLOCK, original)
        baseline = self.commit(original, VISUAL)
        widened = original.replace(
            "      actions: read\n",
            "      actions: write\n",
            1,
        )
        self.assertNotEqual(widened, original)
        changed = self.commit(widened)
        self.assertFalse(impact.workflow_trigger_only(baseline, changed, root=self.root))
        self.assertTrue(impact.classify(baseline, changed, root=self.root)[0])

    def test_push_and_pr_use_same_fail_closed_diff_manual_dispatch_forces_build(self):
        w = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn('case "$ORDAX_EVENT_NAME" in', w)
        self.assertIn("pull_request|push)", w)
        self.assertIn("workflow_dispatch)", w)
        self.assertEqual(w.count('git fetch --no-tags --depth=1 origin "$ORDAX_BASE_SHA"'), 1)
        normal = 'python3 tools/ci/creator_owner_impact.py classify --base "$ORDAX_BASE_SHA" --head "$ORDAX_HEAD_SHA"'
        self.assertEqual(w.count(normal + "\n"), 1)
        self.assertEqual(w.count(normal + " --force"), 1)
        self.assertIn("Unsupported Owner USB event: fail closed", w)
        self.assertIn("if: needs.impact.outputs.required == 'true'", w)
        self.assertIn("case \"$ORDAX_EVENT_NAME\" in", impact.EXPECTED_IMPACT_JOB)

    def test_causal_main_push_decisions_match_real_git_deltas(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        light = self.commit(path="tools/ci/creator_owner_impact.py")
        self.assertEqual(impact.classify(base, light, root=self.root),
                         (False, "nonproducer-contract-only"))
        boot = self.commit(path="bootstrap/initramfs/build.py")
        self.assertTrue(impact.classify(light, boot, root=self.root)[0])
        self.assertTrue(impact.classify("0" * 40, boot, root=self.root)[0])

    def test_pull_script_only_uses_owner_preflight_on_pr_and_main(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        preflight = (ROOT / ".github/workflows/owner-dev-preflight.yml").read_text(encoding="utf-8")
        inventory = (ROOT / "tools/ci/preflight_owner_dev.py").read_text(encoding="utf-8")
        self.assertIn("'bootstrap/dev-base/**'", preflight)
        self.assertIn('"tests/test_dev_pull_expected_sha.py"', inventory)
        self.assertIn('"tests/test_dev_checkout_exchange.py"', inventory)
        self.assertIn('GITHUB_EVENT_NAME', (ROOT / "tools/ci/creator_owner_impact.py").read_text())

        base = self.commit(workflow, VISUAL)
        pull = self.commit(path="bootstrap/dev-base/ordax-pull")
        self.assertEqual(impact.classify(base, pull, root=self.root, event="pull_request"),
                         (False, "pull-source-owner-preflight"))
        self.assertEqual(impact.classify(base, pull, root=self.root, event="push"),
                         (False, "pull-source-owner-preflight"))
        self.assertTrue(impact.classify(base, pull, root=self.root, event="workflow_dispatch")[0])
        self.assertTrue(impact.classify(base, pull, root=self.root, event="unknown")[0])

        # A reviewed Pull change and its own regression tests/docs are light;
        # main uses the same source-only update path.
        for path in ("tests/test_dev_pull_expected_sha.py",
                     "tests/test_dev_checkout_exchange.py",
                     "docs/DEV-USB-GIT.md"):
            head = self.commit(path=path)
            self.assertEqual(impact.classify(base, head, root=self.root, event="pull_request"),
                             (False, "pull-source-owner-preflight"))
            self.assertFalse(impact.classify(base, head, root=self.root, event="push")[0])

        # A mixed Native, Base, boot or untrusted delta must never be hidden
        # behind the otherwise eligible Pull script.
        for path in ("bootstrap/dev-base/ordax-dev-init",
                     "bootstrap/dev-base/ordax_checkout_exchange.c",
                     "bootstrap/dev-base/build.py",
                     "system/supervisor",
                     "bootstrap/initramfs/build.py",
                     "docs/contracts/unowned-release.json"):
            head = self.commit(path=path)
            self.assertTrue(impact.classify(base, head, root=self.root, event="pull_request")[0],
                            path)

    def test_existing_git_helpers_use_owner_preflight_without_creator_media(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        for filename in ("bootstrap/dev-base/ordax-run",
                         "bootstrap/dev-base/ordax-rollback",
                         "bootstrap/dev-base/ordax-main-watch",
                         "system/services/base-update/dev-helpers.sh"):
            head = self.commit(path=filename)
            for event in ("push", "pull_request"):
                self.assertEqual(impact.classify(base, head, root=self.root, event=event),
                                 (False, "pull-source-owner-preflight"))
            self.assertTrue(impact.classify(base, head, root=self.root, event="workflow_dispatch")[0])
        mixed = self.commit(path="bootstrap/dev-base/ordax-dev-init")
        self.assertTrue(impact.classify(base, mixed, root=self.root)[0])

    def test_native_host_runtime_source_uses_pull_without_usb_build(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        source = self.commit(path="system/surface/runtime/native_host_server.py")
        self.assertEqual(
            impact.classify(base, source, root=self.root, event="push"),
            (False, "nonproducer-contract-only"),
        )
        self.assertEqual(
            impact.classify(base, source, root=self.root, event="pull_request"),
            (False, "nonproducer-contract-only"),
        )

        # This permission is narrow: a mixed Supervisor change remains gated.
        mixed = self.commit(path="system/supervisor")
        self.assertEqual(
            impact.classify(base, mixed, root=self.root, event="push"),
            (True, "real-or-unknown-usb-producer:system/supervisor"),
        )
        self.assertTrue(
            impact.classify(base, source, root=self.root, event="workflow_dispatch")[0]
        )

    def test_source_addressed_desktop_dev_runtime_selection_skips_usb_only(self):
        # The Windows Desktop Supervisor consumes this selected DEV binary.
        # Its selector and source-addressed proof never enter USB/EROFS media.
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        pin = self.commit(path="docs/contracts/desktop-runtime-dev-candidate.json")
        evidence_name = (
            "docs/evidence/desktop-runtime-windows-candidate-"
            + ("e" * 40) + ".json"
        )
        evidence = self.commit(path=evidence_name)
        for event in ("push", "pull_request"):
            self.assertEqual(
                impact.classify(base, pin, root=self.root, event=event),
                (False, "nonproducer-contract-only"),
            )
            self.assertEqual(
                impact.classify(base, evidence, root=self.root, event=event),
                (False, "nonproducer-contract-only"),
            )
        self.assertTrue(
            impact.classify(base, evidence, root=self.root, event="workflow_dispatch")[0]
        )
        # Neither a nearby unrecognized evidence file nor a Stable trust,
        # native boot or physical media change can borrow this exception.
        previous = evidence
        for disallowed in (
            "docs/evidence/desktop-runtime-windows-candidate-not-source.json",
            "docs/contracts/runtime-component-trust-policy.json",
            "system/supervisor",
            "bootstrap/surface-runtime/build.py",
        ):
            next_sha = self.commit(path=disallowed)
            self.assertEqual(
                impact.classify(previous, next_sha, root=self.root, event="pull_request"),
                (True, "real-or-unknown-usb-producer:" + disallowed),
            )
            previous = next_sha

    def test_desktop_surface_reporter_is_source_only_not_usb_media(self):
        # The Desktop reporter ships through the existing Git-owned Native
        # source checkout; this module does not change any compiled EROFS.
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        reporter = self.commit(path="system/adapters/native/desktop-surface-state-report.mjs")
        for event in ("push", "pull_request"):
            self.assertEqual(
                impact.classify(base, reporter, root=self.root, event=event),
                (False, "nonproducer-contract-only"),
            )
        # Boot/base producer changes are never suppressed by this exception.
        combined = self.commit(path="bootstrap/surface-runtime/build.py")
        self.assertTrue(impact.classify(base, combined, root=self.root)[0])

    def test_test_only_changes_skip_usb_but_mixed_product_delta_remains_gated(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        tests_only = self.commit(path="tests/test_canonical_document_freshness.py")
        self.assertEqual(
            impact.classify(base, tests_only, root=self.root),
            (False, "nonproducer-contract-only"),
        )
        mixed = self.commit(path="system/supervisor")
        required, reason = impact.classify(base, mixed, root=self.root)
        self.assertTrue(required)
        self.assertEqual(reason, "real-or-unknown-usb-producer:system/supervisor")

    def test_remote_account_subscription_slice_skips_physical_usb_only_when_exact(self):
        # The actual 2026-11-18 remote Account/Gateway delta was previously
        # classified as an unknown USB producer and rebuilt Buildroot.
        # Exact cloud owner files, docs and quota workflow cannot change the
        # Creator media; anything executable/unknown stays heavy.
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        remote_only = (
            ".github/workflows/service-quota-contract.yml",
            "00-PLANOS-PRIORITARIOS/plans/COMMERCE-001-SUBSCRIPTIONS-AND-BENEFITS.md",
            "infra/supabase/functions/_shared/account_subscription.mjs",
            "infra/supabase/functions/_shared/account_transport_admission.mjs",
            "infra/supabase/functions/ordax-account-gateway/index.ts",
            "infra/supabase/product/migrations/20261118000000_account_commerce_subscription_read_v1.sql",
            "system/services/entitlements/README.md",
            "tests/sql/test_account_commerce_subscription_read_v1.sql",
            "tests/test_account_subscription_projection.mjs",
            "tests/test_account_transport_admission.mjs",
        )
        head = base
        for path in remote_only:
            head = self.commit(path=path)
        self.assertEqual(
            impact.classify(base, head, root=self.root, event="push"),
            (False, "nonproducer-contract-only"),
        )
        self.assertEqual(
            impact.classify(base, head, root=self.root, event="pull_request"),
            (False, "nonproducer-contract-only"),
        )
        # Never broaden the exemption to Native quota logic, boot or newly
        # introduced remote files with unknown producer dependencies.
        for path in (
            "system/services/entitlements/quota.mjs",
            "system/supervisor",
            "bootstrap/dev-base/ordax-network",
            "infra/supabase/functions/_shared/unclassified_new_owner.mjs",
            ".github/workflows/unclassified-new-publisher.yml",
        ):
            with self.subTest(path=path):
                changed = self.commit(path=path)
                required, reason = impact.classify(base, changed, root=self.root)
                self.assertTrue(required, reason)

    def test_boot_and_unknown_owner_changes_require_real_usb(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        for path in ("bootstrap/initramfs/build.py", "bootstrap/surface-runtime/build.py",
                     "system/supervisor", "tools/creator/assemble.py",
                     "docs/contracts/unknown-owner.json"):
            with self.subTest(path=path):
                current = self.commit(path=path)
                self.assertTrue(impact.classify(base, current, root=self.root)[0])

    def test_signed_windows_broker_only_changes_do_not_start_usb_producer(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        desktop_only = (
            ".github/workflows/windows-desktop-dev.yml",
            "system/adapters/desktop/verified-component-slot-host.mjs",
            "system/adapters/native/signed-current-compatibility.mjs",
            "tests/test_native_signed_current_compatibility.mjs",
            "tests/test_native_verified_installed_apps.mjs",
            "tools/windows-emulator/desktop-verified-component-slot.test.mjs",
            "tools/surface-web/browser-smoke.mjs",
            "tests/test_windows_desktop_client_diagnostics.mjs",
        )
        for path in desktop_only:
            current = self.commit(path=path)
        self.assertEqual(impact.classify(base, current, root=self.root),
                         (False, "nonproducer-contract-only"))
        # The Linux/Windows shared Native mount owner is still part of the
        # bootable USB payload, despite accompanying Windows-only changes.
        shared = self.commit(path="system/composition/native/verified-installed-apps.mjs")
        self.assertEqual(impact.classify(base, shared, root=self.root),
                         (True, "real-or-unknown-usb-producer:system/composition/native/verified-installed-apps.mjs"))
        # Fail closed if a Windows path change accompanies a real OS producer.
        boot = self.commit(path="bootstrap/surface-runtime/build.py")
        self.assertTrue(impact.classify(base, boot, root=self.root)[0])

    def test_exact_windows_product_bridge_has_no_usb_producer_delta(self):
        # This is an exact *source-diff* proof, never a wildcard exclusion:
        # shared Native modules are additive and Windows-guarded, translations
        # contain only added data, and sidecar/evidence bytes are pinned.
        native, catalog = tuple(impact.WINDOWS_PRODUCT_SHARED_ADDITIONS)
        for path in (native, catalog):
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("// existing shared native data\n", encoding="utf-8")
        base = self.commit(workflow=WORKFLOW.read_text(encoding="utf-8"), lock=VISUAL)
        for path, additions in impact.WINDOWS_PRODUCT_SHARED_ADDITIONS.items():
            target = self.root / path
            with target.open("a", encoding="utf-8") as output:
                output.write("\n".join(additions) + "\n")
        for path in impact.WINDOWS_PRODUCT_PINNED_BLOBS:
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / path).read_bytes())
        head = self.commit(path="docs/DEVELOPMENT-WORKFLOW.md")
        for path in impact.WINDOWS_PRODUCT_SHARED_ADDITIONS:
            self.assertTrue(impact.verified_windows_product_additions(
                base, head, path, root=self.root), path)
        for path in impact.WINDOWS_PRODUCT_PINNED_BLOBS:
            self.assertTrue(impact.verified_windows_product_blob(
                head, path, root=self.root), path)
        self.assertEqual(impact.classify(base, head, root=self.root),
                         (False, "nonproducer-contract-only"))
        # An actual boot-side edit cannot piggyback on the approved lines.
        bad = self.commit(path="system/composition/native/main.mjs")
        self.assertEqual(impact.classify(base, bad, root=self.root)[0], True)
        self.assertFalse(impact.verified_windows_product_additions(
            base, bad, native, root=self.root))
        # A candidate's signature or authority cannot change under a stale
        # content pin, even if its path looks Windows-only.
        suspect = self.commit(path="docs/evidence/desktop-runtime-windows-candidate-2026-11-14.json")
        self.assertEqual(impact.classify(base, suspect, root=self.root)[0], True)

    def test_exact_windows_semantic_surface_mount_is_not_a_usb_producer(self):
        # Exact source-diff proof: the same Linux Native composition remains
        # byte-identical except for one call inside an existing Windows guard.
        path = "system/composition/native/main.mjs"
        source = self.root / path
        source.parent.mkdir(parents=True, exist_ok=True)
        old = (
            "const something = true;\n"
            "  const desktopSurfaceReporter = windowsDesktopHost\n"
            "    ? mountNativeDesktopSurfaceStateReport(window, root, surface, appActivation)\n"
            "    : null;\n"
        )
        source.write_text(old, encoding="utf-8")
        base = self.commit(workflow=WORKFLOW.read_text(encoding="utf-8"), lock=VISUAL)
        new = old.replace(
            "mountNativeDesktopSurfaceStateReport(window, root, surface, appActivation)",
            "mountNativeDesktopSurfaceStateReport(window, surface, appActivation)",
        )
        source.write_text(new, encoding="utf-8")
        head = self.commit()
        self.assertTrue(impact.verified_windows_semantic_surface_mount(
            base, head, root=self.root
        ))
        self.assertEqual(impact.classify(base, head, root=self.root),
                         (False, "nonproducer-contract-only"))
        # Any extra Native or USB mutation invalidates the exception.
        source.write_text(new + "\nconst unexpectedNativeChange = true;\n", encoding="utf-8")
        bad = self.commit()
        self.assertFalse(impact.verified_windows_semantic_surface_mount(
            base, bad, root=self.root
        ))
        self.assertTrue(impact.classify(base, bad, root=self.root)[0])
        # Even if the same call text is moved out of the Windows guard, no skip.
        source.write_text(old.replace(
            "const desktopSurfaceReporter = windowsDesktopHost",
            "const desktopSurfaceReporter = true",
        ).replace(
            "mountNativeDesktopSurfaceStateReport(window, root, surface, appActivation)",
            "mountNativeDesktopSurfaceStateReport(window, surface, appActivation)",
        ), encoding="utf-8")
        unguarded = self.commit()
        self.assertTrue(impact.classify(base, unguarded, root=self.root)[0])

    def test_exact_windows_project_links_reporter_wiring_is_not_a_usb_producer(self):
        path = "system/composition/native/main.mjs"
        source = self.root / path
        source.parent.mkdir(parents=True, exist_ok=True)
        old = (
            "const something = true;\n"
            "  const desktopSurfaceReporter = windowsDesktopHost\n"
            "    ? mountNativeDesktopSurfaceStateReport(window, surface, appActivation)\n"
            "    : null;\n"
        )
        source.write_text(old, encoding="utf-8")
        base = self.commit(workflow=WORKFLOW.read_text(encoding="utf-8"), lock=VISUAL)
        new = old.replace(
            "    ? mountNativeDesktopSurfaceStateReport(window, surface, appActivation)\n",
            (
                "    ? mountNativeDesktopSurfaceStateReport(\n"
                "        window, surface, appActivation, projectCloudLinksReader,\n"
                "      )\n"
            ),
        )
        source.write_text(new, encoding="utf-8")
        head = self.commit()
        self.assertTrue(impact.verified_windows_semantic_surface_mount(
            base, head, root=self.root
        ))
        self.assertEqual(impact.classify(base, head, root=self.root),
                         (False, "nonproducer-contract-only"))
        source.write_text(new + "\nconst unrelatedNativeMutation = true;\n", encoding="utf-8")
        bad = self.commit()
        self.assertFalse(impact.verified_windows_semantic_surface_mount(
            base, bad, root=self.root
        ))
        self.assertTrue(impact.classify(base, bad, root=self.root)[0])

    def test_unrecognized_native_and_catalog_additions_remain_usb_gated(self):
        native, catalog = tuple(impact.WINDOWS_PRODUCT_SHARED_ADDITIONS)
        for path in (native, catalog):
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("baseline\n", encoding="utf-8")
        base = self.commit(workflow=WORKFLOW.read_text(encoding="utf-8"), lock=VISUAL)
        for path in (native, catalog):
            self.commit(path=path)
            self.assertTrue(impact.classify(base,
                subprocess.check_output(["git", "-C", str(self.root),
                "rev-parse", "HEAD"], text=True).strip(), root=self.root)[0])

    def test_exact_freshness_only_workflow_migration_skips_physical_usb_producer(self):
        current = WORKFLOW.read_text(encoding="utf-8")
        old = current.replace(
            "      required: ${{ steps.scope.outputs.required == 'true' && steps.freshness.outputs.publish_allowed != 'false' }}\n"
            "      reason: ${{ steps.freshness.outputs.reason || steps.scope.outputs.reason }}",
            "      required: ${{ steps.scope.outputs.required }}\n"
            "      reason: ${{ steps.scope.outputs.reason }}",
        )
        self.assertNotEqual(old, current)
        early = old.index("      # On a queued main push, avoid an expensive build")
        early_end = old.index("  owner-dev-contract:", early)
        old = old[:early] + old[early_end:]
        publish = old.index("      - name: Publish verified OS media for independent Creator owner")
        late = old.index(
            '          freshness="$(python3 tools/ci/creator_owner_publish_freshness.py \\',
            publish,
        )
        late_end = old.index("          repo='ordaxsystems/ordax-os'", late)
        old = old[:late] + old[late_end:]
        base = self.commit(workflow=old, lock=VISUAL)
        head = self.commit(workflow=current, path="tools/ci/creator_owner_publish_freshness.py")
        self.assertTrue(impact.verified_creator_freshness_wiring_only(
            base, head, root=self.root))
        self.assertEqual(
            impact.classify(base, head, root=self.root, event="pull_request"),
            (False, "nonproducer-contract-only"),
        )
        self.assertEqual(
            impact.classify(base, head, root=self.root, event="push"),
            (False, "nonproducer-contract-only"),
        )
        # A changed publisher command, permissions, raw USB producer or unknown
        # extension cannot be smuggled through this exact governance proof.
        tampered = current.replace(
            'gh release upload "$tag"',
            'gh release upload untrusted-owner-media')
        self.assertNotEqual(current, tampered)
        bad = self.commit(workflow=tampered)
        self.assertFalse(impact.verified_creator_freshness_wiring_only(
            base, bad, root=self.root))
        self.assertTrue(impact.classify(base, bad, root=self.root)[0])
        mixed = self.commit(path="bootstrap/dev-base/ordax-main-watch")
        self.assertTrue(impact.classify(base, mixed, root=self.root)[0])

    def test_new_workflow_producer_step_forces_usb(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        base = self.commit(workflow, VISUAL)
        changed = workflow.replace("timeout-minutes: 360", "timeout-minutes: 365")
        self.assertNotEqual(workflow, changed)
        current = self.commit(changed)
        self.assertTrue(impact.classify(base, current, root=self.root)[0])

    def test_malformed_revisions_and_nonvisual_pin_fail_closed(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        current = self.commit(lock={**VISUAL, "source_commit": "b" * 40,
                                    "os_host_paths": ["system/entrypoint"]})
        self.assertTrue(impact.classify(base, current, root=self.root)[0])
        self.assertTrue(impact.classify("not-a-sha", current, root=self.root)[0])

    def test_desktop_and_web_client_owners_do_not_depend_on_usb_creator(self):
        base = self.commit(WORKFLOW.read_text(encoding="utf-8"), VISUAL)
        for path in (
            "system/adapters/desktop/space-create.mjs",
            "system/adapters/desktop/display-current-mode-host.mjs",
            "system/composition/web/account-session.mjs",
            "system/adapters/desktop/local-ai-package.mjs",
            "tools/windows-emulator/account-gateway.mjs",
            "system/contracts/space-create-port.mjs",
            "tests/test_space_create_bridge.mjs",
            "docs/contracts/build-autonomy.json",
            "docs/BUILD-AUTONOMY.md",
            "docs/CURRENT-STATE.md",
            "docs/DECISIONS.md",
            "docs/README.md",
            "docs/SPACES-AND-PROFILES.md",
            "README.md",
            "00-PLANOS-PRIORITARIOS/REGISTRY.md",
            "00-PLANOS-PRIORITARIOS/README.md",
            "00-PLANOS-PRIORITARIOS/ROADMAP.md",
            "00-PLANOS-PRIORITARIOS/plans/MODE-001-WEB-CLOUD-DEVICE-RUNTIME.md",
            "00-PLANOS-PRIORITARIOS/plans/FOOD-001-ORDAX-FOOD-PIZZA-PILOT.md",
            "00-PLANOS-PRIORITARIOS/plans/FAB-001-ORDAX-FABRICATION-3D-PRINTING-PILOT.md",
        ):
            with self.subTest(path=path):
                next_rev = self.commit(path=path)
                self.assertEqual(impact.classify(base, next_rev, root=self.root),
                                 (False, "nonproducer-contract-only"))
        for shared in (
            "system/composition/native/main.mjs",
            "system/adapters/native/space-selection.mjs",
            "system/adapters/web/spaces.mjs",
            "system/contracts/space-creation.mjs",
            "system/supervisor",
            "bootstrap/initramfs/build.py",
            "docs/contracts/unknown-new-owner.json",
        ):
            with self.subTest(shared=shared):
                next_rev = self.commit(path=shared)
                self.assertTrue(impact.classify(base, next_rev, root=self.root)[0])

    def test_intelligence_foundation_workflow_is_ci_only_but_native_source_is_not(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        intelligence = (ROOT / impact.INTELLIGENCE_WORKFLOW).read_text(encoding="utf-8")
        base = self.commit(
            workflow=workflow,
            lock=VISUAL,
            intelligence_workflow=intelligence,
        )
        changed_workflow = self.commit(
            intelligence_workflow=intelligence + "\n# CI-only metadata change\n"
        )
        self.assertEqual(
            impact.classify(base, changed_workflow, root=self.root),
            (False, "nonproducer-contract-only"),
        )
        native = self.commit(path="system/services/intelligence/native-service.mjs")
        self.assertTrue(impact.classify(changed_workflow, native, root=self.root)[0])

    def test_verified_detached_windows_source_cutover_skips_usb_without_bypassing_boot(self):
        """Exact owner migration, not an arbitrary workflow/Native code exemption."""
        trigger = impact.DESKTOP_TRIGGER_WORKFLOW
        distribution = impact.DESKTOP_DISTRIBUTION_CONTRACT
        old_trigger = "              workflows+=(surface-source-consumer.yml owner-surface-source.yml windows-desktop-dev.yml)"
        new_trigger = "              workflows+=(surface-source-consumer.yml owner-surface-source.yml)"
        before = "first\n" + old_trigger + "\nlast\n"
        original = (
            '{\n  "git_main_materializer": "tools/windows-desktop/dev-update.cjs",\n'
            '  "health_promotion_owner": "tools/windows-desktop/dev-update.cjs",\n'
            '  "application_relaunch_owner": "tools/windows-desktop/main.cjs"\n}\n'
        )
        for name, contents in ((trigger, before), (distribution, "".join(original)),
                               ("tools/windows-desktop/main.cjs", "old Electron bytes\n")):
            file = self.root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(contents, encoding="utf-8")
        base = self.commit()
        (self.root / trigger).write_text(before.replace(old_trigger, new_trigger), encoding="utf-8")
        dist = "".join(original)
        dist = dist.replace("tools/windows-desktop/dev-update.cjs",
                            "ordaxsystems/ordax-os/desktop/dev-update.cjs")
        dist = dist.replace("tools/windows-desktop/main.cjs",
                            "ordaxsystems/ordax-os/desktop/main.cjs")
        (self.root / distribution).write_text(dist, encoding="utf-8")
        migrated = self.commit(delete_path="tools/windows-desktop/main.cjs")
        self.assertEqual(impact.classify(base, migrated, root=self.root),
                         (False, "nonproducer-contract-only"))
        self.assertEqual(impact.classify(base, migrated, root=self.root, event="pull_request"),
                         (False, "nonproducer-contract-only"))
        # Extra workflow or distribution changes invalidate the exact proof.
        (self.root / trigger).write_text(before.replace(old_trigger, new_trigger) +
                                          "another: command\n", encoding="utf-8")
        invalid_workflow = self.commit()
        self.assertTrue(impact.classify(base, invalid_workflow, root=self.root)[0])
        (self.root / trigger).write_text(before.replace(old_trigger, new_trigger), encoding="utf-8")
        (self.root / distribution).write_text(dist + "\nextra", encoding="utf-8")
        invalid_distribution = self.commit()
        self.assertTrue(impact.classify(base, invalid_distribution, root=self.root)[0])
        # A changed or newly introduced Desktop implementation is not a deletion.
        (self.root / trigger).write_text(before.replace(old_trigger, new_trigger), encoding="utf-8")
        (self.root / distribution).write_text(dist, encoding="utf-8")
        changed_shell = self.commit(path="tools/windows-desktop/main.cjs")
        self.assertTrue(impact.classify(base, changed_shell, root=self.root)[0])
        # Actual boot and USB bytes always trigger Creator.
        actual_boot = self.commit(path="bootstrap/kernel/source.json")
        self.assertTrue(impact.classify(base, actual_boot, root=self.root)[0])

    def test_surface_impact_policy_does_not_rebuild_physical_usb(self):
        base = self.commit(path="docs/DEV-USB-GIT.md")
        policy = self.commit(path="tools/ci/independent_surface_impact.py")
        self.assertEqual(
            impact.classify(base, policy, root=self.root, event="push"),
            (False, "nonproducer-contract-only"),
        )
        roadmap = self.commit(path="docs/evidence/architecture-consolidation-history-2026-11-14.md")
        self.assertEqual(
            impact.classify(policy, roadmap, root=self.root, event="push"),
            (False, "nonproducer-contract-only"),
        )
        boot = self.commit(path="bootstrap/kernel/source.json")
        self.assertTrue(impact.classify(roadmap, boot, root=self.root, event="push")[0])

    def test_build_autonomy_has_no_creator_dependency_for_web_or_desktop(self):
        contract = json.loads((ROOT / "docs/contracts/build-autonomy.json").read_text(encoding="utf-8"))
        graph = contract["target_relationships"]
        independent = contract["client_build_independence"]
        for target in ("web-client", "desktop-client"):
            self.assertNotIn("creator", graph[target])
            self.assertNotIn("minimal-bootstrap", graph[target])
            self.assertNotIn("native-system-release", graph[target])
            self.assertFalse(independent[target]["requires_creator"])
            self.assertFalse(independent[target]["requires_usb_producer"])
        self.assertTrue(independent["shared_native_changes_require_usb_proof"])
        self.assertTrue(independent["unknown_owner_changes_fail_closed"])
        self.assertEqual(tuple(impact.CLIENT_ONLY_PREFIXES),
                         tuple(independent["client_only_source_prefixes"]))
        pull = contract["owner_dev_pull_ci"]
        self.assertEqual(pull["distribution_owner_ssot"],
                         "docs/contracts/distribution-profiles.json#profiles.owner-development")
        self.assertEqual(pull["pull_review_fast_path_scope"],
                         "tools/ci/creator_owner_impact.py#PULL_REVIEW_ONLY_PATHS")
        self.assertEqual(pull["pull_review_validation_owner"], "Owner Development Preflight")
        self.assertTrue(pull["pull_only_pull_request_skips_creator_usb_build"])
        self.assertFalse(pull["pull_source_change_on_main_preserves_creator_usb_publish"])
        self.assertEqual(
            pull["source_only_pull_paths"],
            ["system/surface/runtime/native_host_server.py"],
        )
        self.assertTrue(pull["source_only_runtime_updates_skip_creator_usb_build"])
        self.assertTrue(pull["mixed_boot_base_native_or_unknown_changes_require_full_usb_proof"])
        self.assertTrue(pull["manual_creator_usb_production_requires_full_proof"])
        self.assertFalse(pull["installed_git_updates_require_creator"])
        self.assertIn("docs/DEV-USB-GIT.md", impact.LIGHT_EXACT)

if __name__ == "__main__":
    unittest.main()

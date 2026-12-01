"""Alpine retirement: no executable producer or package resolver may return."""
from __future__ import annotations

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
RETIRED_FILES = (
    "bootstrap/base/alpine_core.py",
    "bootstrap/base/runtime_policy.py",
    "bootstrap/stable-base/build.py",
    "bootstrap/windows-compat-runtime/configure_probe.py",
    "bootstrap/windows-compat-runtime/discover_apk_content.py",
    "bootstrap/windows-compat-runtime/apk-content-lock.json",
    ".github/workflows/windows-compat-apk-content-discovery.yml",
    ".github/workflows/windows-compat-full-build-dependency-diagnostic.yml",
    ".github/workflows/windows-compat-wine-configure-proof.yml",
    ".github/workflows/windows-compat-wine-full-build-proof.yml",
)
FORBIDDEN_ACTIONS = ("apk add", "alpine-minirootfs", "dl-cdn.alpinelinux.org")


class AlpineRemovalBoundaryTests(unittest.TestCase):
    def test_retired_producers_and_apk_proofs_are_absent(self):
        for name in RETIRED_FILES:
            with self.subTest(name=name):
                self.assertFalse((ROOT / name).exists())

    def test_active_workflows_cannot_install_alpine_or_invoke_old_builder(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            text = path.read_text(encoding="utf-8")
            with self.subTest(workflow=path.name):
                self.assertFalse(any(action in text for action in FORBIDDEN_ACTIONS))
                self.assertNotIn("bootstrap/stable-base/build.py build", text)
                self.assertNotIn("bootstrap/stable-base/build.py verify", text)
                self.assertNotIn("bootstrap/windows-compat-runtime/configure_probe.py", text)

    def test_stable_rootfs_and_compliance_are_bound_only_to_buildroot(self):
        stable = json.loads((ROOT / "bootstrap/stable-base/source.json").read_text(encoding="utf-8"))
        self.assertNotIn("alpine", stable)
        self.assertNotIn("apk_package_lock", stable)
        self.assertEqual(stable["base_producer"]["profile"], "stable-mvp")
        self.assertEqual(stable["base_producer"]["entrypoint"], "bootstrap/independent-base/build.py")
        self.assertFalse(stable["base_producer"]["physical_artifact_authorized"])
        self.assertFalse(stable["base_producer"]["package_manager_in_runtime_allowed"])
        inputs = json.loads((ROOT / "platform/compliance/declared-inputs.json").read_text(encoding="utf-8"))["inputs"]
        self.assertFalse(any(item["id"].startswith("alpine-") for item in inputs))

    def test_runtime_and_local_ai_do_not_restore_apk(self):
        runtime = (ROOT / "bootstrap/surface-runtime/source.json").read_text(encoding="utf-8")
        self.assertIn('"package_manager_in_runtime_allowed": false', runtime)
        self.assertNotIn('"apk_package_lock"', runtime)
        ai = (ROOT / ".github/workflows/local-ai-runtime-candidate.yml").read_text(encoding="utf-8")
        self.assertNotIn("sudo chroot", ai)
        self.assertIn("LOCAL_AI_REAL_INFERENCE=PASS", ai)
        self.assertIn("LOCAL_AI_UNAUTHENTICATED_COMPLETION=DENIED", ai)

    def test_future_image_proposal_does_not_reintroduce_alpine_or_package_install(self):
        proposal = (ROOT / "docs/proposals/ORDAX-OS-OFFICIAL-IMAGE-AND-RUFUS.md").read_text(encoding="utf-8")
        self.assertIn("imagem oficial completa", proposal.lower())
        self.assertIn("Rufus", proposal)
        self.assertNotIn("apk add", proposal)
        self.assertFalse((ROOT / ".github/workflows/first-physical-usb-payload.yml").exists())


if __name__ == "__main__":
    unittest.main()

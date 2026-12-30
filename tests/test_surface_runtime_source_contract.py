"""Canonical Surface Buildroot contract: no second package-based producer."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
OWNER = ROOT / "bootstrap/surface-runtime"
SRC = OWNER / "source.json"
BUILD = OWNER / "build.py"
PROFILE = OWNER / "configs/ordax_surface_defconfig"
PREPARE = OWNER / "prepare_config.py"
LAUNCHER = ROOT / "system/surface/bin/ordax-surface"

class SurfaceRuntimeSourceContractTests(unittest.TestCase):
    def test_one_canonical_buildroot_source(self):
        contract=json.loads(SRC.read_text())
        self.assertEqual(contract["$schema"], "prototype-ordax.surface-runtime-source/1")
        self.assertEqual(contract["status"], "candidate-not-promotable")
        self.assertEqual(contract["buildroot_source_contract"], "bootstrap/independent-base/source.json")
        self.assertEqual(contract["kernel_source_contract"], "bootstrap/kernel/source.json")
        self.assertEqual(contract["architecture"], "x86_64")
        self.assertEqual(contract["libc"], "musl")
        self.assertTrue(contract["first_boot_offline_required"])
        self.assertFalse(contract["network_package_install_during_boot_allowed"])
        self.assertFalse(contract["package_manager_in_runtime_allowed"])
        self.assertFalse(contract["artifact"]["physical_artifact_authorized"])
        self.assertFalse(contract["artifact"]["stable_promotion_authorized"])
        self.assertFalse((ROOT/"bootstrap/independent-surface-runtime").exists())

    def test_canonical_runtime_abi_is_one_immutable_erofs(self):
        contract=json.loads(SRC.read_text())
        self.assertEqual(contract["artifact"]["name"], "native-surface-runtime.erofs")
        self.assertEqual(contract["artifact"]["filesystem"], "erofs")
        self.assertEqual(contract["artifact"]["compression"], "lz4hc")
        self.assertEqual(contract["artifact"]["max_pcluster_bytes"], 65536)
        self.assertEqual(contract["artifact"]["label"], "ORDAX-SURFACE")
        required=set(contract["required_runtime_paths"])
        self.assertTrue({"usr/bin/cage","usr/bin/python3","usr/bin/pipewire","usr/bin/wireplumber","usr/bin/grim"}.issubset(required))
        # Lean profile: no X11. GStreamer is back for browser video
        # (2026-12-27).
        self.assertNotIn("usr/bin/Xwayland", required)
        self.assertIn("usr/lib/gstreamer-1.0/libgstlibav.so", required)
        forbidden=set(contract["forbidden_runtime_paths"])
        self.assertTrue({"sbin/apk","lib/apk","etc/apk","etc/alpine-release"}.issubset(forbidden))
        self.assertFalse(required & forbidden)

    def test_old_alpine_producer_and_discovery_are_absent(self):
        self.assertTrue(BUILD.is_file())
        self.assertTrue(PREPARE.is_file())
        self.assertTrue(PROFILE.is_file())
        self.assertFalse((OWNER/"discover_lock.py").exists())
        self.assertFalse((OWNER/"package_config.py").exists())
        self.assertFalse((ROOT/".github/workflows/surface-runtime-lock-discovery.yml").exists())
        build=BUILD.read_text()
        self.assertIn("mkfs.erofs",build)
        self.assertIn("verify_build_config",build)
        self.assertNotIn("alpine_core",build)
        self.assertNotIn("apk add",build)
        self.assertNotIn("proot_rootfs",build)
        launcher=LAUNCHER.read_text()
        self.assertNotIn("run_bounded_apk",launcher)
        self.assertNotIn("/sbin/apk",launcher)

    def test_native_and_portable_consumers_verify_the_same_surface_builder(self):
        proof = (ROOT / ".github/workflows/portable-v2-qemu-boot-proof.yml").read_text()
        surface = (ROOT / ".github/workflows/independent-surface-runtime.yml").read_text()
        release = (ROOT / ".github/workflows/dev-base-channel.yml").read_text()
        self.assertIn("uses: ./.github/actions/prepare-verified-surface", proof)
        attempt = (ROOT / ".github/workflows/surface-compile-attempt.yml").read_text()
        # Every producer job builds and verifies through the one canonical
        # builder; assert that mechanism, not a comment describing it (the
        # no-barriers wave reworded the comment and this test went red while
        # the contract itself never changed).
        for workflow in (surface, attempt):
            self.assertIn("bootstrap/surface-runtime/build.py build", workflow)
            self.assertIn("bootstrap/surface-runtime/build.py verify", workflow)
        # The release pipeline no longer compiles: it verifies what it reuses.
        self.assertNotIn("bootstrap/surface-runtime/build.py build", release)
        self.assertIn("bootstrap/surface-runtime/build.py verify", release)
        self.assertIn("uses: ./.github/workflows/surface-compile-attempt.yml", release)
        # Sharing the producer means sharing the exact concurrency group, so
        # the release pipeline and the Independent Surface proof serialize on
        # main instead of compiling the same EROFS twice in parallel.
        group = "group: ordax-surface-producer-${{ github.event.pull_request.number || github.ref }}"
        self.assertIn(group, surface)
        self.assertIn(group, release)
        self.assertIn(group, attempt)
        self.assertFalse((ROOT / ".github/workflows/creator-owner-dev-git.yml").exists())


if __name__ == "__main__":
    unittest.main()

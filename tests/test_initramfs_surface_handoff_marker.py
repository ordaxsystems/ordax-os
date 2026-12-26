"""The initramfs says VERIFIED only for a runtime it really verified.

Runs the real shell of bootstrap/initramfs/root/init, from the pin/hash
stage to the marker, over a disposable tree. Only absolute prefixes and
the privileged mount are replaced.
"""
import hashlib
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
INIT = (ROOT / "bootstrap/initramfs/root/init").read_text(encoding="utf-8")
VERIFIED = "ORDAX_SURFACE_RUNTIME_HANDOFF=VERIFIED"
DEGRADED = "ORDAX_SURFACE_RUNTIME_HANDOFF=DEGRADED reason="
IMAGE = b"erofs runtime bytes"
OFFLINE = "state/ordax/runtime/native-surface/offline"

START = "    SURFACE_RUNTIME_IMAGE=/state/"
END = "    ORDAX_DISTRIBUTION_PROFILE=owner-development\n"


def _prove_boot():
    spec = importlib.util.spec_from_file_location(
        "ordax_prove_boot_handoff", ROOT / "tools/owner-usb-dev-image/prove_boot.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SurfaceHandoffMarkerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.offline = self.root / OFFLINE
        self.offline.mkdir(parents=True)
        (self.root / "run").mkdir()
        (self.root / "sbin").mkdir()
        self.image = self.offline / "native-surface-runtime.erofs"
        self.pin = self.offline / "owner-surface-runtime.sha256"
        self.write_mount_helper(0)

    def write_mount_helper(self, status):
        helper = self.root / "sbin/ordax-portable-mount"
        helper.write_text(f"#!/bin/sh\nexit {status}\n", encoding="utf-8")
        helper.chmod(0o755)

    def seed(self, pin=None):
        self.image.write_bytes(IMAGE)
        digest = hashlib.sha256(IMAGE).hexdigest() if pin is None else pin
        self.pin.write_text(f"{digest}  runtime\n", encoding="utf-8")

    def handoff(self):
        self.assertEqual(INIT.count(START), 1)
        block = START + INIT.split(START, 1)[1].split(END, 1)[0]
        block = block.replace("/bin/busybox ", "")
        block = re.sub(r"(?<![\w}])/(?=(?:state|run|sbin)\b)", f"{self.root}/", block)
        script = (
            "set -eu\nSPLASH_MODE=1\nBOOT_TIMING_FILE=/dev/null\n"
            "say() { printf '%s\\n' \"$*\"; }\n"
            "boot_timing_mark() { :; }\nmount() { :; }\n" + block)
        result = subprocess.run(["/bin/sh", "-c", script], text=True,
                                capture_output=True, timeout=30, env=dict(os.environ))
        # Degraded or not, this stage never stops the boot.
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def assertDegraded(self, output, reason):
        self.assertIn(DEGRADED + reason, output)
        self.assertNotIn(VERIFIED, output)

    def test_matching_pin_is_verified_on_miss_and_on_cache_hit(self):
        self.seed()
        for _ in ("miss", "hit"):
            output = self.handoff()
            self.assertIn(VERIFIED, output)
            self.assertNotIn("DEGRADED", output)

    def test_missing_runtime(self):
        self.assertDegraded(self.handoff(), "runtime-missing")

    def test_missing_mount_helper(self):
        self.seed()
        (self.root / "sbin/ordax-portable-mount").unlink()
        self.assertDegraded(self.handoff(), "mount-helper-missing")

    def test_divergent_and_absent_pin(self):
        self.seed(pin="0" * 64)
        self.assertDegraded(self.handoff(), "pin-mismatch")
        self.seed()
        self.pin.unlink()
        (self.offline / ".erofs-verify-cache").unlink()
        self.assertDegraded(self.handoff(), "pin-mismatch")

    def test_failed_mount(self):
        self.seed()
        self.write_mount_helper(1)
        self.assertDegraded(self.handoff(), "mount-failed")

    def test_boot_proof_rejects_a_degraded_handoff(self):
        checks = _prove_boot().required_checks
        self.assertTrue(checks(VERIFIED, "a" * 40)["surface_runtime_handoff_verified"])
        self.assertFalse(checks(DEGRADED + "pin-mismatch", "a" * 40)
                         ["surface_runtime_handoff_verified"])


if __name__ == "__main__":
    unittest.main()

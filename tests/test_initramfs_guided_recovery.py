"""Guided recovery embedded in the fixed initramfs (issue #2005).

When the ORDAX ext4 cannot even be probed or mounted read-only, PID 1
lands in rescue() and the partition copy of the guided flow is
unreachable by definition. The initramfs builder therefore installs
the one canonical flow source (bootstrap/recovery/guided-recovery)
into the fixed archive as /sbin/ordax-guided-recovery, and rescue()
invokes that embedded copy. These tests pin the source contract, the
builder wiring, the PID 1 preference order, and -- functionally --
that the embedded copy completes the whole state machine while the
damaged root is an empty, unmounted mountpoint, while still failing
closed at the diagnosis state when the release agent (deliberately
not embedded; it keeps its own pinned delivery boundary on the
partition) is unreachable.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = json.loads(
    (ROOT / "bootstrap/initramfs/source.json").read_text(encoding="utf-8"))
BUILDER_PATH = ROOT / "bootstrap/initramfs/build.py"
BUILDER = BUILDER_PATH.read_text(encoding="utf-8")
INIT = (ROOT / "bootstrap/initramfs/root/init").read_text(encoding="utf-8")
FLOW_SOURCE = ROOT / "bootstrap/recovery/guided-recovery"
EMBEDDED_RUNTIME_PATH = "/sbin/ordax-guided-recovery"

COMMIT = "b" * 40
DEVICE_BYTES = b"ORDAX-UNREADABLE-ROOT" * 2048
ENVELOPE_BYTES = b'{"signed":"envelope"}\n'

AGENT_STUB = """#!/bin/sh
# Stub of ordax-release-agent: records argv, materializes a fake
# release tree from the bundle envelope unless STUB_AGENT_FAIL=1.
printf '%s\\n' "$*" >>"$STUB_AGENT_LOG"
case "${STUB_AGENT_FAIL:-0}" in
    1) exit 3 ;;
esac
root=""
bundle=""
commit=""
while test $# -gt 0; do
    case "$1" in
        --root) root=$2; shift 2 ;;
        --local-bundle) bundle=$2; shift 2 ;;
        --expected-commit) commit=$2; shift 2 ;;
        *) shift ;;
    esac
done
mkdir -p "$root/releases/$commit"
cp "$bundle/release-envelope.json" "$root/releases/$commit/release-envelope.json"
printf '%s\\n' '{}' >"$root/releases/$commit/release-manifest.json"
exit 0
"""

DIAGNOSE_STUB = """#!/bin/sh
printf '%s\\n' "diagnose: ext4 unreadable (read-only evidence)"
exit 0
"""


class InitramfsGuidedRecoveryContractTests(unittest.TestCase):
    def test_contract_installs_the_canonical_flow_source(self):
        guided = CONTRACT["guided_recovery"]
        self.assertEqual(guided["source"], "bootstrap/recovery/guided-recovery")
        self.assertEqual(guided["runtime_path"], EMBEDDED_RUNTIME_PATH)
        self.assertEqual(guided["cmdline_token"], "ordax.recovery=guided")
        self.assertEqual(
            guided["partition_path"], "/ordax/bootstrap/recovery/guided-recovery")
        # The release agent keeps its own delivery boundary on the
        # ORDAX partition; embedding it in the fixed archive would
        # freeze a separately refreshed binary into the boot image.
        self.assertFalse(guided["release_agent_embedded"])
        self.assertTrue(guided["backup_dd_applet"])
        self.assertFalse(guided["network_inside_fixed_initramfs"])
        self.assertFalse(guided["physical_write_authorized"])
        self.assertTrue(FLOW_SOURCE.is_file())

    def test_builder_installs_embedded_copy_and_dd_applet(self):
        self.assertIn("def guided_recovery_source_path()", BUILDER)
        self.assertIn(
            'guided_recovery_install = rootfs / "sbin" / "ordax-guided-recovery"',
            BUILDER,
        )
        self.assertIn("shutil.copy2(guided_recovery_source, guided_recovery_install)", BUILDER)
        self.assertIn('"guided_recovery": {', BUILDER)
        # The flow's backup stage invokes dd; without the applet the
        # embedded copy could never pass backup-verificado in-capsule.
        self.assertIn('"dd"', BUILDER)
        self.assertIn('"CONFIG_DD": "y"', BUILDER)

    def test_builder_check_accepts_the_guided_recovery_contract(self):
        result = subprocess.run(
            [sys.executable, str(BUILDER_PATH), "check"],
            check=False, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        guided = report["guided_recovery"]
        self.assertEqual(guided["source"], "bootstrap/recovery/guided-recovery")
        self.assertEqual(guided["runtime_path"], EMBEDDED_RUNTIME_PATH)
        self.assertFalse(guided["release_agent_embedded"])
        expected = hashlib.sha256(FLOW_SOURCE.read_bytes()).hexdigest()
        self.assertEqual(guided["source_sha256"], expected)

    def test_rescue_prefers_the_embedded_copy(self):
        self.assertIn(
            "GUIDED_RECOVERY_EMBEDDED_PATH=/sbin/ordax-guided-recovery", INIT)
        rescue = INIT.split("rescue() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('test -x "$GUIDED_RECOVERY_EMBEDDED_PATH"', rescue)
        self.assertLess(
            rescue.index("GUIDED_RECOVERY_EMBEDDED_PATH"),
            rescue.index('test -x "$GUIDED_RECOVERY_PATH"'),
        )
        self.assertIn('"$guided_tool"', rescue)
        # PID 1 provisions the one input it knows first-hand.
        self.assertIn("ORDAX_GR_DEVICE=$ORDAX_DEVICE", rescue)
        # The failure stays named when neither copy is reachable.
        self.assertIn("recuperacao guiada indisponivel", rescue)
        self.assertNotIn("e2fsck", rescue.lower())


class EmbeddedGuidedRecoveryFunctionalTests(unittest.TestCase):
    """Run the embedded copy the way rescue() reaches it: the damaged
    root is an empty directory (the ext4 never mounted), so nothing
    under it -- including the partition copy of the flow -- exists."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        # Fake fixed-initramfs root: only the embedded copy exists.
        self.sbin = base / "sbin"
        self.sbin.mkdir()
        self.embedded = self.sbin / "ordax-guided-recovery"
        self.embedded.write_bytes(FLOW_SOURCE.read_bytes())
        self.embedded.chmod(0o755)
        # The damaged partition: a device stand-in and an EMPTY
        # mountpoint (the ext4 is unreadable and never mounted).
        self.device = base / "damaged-partition"
        self.device.write_bytes(DEVICE_BYTES)
        self.root = base / "ordax"
        self.root.mkdir()
        # Operator-carried field media: bundle, agent, trust,
        # diagnostics and the backup target all live outside the
        # damaged root, per the flow's ORDAX_GR_* contract.
        self.media = base / "field-media"
        self.media.mkdir()
        self.backup = self.media / "backup"
        self.backup.mkdir()
        self.bundle = self.media / "bundle"
        self.bundle.mkdir()
        (self.bundle / "release-envelope.json").write_bytes(ENVELOPE_BYTES)
        self.agent_log = self.media / "agent-calls.log"
        self.agent = self._install("ordax-release-agent", AGENT_STUB)
        self.diagnose = self._install("ordax-diagnose", DIAGNOSE_STUB)
        self.trust = self.media / "release-ed25519.json"
        self.trust.write_text("{}\n", encoding="utf-8")
        self.consent = self.media / "consent.txt"
        self.consent.write_text(f"RESTAURAR {COMMIT}\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _install(self, name, text):
        path = self.media / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        return path

    def _env(self, **overrides):
        env = os.environ.copy()
        env.update({
            # What PID 1 provisions in rescue(): the discovered
            # damaged device. Everything else is the operator's
            # ORDAX_GR_* contract, satisfied from field media here.
            "ORDAX_GR_DEVICE": str(self.device),
            "ORDAX_GR_REQUIRE_DEVICE": "0",
            "ORDAX_GR_ROOT": str(self.root),
            "ORDAX_GR_BACKUP_DIR": str(self.backup),
            "ORDAX_GR_BUNDLE_DIR": str(self.bundle),
            "ORDAX_GR_EXPECTED_COMMIT": COMMIT,
            "ORDAX_GR_AGENT": str(self.agent),
            "ORDAX_GR_TRUST": str(self.trust),
            "ORDAX_GR_DIAGNOSE": str(self.diagnose),
            "ORDAX_GR_CONSENT_FILE": str(self.consent),
            "STUB_AGENT_LOG": str(self.agent_log),
        })
        env.update(overrides)
        return env

    def _run_embedded(self, **overrides):
        return subprocess.run(
            ["sh", str(self.embedded)], env=self._env(**overrides),
            text=True, capture_output=True, timeout=60,
        )

    def test_embedded_flow_completes_with_unreadable_root(self):
        proc = self._run_embedded()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        audit = (self.backup / "guided-recovery-audit.log").read_text(
            encoding="utf-8")
        states = ["detectado", "diagnosticado", "backup-verificado",
                  "consentido", "materializado", "readback-ok"]
        positions = [audit.index(f"state={name}") for name in states]
        self.assertEqual(positions, sorted(positions))
        backup_img = self.backup / "ordax-root-backup.img"
        self.assertEqual(backup_img.read_bytes(), DEVICE_BYTES)
        release = self.backup / "materialized" / "releases" / COMMIT
        self.assertEqual(
            (release / "release-envelope.json").read_bytes(), ENVELOPE_BYTES)
        # The damaged device is byte-identical afterwards and the
        # unmounted root gained nothing.
        self.assertEqual(self.device.read_bytes(), DEVICE_BYTES)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_unreachable_agent_fails_closed_before_backup(self):
        missing = Path(self._tmp.name) / "no-agent-here"
        proc = self._run_embedded(ORDAX_GR_AGENT=str(missing))
        self.assertEqual(proc.returncode, 11, proc.stderr)
        self.assertFalse((self.backup / "ordax-root-backup.img").exists())
        self.assertFalse((self.backup / "materialized").exists())
        self.assertEqual(self.device.read_bytes(), DEVICE_BYTES)


if __name__ == "__main__":
    unittest.main()

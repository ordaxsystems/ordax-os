"""Guided recovery state machine (issue #2005): fail-closed gates.

The flow must never write without a hash-verified backup AND an
explicit audited consent, must materialize exclusively through the
canonical release agent with --local-bundle, and must abort before
touching the materialization root when the package is invalid.
All effects are exercised with disposable stub commands; no device
I/O and no network happen here.
"""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "bootstrap/recovery/guided-recovery"
ENTRYPOINT = ROOT / "bootstrap/recovery/entrypoint"
INIT = ROOT / "bootstrap/initramfs/root/init"
SOURCE = SCRIPT.read_text(encoding="utf-8")

COMMIT = "a" * 40
DEVICE_BYTES = b"ORDAX-DAMAGED-ROOT" * 4096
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
printf '%s\\n' "diagnose: root probe failed (read-only evidence)"
case "${STUB_DIAG_FAIL:-0}" in
    1) exit 2 ;;
esac
exit 0
"""

DD_FAIL_STUB = """#!/bin/sh
exit 1
"""


class GuidedRecoveryFlowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.device = base / "device.img"
        self.device.write_bytes(DEVICE_BYTES)
        self.root = base / "ordax"
        self.root.mkdir()
        self.backup = base / "backup-media"
        self.backup.mkdir()
        self.bundle = base / "bundle"
        self.bundle.mkdir()
        (self.bundle / "release-envelope.json").write_bytes(ENVELOPE_BYTES)
        self.bin = base / "bin"
        self.bin.mkdir()
        self.agent_log = base / "agent-calls.log"
        self.agent = self._install("ordax-release-agent", AGENT_STUB)
        self.diagnose = self._install("ordax-diagnose", DIAGNOSE_STUB)
        self.trust = base / "release-ed25519.json"
        self.trust.write_text("{}\n", encoding="utf-8")
        self.consent = base / "consent.txt"
        self.consent.write_text(f"RESTAURAR {COMMIT}\n", encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _install(self, name, text):
        path = self.bin / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
        return path

    def _env(self, **overrides):
        env = os.environ.copy()
        env.update({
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

    def _run(self, **overrides):
        return subprocess.run(
            ["sh", str(SCRIPT)], env=self._env(**overrides),
            text=True, capture_output=True, timeout=60,
        )

    def _agent_calls(self):
        if not self.agent_log.exists():
            return ""
        return self.agent_log.read_text(encoding="utf-8")

    def _audit(self):
        log = self.backup / "guided-recovery-audit.log"
        return log.read_text(encoding="utf-8") if log.exists() else ""

    def test_script_parses(self):
        subprocess.run(["sh", "-n", str(SCRIPT)], check=True)

    def test_happy_path_reaches_readback_ok_in_order(self):
        proc = self._run()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        audit = self._audit()
        states = ["detectado", "diagnosticado", "backup-verificado",
                  "consentido", "materializado", "readback-ok"]
        positions = [audit.index(f"state={name}") for name in states]
        self.assertEqual(positions, sorted(positions))
        backup_img = self.backup / "ordax-root-backup.img"
        self.assertEqual(backup_img.read_bytes(), DEVICE_BYTES)
        expected = hashlib.sha256(DEVICE_BYTES).hexdigest()
        self.assertIn(f"sha256={expected}", audit)
        calls = self._agent_calls()
        self.assertEqual(calls.count("--local-bundle"), 1)
        self.assertIn(f"--expected-commit {COMMIT}", calls)
        release = self.backup / "materialized" / "releases" / COMMIT
        self.assertEqual(
            (release / "release-envelope.json").read_bytes(), ENVELOPE_BYTES)
        # The damaged device is byte-identical afterwards.
        self.assertEqual(self.device.read_bytes(), DEVICE_BYTES)

    def test_no_consent_means_no_materialization(self):
        self.consent.write_text("pode restaurar\n", encoding="utf-8")
        proc = self._run()
        self.assertEqual(proc.returncode, 13, proc.stderr)
        self.assertEqual(self._agent_calls(), "")
        self.assertFalse((self.backup / "materialized").exists())
        # The verified backup still happened before the consent gate.
        self.assertTrue((self.backup / "ordax-root-backup.img").exists())

    def test_missing_consent_input_means_no_materialization(self):
        self.consent.unlink()
        proc = self._run()
        self.assertEqual(proc.returncode, 13, proc.stderr)
        self.assertEqual(self._agent_calls(), "")
        self.assertFalse((self.backup / "materialized").exists())

    def test_invalid_package_aborts_before_touching_destination(self):
        proc = self._run(STUB_AGENT_FAIL="1")
        self.assertEqual(proc.returncode, 14, proc.stderr)
        self.assertIn("--local-bundle", self._agent_calls())
        self.assertFalse(
            (self.backup / "materialized" / "releases").exists())
        self.assertEqual(self.device.read_bytes(), DEVICE_BYTES)

    def test_failed_backup_blocks_everything_downstream(self):
        dd_fail = self._install("dd-fail", DD_FAIL_STUB)
        proc = self._run(ORDAX_GR_DD=str(dd_fail))
        self.assertEqual(proc.returncode, 12, proc.stderr)
        self.assertEqual(self._agent_calls(), "")
        self.assertFalse((self.backup / "materialized").exists())

    def test_failed_diagnosis_blocks_backup(self):
        proc = self._run(STUB_DIAG_FAIL="1")
        self.assertEqual(proc.returncode, 11, proc.stderr)
        self.assertFalse((self.backup / "ordax-root-backup.img").exists())
        self.assertEqual(self._agent_calls(), "")

    def test_backup_inside_damaged_root_is_refused(self):
        inside = self.root / "backup"
        inside.mkdir()
        proc = self._run(ORDAX_GR_BACKUP_DIR=str(inside))
        self.assertEqual(proc.returncode, 10, proc.stderr)
        self.assertEqual(self._agent_calls(), "")

    def test_flow_uses_only_local_bundle_materialization(self):
        self.assertIn("--local-bundle", SOURCE)
        self.assertNotIn("activate-exact", SOURCE)
        self.assertNotIn(" install ", SOURCE)
        self.assertNotIn("--envelope-url", SOURCE)

    def test_entrypoint_hook_is_opt_in_and_before_shell(self):
        source = ENTRYPOINT.read_text(encoding="utf-8")
        self.assertIn("ORDAX_GUIDED_RECOVERY", source)
        self.assertIn("/ordax/bootstrap/recovery/guided-recovery", source)
        self.assertLess(source.index("guided-recovery"),
                        source.index("setsid -c sh"))

    def test_initramfs_forwards_guided_token_and_rescue_names_failure(self):
        source = INIT.read_text(encoding="utf-8")
        self.assertIn("ordax.recovery=guided", source)
        self.assertIn("ORDAX_GUIDED_RECOVERY=1", source)
        self.assertIn("recuperacao guiada indisponivel", source)
        self.assertNotIn("fsck", source.lower())


if __name__ == "__main__":
    unittest.main()

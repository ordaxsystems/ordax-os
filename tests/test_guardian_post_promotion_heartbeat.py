#!/usr/bin/env python3
"""End-to-end proof of the post-promotion confirmation evidence chain.

The Guardian entrypoint owns the base heartbeat. A promoted current
entry boots counted with slot identity but no candidate identity, so
before this wiring the Guardian published no heartbeat for the very
boot that had to confirm the promotion, and confirm.py could only fail
closed. These tests extract the real heartbeat functions from
system/entrypoint and run them against fixtures (with the busybox
prefix stripped and the runtime source resolver doubled: on device both
resolve to the running release), then feed the produced heartbeat to
the real confirm.py:

- a healthy counted boot produces a valid same-boot heartbeat and
  confirm.py confirms, restoring the plain entry byte-for-byte;
- a trial boot (candidate identity present) may produce its candidate
  heartbeat, but confirm.py still refuses to confirm it;
- a counted boot whose durable record does not verify (wrong slot, or
  no record at all) produces no heartbeat, so nothing can confirm.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = ROOT / "system" / "entrypoint"
CONFIRM_MODULE = ROOT / "bootstrap" / "base-update" / "confirm.py"
PROMOTE_MODULE = ROOT / "bootstrap" / "base-update" / "promote.py"

RELEASE_SHA = "a" * 40
CANDIDATE_SHA = "c" * 40
SOURCE_SHA = "b" * 40
BOOT_ID = "0123456789abcdef0123456789abcdef"
PROMOTION_BOOT_ID = "fedcba9876543210fedcba9876543210"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


confirm = load_module("ordax_guardian_chain_confirm", CONFIRM_MODULE)
promote = load_module("ordax_guardian_chain_promote", PROMOTE_MODULE)


def extract_function(text: str, name: str) -> str:
    body = text.split(name + "() {", 1)[1].split("\n}", 1)[0]
    return name + "() {" + body + "\n}"


class GuardianPostPromotionHeartbeatTests(unittest.TestCase):
    def setUp(self):
        self.entrypoint_text = ENTRYPOINT.read_text(encoding="utf-8")

    def fixture(self, root: Path, *, with_record=True, record_slot="b"):
        state = root / "state"
        run = root / "run"
        (state / "base-update").mkdir(parents=True)
        run.mkdir(parents=True)
        record = None
        if with_record:
            state.mkdir(exist_ok=True)
            temporary, target = promote.prepare_active_record(
                state,
                RELEASE_SHA,
                record_slot,
                "a" if record_slot == "b" else "b",
                PROMOTION_BOOT_ID,
            )
            self.assertTrue(promote.finalize_active_record(temporary, target))
            record = json.loads(target.read_text(encoding="utf-8"))
        (run / "base-boot-id").write_text(BOOT_ID + "\n", encoding="utf-8")

        esp = root / "esp"
        entries = esp / "loader" / "entries"
        entries.mkdir(parents=True)
        counted = entries / "ordax+03-00.conf"
        counted.write_bytes(promote.entry_payload("OrdaX", "b", "normal"))
        (entries / "ordax-recovery.conf").write_bytes(
            promote.entry_payload("OrdaX - Recuperacao", "a", "recovery")
        )
        plain = entries / "ordax.conf"
        return state, run, esp, record, plain, counted

    def run_heartbeat(self, root: Path, cmdline_text: str):
        state = root / "state"
        run = root / "run"
        cmdline = root / "cmdline"
        cmdline.write_text(cmdline_text, encoding="utf-8")
        functions = "\n".join(
            extract_function(self.entrypoint_text, name)
            for name in (
                "is_sha",
                "cmdline_value",
                "promoted_base_release_sha",
                "write_base_update_heartbeat",
            )
        )
        # On device every helper below is a busybox applet; the used
        # applets (cat, sed, stat, tr, mkdir, mv) behave identically in
        # their coreutils form for the operations these functions use.
        functions = functions.replace("/bin/busybox ", "")
        harness = "\n".join(
            [
                "GUARDIAN_LOG=" + str(run / "guardian.log"),
                "BASE_UPDATE_STATE_DIR=" + str(state / "base-update"),
                "BASE_HEARTBEAT_FILE=$BASE_UPDATE_STATE_DIR/base-heartbeat.json",
                "BASE_BOOT_ID_FILE=" + str(run / "base-boot-id"),
                "BASE_ACTIVE_RECORD_FILE=" + str(state / "base" / "active-slot.json"),
                "CMDLINE_FILE=" + str(cmdline),
                "log() { printf '%s\\n' \"$*\" >>\"$GUARDIAN_LOG\"; }",
                "runtime_source_sha() { printf '%s' '" + SOURCE_SHA + "'; }",
                functions,
                "write_base_update_heartbeat",
                "",
            ]
        )
        script = root / "heartbeat-harness.sh"
        script.write_text(harness, encoding="utf-8")
        completed = subprocess.run(
            ["sh", str(script)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        heartbeat_file = state / "base-update" / "base-heartbeat.json"
        if not heartbeat_file.exists():
            return None
        return json.loads(heartbeat_file.read_text(encoding="utf-8"))

    def surface_heartbeat(self):
        return {
            "sourceSha": SOURCE_SHA,
            "bootId": BOOT_ID,
            "observedEpoch": 1,
        }

    def test_healthy_counted_boot_heartbeat_confirms(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _state, _run, esp, record, plain, counted = self.fixture(root)
            cmdline = "console=tty0 ordax.mode=normal ordax.base_slot=b"

            heartbeat = self.run_heartbeat(root, cmdline)

            self.assertIsNotNone(heartbeat)
            self.assertEqual(heartbeat["candidateSha"], RELEASE_SHA)
            self.assertEqual(heartbeat["sourceSha"], SOURCE_SHA)
            self.assertEqual(heartbeat["slot"], "b")
            self.assertEqual(heartbeat["bootId"], BOOT_ID)

            proof = confirm.evaluate_confirmation(
                cmdline=cmdline,
                boot_id=BOOT_ID,
                base_heartbeat=heartbeat,
                surface_heartbeat=self.surface_heartbeat(),
                active_record=record,
            )
            payload = counted.read_bytes()
            result = confirm.confirm_promotion(
                esp_root=esp, confirmation=proof
            )

            self.assertTrue(result["confirmed"])
            self.assertFalse(counted.exists())
            self.assertEqual(plain.read_bytes(), payload)

    def test_trial_boot_heartbeat_never_confirms(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _state, _run, esp, record, plain, counted = self.fixture(root)
            cmdline = (
                "console=tty0 ordax.mode=normal ordax.base_slot=b"
                f" ordax.base_candidate={CANDIDATE_SHA}"
            )

            heartbeat = self.run_heartbeat(root, cmdline)

            # The candidate branch still publishes its own heartbeat;
            # confirmation is what must refuse a trial boot.
            self.assertIsNotNone(heartbeat)
            self.assertEqual(heartbeat["candidateSha"], CANDIDATE_SHA)
            before = counted.read_bytes()
            with self.assertRaises(confirm.ConfirmationError):
                confirm.evaluate_confirmation(
                    cmdline=cmdline,
                    boot_id=BOOT_ID,
                    base_heartbeat=heartbeat,
                    surface_heartbeat=self.surface_heartbeat(),
                    active_record=record,
                )
            self.assertEqual(counted.read_bytes(), before)
            self.assertFalse(plain.exists())

    def test_record_for_another_slot_publishes_no_heartbeat(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            state, _run, _esp, _record, _plain, _counted = self.fixture(
                root, record_slot="a"
            )
            heartbeat_file = state / "base-update" / "base-heartbeat.json"
            heartbeat_file.write_text('{"stale":true}\n', encoding="utf-8")

            heartbeat = self.run_heartbeat(
                root, "console=tty0 ordax.mode=normal ordax.base_slot=b"
            )

            self.assertIsNone(heartbeat)
            self.assertFalse(heartbeat_file.exists())

    def test_counted_boot_without_record_publishes_no_heartbeat(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.fixture(root, with_record=False)

            heartbeat = self.run_heartbeat(
                root, "console=tty0 ordax.mode=normal ordax.base_slot=b"
            )

            self.assertIsNone(heartbeat)

    def test_candidate_boot_needs_no_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.fixture(root, with_record=False)

            heartbeat = self.run_heartbeat(
                root,
                "console=tty0 ordax.mode=normal ordax.base_slot=b"
                f" ordax.base_candidate={CANDIDATE_SHA}",
            )

            self.assertIsNotNone(heartbeat)
            self.assertEqual(heartbeat["candidateSha"], CANDIDATE_SHA)


if __name__ == "__main__":
    unittest.main()

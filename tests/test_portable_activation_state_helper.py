#!/usr/bin/env python3
"""Dynamic tests for the Portable Stable activation state helper."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "bootstrap" / "initramfs" / "portable_state.c"
SUPERVISOR = ROOT / "system" / "supervisor"

OLD = "1" * 40
OLDER = "0" * 40
NEW = "2" * 40
NEXT = "3" * 40


def write_release(root: Path, commit: str) -> None:
    release = root / "releases" / commit
    release.mkdir(parents=True)
    image = bytearray(4096)
    image[1024:1028] = bytes((0xE2, 0xE1, 0xF5, 0xE0))
    (release / "system.erofs").write_bytes(image)
    (release / "release-manifest.json").write_text("{}\n", encoding="utf-8")
    (release / "release-envelope.json").write_text("{}\n", encoding="utf-8")


class PortableActivationStateHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        compiler = shutil.which("cc")
        if compiler is None:
            raise unittest.SkipTest("host C compiler is unavailable")
        cls._build = tempfile.TemporaryDirectory()
        cls.binary = Path(cls._build.name) / "ordax-portable-state"
        subprocess.run(
            [
                compiler,
                "-O2",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-o",
                str(cls.binary),
                str(SOURCE),
            ],
            check=True,
        )

    @classmethod
    def tearDownClass(cls) -> None:
        if hasattr(cls, "_build"):
            cls._build.cleanup()

    def fixture(self) -> tuple[Path, Path, Path]:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        state = root / "state"
        portable = root / "portable"
        activation = state / "ordax" / "portable-release"
        activation.mkdir(parents=True)
        portable.mkdir()
        for commit in (OLDER, OLD, NEW, NEXT):
            write_release(portable, commit)
        (activation / "current").write_text(OLD + "\n", encoding="ascii")
        (activation / "known-good").write_text(OLDER + "\n", encoding="ascii")
        return state, portable, activation

    def run_helper(
        self,
        *args: str | Path,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(self.binary), *(str(arg) for arg in args)],
            text=True,
            capture_output=True,
            check=check,
        )

    def run_helper_as_pid1(
        self,
        *args: str | Path,
    ) -> subprocess.CompletedProcess[str]:
        # The helper runs in the initramfs, where it routinely gets the
        # same small pid at every boot. A fresh PID namespace reproduces
        # that deterministically: the helper executes as pid 1.
        unshare = shutil.which("unshare")
        if unshare is None:
            raise unittest.SkipTest("unshare is unavailable")
        probe = subprocess.run(
            [unshare, "-Urpf", "/bin/true"], capture_output=True,
        )
        if probe.returncode != 0:
            raise unittest.SkipTest("PID namespaces are unavailable")
        return subprocess.run(
            [unshare, "-Urpf", str(self.binary),
             *(str(arg) for arg in args)],
            text=True,
            capture_output=True,
        )

    def test_supervisor_arms_verified_release_and_waits_for_restart(self):
        source = SUPERVISOR.read_text(encoding="utf-8")
        functions = []
        for name in (
            "bb",
            "check_stable_portable_update",
            "is_sha",
            "portable_prepare_candidate",
            "portable_rejected_sha",
            "portable_release_is_verified",
            "portable_release_schema_supported",
            "portable_state_helper_ready",
            "stable_receipt_string",
        ):
            marker = f"{name}() {{"
            body = source.split(marker, 1)[1].split("\n}\n", 1)[0]
            functions.append(marker + body + "\n}")
        # Exercise the real shell and C state machine. The release agent
        # fixture supplies the canonical CLI receipts for preloaded images.
        shell = "\n".join(functions).replace("/bin/busybox ", "") + """
        set -eu
        stable_channel_url() { echo https://example.invalid/release-envelope.json; }
        utc_now() { echo check-time; }
        epoch_now() { echo 1; }
        record_elapsed_seconds() { :; }
        run_bounded_update_job() { shift 2; "$@"; }
        set_update_context() { printf '%s %s\\n' "$1" "$2"; }
        write_update_state() { printf '%s %s %s\\n' "$1" "$2" "$3"; }
        write_state_value() { printf '%s\\n' "$2" > "$1"; }
        log() { :; }
        portable_reboot_now() { exit 90; }
        check_stable_portable_update "$OLD"
        check_stable_portable_update "$OLD"
        """

        state, portable, activation = self.fixture()
        agent = state / "release-agent"
        agent.write_text("""#!/bin/sh
printf '%s\\n' "$1" >> "$CALLS"
case "$1" in
    inspect) status=verified ;;
    verify-portable-v4-exact) status=verified-portable-v4-exact ;;
    *) exit 90 ;;
esac
printf '{\\n  "status": "%s",\\n  "source_commit": "%s",\\n  "manifest_schema": "prototype-ordax.release-manifest/4"\\n}\\n' "$status" "$NEW"
""", encoding="ascii")
        agent.chmod(0o700)
        trust = state / "trust"
        trust.touch()
        user_file = portable.parent / "user-file"
        user_file.write_text("dados pessoais", encoding="utf-8")
        env = os.environ | {
            "PRODUCT_MODE": "usb",
            "STABLE_LAYOUT": "portable-v2",
            "PORTABLE_RELEASE_MANIFEST_SCHEMA": "4",
            "PORTABLE_ROOT": str(portable),
            "PORTABLE_STATE_ROOT": str(state),
            "PORTABLE_STATE_HELPER": str(self.binary),
            "STABLE_RELEASE_AGENT": str(agent),
            "STABLE_TRUST_FILE": str(trust),
            "STABLE_INSPECT_TIMEOUT": "30",
            "STABLE_MATERIALIZE_TIMEOUT": "660",
            "STABLE_INSPECT_RECEIPT": str(state / "inspect.json"),
            "PORTABLE_VERIFY_RECEIPT": str(state / "verify.json"),
            "STABLE_HEALTH_REJECTED_FILE": str(state / "rejected"),
            "STAGED_RELEASE_FILE": str(state / "staged"),
            "LAST_STAGE_DURATION_FILE": str(state / "duration"),
            "UPDATE_LOG": str(state / "update.log"),
            "OLD": OLD,
            "NEW": NEW,
            "CALLS": str(state / "calls"),
        }
        result = subprocess.run(
            ["sh", "-c", shell], env=env, text=True, capture_output=True, check=True,
        )
        self.assertEqual(result.stdout.count(f"{OLD} candidate-armed signed-release"), 2)
        self.assertEqual((state / "calls").read_text().splitlines(), ["inspect", "verify-portable-v4-exact"])
        self.assertEqual((activation / "current").read_text().strip(), OLD)
        self.assertEqual((activation / "known-good").read_text().strip(), OLDER)
        self.assertEqual(user_file.read_text(encoding="utf-8"), "dados pessoais")
        self.assertEqual(self.run_helper("select-boot", state, portable).stdout.strip(), f"candidate {NEW}")
        self.assertEqual(self.run_helper("select-boot", state, portable).stdout.strip(), f"current {OLD}")

    def test_inspection_is_read_only_across_one_shot_rollback(self):
        state, portable, activation = self.fixture()
        def inspect():
            before = {p.name: p.read_bytes() for p in activation.iterdir()}
            result = self.run_helper("inspect", state, portable)
            self.assertEqual(before, {p.name: p.read_bytes() for p in activation.iterdir()})
            return json.loads(result.stdout)

        idle = inspect()
        self.assertEqual(idle["schema"], "ordax.portable-state-inspection/1")
        self.assertEqual(idle["phase"], "idle")
        self.assertEqual(idle["current"], OLD)
        self.assertEqual(idle["knownGood"], OLDER)
        self.assertIsNone(idle["candidate"])
        self.assertIsNone(idle["attempt"])
        self.assertTrue(idle["materializedShapeChecked"])

        self.run_helper("prepare", state, portable, NEW)
        armed = inspect()
        self.assertEqual(armed["phase"], "armed")
        self.assertEqual(armed["candidate"], NEW)
        self.assertEqual(armed["attempt"], 0)
        self.run_helper("select-boot", state, portable)
        self.assertEqual(inspect()["attempt"], 1)
        self.run_helper("select-boot", state, portable)
        fallback = inspect()
        self.assertEqual(fallback["phase"], "idle")
        self.assertEqual(fallback["current"], OLD)
        self.assertEqual(fallback["knownGood"], OLDER)
        self.assertIsNone(fallback["candidate"])
        self.assertEqual(fallback["rejected"], NEW)

    def test_inspection_never_treats_orphan_as_boot_authority(self):
        state, portable, activation = self.fixture()
        (activation / "candidate").write_text(NEW + "\n", encoding="ascii")
        before = {p.name: p.read_bytes() for p in activation.iterdir()}
        snapshot = json.loads(self.run_helper("inspect", state, portable).stdout)
        self.assertEqual(snapshot["phase"], "orphan-advisory")
        self.assertEqual(snapshot["candidate"], NEW)
        self.assertIsNone(snapshot["attempt"])
        self.assertEqual(before, {p.name: p.read_bytes() for p in activation.iterdir()})

    def test_inspection_reports_interrupted_commit_without_writing(self):
        state, portable, activation = self.fixture()
        self.run_helper("prepare", state, portable, NEW)
        self.run_helper("select-boot", state, portable)
        # Simulate power loss after durable current+known-good writes but before
        # transaction cleanup, matching the canonical select-boot recovery path.
        (activation / "current").write_text(NEW + "\n", encoding="ascii")
        (activation / "known-good").write_text(OLD + "\n", encoding="ascii")
        before = {p.name: p.read_bytes() for p in activation.iterdir()}
        snapshot = json.loads(self.run_helper("inspect", state, portable).stdout)
        self.assertEqual(snapshot["phase"], "commit-interrupted")
        self.assertEqual(snapshot["current"], NEW)
        self.assertEqual(snapshot["knownGood"], OLD)
        self.assertEqual(snapshot["attempt"], 1)
        self.assertEqual(before, {p.name: p.read_bytes() for p in activation.iterdir()})

    def test_inspection_fails_closed_on_corruption(self):
        for defect in ("symlink", "mismatch", "invalid-transaction", "missing-known-good", "invalid-erofs"):
            with self.subTest(defect=defect):
                state, portable, activation = self.fixture()
                self.run_helper("prepare", state, portable, NEW)
                if defect == "symlink":
                    (activation / "candidate").unlink()
                    (activation / "candidate").symlink_to(activation / "current")
                elif defect == "mismatch":
                    (activation / "candidate").write_text(NEXT + "\n", encoding="ascii")
                elif defect == "invalid-transaction":
                    (activation / "activation-transaction.json").write_text("{}", encoding="ascii")
                elif defect == "missing-known-good":
                    (activation / "known-good").unlink()
                else:
                    (portable / "releases" / NEW / "system.erofs").write_bytes(b"invalid")
                before = {p.name: (p.is_symlink(), p.read_bytes()) for p in activation.iterdir()}
                result = self.run_helper("inspect", state, portable, check=False)
                self.assertEqual(result.returncode, 4, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertEqual(before, {p.name: (p.is_symlink(), p.read_bytes()) for p in activation.iterdir()})

    def test_prepare_and_uncommitted_boot_is_one_shot(self):
        state, portable, activation = self.fixture()

        prepared = self.run_helper("prepare", state, portable, NEW)
        self.assertEqual(prepared.stdout.strip(), NEW)
        self.assertEqual((activation / "current").read_text().strip(), OLD)
        self.assertEqual((activation / "known-good").read_text().strip(), OLDER)
        self.assertEqual((activation / "candidate").read_text().strip(), NEW)

        transaction = json.loads(
            (activation / "activation-transaction.json").read_text(encoding="utf-8")
        )
        self.assertEqual(transaction["previous"], OLD)
        self.assertEqual(transaction["candidate"], NEW)
        self.assertEqual(transaction["attempt"], 0)

        first = self.run_helper("select-boot", state, portable)
        self.assertEqual(first.stdout.strip(), f"candidate {NEW}")
        transaction = json.loads(
            (activation / "activation-transaction.json").read_text(encoding="utf-8")
        )
        self.assertEqual(transaction["attempt"], 1)

        second = self.run_helper("select-boot", state, portable)
        self.assertEqual(second.stdout.strip(), f"current {OLD}")
        self.assertEqual((activation / "current").read_text().strip(), OLD)
        self.assertFalse((activation / "candidate").exists())
        self.assertFalse((activation / "activation-transaction.json").exists())
        self.assertEqual((activation / "rejected").read_text().strip(), NEW)

    def test_missing_candidate_before_first_boot_preserves_previous(self):
        state, portable, activation = self.fixture()
        self.run_helper("prepare", state, portable, NEW)
        (portable / "releases" / NEW / "system.erofs").unlink()

        selected = self.run_helper("select-boot", state, portable)
        self.assertEqual(selected.stdout.strip(), f"current {OLD}")
        self.assertEqual((activation / "current").read_text().strip(), OLD)
        self.assertEqual((activation / "known-good").read_text().strip(), OLDER)
        self.assertEqual((activation / "rejected").read_text().strip(), NEW)
        self.assertFalse((activation / "candidate").exists())
        self.assertFalse((activation / "activation-transaction.json").exists())

    def test_corrupted_candidate_after_one_shot_falls_back_durably(self):
        state, portable, activation = self.fixture()
        self.run_helper("prepare", state, portable, NEW)
        self.assertEqual(
            self.run_helper("select-boot", state, portable).stdout.strip(),
            f"candidate {NEW}",
        )
        # A power failure left an unusable candidate but not a damaged current.
        (portable / "releases" / NEW / "system.erofs").write_bytes(b"bad")
        selected = self.run_helper("select-boot", state, portable)
        self.assertEqual(selected.stdout.strip(), f"current {OLD}")
        self.assertEqual((activation / "rejected").read_text().strip(), NEW)
        self.assertFalse((activation / "activation-transaction.json").exists())

    def test_candidate_identity_mismatch_never_triggers_rollback(self):
        state, portable, activation = self.fixture()
        self.run_helper("prepare", state, portable, NEW)
        (activation / "candidate").write_text(NEXT + "\n", encoding="ascii")
        result = self.run_helper("select-boot", state, portable, check=False)
        self.assertEqual(result.returncode, 4)
        self.assertIn("unsafe release state", result.stderr)
        self.assertEqual((activation / "current").read_text().strip(), OLD)
        self.assertFalse((activation / "rejected").exists())
        self.assertTrue((activation / "activation-transaction.json").exists())

    def test_damaged_known_good_never_grants_fallback_authority(self):
        state, portable, activation = self.fixture()
        self.run_helper("prepare", state, portable, NEW)
        (portable / "releases" / OLDER / "system.erofs").unlink()
        (portable / "releases" / NEW / "system.erofs").unlink()
        result = self.run_helper("select-boot", state, portable, check=False)
        self.assertEqual(result.returncode, 4)
        self.assertIn("unsafe release state", result.stderr)
        self.assertTrue((activation / "activation-transaction.json").exists())

    def test_rejected_candidate_is_not_rearmed_until_channel_advances(self):
        state, portable, activation = self.fixture()

        self.run_helper("prepare", state, portable, NEW)
        self.run_helper("select-boot", state, portable)
        self.run_helper("select-boot", state, portable)

        rejected = self.run_helper(
            "prepare",
            state,
            portable,
            NEW,
            check=False,
        )
        self.assertEqual(rejected.returncode, 4)
        self.assertIn("candidate was already rejected", rejected.stderr)
        self.assertEqual((activation / "rejected").read_text().strip(), NEW)

        prepared = self.run_helper("prepare", state, portable, NEXT)
        self.assertEqual(prepared.stdout.strip(), NEXT)
        self.assertFalse((activation / "rejected").exists())
        self.assertEqual((activation / "candidate").read_text().strip(), NEXT)

    def test_orphan_candidate_without_transaction_has_no_boot_authority(self):
        state, portable, activation = self.fixture()

        # Model power loss after durable transaction removal but before the
        # advisory candidate file is removed.
        (activation / "candidate").write_text(NEW + "\n", encoding="ascii")

        selected = self.run_helper("select-boot", state, portable)
        self.assertEqual(selected.stdout.strip(), f"current {OLD}")
        self.assertEqual((activation / "candidate").read_text().strip(), NEW)

        # The next different candidate arm cleans the harmless orphan first.
        prepared = self.run_helper("prepare", state, portable, NEXT)
        self.assertEqual(prepared.stdout.strip(), NEXT)
        self.assertEqual((activation / "candidate").read_text().strip(), NEXT)

    def test_successful_candidate_commit_rotates_known_good(self):
        state, portable, activation = self.fixture()

        self.run_helper("prepare", state, portable, NEW)
        self.assertEqual(
            self.run_helper("select-boot", state, portable).stdout.strip(),
            f"candidate {NEW}",
        )
        committed = self.run_helper("commit", state, portable, NEW)

        self.assertEqual(committed.stdout.strip(), NEW)
        self.assertEqual((activation / "current").read_text().strip(), NEW)
        self.assertEqual((activation / "known-good").read_text().strip(), OLD)
        self.assertFalse((activation / "candidate").exists())
        self.assertFalse((activation / "activation-transaction.json").exists())
        self.assertEqual(
            self.run_helper("select-boot", state, portable).stdout.strip(),
            f"current {NEW}",
        )

    def test_explicit_candidate_rollback_keeps_current(self):
        state, portable, activation = self.fixture()

        self.run_helper("prepare", state, portable, NEW)
        self.run_helper("select-boot", state, portable)
        rolled_back = self.run_helper("rollback", state, portable, NEW)

        self.assertEqual(rolled_back.stdout.strip(), OLD)
        self.assertEqual((activation / "current").read_text().strip(), OLD)
        self.assertEqual((activation / "known-good").read_text().strip(), OLDER)
        self.assertFalse((activation / "candidate").exists())
        self.assertFalse((activation / "activation-transaction.json").exists())
        self.assertEqual((activation / "rejected").read_text().strip(), NEW)

    def test_rollback_survives_staging_leftover_from_interrupted_write(self):
        state, portable, activation = self.fixture()

        self.run_helper("prepare", state, portable, NEW)
        # A rollback interrupted by power loss after creating its
        # "rejected" staging leaves it behind; in the initramfs the
        # retried rollback runs with the same pid 1, so a pid-only
        # staging name would collide with the leftover forever.
        leftover = activation / ".rejected.tmp.1"
        leftover.write_text("partial-bytes", encoding="ascii")

        rolled_back = self.run_helper_as_pid1("rollback", state, portable, NEW)

        self.assertEqual(rolled_back.returncode, 0, rolled_back.stderr)
        self.assertEqual(rolled_back.stdout.strip(), OLD)
        self.assertEqual((activation / "rejected").read_text().strip(), NEW)
        # The leftover is inert debris of another attempt: untouched.
        self.assertEqual(leftover.read_text(encoding="ascii"), "partial-bytes")

    def test_commit_survives_staging_leftover_from_interrupted_write(self):
        state, portable, activation = self.fixture()

        self.run_helper("prepare", state, portable, NEW)
        self.run_helper("select-boot", state, portable)
        leftover = activation / ".known-good.tmp.1"
        leftover.write_text("partial-bytes", encoding="ascii")

        committed = self.run_helper_as_pid1("commit", state, portable, NEW)

        self.assertEqual(committed.returncode, 0, committed.stderr)
        self.assertEqual(committed.stdout.strip(), NEW)
        self.assertEqual((activation / "current").read_text().strip(), NEW)
        self.assertEqual((activation / "known-good").read_text().strip(), OLD)
        self.assertEqual(leftover.read_text(encoding="ascii"), "partial-bytes")

    def test_interrupted_commit_is_finalized_on_next_boot(self):
        state, portable, activation = self.fixture()

        self.run_helper("prepare", state, portable, NEW)
        self.run_helper("select-boot", state, portable)

        # Model a crash after durable known-good/current replacements but before
        # candidate/transaction cleanup.
        (activation / "known-good").write_text(OLD + "\n", encoding="ascii")
        (activation / "current").write_text(NEW + "\n", encoding="ascii")

        selected = self.run_helper("select-boot", state, portable)
        self.assertEqual(selected.stdout.strip(), f"current {NEW}")
        self.assertEqual((activation / "known-good").read_text().strip(), OLD)
        self.assertFalse((activation / "candidate").exists())
        self.assertFalse((activation / "activation-transaction.json").exists())

    def test_invalid_or_replaced_transaction_fails_closed(self):
        state, portable, activation = self.fixture()

        self.run_helper("prepare", state, portable, NEW)
        transaction = activation / "activation-transaction.json"
        transaction.unlink()
        transaction.symlink_to(activation / "current")

        result = self.run_helper("select-boot", state, portable, check=False)
        self.assertEqual(result.returncode, 4)
        self.assertIn("activation transaction is invalid", result.stderr)
        self.assertEqual((activation / "current").read_text().strip(), OLD)


if __name__ == "__main__":
    unittest.main()

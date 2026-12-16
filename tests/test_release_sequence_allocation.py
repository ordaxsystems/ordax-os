"""Synthetic-only tests; no GitHub access, network or signing is performed."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "tools/release-operator/allocate_release_sequence.py"
spec = importlib.util.spec_from_file_location("ordax_release_sequence_allocator", SOURCE)
allocator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(allocator)

COMMIT = "b" * 40
NEXT_COMMIT = "c" * 40
KEY_ID = "ordax-prototype-release-v1"
REPO = "ordaxsystems/ordax-os"


def agent_result(sequence, commit=COMMIT):
    return {
        "status": "verified",
        "source_commit": commit,
        "artifact_count": 1,
        "release_sequence": sequence,
    }


def release(release_id, assets=(), draft=False):
    return {
        "id": release_id,
        "tag_name": f"release-{release_id}",
        "draft": draft,
        "assets": list(assets),
    }


def envelope_asset(asset_id):
    return {"id": asset_id, "name": "release-envelope.json"}


class FakeWorld:
    """Scripted gh + release-agent pair injected over the module's commands."""

    def __init__(self):
        self.pages = [[]]
        self.envelopes = {}
        self.agent_results = {}
        self.gh_error = None
        self.download_error = None
        self.agent_error = None

    def add_envelope(self, asset_id, sequence):
        payload = f"envelope-bytes-{asset_id}".encode("utf-8")
        self.envelopes[asset_id] = payload
        self.agent_results[payload] = agent_result(sequence)
        return payload

    def command(self, args, *, timeout=120):
        if args[0] == "gh":
            if self.gh_error is not None:
                raise allocator.AllocationError("required command failed: gh")
            match = re.search(r"[?&]page=(\d+)", args[2])
            page = int(match.group(1))
            if 1 <= page <= len(self.pages):
                return json.dumps(self.pages[page - 1])
            return "[]"
        if self.agent_error is not None:
            raise allocator.AllocationError(
                "required command failed: " + args[0]
            )
        envelope_path = Path(args[args.index("--envelope") + 1])
        result = self.agent_results.get(envelope_path.read_bytes())
        if result is None:
            raise allocator.AllocationError(
                "required command failed: " + args[0]
            )
        return json.dumps(result)

    def command_bytes(self, args, *, timeout=120):
        if self.download_error is not None:
            raise allocator.AllocationError("required command failed: gh")
        asset_id = int(args[2].rsplit("/", 1)[1])
        if asset_id not in self.envelopes:
            raise allocator.AllocationError("required command failed: gh")
        return self.envelopes[asset_id]


class AllocationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.ledger = self.root / "release-sequence-ledger.json"
        self.trust = self.root / "release-ed25519.json"
        self.trust.write_text(
            json.dumps({
                "$schema": "prototype-ordax.release-trust/1",
                "key_id": KEY_ID,
                "public_key": "AAAA",
            }),
            encoding="utf-8",
        )
        self.agent = self.root / "ordax-release-agent"
        self.agent.write_bytes(b"fake agent\n")
        self.world = FakeWorld()

    def write_ledger(self, last_allocated, commit=COMMIT):
        self.ledger.write_text(
            json.dumps({
                "$schema": "prototype-ordax.release-sequence-ledger/1",
                "key_id": KEY_ID,
                "last_allocated": last_allocated,
                "last_source_commit": commit,
            }),
            encoding="utf-8",
        )

    def read_ledger(self):
        return json.loads(self.ledger.read_text(encoding="utf-8"))

    def allocate(self, commit=COMMIT):
        with patch.object(allocator, "command", self.world.command), \
                patch.object(allocator, "command_bytes", self.world.command_bytes):
            return allocator.allocate(
                ledger=self.ledger, source_commit=commit,
                agent=self.agent, trust=self.trust, repo=REPO,
            )

    def assert_blocked_and_ledger_untouched(self, commit=COMMIT):
        before = self.ledger.read_bytes() if self.ledger.exists() else None
        with self.assertRaises(allocator.AllocationError):
            self.allocate(commit=commit)
        after = self.ledger.read_bytes() if self.ledger.exists() else None
        self.assertEqual(before, after)
        self.assertFalse(
            (self.root / "release-sequence-ledger.lock").exists(),
            "a refused allocation must release the ledger lock",
        )

    def test_monotonic_allocation_never_repeats(self):
        self.write_ledger(7)
        self.world.add_envelope(501, 9)
        self.world.pages = [[release(1, [envelope_asset(501)])]]

        result = self.allocate()
        self.assertEqual(result["status"], "allocated")
        self.assertEqual(result["release_sequence"], 10)
        self.assertEqual(result["ledger_high_water_before"], 7)
        self.assertEqual(result["published_max"], 9)
        self.assertFalse(result["signing_performed"])
        self.assertFalse(result["publication_performed"])
        self.assertEqual(self.read_ledger()["last_allocated"], 10)
        self.assertEqual(self.read_ledger()["last_source_commit"], COMMIT)

        again = self.allocate(commit=NEXT_COMMIT)
        self.assertEqual(again["release_sequence"], 11)
        self.assertEqual(self.read_ledger()["last_allocated"], 11)
        self.assertEqual(self.read_ledger()["last_source_commit"], NEXT_COMMIT)

    def test_reconciliation_counts_drafts_and_ignores_legacy(self):
        # No ledger at all: first use, the published record is the authority.
        self.world.add_envelope(601, 5)
        self.world.add_envelope(602, None)  # verified /4 envelope: no sequence
        self.world.add_envelope(603, 3)
        self.world.pages = [[
            release(1, [envelope_asset(601)], draft=True),
            release(2, [envelope_asset(602)]),
            release(3, [envelope_asset(603)]),
            release(4, [{"id": 604, "name": "release-manifest.json"}]),
            release(5),
        ]]

        result = self.allocate()
        self.assertEqual(result["published_max"], 5)
        self.assertEqual(result["ledger_high_water_before"], 0)
        self.assertEqual(result["release_sequence"], 6)
        self.assertEqual(self.read_ledger()["last_allocated"], 6)

    def test_ledger_heals_from_published_max(self):
        self.write_ledger(3)
        self.world.add_envelope(701, 9)
        self.world.pages = [[release(1, [envelope_asset(701)])]]

        result = self.allocate()
        self.assertEqual(result["release_sequence"], 10)
        self.assertEqual(self.read_ledger()["last_allocated"], 10)

    def test_burned_number_is_never_handed_back(self):
        first = self.allocate()
        self.assertEqual(first["release_sequence"], 1)
        # Nothing was signed or published with 1; it stays burned.
        second = self.allocate(commit=NEXT_COMMIT)
        self.assertEqual(second["release_sequence"], 2)
        self.assertEqual(self.read_ledger()["last_allocated"], 2)

    def test_gh_failure_blocks_without_touching_ledger(self):
        self.write_ledger(7)
        self.world.gh_error = RuntimeError("unauthenticated")
        self.assert_blocked_and_ledger_untouched()

    def test_pagination_overflow_blocks(self):
        self.write_ledger(7)
        full_page = [release(i) for i in range(100)]
        self.world.pages = [list(full_page) for _ in range(20)]
        self.assert_blocked_and_ledger_untouched()

    def test_envelope_download_failure_blocks(self):
        self.write_ledger(7)
        self.world.pages = [[release(1, [envelope_asset(801)])]]
        self.world.download_error = RuntimeError("asset gone")
        self.assert_blocked_and_ledger_untouched()

    def test_unverifiable_envelope_blocks_whole_allocation(self):
        self.write_ledger(7)
        payload = b"envelope-that-does-not-verify"
        self.world.envelopes[901] = payload
        self.world.agent_results[payload] = agent_result(3)
        self.world.agent_error = RuntimeError("bad signature")
        self.world.pages = [[release(1, [envelope_asset(901)])]]
        self.assert_blocked_and_ledger_untouched()

    def test_corrupt_ledger_blocks_and_is_never_treated_as_zero(self):
        self.ledger.write_bytes(b"{not json")
        self.assert_blocked_and_ledger_untouched()

    def test_wrong_schema_ledger_blocks(self):
        self.ledger.write_text(
            json.dumps({
                "$schema": "prototype-ordax.release-sequence-ledger/99",
                "key_id": KEY_ID,
                "last_allocated": 7,
                "last_source_commit": COMMIT,
            }),
            encoding="utf-8",
        )
        self.assert_blocked_and_ledger_untouched()

    def test_ledger_for_another_key_blocks(self):
        self.ledger.write_text(
            json.dumps({
                "$schema": "prototype-ordax.release-sequence-ledger/1",
                "key_id": "some-other-key",
                "last_allocated": 7,
                "last_source_commit": COMMIT,
            }),
            encoding="utf-8",
        )
        self.assert_blocked_and_ledger_untouched()

    def test_symlink_ledger_blocks(self):
        target = self.root / "elsewhere.json"
        target.write_text(
            json.dumps({
                "$schema": "prototype-ordax.release-sequence-ledger/1",
                "key_id": KEY_ID,
                "last_allocated": 7,
                "last_source_commit": COMMIT,
            }),
            encoding="utf-8",
        )
        try:
            os.symlink(target, self.ledger)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        before = target.read_bytes()
        with self.assertRaises(allocator.AllocationError):
            self.allocate()
        self.assertEqual(target.read_bytes(), before)

    def test_present_lock_blocks(self):
        self.write_ledger(7)
        lock = self.root / "release-sequence-ledger.lock"
        lock.write_bytes(b"")
        before = self.ledger.read_bytes()
        with self.assertRaises(allocator.AllocationError):
            self.allocate()
        self.assertEqual(self.ledger.read_bytes(), before)
        # A foreign lock is evidence, not ours to remove.
        self.assertTrue(lock.exists())

    def test_missing_agent_blocks(self):
        self.write_ledger(7)
        before = self.ledger.read_bytes()
        with patch.object(allocator, "command", self.world.command), \
                patch.object(allocator, "command_bytes", self.world.command_bytes):
            with self.assertRaises(allocator.AllocationError):
                allocator.allocate(
                    ledger=self.ledger, source_commit=COMMIT,
                    agent=self.root / "no-such-agent", trust=self.trust,
                    repo=REPO,
                )
        self.assertEqual(self.ledger.read_bytes(), before)

    def test_old_agent_without_sequence_key_blocks(self):
        self.write_ledger(7)
        payload = self.world.add_envelope(1001, 4)
        legacy_result = agent_result(4)
        del legacy_result["release_sequence"]
        self.world.agent_results[payload] = legacy_result
        self.world.pages = [[release(1, [envelope_asset(1001)])]]
        self.assert_blocked_and_ledger_untouched()

    def test_main_reports_blocked_for_invalid_commit(self):
        stderr = io.StringIO()
        argv = [
            "allocate_release_sequence.py",
            "--ledger", str(self.ledger),
            "--source-commit", "not-a-commit",
            "--release-agent", str(self.agent),
            "--trust", str(self.trust),
        ]
        with patch.object(sys, "argv", argv):
            with contextlib.redirect_stderr(stderr):
                code = allocator.main()
        self.assertEqual(code, 2)
        report = json.loads(stderr.getvalue())
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(
            report["schema"], "prototype-ordax.release-sequence-allocation/1"
        )
        self.assertFalse(self.ledger.exists())


if __name__ == "__main__":
    unittest.main()

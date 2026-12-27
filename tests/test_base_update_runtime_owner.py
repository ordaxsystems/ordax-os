#!/usr/bin/env python3
"""Regress the autonomous low-level base-update runtime owner boundary."""

import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "system" / "services" / "base-update" / "orchestrator.py"
AGENT = ROOT / "system" / "services" / "base-update" / "agent.sh"
SURFACE = ROOT / "system" / "surface" / "bin" / "ordax-surface"

spec = importlib.util.spec_from_file_location("ordax_base_update_owner_test", MODULE_PATH)
owner = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(owner)


def write_json(path: Path, value: dict) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(value, indent=2) + "\n").encode("utf-8")
    path.write_bytes(payload)
    return payload


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()

CANONICAL_FIRST_RUN_RECEIPT = {
    "schema": "ordax.first-run-state/1",
    "completed": True,
    "locale": "pt-BR",
    "timeZone": "America/Sao_Paulo",
    "accountMode": "local-only",
}

_REAL_POPEN = subprocess.Popen


def _popen_double(double):
    """Popen side_effect that keeps the host First Run verdict real.

    The orchestrator consumes the Surface host's strict First Run
    verdict by running native_host_server.py
    --verify-first-run-receipt as a subprocess. A double that forbids
    or fakes acquisition subprocesses must not intercept that
    verdict -- it is the check under test -- so the verdict command
    is delegated to the real Popen and every other command goes to
    ``double`` (an exception to raise, a callable side effect, or a
    fixed process to return).
    """

    def dispatch(command, *args, **kwargs):
        if "--verify-first-run-receipt" in command:
            return _REAL_POPEN(command, *args, **kwargs)
        if isinstance(double, BaseException):
            raise double
        if callable(double):
            return double(command, *args, **kwargs)
        return double

    return dispatch


class BaseUpdateRuntimeOwnerTests(unittest.TestCase):
    def fixture(self, root: Path, promoted: bool = True):
        repo = root / "repo"
        state = root / "state"
        physical = root / "physical"
        repo.mkdir()
        state.mkdir()
        (physical / "bootstrap").mkdir(parents=True)

        fixture_agent_bytes = b"fixture-current-materialize-agent"
        fixture_agent = physical / "bootstrap/release-acquisition/ordax-release-agent"
        fixture_agent.parent.mkdir(parents=True)
        fixture_agent.write_bytes(fixture_agent_bytes)
        fixture_agent.chmod(0o755)
        fixture_agent_sha = sha256(fixture_agent_bytes)

        fixture_channel_bytes = (
            b"https://github.com/ordaxsystems/ordax-os/"
            b"releases/latest/download/release-envelope.json\n"
        )
        fixture_channel_sha = sha256(fixture_channel_bytes)
        repo_channel = repo / "bootstrap/config/release-envelope-url"
        repo_channel.parent.mkdir(parents=True, exist_ok=True)
        repo_channel.write_bytes(fixture_channel_bytes)
        physical_channel = physical / "bootstrap/config/release-envelope-url"
        physical_channel.parent.mkdir(parents=True, exist_ok=True)
        physical_channel.write_bytes(fixture_channel_bytes)

        write_json(
            repo / "system/services/base-update/release-agent-refresh.json",
            {
                "$schema": "prototype-ordax.release-agent-refresh/1",
                "status": "development-git-migration",
                "component": "bootstrap-release-acquisition",
                "artifact": "ordax-release-agent",
                "allow_absent_enrollment": True,
                "allowed_from_sha256": [sha256(b"fixture-legacy-agent")],
                "target_sha256": fixture_agent_sha,
                "target_size": len(fixture_agent_bytes),
                "download_url": (
                    "https://github.com/ordaxsystems/ordax-os/releases/download/"
                    f"ordax-release-agent-{fixture_agent_sha}/ordax-release-agent"
                ),
                "target_path": "/ordax/bootstrap/release-acquisition/ordax-release-agent",
                "mode": "0755",
                "physical_media_rewrite_required": False,
                "raw_device_write_allowed": False,
                "unknown_installed_hash_policy": "block",
                "replacement": "same-directory-temp-fsync-atomic-replace",
            },
        )

        if not promoted:
            policy = {
                "$schema": "prototype-ordax.release-trust-policy/1",
                "status": "policy-resolved-key-material-pending",
                "canonical_key_id": "ordax-prototype-release-v1",
                "gates": {
                    "key_material_generated": False,
                    "public_anchor_pinned": False,
                    "minimal_bootstrap_resolved": False,
                    "physical_authorization_eligible": False,
                },
            }
            minimal = {
                "$schema": "prototype-ordax.minimal-bootstrap/4",
                "status": "candidate-bytes-resolved-trust-pending",
                "physical_write_allowed": False,
                "all_artifacts_resolved": False,
                "artifact_groups": [
                    {
                        "id": "bootstrap-release-channel",
                        "resolved": True,
                        "artifacts": [
                            {
                                "source_path": "bootstrap/config/release-envelope-url",
                                "target_path": "/ordax/bootstrap/config/release-envelope-url",
                                "sha256": fixture_channel_sha,
                                "mode": "0644",
                            }
                        ],
                    }
                ],
            }
            write_json(repo / "docs/contracts/release-trust-policy.json", policy)
            write_json(repo / "docs/contracts/minimal-bootstrap.json", minimal)
            return repo, state, physical, None

        trust = {
            "$schema": "prototype-ordax.release-trust/1",
            "key_id": "ordax-prototype-release-v1",
            "public_key_base64": base64.b64encode(bytes(range(32))).decode("ascii"),
        }
        trust_bytes = write_json(repo / "bootstrap/trust/release-ed25519.json", trust)
        trust_sha = sha256(trust_bytes)

        evidence_paths = {}
        for relative, payload in (
            ("docs/evidence/release-trust-ceremony.json", b'{"evidence":true}\n'),
            ("docs/evidence/release-trust-proof-manifest.json", b'{"proof":true}\n'),
            ("docs/evidence/release-trust-recovery-envelope.json", b'{"envelope":true}\n'),
        ):
            path = repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            evidence_paths[relative] = sha256(payload)

        policy = {
            "$schema": "prototype-ordax.release-trust-policy/1",
            "status": "canonical-public-trust-pinned",
            "canonical_key_id": "ordax-prototype-release-v1",
            "public_anchor": {
                "sha256": trust_sha,
                "ceremony_evidence_repository_path": "docs/evidence/release-trust-ceremony.json",
                "ceremony_evidence_sha256": evidence_paths[
                    "docs/evidence/release-trust-ceremony.json"
                ],
                "proof_manifest_repository_path": "docs/evidence/release-trust-proof-manifest.json",
                "proof_manifest_sha256": evidence_paths[
                    "docs/evidence/release-trust-proof-manifest.json"
                ],
                "recovery_envelope_repository_path": "docs/evidence/release-trust-recovery-envelope.json",
                "recovery_envelope_sha256": evidence_paths[
                    "docs/evidence/release-trust-recovery-envelope.json"
                ],
            },
            "gates": {
                "key_material_generated": True,
                "public_anchor_pinned": True,
                "minimal_bootstrap_resolved": True,
                "physical_authorization_eligible": True,
            },
        }
        write_json(repo / "docs/contracts/release-trust-policy.json", policy)

        minimal = {
            "$schema": "prototype-ordax.minimal-bootstrap/4",
            "status": "canonical-bytes-resolved",
            "physical_write_allowed": False,
            "all_artifacts_resolved": True,
            "artifact_groups": [
                {
                    "id": "kernel",
                    "resolved": True,
                    "artifacts": [{"source_path": "bootstrap/kernel/vmlinuz"}],
                },
                {
                    "id": "bootstrap-release-trust",
                    "resolved": True,
                    "artifacts": [
                        {
                            "source_path": "bootstrap/trust/release-ed25519.json",
                            "target_path": "/ordax/bootstrap/trust/release-ed25519.json",
                            "sha256": trust_sha,
                            "mode": "0644",
                        }
                    ],
                },
                {
                    "id": "bootstrap-release-channel",
                    "resolved": True,
                    "artifacts": [
                        {
                            "source_path": "bootstrap/config/release-envelope-url",
                            "target_path": "/ordax/bootstrap/config/release-envelope-url",
                            "sha256": fixture_channel_sha,
                            "mode": "0644",
                        }
                    ],
                },
            ],
        }
        write_json(repo / "docs/contracts/minimal-bootstrap.json", minimal)
        return repo, state, physical, trust_bytes

    def test_pending_repository_trust_keeps_owner_dormant(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(Path(temporary), promoted=False)

            status = owner.run_once(
                repo,
                state,
                physical,
                "a" * 40,
            )

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(status["blocker"], "canonical-trust-not-pinned")
            self.assertEqual(status["releaseAgentRefreshState"], "already-current")
            self.assertTrue(status["releaseAgentSha256"])
            self.assertFalse(status["canonicalTrustPinned"])
            self.assertFalse(status["physicalTrustEnrolled"])
            self.assertFalse(status["kernelStaged"])
            self.assertFalse(status["candidateArmed"])
            self.assertFalse(status["rebootRequested"])
            self.assertFalse(status["promotionAttempted"])
            self.assertFalse(
                (physical / "bootstrap/trust/release-ed25519.json").exists()
            )

    def test_missing_release_channel_is_enrolled_from_minimal_bootstrap_authority(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(
                Path(temporary),
                promoted=False,
            )
            repo_channel = repo / "bootstrap/config/release-envelope-url"
            physical_channel = physical / "bootstrap/config/release-envelope-url"
            expected = repo_channel.read_bytes()
            expected_sha = sha256(expected)
            physical_channel.unlink()

            status = owner.run_once(repo, state, physical, "a" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(status["blocker"], "canonical-trust-not-pinned")
            self.assertEqual(
                status["releaseChannelEnrollmentState"],
                "enrolled",
            )
            self.assertEqual(status["releaseChannelSha256"], expected_sha)
            self.assertEqual(physical_channel.read_bytes(), expected)
            self.assertEqual(physical_channel.stat().st_mode & 0o777, 0o644)

            second = owner.run_once(repo, state, physical, "a" * 40)
            self.assertEqual(
                second["releaseChannelEnrollmentState"],
                "already-enrolled",
            )
            self.assertEqual(physical_channel.read_bytes(), expected)

    def test_divergent_existing_release_channel_blocks_without_replacement(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(
                Path(temporary),
                promoted=False,
            )
            physical_channel = physical / "bootstrap/config/release-envelope-url"
            divergent = b"https://example.invalid/other-release-envelope.json\n"
            physical_channel.write_bytes(divergent)

            status = owner.run_once(repo, state, physical, "a" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(status["blocker"], "release-channel-conflict")
            self.assertEqual(physical_channel.read_bytes(), divergent)
            self.assertFalse(status["canonicalTrustPinned"])

    def test_release_channel_source_must_match_minimal_bootstrap_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(
                Path(temporary),
                promoted=False,
            )
            physical_channel = physical / "bootstrap/config/release-envelope-url"
            physical_channel.unlink()
            repo_channel = repo / "bootstrap/config/release-envelope-url"
            repo_channel.write_bytes(
                b"https://example.invalid/tampered-release-envelope.json\n"
            )

            status = owner.run_once(repo, state, physical, "a" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(
                status["blocker"],
                "release-channel-enrollment-validation-failed",
            )
            self.assertFalse(physical_channel.exists())
            self.assertFalse(status["canonicalTrustPinned"])

    def test_promoted_public_trust_is_enrolled_exactly_and_idempotently(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, trust_bytes = self.fixture(Path(temporary))

            first = owner.run_once(repo, state, physical, "b" * 40)
            second = owner.run_once(repo, state, physical, "b" * 40)

            target = physical / "bootstrap/trust/release-ed25519.json"
            self.assertEqual(target.read_bytes(), trust_bytes)
            self.assertEqual(target.stat().st_mode & 0o777, 0o644)
            self.assertTrue(first["physicalTrustEnrolled"])
            self.assertEqual(first["trustEnrollmentState"], "enrolled")
            self.assertEqual(second["trustEnrollmentState"], "already-enrolled")
            self.assertEqual(first["phase"], "no-base-update-pending")
            self.assertEqual(first["releaseMaterializationState"], "not-required")
            self.assertFalse(first["signedReleaseMaterialized"])
            self.assertFalse(first["rebootRequested"])
            persisted = json.loads(
                (state / "base-update/owner-status.json").read_text(encoding="utf-8")
            )
            self.assertEqual(persisted["sourceSha"], "b" * 40)
            self.assertTrue(persisted["physicalTrustEnrolled"])

    def test_pending_base_update_materializes_exact_current_signed_release_without_activation(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = "f" * 40
            repo, state, physical, _trust = self.fixture(Path(temporary))
            (state / "boot-refresh-required").write_text(source + "\n", encoding="ascii")

            channel = physical / "bootstrap/config/release-envelope-url"
            channel.parent.mkdir(parents=True, exist_ok=True)
            channel.write_text(
                "https://github.com/ordaxsystems/ordax-os/releases/latest/download/release-envelope.json\n",
                encoding="ascii",
            )
            old = "a" * 40
            (physical / "releases" / old).mkdir(parents=True)
            (physical / "current").symlink_to(Path("releases") / old)
            expected_release = physical / "releases" / source
            expected_release.mkdir(parents=True)
            receipt = {
                "status": "materialized",
                "source_commit": source,
                "release_path": str(expected_release),
                "artifacts": ["system.tar"],
                "idempotent": False,
            }

            class FakeProcess:
                pid = 987654
                returncode = 0

                def communicate(self, timeout=None):
                    return (json.dumps(receipt) + "\n").encode("utf-8"), b""

            with mock.patch.object(
                owner.subprocess, "Popen", return_value=FakeProcess(),
            ) as run:
                status = owner.run_once(repo, state, physical, source)

            self.assertEqual(status["status"], "idle")
            self.assertEqual(status["phase"], "waiting-for-base-staging-owner")
            self.assertTrue(status["signedReleaseMaterialized"])
            self.assertEqual(status["materializedReleaseSha"], source)
            self.assertEqual(status["releaseMaterializationState"], "materialized")
            command = run.call_args.args[0]
            self.assertEqual(command[1], "materialize")
            self.assertIn("--expected-commit", command)
            self.assertEqual(command[command.index("--expected-commit") + 1], source)
            self.assertNotIn("install", command)
            self.assertEqual((physical / "current").readlink(), Path("releases") / old)
            self.assertFalse(status["kernelStaged"])
            self.assertFalse(status["candidateArmed"])
            self.assertFalse(status["rebootRequested"])
            self.assertFalse(status["promotionAttempted"])

    def test_hash_pinned_release_agent_refresh_is_atomic_and_idempotent(self):
        class FakeResponse:
            status = 200

            def __init__(self, payload):
                self._stream = io.BytesIO(payload)
                self.headers = {"Content-Length": str(len(payload))}

            def read(self, size=-1):
                return self._stream.read(size)

            def geturl(self):
                return "https://objects.githubusercontent.com/ordax/agent"

            def close(self):
                self._stream.close()

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, state, physical, _trust = self.fixture(root, promoted=False)
            legacy = b"fixture-legacy-agent"
            target = b"fixture-upgraded-materialize-agent"
            agent = physical / "bootstrap/release-acquisition/ordax-release-agent"
            agent.write_bytes(legacy)
            agent.chmod(0o755)
            target_sha = sha256(target)
            write_json(
                repo / "system/services/base-update/release-agent-refresh.json",
                {
                    "$schema": "prototype-ordax.release-agent-refresh/1",
                    "status": "development-git-migration",
                    "component": "bootstrap-release-acquisition",
                    "artifact": "ordax-release-agent",
                    "allow_absent_enrollment": True,
                    "allowed_from_sha256": [sha256(legacy)],
                    "target_sha256": target_sha,
                    "target_size": len(target),
                    "download_url": (
                        "https://github.com/ordaxsystems/ordax-os/releases/download/"
                        f"ordax-release-agent-{target_sha}/ordax-release-agent"
                    ),
                    "target_path": "/ordax/bootstrap/release-acquisition/ordax-release-agent",
                    "mode": "0755",
                    "physical_media_rewrite_required": False,
                    "raw_device_write_allowed": False,
                    "unknown_installed_hash_policy": "block",
                    "replacement": "same-directory-temp-fsync-atomic-replace",
                },
            )

            with mock.patch.object(
                owner,
                "urlopen",
                return_value=FakeResponse(target),
            ) as download:
                first = owner.run_once(repo, state, physical, "e" * 40)

            self.assertEqual(first["blocker"], "canonical-trust-not-pinned")
            self.assertEqual(first["releaseAgentRefreshState"], "refreshed")
            self.assertEqual(first["releaseAgentSha256"], target_sha)
            self.assertEqual(agent.read_bytes(), target)
            self.assertEqual(agent.stat().st_mode & 0o777, 0o755)
            download.assert_called_once()

            with mock.patch.object(
                owner,
                "urlopen",
                side_effect=AssertionError("already-current refresh must not redownload"),
            ):
                second = owner.run_once(repo, state, physical, "e" * 40)
            self.assertEqual(second["releaseAgentRefreshState"], "already-current")
            self.assertEqual(agent.read_bytes(), target)

    def test_refresh_download_trickle_fails_at_total_deadline(self):
        payload = b"y" * 4096
        clock_state = {"t": 0.0}

        def fake_clock():
            return clock_state["t"]

        class TrickleResponse:
            status = 200
            headers = {"Content-Length": str(len(payload))}

            def __init__(self):
                self._stream = io.BytesIO(payload)

            def read(self, size=-1):
                clock_state["t"] += 1000.0
                return self._stream.read(64)

            def geturl(self):
                return "https://objects.githubusercontent.com/ordax/agent"

            def close(self):
                self._stream.close()

        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "ordax-release-agent"
            with mock.patch.object(
                owner, "urlopen", return_value=TrickleResponse()
            ):
                with self.assertRaises(owner.OwnerError) as raised:
                    owner._download_release_agent(
                        "https://github.com/ordaxsystems/ordax-os/releases/download/x/agent",
                        target,
                        sha256(payload),
                        len(payload),
                        clock=fake_clock,
                    )
            self.assertIn("deadline exceeded", str(raised.exception))
            self.assertFalse(target.exists())
            self.assertEqual(list(Path(temporary).iterdir()), [])

        # The same bytes inside the budget download and verify normally.
        clock_state["t"] = 0.0

        class PromptResponse(TrickleResponse):
            def read(self, size=-1):
                clock_state["t"] += 0.001
                return self._stream.read(size)

        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "ordax-release-agent"
            with mock.patch.object(
                owner, "urlopen", return_value=PromptResponse()
            ):
                owner._download_release_agent(
                    "https://github.com/ordaxsystems/ordax-os/releases/download/x/agent",
                    target,
                    sha256(payload),
                    len(payload),
                    clock=fake_clock,
                )
            self.assertEqual(target.read_bytes(), payload)

    def test_missing_release_agent_is_enrolled_from_exact_pinned_asset(self):
        class FakeResponse:
            status = 200

            def __init__(self, payload):
                self._stream = io.BytesIO(payload)
                self.headers = {"Content-Length": str(len(payload))}

            def read(self, size=-1):
                return self._stream.read(size)

            def geturl(self):
                return "https://objects.githubusercontent.com/ordax/agent"

            def close(self):
                self._stream.close()

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, state, physical, _trust = self.fixture(root, promoted=False)
            agent = physical / "bootstrap/release-acquisition/ordax-release-agent"
            descriptor_path = (
                repo / "system/services/base-update/release-agent-refresh.json"
            )
            descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
            target = b"fixture-current-materialize-agent"
            self.assertEqual(descriptor["target_sha256"], sha256(target))
            agent.unlink()

            with mock.patch.object(
                owner,
                "urlopen",
                return_value=FakeResponse(target),
            ) as download:
                status = owner.run_once(repo, state, physical, "e" * 40)

            self.assertEqual(status["blocker"], "canonical-trust-not-pinned")
            self.assertEqual(status["releaseAgentRefreshState"], "enrolled")
            self.assertEqual(
                status["releaseAgentSha256"],
                descriptor["target_sha256"],
            )
            self.assertEqual(agent.read_bytes(), target)
            self.assertEqual(agent.stat().st_mode & 0o777, 0o755)
            download.assert_called_once()

    def test_missing_release_agent_requires_explicit_absent_enrollment_gate(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, state, physical, _trust = self.fixture(root, promoted=False)
            agent = physical / "bootstrap/release-acquisition/ordax-release-agent"
            agent.unlink()
            descriptor_path = (
                repo / "system/services/base-update/release-agent-refresh.json"
            )
            descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
            descriptor["allow_absent_enrollment"] = False
            write_json(descriptor_path, descriptor)

            with mock.patch.object(
                owner,
                "urlopen",
                side_effect=AssertionError(
                    "absent enrollment without explicit gate must not download"
                ),
            ):
                status = owner.run_once(repo, state, physical, "e" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(
                status["blocker"],
                "release-agent-refresh-validation-failed",
            )
            self.assertFalse(agent.exists())

    def test_unknown_release_agent_hash_blocks_without_download_or_mutation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, state, physical, _trust = self.fixture(root, promoted=False)
            agent = physical / "bootstrap/release-acquisition/ordax-release-agent"
            unknown = b"unexpected-local-agent"
            agent.write_bytes(unknown)
            agent.chmod(0o755)

            with mock.patch.object(
                owner,
                "urlopen",
                side_effect=AssertionError("unknown installed bytes must never trigger download"),
            ):
                status = owner.run_once(repo, state, physical, "e" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(
                status["blocker"],
                "release-agent-installed-hash-unrecognized",
            )
            self.assertEqual(agent.read_bytes(), unknown)
            self.assertFalse(status["canonicalTrustPinned"])

    def test_bad_refresh_download_preserves_known_legacy_agent(self):
        class FakeResponse:
            status = 200

            def __init__(self, payload):
                self._stream = io.BytesIO(payload)
                self.headers = {"Content-Length": str(len(payload))}

            def read(self, size=-1):
                return self._stream.read(size)

            def geturl(self):
                return "https://objects.githubusercontent.com/ordax/agent"

            def close(self):
                self._stream.close()

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo, state, physical, _trust = self.fixture(root, promoted=False)
            legacy = b"fixture-legacy-agent"
            target = b"fixture-upgraded-materialize-agent"
            corrupt = b"fixture-corrupt-materialize-agent!"
            agent = physical / "bootstrap/release-acquisition/ordax-release-agent"
            agent.write_bytes(legacy)
            agent.chmod(0o755)
            target_sha = sha256(target)
            write_json(
                repo / "system/services/base-update/release-agent-refresh.json",
                {
                    "$schema": "prototype-ordax.release-agent-refresh/1",
                    "status": "development-git-migration",
                    "component": "bootstrap-release-acquisition",
                    "artifact": "ordax-release-agent",
                    "allow_absent_enrollment": True,
                    "allowed_from_sha256": [sha256(legacy)],
                    "target_sha256": target_sha,
                    "target_size": len(corrupt),
                    "download_url": (
                        "https://github.com/ordaxsystems/ordax-os/releases/download/"
                        f"ordax-release-agent-{target_sha}/ordax-release-agent"
                    ),
                    "target_path": "/ordax/bootstrap/release-acquisition/ordax-release-agent",
                    "mode": "0755",
                    "physical_media_rewrite_required": False,
                    "raw_device_write_allowed": False,
                    "unknown_installed_hash_policy": "block",
                    "replacement": "same-directory-temp-fsync-atomic-replace",
                },
            )

            with mock.patch.object(
                owner,
                "urlopen",
                return_value=FakeResponse(corrupt),
            ):
                status = owner.run_once(repo, state, physical, "e" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(
                status["blocker"],
                "release-agent-refresh-validation-failed",
            )
            self.assertEqual(agent.read_bytes(), legacy)
            self.assertEqual(
                list(agent.parent.glob(".ordax-release-agent.ordax-refresh-*")),
                [],
            )

    def test_existing_different_physical_trust_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(Path(temporary))
            trust_dir = physical / "bootstrap/trust"
            trust_dir.mkdir(parents=True)
            (trust_dir / "release-ed25519.json").write_text(
                '{"different":true}\n',
                encoding="utf-8",
            )

            status = owner.run_once(repo, state, physical, "c" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(status["blocker"], "physical-trust-conflict")
            self.assertFalse(status["physicalTrustEnrolled"])
            self.assertEqual(
                (trust_dir / "release-ed25519.json").read_text(encoding="utf-8"),
                '{"different":true}\n',
            )

    def test_public_evidence_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(Path(temporary))
            policy_path = repo / "docs/contracts/release-trust-policy.json"
            policy = json.loads(policy_path.read_text(encoding="utf-8"))
            policy["public_anchor"][
                "ceremony_evidence_repository_path"
            ] = "../outside.json"
            write_json(policy_path, policy)

            status = owner.run_once(repo, state, physical, "d" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertEqual(status["blocker"], "trust-enrollment-validation-failed")
            self.assertFalse(status["physicalTrustEnrolled"])

    def test_unresolved_group_blocks_public_trust_enrollment(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(Path(temporary))
            minimal_path = repo / "docs/contracts/minimal-bootstrap.json"
            minimal = json.loads(minimal_path.read_text(encoding="utf-8"))
            minimal["artifact_groups"][0]["resolved"] = False
            write_json(minimal_path, minimal)

            status = owner.run_once(repo, state, physical, "e" * 40)

            self.assertEqual(status["status"], "blocked")
            self.assertFalse(status["physicalTrustEnrolled"])

    def test_runtime_owner_has_no_stage_activate_or_reboot_path_yet(self):
        orchestrator = MODULE_PATH.read_text(encoding="utf-8")
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn('"materialize",', orchestrator)
        self.assertNotIn('"install",', orchestrator)
        self.assertIn("release-agent-refresh.json", orchestrator)
        self.assertIn("unknown_installed_hash_policy", orchestrator)
        self.assertIn("os.replace(temporary, target)", orchestrator)
        self.assertNotIn("stage.py", orchestrator)
        self.assertNotIn("activate.py", orchestrator)
        self.assertNotIn("promote.py", orchestrator)
        self.assertNotIn("LoaderEntryOneShot", orchestrator)
        self.assertNotIn("/sys/firmware/efi/efivars", orchestrator)
        self.assertNotIn("power-request", orchestrator)
        self.assertNotIn("reboot -f", agent)
        self.assertNotIn("busybox reboot", agent)
        self.assertNotIn("sysrq", agent)

    def test_agent_maps_development_root_to_real_physical_ordax_root(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn("MOUNTINFO_FILE=${ORDAX_BASE_MOUNTINFO_FILE:-/proc/self/mountinfo}", agent)
        self.assertIn("MOUNT_STAGE_HOST=${ORDAX_BASE_MOUNT_STAGE_ROOT:-/run/ordax-base-owner}", agent)
        self.assertIn("PHYSICAL_MOUNT_CHROOT=/mnt/ordax-device", agent)
        self.assertIn('root_mount_record()', agent)
        self.assertIn('ensure_mount_stage()', agent)
        self.assertIn('mount -t tmpfs -o mode=0700,size=1m tmpfs "$MOUNT_STAGE_HOST"', agent)
        self.assertIn('PHYSICAL_MOUNT_HOST=$MOUNT_STAGE_HOST/physical', agent)
        self.assertIn('mount -o bind "$PHYSICAL_MOUNT_HOST" "$PHYSICAL_BIND_HOST"', agent)
        self.assertIn('$5 == "/"', agent)
        self.assertIn('[ "$root_fstype" = "ext4" ]', agent)
        self.assertIn('/dev/*)', agent)
        self.assertIn('mount -t ext4 -o rw "$root_source" "$PHYSICAL_MOUNT_HOST"', agent)
        self.assertNotIn("release-agent-missing", agent)
        self.assertNotIn("release-channel-missing", agent)
        self.assertNotIn(
            'release_agent=$PHYSICAL_MOUNT_HOST/bootstrap/release-acquisition/ordax-release-agent',
            agent,
        )
        self.assertNotIn(
            'release_channel=$PHYSICAL_MOUNT_HOST/bootstrap/config/release-envelope-url',
            agent,
        )
        self.assertIn('seed_subpath=$(seed_root_subpath "$root_subpath")', agent)
        self.assertIn('host_state=$PHYSICAL_MOUNT_HOST$seed_subpath/state/ordax', agent)
        self.assertIn(
            'OWNER_STATE_CHROOT=$PHYSICAL_MOUNT_CHROOT$seed_subpath/state/ordax',
            agent,
        )
        self.assertIn(
            'OWNER_BASE_ROOT_CHROOT=$PHYSICAL_MOUNT_CHROOT$seed_subpath',
            agent,
        )
        self.assertIn('suffix=${value##*/versions/}', agent)
        self.assertIn('prefix=${value%/versions/*}', agent)
        self.assertIn('--state-root "$OWNER_STATE_CHROOT"', agent)
        self.assertIn('--physical-root "$PHYSICAL_MOUNT_CHROOT"', agent)
        self.assertNotIn("--state-root /var/lib/ordax", agent)
        self.assertNotIn("--physical-root /ordax", agent)
        self.assertIn("write_preflight_status()", agent)
        self.assertIn('"$schema":"ordax.base-update-owner-status/1"', agent)
        self.assertIn("temporary=$status_dir/.owner-status.json.preflight.$", agent)
        self.assertIn('"phase":"physical-root-preflight"', agent)
        self.assertIn("physical-mount-failed", agent)
        self.assertNotIn("release-channel-missing", agent)
        self.assertNotIn("release-agent-missing", agent)
        self.assertNotIn(r'\\$schema', agent)
        self.assertIn("prepare_dev_base_candidate()", agent)
        self.assertIn('DEV_BASE_REQUEST_FILE=$HOST_STATE_ROOT/dev-base-request-sha', agent)
        self.assertIn('/usr/bin/python3 "$channel"', agent)
        self.assertIn('--compatible-worktree /srv/ordax-repo', agent)
        self.assertIn('--ready-pair', agent)
        self.assertIn('--destination-root "$destination"', agent)
        self.assertIn('--version-root "$version_root"', agent)
        self.assertIn('version_root=$OWNER_BASE_ROOT_CHROOT/versions', agent)
        self.assertNotIn("reboot -f", agent)

    def test_dev_base_owner_consumes_only_readonly_same_disk_usb_data(self):
        agent = AGENT.read_text(encoding="utf-8")
        media = agent[agent.index("mount_owner_usb_base_media() {"):
                      agent.index("prepare_dev_base_candidate() {")]
        self.assertIn("--kind owner-data", media)
        self.assertIn("--root-source \"$PHYSICAL_ROOT_SOURCE\"", media)
        self.assertIn("safe_block_source \"$data_device\"", media)
        self.assertIn('blkid "$data_device"', media)
        self.assertIn('LABEL="ORDAX-DATA"', media)
        self.assertIn('TYPE="exfat"', media)
        self.assertLess(media.index('blkid "$data_device"'),
                        media.index("mount -t exfat -o ro,nosuid,nodev,noexec"))

        self.assertIn("mount -t exfat -o ro,nosuid,nodev,noexec", media)
        self.assertIn("mount_record_for \"$OWNER_USB_MEDIA_HOST\"", media)
        self.assertIn("unmount_owner_usb_base_media()", media)
        self.assertNotIn("mount -t exfat -o rw", media)
        prepare = agent[agent.index("prepare_dev_base_candidate() {"):
                        agent.index("prepare_esp_readonly_preflight() {")]
        self.assertIn("media_arg=--usb-media-root=$OWNER_USB_MEDIA_ROOT", prepare)
        self.assertIn("unmount_owner_usb_base_media", prepare)
        self.assertIn("--ready-pair", prepare)
        self.assertLess(prepare.index("unmount_owner_usb_base_media"),
                        prepare.index('artifact_sha=$(read_state_value "$temporary")'))
        self.assertNotIn("LoaderEntryOneShot", prepare)
        self.assertNotIn("reboot -f", prepare)

    def test_agent_publishes_read_only_esp_discovery_without_blocking_candidate_acquisition(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn(
            "ESP_DISCOVERY_FILE=$HOST_STATE_ROOT/base-update/esp-discovery.json",
            agent,
        )
        self.assertIn("PHYSICAL_ROOT_SOURCE=$root_source", agent)
        self.assertIn("discover_esp_read_only()", agent)
        self.assertIn(
            "discovery=/srv/ordax-system/services/base-update/esp_discovery.py",
            agent,
        )
        self.assertIn('--root-source "$PHYSICAL_ROOT_SOURCE"', agent)
        self.assertIn('publish_if_changed "$temporary" "$ESP_DISCOVERY_FILE"', agent)
        self.assertIn('rm -f "$temporary" "$ESP_DISCOVERY_FILE"', agent)
        loop = agent.split("while :; do", 1)[1]
        self.assertLess(
            loop.index("discover_esp_read_only"),
            loop.index("prepare_dev_base_candidate"),
        )
        discovery = agent.split("discover_esp_read_only() {", 1)[1].split("\n}", 1)[0]
        self.assertNotIn("mount ", discovery)
        self.assertNotIn("stage.py", discovery)
        self.assertNotIn("activate.py", discovery)
        self.assertNotIn("LoaderEntryOneShot", discovery)
        self.assertNotIn("reboot", discovery)

    def test_agent_runs_readonly_esp_preflight_once_per_ready_candidate(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn(
            "ESP_READONLY_PREFLIGHT_FILE=$HOST_STATE_ROOT/base-update/esp-readonly-preflight.json",
            agent,
        )
        self.assertIn(
            "ESP_READONLY_PREFLIGHT_SHA_FILE=$HOST_STATE_ROOT/base-update/esp-readonly-preflight-sha",
            agent,
        )
        self.assertIn("prepare_esp_readonly_preflight()", agent)
        self.assertIn(
            "helper=/srv/ordax-system/services/base-update/esp_readonly.py",
            agent,
        )
        self.assertIn('ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")', agent)
        self.assertIn('cached_sha=$(read_state_value "$ESP_READONLY_PREFLIGHT_SHA_FILE")', agent)
        self.assertIn('[ "$cached_sha" = "$ready_sha" ]', agent)
        self.assertIn('--root-source "$PHYSICAL_ROOT_SOURCE"', agent)
        self.assertIn('--mount-root "$ESP_READONLY_MOUNT_ROOT"', agent)
        self.assertIn(
            'write_state_value "$ESP_READONLY_PREFLIGHT_SHA_FILE" "$ready_sha"',
            agent,
        )
        loop = agent.split("while :; do", 1)[1]
        self.assertLess(
            loop.index("prepare_dev_base_candidate"),
            loop.index("prepare_esp_readonly_preflight"),
        )
        preflight = agent.split("prepare_esp_readonly_preflight() {", 1)[1].split(
            "\n}",
            1,
        )[0]
        self.assertNotIn("stage.py", preflight)
        self.assertNotIn("activate.py", preflight)
        self.assertNotIn("LoaderEntryOneShot", preflight)
        self.assertNotIn("reboot", preflight)

    def test_agent_stages_ready_candidate_without_activation_or_reboot(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn(
            "DEV_BASE_STAGED_FILE=$HOST_STATE_ROOT/base-update/dev-base-staged-sha",
            agent,
        )
        self.assertIn(
            "DEV_BASE_STAGE_RESULT_FILE=$HOST_STATE_ROOT/base-update/dev-base-stage-result.json",
            agent,
        )
        self.assertIn(
            "DEV_BASE_STAGE_LOG=$HOST_STATE_ROOT/base-update/dev-physical-stage.log",
            agent,
        )
        self.assertIn("prepare_dev_base_physical_stage()", agent)
        self.assertIn(
            "helper=/srv/ordax-system/services/base-update/dev_physical_stage.py",
            agent,
        )
        self.assertIn('ready_sha=$(read_state_value "$DEV_BASE_READY_FILE")', agent)
        self.assertIn(
            'preflight_sha=$(read_state_value "$ESP_READONLY_PREFLIGHT_SHA_FILE")',
            agent,
        )
        self.assertIn('[ "$preflight_sha" != "$ready_sha" ]', agent)
        self.assertIn('--repo-root /srv/ordax-repo', agent)
        self.assertIn('--root-source "$PHYSICAL_ROOT_SOURCE"', agent)
        self.assertIn('--candidate-root "$candidate_root"', agent)
        self.assertIn('--version-root "$version_root"', agent)
        self.assertIn('--source-commit "$ready_sha"', agent)
        self.assertIn('--mount-root "$ESP_STAGE_MOUNT_ROOT"', agent)
        self.assertIn('"activation_performed": false', agent)
        self.assertIn('"efi_variable_written": false', agent)
        self.assertIn('"reboot_requested": false', agent)
        self.assertIn(
            'write_state_value "$DEV_BASE_STAGED_FILE" "$ready_sha"',
            agent,
        )
        loop = agent.split("while :; do", 1)[1]
        self.assertLess(
            loop.index("prepare_esp_readonly_preflight"),
            loop.index("prepare_dev_base_physical_stage"),
        )
        stage = agent.split("prepare_dev_base_physical_stage() {", 1)[1].split(
            "\n}",
            1,
        )[0]
        self.assertNotIn("activate.py", stage)
        self.assertNotIn("promote.py", stage)
        self.assertNotIn("LoaderEntryOneShot", stage)
        self.assertNotIn("/sys/firmware/efi/efivars", stage)
        self.assertNotIn("reboot -f", stage)
        self.assertNotIn("busybox reboot", stage)
        self.assertNotIn("power-request", stage)

    def test_agent_collects_real_efivarfs_evidence_without_activation(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn(
            "EFIVARFS_PREFLIGHT_FILE=$HOST_STATE_ROOT/base-update/efivarfs-preflight.json",
            agent,
        )
        self.assertIn(
            "EFIVARFS_PREFLIGHT_LOG=$HOST_STATE_ROOT/base-update/efivarfs-preflight.log",
            agent,
        )
        self.assertIn("prepare_efivarfs_preflight_evidence()", agent)
        self.assertIn(
            "helper=/srv/ordax-system/services/base-update/efivarfs_preflight.py",
            agent,
        )
        self.assertIn('"status": "valid"', agent)
        self.assertIn('"uefi_boot_environment_present": true', agent)
        self.assertIn('"writable_mount": true', agent)
        self.assertIn('"direct_mountpoint": true', agent)
        self.assertIn('"probe_only": true', agent)
        self.assertIn('"write_authorized": false', agent)
        self.assertIn('"activation_authorized": false', agent)
        self.assertIn('"variable_written": false', agent)
        self.assertIn('"reboot_requested": false', agent)

        loop = agent.split("while :; do", 1)[1]
        self.assertLess(
            loop.index("prepare_efivarfs_preflight_evidence"),
            loop.index("prepare_dev_base_candidate"),
        )

        fn = agent.split("prepare_efivarfs_preflight_evidence() {", 1)[1].split(
            "\n}",
            1,
        )[0]
        self.assertNotIn("dev_activation_arm.py", fn)
        self.assertNotIn("activate.py", fn)
        self.assertNotIn("LoaderEntryOneShot", fn)
        self.assertNotIn("efivars/LoaderEntryOneShot", fn)
        self.assertNotIn("reboot -f", fn)
        self.assertNotIn("busybox reboot", fn)
        self.assertNotIn("power-request", fn)

    def test_agent_promotes_only_candidate_boot_after_matching_readiness(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn(
            "DEV_BASE_PROMOTED_FILE=$HOST_STATE_ROOT/base-update/dev-base-promoted-sha",
            agent,
        )
        self.assertIn(
            "DEV_BASE_PROMOTION_RESULT_FILE=$HOST_STATE_ROOT/base-update/dev-base-promotion-result.json",
            agent,
        )
        self.assertIn("prepare_dev_base_postboot_promotion()", agent)
        self.assertIn(
            "helper=/srv/ordax-system/services/base-update/dev_postboot_promote.py",
            agent,
        )
        self.assertIn(
            'readiness_sha=$(read_state_value "$DEV_BASE_ACTIVATION_READINESS_SHA_FILE")',
            agent,
        )
        self.assertIn('[ "$readiness_sha" != "$staged_sha" ]', agent)
        self.assertIn("grep -q 'ordax.base_candidate=' /proc/cmdline", agent)
        self.assertIn("grep -q 'ordax.base_slot=' /proc/cmdline", agent)
        self.assertIn('--expected-release-sha "$staged_sha"', agent)
        self.assertIn('--source-sha "$source_sha"', agent)
        self.assertIn('--base-heartbeat "$base_heartbeat"', agent)
        self.assertIn("surface_heartbeat=/run/ordax-update/surface-heartbeat.json", agent)
        self.assertIn('[ -s "$RUNTIME_ROOT$surface_heartbeat" ]', agent)
        self.assertIn('--surface-heartbeat "$surface_heartbeat"', agent)
        self.assertIn('--healthy-sha /run/ordax-update/healthy-sha', agent)
        self.assertIn('"status": "promoted"', agent)
        self.assertIn('"health_verified": true', agent)
        self.assertIn('"postflight_verified": true', agent)
        self.assertIn('"reboot_requested": false', agent)
        self.assertIn('"efi_variable_written": false', agent)
        loop = agent.split("while :; do", 1)[1]
        self.assertLess(
            loop.index("prepare_dev_base_activation_readiness"),
            loop.index("prepare_dev_base_postboot_promotion"),
        )
        # After promotion the verified Surface runtime+pin are installed
        # into offline state, fail-soft, with a named log and retry marker.
        self.assertIn("install_dev_surface_runtime() {", agent)
        self.assertIn("--install-surface-runtime-only", agent)
        self.assertIn(
            '--destination-root "$OWNER_STATE_CHROOT/base-update/dev-candidates"',
            agent,
        )
        self.assertIn('--state-root "$OWNER_STATE_CHROOT"', agent)
        self.assertIn("dev-surface-runtime-install.log", agent)
        self.assertIn("surface-runtime-install failed", agent)
        self.assertIn("promotion unchanged, will retry", agent)
        promote_fn = agent.split("prepare_dev_base_postboot_promotion() {", 1)[1]
        self.assertIn('install_dev_surface_runtime "$staged_sha"', promote_fn)
        # Already-promoted path retries the install instead of returning mute.
        self.assertGreaterEqual(
            promote_fn.count('install_dev_surface_runtime "$staged_sha"'), 2,
        )

    def test_surface_binds_repo_and_ordax_before_starting_owner(self):
        text = SURFACE.read_text(encoding="utf-8")
        self.assertIn('BASE_UPDATE_SOURCE=$SYSTEM_ROOT/services/base-update/agent.sh', text)
        self.assertIn('mount -o bind "$repo_root" "$RUNTIME_ROOT/srv/ordax-repo"', text)
        self.assertIn('mount -o bind /ordax "$RUNTIME_ROOT/ordax"', text)
        self.assertIn("ensure_base_update_agent()", text)
        self.assertIn("REPO_BOUND=0", text)
        self.assertIn("ORDAX_BOUND=0", text)
        self.assertLess(
            text.index("bind_runtime_mounts ||"),
            text.index("ensure_base_update_agent ||"),
        )
        self.assertLess(
            text.index("prepare_power_broker ||"),
            text.index("ensure_base_update_agent ||"),
        )


    def _aura_fixture(self, root: Path):
        repo, state, physical, trust = self.fixture(root)
        digest = "a" * 64
        size = 32
        release = "b" * 40
        lock = b'{"schema":"fixture-aura-lock"}\n'
        launcher = (
            "IMAGE_SHA256=" + digest + "\n"
            "IMAGE_SIZE=" + str(size) + "\n"
        )
        locker = repo / "system/services/local-ai/source-lock.json"
        locker.parent.mkdir(parents=True)
        locker.write_bytes(lock)
        script = repo / "system/services/local-ai/owner-dev-runtime.sh"
        script.write_text(launcher, encoding="utf-8")
        proof = {
            "schema": "prototype-ordax.portable-v4-canonical-release-proof/1",
            "source_commit": release,
            "signed_handoff_verified": True,
            "canonical_materialization_verified": True,
            "canonical_trust_sha256": sha256(trust),
            "canonical_envelope_url": (
                "https://github.com/ordaxsystems/ordax-os/releases/download/"
                f"ordax-stable-v4-{release}/release-envelope.json"
            ),
            "artifacts": {
                "local-ai-runtime.erofs": {
                    "sha256": digest,
                    "size": size,
                },
            },
        }
        write_json(repo / "docs/evidence/canonical-v4-release-proof.json", proof)
        write_json(state / "native-state/first-run.json", CANONICAL_FIRST_RUN_RECEIPT)
        return repo, state, physical, digest, size, release, lock

    def test_optional_aura_never_runs_before_first_run_or_for_stable(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, _trust = self.fixture(Path(temporary))
            with mock.patch.object(owner.subprocess, "Popen", side_effect=AssertionError("unexpected acquisition")):
                dev = owner.run_once(repo, state, physical, "c" * 40, "owner-development")
                stable = owner.run_once(repo, state, physical, "c" * 40, "stable-mvp")
                first_run = owner.run_aura_once(repo, state, physical, "owner-development")
                skipped = owner.run_aura_once(repo, state, physical, "stable-mvp")
            self.assertEqual(dev["status"], "idle")
            self.assertEqual(dev["localAiAcquisitionState"], "first-run-pending")
            self.assertNotIn("localAiAcquisitionState", stable)
            self.assertEqual(first_run["state"], "first-run-pending")
            self.assertEqual(skipped["state"], "unsupported-profile")
            self.assertFalse((state / "base-update/aura-ready.sha256").exists())

    def test_optional_aura_rejects_receipt_the_host_would_reject(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, *_rest = self._aura_fixture(Path(temporary))
            # The shape the orchestrator's old intermediate criterion
            # accepted on its own: strict JSON, completed true, and
            # nothing else. The host's valid_first_run_state() rejects
            # it (no schema, locale, timeZone or accountMode), so the
            # strict verdict keeps eligibility pending and no
            # acquisition subprocess may run.
            write_json(state / "native-state/first-run.json", {"completed": True})
            with mock.patch.object(
                owner.subprocess, "Popen",
                side_effect=_popen_double(AssertionError("unexpected acquisition")),
            ):
                dev = owner.run_once(repo, state, physical, "c" * 40, "owner-development")
                first_run = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(dev["localAiAcquisitionState"], "first-run-pending")
            self.assertEqual(first_run["state"], "first-run-pending")
            self.assertFalse((state / "base-update/aura-ready.sha256").exists())

    def test_optional_aura_exact_signed_acquisition_reuses_private_persisted_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, digest, size, release, lock = self._aura_fixture(Path(temporary))
            image = state / "local-ai" / "sha256" / digest / "local-ai-runtime.erofs"
            calls = []

            class CompletedAgent:
                pid = 987654
                returncode = 0

                def __init__(self, data, rc=0):
                    self.data = data
                    self.returncode = rc

                def communicate(self, timeout):
                    self.timeout = timeout
                    return self.data, b""

                def poll(self):
                    return self.returncode

            def materialize(command, **kwargs):
                calls.append(command)
                self.assertEqual(command[1], "materialize-owner-dev-local-ai")
                self.assertTrue(kwargs["start_new_session"])
                self.assertTrue(kwargs["close_fds"])
                self.assertEqual(command[command.index("--expected-release-commit") + 1], release)
                self.assertEqual(command[command.index("--expected-artifact-sha256") + 1], digest)
                self.assertEqual(command[command.index("--expected-artifact-size") + 1], str(size))
                self.assertEqual(command[command.index("--source-lock") + 1],
                                 str(repo / "system/services/local-ai/source-lock.json"))
                self.assertNotIn("system.erofs", " ".join(command))
                image.parent.mkdir(parents=True)
                for directory in [image.parents[2], image.parents[1], image.parent]:
                    directory.chmod(0o700)
                image.write_bytes(b"x" * size)
                image.chmod(0o600)
                payload = {
                    "status": "materialized-owner-dev-local-ai",
                    "release_commit": release,
                    "source_lock_sha256": sha256(lock),
                    "artifact_sha256": digest,
                    "artifact_path": str(image),
                    "reused": False,
                    "activation_allowed": False,
                }
                return CompletedAgent((json.dumps(payload) + "\n").encode())

            prepared = owner.run_once(repo, state, physical, "c" * 40, "owner-development")
            self.assertEqual(prepared["localAiAcquisitionState"], "worker-eligible")
            with mock.patch.object(owner.subprocess, "Popen", side_effect=_popen_double(materialize)):
                first = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(first["state"], "materialized")
            self.assertEqual(len(calls), 1)
            marker = state / "base-update/aura-ready.sha256"
            self.assertEqual(marker.read_text(encoding="ascii"), digest + "\n")
            self.assertEqual(marker.stat().st_mode & 0o777, 0o600)
            with mock.patch.object(owner.subprocess, "Popen", side_effect=_popen_double(AssertionError("should reuse"))):
                second = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(second["state"], "already-materialized")
            self.assertEqual(len(calls), 1)

            # Same-size tampering invalidates the cache; the verified agent
            # refuses an already existing, inconsistent digest directory.
            image.write_bytes(b"z" * size)
            with mock.patch.object(owner.subprocess, "Popen", side_effect=_popen_double(CompletedAgent(b"", 1))):
                third = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(third["state"], "blocked")
            self.assertFalse(third["boot_authority"])

    def test_optional_aura_timeout_terminates_signed_child_group_without_touching_base(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, *_rest = self._aura_fixture(Path(temporary))
            ready = owner.run_once(repo, state, physical, "c" * 40, "owner-development")
            self.assertEqual(ready["status"], "idle")

            class StalledAgent:
                pid = 987456
                returncode = None
                def communicate(self, timeout):
                    raise subprocess.TimeoutExpired(cmd="signed Aura agent", timeout=timeout)
                def poll(self):
                    return None
                def wait(self, timeout):
                    self.returncode = -15
                    return self.returncode

            calls = []
            with mock.patch.object(owner.subprocess, "Popen", side_effect=_popen_double(StalledAgent())), \
                 mock.patch.object(owner.os, "killpg", side_effect=lambda pid, sig: calls.append((pid, sig))):
                result = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(result["state"], "blocked")
            self.assertIn("bounded timeout", result["detail"])
            self.assertEqual(calls, [(987456, owner.signal.SIGTERM)])
            self.assertFalse((state / "base-update/aura-ready.sha256").exists())
            self.assertEqual(ready["status"], "idle")
            self.assertFalse(ready["rebootRequested"])

    def test_optional_aura_insufficient_space_blocks_only_aura_without_agent(self):
        # #2071: the disk-space check runs before materialization; when
        # persistent space cannot hold the pinned EROFS plus the reserve,
        # only Intelligence degrades -- the signed agent is never invoked,
        # no readiness marker is written and boot authority is untouched.
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, *_rest = self._aura_fixture(Path(temporary))
            ready = owner.run_once(repo, state, physical, "c" * 40, "owner-development")
            self.assertEqual(ready["status"], "idle")
            self.assertEqual(ready["localAiAcquisitionState"], "worker-eligible")
            full = mock.Mock(f_bavail=0, f_frsize=4096)
            with mock.patch.object(owner.os, "statvfs", return_value=full), \
                 mock.patch.object(
                     owner.subprocess, "Popen",
                     side_effect=_popen_double(AssertionError("agent must not run")),
                 ):
                result = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(result["state"], "blocked")
            self.assertIn("insufficient persistent space", result["detail"])
            self.assertFalse(result["boot_authority"])
            self.assertFalse(result["stable_activation"])
            self.assertFalse((state / "base-update/aura-ready.sha256").exists())
            status = json.loads(
                (state / "base-update/aura-status.json").read_text(encoding="utf-8")
            )
            self.assertEqual(status["state"], "blocked")
            self.assertFalse(status["boot_authority"])

    # #2071 regression coverage proposed in review: the branches below
    # (space boundary, unreadable storage budget, activating/malformed
    # agent receipt, candidate diverging from proof/launcher, unenrolled
    # agent/physical trust, prior ready marker, doc anti-drift) had no
    # named test. Common invariant: a blocked Aura run degrades only
    # Intelligence -- no boot authority, no Stable activation, and the
    # persisted aura-status.json agrees with the returned state.
    def _assert_aura_blocked(self, result, state):
        self.assertEqual(result["state"], "blocked")
        self.assertFalse(result["boot_authority"])
        self.assertFalse(result["stable_activation"])
        status = json.loads(
            (state / "base-update/aura-status.json").read_text(encoding="utf-8")
        )
        self.assertEqual(status["state"], "blocked")
        self.assertFalse(status["boot_authority"])
        self.assertFalse(status["stable_activation"])

    def _aura_completed_agent(self, data, returncode=0):
        class CompletedAgent:
            pid = 987654

            def __init__(self, payload, rc):
                self.data = payload
                self.returncode = rc

            def communicate(self, timeout):
                self.timeout = timeout
                return self.data, b""

            def poll(self):
                return self.returncode

        return CompletedAgent(data, returncode)

    def _aura_materializing_agent(self, state, digest, size, release, lock):
        image = state / "local-ai" / "sha256" / digest / "local-ai-runtime.erofs"

        def materialize(command, **kwargs):
            self.assertEqual(command[1], "materialize-owner-dev-local-ai")
            image.parent.mkdir(parents=True)
            for directory in [image.parents[2], image.parents[1], image.parent]:
                directory.chmod(0o700)
            image.write_bytes(b"x" * size)
            image.chmod(0o600)
            payload = {
                "status": "materialized-owner-dev-local-ai",
                "release_commit": release,
                "source_lock_sha256": sha256(lock),
                "artifact_sha256": digest,
                "artifact_path": str(image),
                "reused": False,
                "activation_allowed": False,
            }
            return self._aura_completed_agent((json.dumps(payload) + "\n").encode())

        return materialize

    def test_optional_aura_space_boundary_is_size_plus_reserve(self):
        # One byte below size + reserve blocks without invoking the
        # agent; exactly size + reserve is enough (the check is "<").
        for available, expected in (
            (None, "blocked"),  # filled in below: size + reserve - 1
            ("exact", "materialized"),
        ):
            with self.subTest(expected=expected), \
                    tempfile.TemporaryDirectory() as temporary:
                repo, state, physical, digest, size, release, lock = \
                    self._aura_fixture(Path(temporary))
                ready = owner.run_once(
                    repo, state, physical, "c" * 40, "owner-development",
                )
                self.assertEqual(ready["localAiAcquisitionState"], "worker-eligible")
                budget = size + owner.AURA_MIN_FREE_RESERVE
                if available is None:
                    budget -= 1
                    double = _popen_double(AssertionError("agent must not run"))
                else:
                    double = _popen_double(self._aura_materializing_agent(
                        state, digest, size, release, lock,
                    ))
                space = mock.Mock(f_bavail=budget, f_frsize=1)
                with mock.patch.object(owner.os, "statvfs", return_value=space), \
                        mock.patch.object(owner.subprocess, "Popen", side_effect=double):
                    result = owner.run_aura_once(
                        repo, state, physical, "owner-development",
                    )
                self.assertEqual(result["state"], expected)
                self.assertFalse(result["boot_authority"])
                self.assertFalse(result["stable_activation"])
                marker = state / "base-update/aura-ready.sha256"
                if expected == "blocked":
                    self.assertIn("insufficient persistent space", result["detail"])
                    self._assert_aura_blocked(result, state)
                    self.assertFalse(marker.exists())
                else:
                    self.assertEqual(marker.read_text(encoding="ascii"), digest + "\n")

    def test_optional_aura_statvfs_failure_blocks_only_aura(self):
        # #2071: without a readable disk budget, only Intelligence
        # degrades; the signed agent is never invoked.
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, *_rest = self._aura_fixture(Path(temporary))
            ready = owner.run_once(repo, state, physical, "c" * 40, "owner-development")
            self.assertEqual(ready["localAiAcquisitionState"], "worker-eligible")
            with mock.patch.object(owner.os, "statvfs", side_effect=OSError("gone")), \
                    mock.patch.object(
                        owner.subprocess, "Popen",
                        side_effect=_popen_double(AssertionError("agent must not run")),
                    ):
                result = owner.run_aura_once(repo, state, physical, "owner-development")
            self._assert_aura_blocked(result, state)
            self.assertIn("storage budget is unavailable", result["detail"])
            self.assertFalse((state / "base-update/aura-ready.sha256").exists())
            self.assertFalse((state / "base-update/aura-acquisition.json").exists())

    def test_optional_aura_rejects_activating_or_malformed_agent_receipt(self):
        # The non-activating invariant of #2071 applied to the receipt
        # the orchestrator validates: anything other than the exact
        # pinned, activation_allowed=false receipt blocks, with no
        # ready marker and no durable acquisition receipt.
        cases = (
            ("activation-allowed", "receipt conflicts with the pinned candidate"),
            ("extra-key", "receipt conflicts with the pinned candidate"),
            ("wrong-artifact-path", "receipt conflicts with the pinned candidate"),
            ("reused-not-bool", "receipt conflicts with the pinned candidate"),
            ("not-json", "receipt is invalid JSON"),
            ("oversized", "exceeds bounded receipt size"),
        )
        for name, detail in cases:
            with self.subTest(case=name), \
                    tempfile.TemporaryDirectory() as temporary:
                repo, state, physical, digest, size, release, lock = \
                    self._aura_fixture(Path(temporary))
                owner.run_once(repo, state, physical, "c" * 40, "owner-development")
                image = state / "local-ai" / "sha256" / digest / "local-ai-runtime.erofs"
                payload = {
                    "status": "materialized-owner-dev-local-ai",
                    "release_commit": release,
                    "source_lock_sha256": sha256(lock),
                    "artifact_sha256": digest,
                    "artifact_path": str(image),
                    "reused": False,
                    "activation_allowed": False,
                }
                if name == "activation-allowed":
                    payload["activation_allowed"] = True
                elif name == "extra-key":
                    payload["extra"] = True
                elif name == "wrong-artifact-path":
                    payload["artifact_path"] = str(image.with_name("other.erofs"))
                elif name == "reused-not-bool":
                    payload["reused"] = "yes"
                if name == "not-json":
                    stdout = b"not-json\n"
                elif name == "oversized":
                    stdout = b"x" * (owner.MAX_RECEIPT_BYTES + 1)
                else:
                    stdout = (json.dumps(payload) + "\n").encode()
                with mock.patch.object(
                    owner.subprocess, "Popen",
                    side_effect=_popen_double(self._aura_completed_agent(stdout)),
                ):
                    result = owner.run_aura_once(
                        repo, state, physical, "owner-development",
                    )
                self._assert_aura_blocked(result, state)
                self.assertIn(detail, result["detail"])
                self.assertFalse((state / "base-update/aura-ready.sha256").exists())
                self.assertFalse((state / "base-update/aura-acquisition.json").exists())

    def test_optional_aura_rejects_candidate_diverging_from_launcher_or_proof(self):
        # Every _aura_candidate branch beyond the already-covered
        # unpinned-trust case: launcher digest/size, unverified signed
        # handoff, envelope URL for another commit, and artifact sizes
        # outside 0 < size < 4 GiB. The agent must never run.
        cases = (
            ("launcher-digest", "signed Aura image differs from active Native launcher"),
            ("launcher-size", "signed Aura image differs from active Native launcher"),
            ("handoff-unverified", "canonical signed v4 Aura evidence differs"),
            ("envelope-other-commit", "canonical signed v4 Aura evidence differs"),
            ("size-zero", "digest or size is invalid"),
            ("size-too-large", "digest or size is invalid"),
        )
        for name, detail in cases:
            with self.subTest(case=name), \
                    tempfile.TemporaryDirectory() as temporary:
                repo, state, physical, digest, size, release, _lock = \
                    self._aura_fixture(Path(temporary))
                owner.run_once(repo, state, physical, "c" * 40, "owner-development")
                proof_path = repo / "docs/evidence/canonical-v4-release-proof.json"
                proof = json.loads(proof_path.read_text(encoding="utf-8"))
                launcher = repo / "system/services/local-ai/owner-dev-runtime.sh"
                if name == "launcher-digest":
                    launcher.write_text(
                        "IMAGE_SHA256=" + "d" * 64 + "\n"
                        "IMAGE_SIZE=" + str(size) + "\n",
                        encoding="utf-8",
                    )
                elif name == "launcher-size":
                    launcher.write_text(
                        "IMAGE_SHA256=" + digest + "\n"
                        "IMAGE_SIZE=" + str(size + 1) + "\n",
                        encoding="utf-8",
                    )
                elif name == "handoff-unverified":
                    proof["signed_handoff_verified"] = False
                    write_json(proof_path, proof)
                elif name == "envelope-other-commit":
                    proof["canonical_envelope_url"] = (
                        "https://github.com/ordaxsystems/ordax-os/releases/download/"
                        "ordax-stable-v4-" + "e" * 40 + "/release-envelope.json"
                    )
                    write_json(proof_path, proof)
                else:
                    bad_size = 0 if name == "size-zero" else 4 << 30
                    proof["artifacts"]["local-ai-runtime.erofs"]["size"] = bad_size
                    write_json(proof_path, proof)
                    launcher.write_text(
                        "IMAGE_SHA256=" + digest + "\n"
                        "IMAGE_SIZE=" + str(bad_size) + "\n",
                        encoding="utf-8",
                    )
                with mock.patch.object(
                    owner.subprocess, "Popen",
                    side_effect=_popen_double(AssertionError("agent must not run")),
                ):
                    result = owner.run_aura_once(
                        repo, state, physical, "owner-development",
                    )
                self._assert_aura_blocked(result, state)
                self.assertIn(detail, result["detail"])
                self.assertFalse((state / "base-update/aura-ready.sha256").exists())

    def test_optional_aura_rejects_unenrolled_agent_or_physical_trust(self):
        # run_aura_once revalidates the physical release-agent binary
        # and the physical trust against the repository pins before
        # any acquisition subprocess.
        cases = (
            ("agent-diverges-from-pin", "not the exact enrolled release binary"),
            ("physical-trust-diverges", "physical trust conflicts"),
        )
        for name, detail in cases:
            with self.subTest(case=name), \
                    tempfile.TemporaryDirectory() as temporary:
                repo, state, physical, *_rest = self._aura_fixture(Path(temporary))
                owner.run_once(repo, state, physical, "c" * 40, "owner-development")
                if name == "agent-diverges-from-pin":
                    agent = physical / owner.RELEASE_AGENT_RELATIVE
                    agent.write_bytes(agent.read_bytes() + b"-tampered")
                else:
                    trust = physical / owner.PHYSICAL_TRUST_RELATIVE
                    trust.write_bytes(b'{"tampered":true}\n')
                with mock.patch.object(
                    owner.subprocess, "Popen",
                    side_effect=_popen_double(AssertionError("agent must not run")),
                ):
                    result = owner.run_aura_once(
                        repo, state, physical, "owner-development",
                    )
                self._assert_aura_blocked(result, state)
                self.assertIn(detail, result["detail"])
                self.assertFalse((state / "base-update/aura-ready.sha256").exists())

    def test_optional_aura_blocked_run_preserves_prior_ready_marker(self):
        # Characterization of current behavior: a later blocked run
        # does not erase a previously verified ready marker (the
        # Native launcher rehashes the EROFS before executing it).
        # Clearing the marker on block instead is an owner decision;
        # this test is the conscious change point if that is chosen.
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, digest, size, release, lock = \
                self._aura_fixture(Path(temporary))
            owner.run_once(repo, state, physical, "c" * 40, "owner-development")
            with mock.patch.object(
                owner.subprocess, "Popen",
                side_effect=_popen_double(self._aura_materializing_agent(
                    state, digest, size, release, lock,
                )),
            ):
                first = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(first["state"], "materialized")
            marker = state / "base-update/aura-ready.sha256"
            marker_bytes = marker.read_bytes()
            self.assertEqual(marker_bytes, (digest + "\n").encode("ascii"))
            proof_path = repo / "docs/evidence/canonical-v4-release-proof.json"
            proof = json.loads(proof_path.read_text(encoding="utf-8"))
            proof["canonical_trust_sha256"] = "f" * 64
            write_json(proof_path, proof)
            with mock.patch.object(
                owner.subprocess, "Popen",
                side_effect=_popen_double(AssertionError("agent must not run")),
            ):
                second = owner.run_aura_once(repo, state, physical, "owner-development")
            self._assert_aura_blocked(second, state)
            self.assertEqual(marker.read_bytes(), marker_bytes)

    def test_aura_delivery_docs_match_governed_wiring_source(self):
        # Anti-drift (#2071): the governed delivery wiring exists in
        # source (run_aura_once/_acquire_owner_dev_aura), so the docs
        # must not claim it is missing, while the physical gates
        # (publication/staging, hardware rollback, real inference)
        # must remain declared.
        readme = (ROOT / "bootstrap/release-acquisition/README.md").read_text(
            encoding="utf-8",
        )
        intelligence = (ROOT / "docs/INTELLIGENCE.md").read_text(encoding="utf-8")
        self.assertNotIn("not delivery wiring", readme)
        self.assertNotIn(
            "disk-space checks, recovery/rollback receipts and real", readme,
        )
        self.assertNotIn("entrega verificada,", intelligence)
        for text in (readme, intelligence):
            self.assertIn("run_aura_once", text)
            self.assertIn("aura-status.json", text)
        self.assertIn("recovery/rollback receipts on hardware", readme)
        self.assertIn("prova física de inferência", intelligence)

    def _materialize_fixture(self, root: Path, agent_script: str) -> Path:
        physical = root / "physical"
        agent = physical / owner.RELEASE_AGENT_RELATIVE
        agent.parent.mkdir(parents=True)
        agent.write_text(agent_script)
        agent.chmod(0o755)
        channel = physical / owner.RELEASE_CHANNEL_RELATIVE
        channel.parent.mkdir(parents=True, exist_ok=True)
        channel.write_text("https://example.invalid/envelope.json\n")
        return physical

    def test_signed_release_materialize_timeout_kills_whole_process_group(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            marker = root / "orphan-survived"
            physical = self._materialize_fixture(
                root,
                "#!/bin/sh\n"
                f"(sleep 2; touch {marker}) &\n"
                "sleep 60\n",
            )
            with mock.patch.object(owner, "MATERIALIZE_TIMEOUT_SECONDS", 1):
                with self.assertRaises(owner.OwnerError) as raised:
                    owner._materialize_signed_release(physical, "a" * 40)
            self.assertIn("timed out", str(raised.exception))
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline and not marker.exists():
                time.sleep(0.1)
            self.assertFalse(
                marker.exists(),
                "timed-out materialize left an orphaned grandchild running",
            )

    def test_signed_release_materialize_accepts_canonical_receipt(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source_sha = "b" * 40
            physical = self._materialize_fixture(
                root,
                "#!/bin/sh\n"
                "root=\n"
                "while [ $# -gt 0 ]; do\n"
                "  if [ \"$1\" = \"--root\" ]; then root=$2; fi\n"
                "  shift\n"
                "done\n"
                f"mkdir -p \"$root/releases/{source_sha}\"\n"
                f"printf '%s' '{{\"status\":\"materialized\",\"source_commit\":\"{source_sha}\","
                f"\"release_path\":\"REPLACE_ROOT/releases/{source_sha}\","
                "\"artifacts\":[\"system.tar\"],\"idempotent\":false}'\n",
            )
            script = (physical / owner.RELEASE_AGENT_RELATIVE).read_text()
            (physical / owner.RELEASE_AGENT_RELATIVE).write_text(
                script.replace("REPLACE_ROOT", str(physical))
            )
            result = owner._materialize_signed_release(physical, source_sha)
            self.assertEqual(result, (source_sha, False))

    def test_signed_release_materialize_reports_agent_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            physical = self._materialize_fixture(
                Path(temporary),
                "#!/bin/sh\necho broken-agent >&2\nexit 3\n",
            )
            with self.assertRaises(owner.OwnerError) as raised:
                owner._materialize_signed_release(physical, "c" * 40)
            self.assertIn(
                "signed release materialization failed: broken-agent",
                str(raised.exception),
            )

    def test_optional_aura_rejects_unpinned_proof_without_invoking_agent(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, digest, size, release, lock = self._aura_fixture(Path(temporary))
            owner.run_once(repo, state, physical, "c" * 40, "owner-development")
            proof_path = repo / "docs/evidence/canonical-v4-release-proof.json"
            proof = json.loads(proof_path.read_text(encoding="utf-8"))
            proof["canonical_trust_sha256"] = "f" * 64
            write_json(proof_path, proof)
            with mock.patch.object(owner.subprocess, "Popen", side_effect=_popen_double(AssertionError("untrusted proof"))):
                status = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(status["state"], "blocked")
            self.assertFalse((state / "base-update/aura-ready.sha256").exists())

    def test_base_owner_never_blocks_on_optional_aura_and_worker_honors_pending_base(self):
        with tempfile.TemporaryDirectory() as temporary:
            repo, state, physical, *_other = self._aura_fixture(Path(temporary))
            with mock.patch.object(owner.subprocess, "Popen", side_effect=_popen_double(AssertionError("Base update must not download Aura"))):
                status = owner.run_once(repo, state, physical, "c" * 40, "owner-development")
            self.assertEqual(status["localAiAcquisitionState"], "worker-eligible")
            (state / "boot-refresh-required").write_text("c" * 40 + "\n")
            blocked = owner.run_aura_once(repo, state, physical, "owner-development")
            self.assertEqual(blocked["state"], "deferred-base-update")
            self.assertFalse((state / "base-update/aura-ready.sha256").exists())

    def test_optional_aura_uses_one_supervised_worker_without_stalling_esp(self):
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn("launch_optional_aura_worker()", agent)
        self.assertIn("stop_aura_worker()", agent)
        self.assertIn("--acquire-aura-only", agent)
        self.assertIn("AURA_WORKER_PID=$!", agent)
        self.assertIn("trap stop_aura_worker EXIT", agent)
        self.assertIn("base_update_priority_pending() {", agent)
        self.assertIn("reconcile_optional_aura_worker() {", agent)
        self.assertIn('if [ "$DISTRIBUTION_PROFILE" != owner-development ] ||', agent)
        self.assertIn('if base_update_priority_pending; then\n            stop_aura_worker\n        fi', agent)
        self.assertIn('        reconcile_optional_aura_worker\n    else', agent)
        self.assertIn('        stop_aura_worker\n        write_preflight_status', agent)
        self.assertIn('[ ! -L "$HOST_STATE_ROOT/boot-refresh-required" ] || return 0', agent)
        self.assertIn('[ "$aura_stop_ticks" -lt 8 ]', agent)
        self.assertIn('kill -KILL "$AURA_WORKER_PID"', agent)
        self.assertIn('"/proc/$AURA_WORKER_PID/stat"', agent)
        self.assertIn("Z|X) break", agent)
        self.assertIn("Z|X) ;;", agent)
        self.assertLess(
            agent.rindex("discover_esp_read_only\n        prepare_efivarfs_preflight_evidence"),
            agent.rindex("reconcile_optional_aura_worker\n    else"),
        )
        self.assertLess(
            agent.rindex("prepare_dev_base_postboot_confirmation\n        fi"),
            agent.rindex("reconcile_optional_aura_worker\n    else"),
        )
        orchestrator = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn('parser.add_argument("--acquire-aura-only", action="store_true")', orchestrator)
        self.assertIn("start_new_session=True, close_fds=True", orchestrator)
        self.assertIn("os.killpg(process.pid, signal.SIGTERM)", orchestrator)
        self.assertIn("signal.signal(signal.SIGTERM, terminate_optional_aura)", orchestrator)

    def test_optional_aura_priority_is_bound_to_canonical_base_pending_marker(self):
        agent = AGENT.read_text(encoding="utf-8")
        self.assertEqual(agent.count("base_update_priority_pending() {"), 1)
        self.assertEqual(agent.count("reconcile_optional_aura_worker() {"), 1)
        self.assertIn(
            '    [ -e "$HOST_STATE_ROOT/boot-refresh-required" ] ||\n'
            '        [ -L "$HOST_STATE_ROOT/boot-refresh-required" ]',
            agent,
        )
        self.assertIn(
            "    if [ \"$DISTRIBUTION_PROFILE\" != owner-development ] ||\n"
            "       base_update_priority_pending; then\n"
            "        stop_aura_worker\n"
            "        return 0\n"
            "    fi\n"
            "    launch_optional_aura_worker",
            agent,
        )
        # This is deliberately one owner process and one pending-Base marker,
        # not a second job queue, updater or retry daemon.
        self.assertNotIn("aura-background-updater", agent)
        subprocess.run(["sh", "-n", str(AGENT)], check=True)

    def test_optional_aura_uses_existing_runtime_watch_and_update_owner(self):
        run = (ROOT / "bootstrap/dev-base/ordax-run").read_text(encoding="utf-8")
        agent = AGENT.read_text(encoding="utf-8")
        self.assertIn('ORDAX_BASE_DISTRIBUTION_PROFILE="$DISTRIBUTION_PROFILE"', agent)
        self.assertIn("AURA_READY_MARKER=$STATE_DIR/base-update/aura-ready.sha256", run)
        self.assertIn('bb grep -qx "IMAGE_SHA256=$ready_hash" "$LOCAL_AI_LIFECYCLE"', run)
        self.assertIn("local_ai_lifecycle start", run)
        self.assertLess(run.index("local_ai_lifecycle start\n\n# Observe late"),
                        run.index("watch_optional_aura &\nWATCH_PID=$!"))
        self.assertNotIn("SURFACE_RUNTIME_PROVISION_MARKER", run)
        subprocess.run(["sh", "-n", str(ROOT / "bootstrap/dev-base/ordax-run")], check=True)
        subprocess.run(["sh", "-n", str(AGENT)], check=True)


if __name__ == "__main__":
    unittest.main()

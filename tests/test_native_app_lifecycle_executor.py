from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

RUNTIME = Path(__file__).resolve().parents[1] / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

import native_app_artifact_store as artifacts
import native_app_lifecycle_executor as lifecycle

COMMIT = "a" * 40


def artifact(name: str, payload: bytes) -> dict:
    return {
        "name": name,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size": len(payload),
    }


def request(operation: str = "install") -> dict:
    return {
        "schema": "ordax.app-lifecycle-request/1",
        "requestId": f"store:{operation}:notes:test",
        "appId": "notes",
        "operation": operation,
        "source": "store",
        "authority": "none",
    }


class Result:
    def __init__(self, stdout: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.stderr = ""
        self.returncode = returncode


class NativeAppLifecycleExecutorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.cache = self.root / "artifacts"
        self.slot_root = self.root / "slots"
        self.trust = self.root / "trust.json"
        self.trust.write_text("{}\n", encoding="utf-8")
        self.channel = str(self.root / "ordax-runtime-component-channel")
        self.watermark = self.root / "store" / "catalog-watermark.json"
        self.watermark.parent.mkdir(mode=0o700)
        self.watermark.write_text(
            json.dumps({
                "schema": "ordax.store-catalog-watermark/1",
                "sequence": 9,
                "catalogSha256": "f" * 64,
            }, sort_keys=True, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )

        self.release_bytes = b'{"release":"notes"}\n'
        self.package_bytes = b"notes-package"
        self.compatibility_bytes = b'{"compatibility":"notes"}\n'
        self.envelope_bytes = (
            json.dumps(
                {
                    "$schema": "prototype-ordax.runtime-component-envelope/1",
                    "payload": base64.b64encode(self.release_bytes).decode("ascii"),
                    "signature": base64.b64encode(bytes(range(64))).decode("ascii"),
                    "key_id": "ordax-runtime-components-v1",
                },
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        ).encode("utf-8")
        self.artifact_set = {
            "package": artifact("notes.zip", self.package_bytes),
            "release": artifact("notes.release.json", self.release_bytes),
            "compatibility": artifact("notes.compatibility.json", self.compatibility_bytes),
            "componentEnvelope": artifact(
                "notes.runtime-component-envelope.json",
                self.envelope_bytes,
            ),
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def plan(self, operation: str = "install", *, candidate: bool = True) -> dict:
        return {
            "schema": "ordax.app-lifecycle-plan/2",
            "request": request(operation),
            "catalogSequence": 9,
            "catalogSha256": "f" * 64,
            "catalogSourceCommit": COMMIT,
            "expectedActivation": (
                {"source": "absent", "revision": 0, "version": None, "sourceCommit": None}
                if operation == "install"
                else {
                    "source": "slot",
                    "revision": 2 if operation == "update" else 12,
                    "version": "0.4.2" if operation == "update" else "0.4.3",
                    "sourceCommit": COMMIT,
                }
            ),
            "candidate": (
                {
                    "appId": "notes",
                    "version": "0.4.3",
                    "sourceCommit": COMMIT,
                    "artifacts": self.artifact_set,
                }
                if candidate
                else None
            ),
            "authority": "none",
        }

    def cache_all(self) -> None:
        for role, payload in {
            "package": self.package_bytes,
            "release": self.release_bytes,
            "compatibility": self.compatibility_bytes,
            "componentEnvelope": self.envelope_bytes,
        }.items():
            artifacts.store_verified_artifact(
                self.artifact_set[role],
                payload,
                root=str(self.cache),
            )

    def install_runner(self, operation: str = "install", slot_override: str | None = None):
        calls = []
        status_reads = 0

        def runner(argv, **kwargs):
            calls.append((list(argv), dict(kwargs)))
            command = argv[1]
            if command == "verify-envelope-v2":
                self.assertEqual(Path(argv[argv.index("--envelope") + 1]).name, "notes.runtime-component-envelope.json")
                self.assertEqual(Path(argv[argv.index("--compatibility") + 1]).name, "notes.compatibility.json")
                return Result(
                    "\n".join([
                        "RUNTIME_COMPONENT_RELEASE_V2_VERIFIED=YES",
                        "COMPONENT_ID=notes",
                        "COMPONENT_VERSION=0.4.3",
                        f"SOURCE_COMMIT={COMMIT}",
                        "PENDING_HEALTH_REQUIRED=YES",
                        "DIRECT_ACTIVATION_ALLOWED=NO",
                        "",
                    ])
                )
            if command == "stage-v2":
                self.assertEqual(Path(argv[argv.index("--package") + 1]).name, "notes.zip")
                self.assertEqual(Path(argv[argv.index("--compatibility") + 1]).name, "notes.compatibility.json")
                slot = slot_override if slot_override is not None else self.slot_root / "notes" / "versions" / "0.4.3" / COMMIT
                return Result(
                    "\n".join([
                        "RUNTIME_COMPONENT_RELEASE_V2_STAGED=YES",
                        "COMPONENT_ID=notes",
                        "COMPONENT_VERSION=0.4.3",
                        f"SOURCE_COMMIT={COMMIT}",
                        f"SLOT={slot}",
                        "SLOT_CHANGED=true",
                        "PENDING_HEALTH_REQUIRED=YES",
                        "ACTIVATED=NO",
                        "",
                    ])
                )
            if command == "verify-slot-v2":
                return Result(
                    "\n".join([
                        "RUNTIME_COMPONENT_RELEASE_V2_SLOT_VERIFIED=YES",
                        "COMPONENT_ID=notes",
                        "COMPONENT_VERSION=0.4.3",
                        f"SOURCE_COMMIT={COMMIT}",
                        "DIRECT_ACTIVATION_ALLOWED=NO",
                        "",
                    ])
                )
            if command == "arm-pending":
                self.assertEqual(
                    argv[argv.index("--expected-revision") + 1],
                    "2" if operation == "update" else "0",
                )
                return Result(
                    "\n".join([
                        "RUNTIME_COMPONENT_PENDING_ARMED=YES",
                        "COMPONENT_ID=notes",
                        "REVISION=3",
                        "PENDING_VERSION=0.4.3",
                        f"PENDING_SOURCE_COMMIT={COMMIT}",
                        "PENDING_HEALTH=unknown",
                        "RUNTIME_ACTIVATED=NO",
                        "",
                    ])
                )
            if command == "status":
                nonlocal status_reads
                status_reads += 1
                self.assertEqual(argv[argv.index("--component") + 1], "notes")
                current = (
                    {"version": "0.4.2", "source_commit": COMMIT}
                    if operation == "update" else None
                )
                return Result(json.dumps({
                    "$schema": "prototype-ordax.runtime-component-activation-state/1",
                    "component_id": "notes",
                    "revision": (2 if operation == "update" else 0)
                    if status_reads == 1 else 3,
                    "current": current,
                    "previous": None,
                    "pending": (
                        None if status_reads == 1
                        else {"version": "0.4.3", "source_commit": COMMIT}
                    ),
                    "rejected": None,
                    "pending_health": "unknown",
                }) + "\n")
            self.fail(f"unexpected command: {command}")

        return calls, runner

    def test_install_uses_only_verified_offline_cache_and_stops_at_pending_health(self) -> None:
        self.cache_all()
        calls, runner = self.install_runner()
        result = lifecycle.execute_offline_lifecycle_plan(
            self.plan(),
            artifact_root=str(self.cache),
            channel_bin=self.channel,
            trust_path=str(self.trust),
            slot_root=str(self.slot_root),
            watermark_path=str(self.watermark),
            runner=runner,
        )
        self.assertEqual(
            [argv[1] for argv, _kwargs in calls],
            ["status", "verify-envelope-v2", "stage-v2", "verify-slot-v2", "arm-pending", "status"],
        )
        for argv, kwargs in calls:
            self.assertNotIn("promote-state", argv)
            self.assertNotIn("record-health", argv)
            self.assertNotIn("http", " ".join(argv).lower())
            self.assertFalse(kwargs["check"])
            self.assertTrue(kwargs["capture_output"])
        self.assertEqual(result["state"], "pending-health")
        self.assertFalse(result["activated"])
        self.assertFalse(result["appDataTouched"])
        self.assertFalse(result["artifactCachePurged"])
        self.assertEqual(result["revision"], 3)

    def test_staged_slot_outside_canonical_root_is_refused_before_verify_or_arm(self) -> None:
        self.cache_all()
        bad_slots = [
            str(self.root / "evil-outside-root" / "notes" / "0.4.3"),
            str(self.slot_root / "notes" / ".." / ".." / "evil"),
            str(self.slot_root),
            "notes/versions/0.4.3",
            "",
        ]
        for bad in bad_slots:
            with self.subTest(slot=bad):
                calls, runner = self.install_runner(slot_override=bad)
                with self.assertRaisesRegex(
                    lifecycle.NativeAppLifecycleError,
                    "stage-v2 did not return canonical slot",
                ):
                    lifecycle.execute_offline_lifecycle_plan(
                        self.plan(),
                        artifact_root=str(self.cache),
                        channel_bin=self.channel,
                        trust_path=str(self.trust),
                        slot_root=str(self.slot_root),
                        watermark_path=str(self.watermark),
                        runner=runner,
                    )
                commands = [argv[1] for argv, _kwargs in calls]
                self.assertNotIn("verify-slot-v2", commands)
                self.assertNotIn("arm-pending", commands)

    def test_staged_slot_with_dotdot_staying_inside_root_is_canonicalized(self) -> None:
        self.cache_all()
        messy = str(self.slot_root / "notes" / "versions" / ".." / "versions" / "0.4.3" / COMMIT)
        calls, runner = self.install_runner(slot_override=messy)
        result = lifecycle.execute_offline_lifecycle_plan(
            self.plan(),
            artifact_root=str(self.cache),
            channel_bin=self.channel,
            trust_path=str(self.trust),
            slot_root=str(self.slot_root),
            watermark_path=str(self.watermark),
            runner=runner,
        )
        self.assertEqual(result["state"], "pending-health")
        expected = str(self.slot_root / "notes" / "versions" / "0.4.3" / COMMIT)
        for argv, _kwargs in calls:
            if argv[1] in ("verify-slot-v2", "arm-pending"):
                self.assertEqual(argv[argv.index("--slot") + 1], expected)

    def test_update_has_same_nonactivating_stage_boundary(self) -> None:
        self.cache_all()
        calls, runner = self.install_runner("update")
        result = lifecycle.execute_offline_lifecycle_plan(
            self.plan("update"),
            artifact_root=str(self.cache),
            channel_bin=self.channel,
            trust_path=str(self.trust),
            slot_root=str(self.slot_root),
            watermark_path=str(self.watermark),
            runner=runner,
        )
        self.assertEqual(result["operation"], "update")
        self.assertEqual(result["state"], "pending-health")
        self.assertEqual([argv[1] for argv, _ in calls][-2:], ["arm-pending", "status"])

    def test_missing_cached_artifact_fails_before_runtime_channel(self) -> None:
        # Only three of four artifacts exist.
        for role, payload in {
            "release": self.release_bytes,
            "compatibility": self.compatibility_bytes,
            "componentEnvelope": self.envelope_bytes,
        }.items():
            artifacts.store_verified_artifact(
                self.artifact_set[role],
                payload,
                root=str(self.cache),
            )
        calls = []

        def runner(*args, **kwargs):
            calls.append((args, kwargs))
            return Result()

        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError,
            "not available offline",
        ):
            lifecycle.execute_offline_lifecycle_plan(
                self.plan(),
                artifact_root=str(self.cache),
                channel_bin=self.channel,
                trust_path=str(self.trust),
                slot_root=str(self.slot_root),
                watermark_path=str(self.watermark),
                runner=runner,
            )
        self.assertEqual(calls, [])

    def test_envelope_release_byte_drift_fails_before_runtime_channel(self) -> None:
        self.cache_all()
        drifted_release = b'{"release":"other"}\n'
        drifted = artifact("notes.release.json", drifted_release)
        artifacts.store_verified_artifact(drifted, drifted_release, root=str(self.cache))
        plan = self.plan()
        plan["candidate"]["artifacts"]["release"] = drifted
        calls = []

        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError,
            "release binding mismatch",
        ):
            lifecycle.execute_offline_lifecycle_plan(
                plan,
                artifact_root=str(self.cache),
                channel_bin=self.channel,
                trust_path=str(self.trust),
                slot_root=str(self.slot_root),
                watermark_path=str(self.watermark),
                runner=lambda *args, **kwargs: calls.append((args, kwargs)),
            )
        self.assertEqual(calls, [])

    def test_remove_resolves_exact_current_revision_and_preserves_data_and_cache(self) -> None:
        calls = []
        status_reads = 0

        def runner(argv, **kwargs):
            nonlocal status_reads
            calls.append(list(argv))
            if argv[1] == "status":
                status_reads += 1
                return Result(json.dumps({
                    "$schema": "prototype-ordax.runtime-component-activation-state/1",
                    "component_id": "notes",
                    "revision": 12 if status_reads == 1 else 13,
                    "current": (
                        {"version": "0.4.3", "source_commit": COMMIT}
                        if status_reads == 1 else None
                    ),
                    "previous": None,
                    "pending": None,
                    "rejected": None,
                    "pending_health": "unknown",
                    "removed_identity": (
                        None if status_reads == 1
                        else {"version": "0.4.3", "source_commit": COMMIT}
                    ),
                    "user_removed": status_reads == 2,
                }) + "\n")
            if argv[1] == "uninstall-state":
                self.assertEqual(argv[argv.index("--expected-revision") + 1], "12")
                return Result(
                    "\n".join([
                        "RUNTIME_COMPONENT_STATE_UNINSTALLED=YES",
                        "COMPONENT_ID=notes",
                        "REVISION=13",
                        "CURRENT_PRESENT=NO",
                        "APP_DATA_TOUCHED=NO",
                        "SLOT_CACHE_PURGED=NO",
                        "",
                    ])
                )
            self.fail(f"unexpected command: {argv[1]}")

        result = lifecycle.execute_offline_lifecycle_plan(
            self.plan("remove", candidate=False),
            channel_bin=self.channel,
            trust_path=str(self.trust),
            slot_root=str(self.slot_root),
            watermark_path=str(self.watermark),
            runner=runner,
        )
        self.assertEqual([argv[1] for argv in calls], ["status", "uninstall-state", "status"])
        self.assertEqual(result["state"], "removed")
        self.assertFalse(result["appDataTouched"])
        self.assertFalse(result["artifactCachePurged"])
        self.assertEqual(result["revision"], 13)

    def test_install_cannot_report_accepted_when_go_status_did_not_commit_pending(self) -> None:
        self.cache_all()
        calls, valid_runner = self.install_runner()

        def stale_runner(argv, **kwargs):
            result = valid_runner(argv, **kwargs)
            if argv[1] == "status" and any(
                call[0][1] == "arm-pending" for call in calls
            ):
                state = json.loads(result.stdout)
                state["pending"] = None
                return Result(json.dumps(state) + "\n")
            return result

        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError, "not durably observed"
        ):
            lifecycle.execute_offline_lifecycle_plan(
                self.plan(),
                artifact_root=str(self.cache),
                channel_bin=self.channel,
                trust_path=str(self.trust),
                slot_root=str(self.slot_root),
                watermark_path=str(self.watermark),
                runner=stale_runner,
            )
        self.assertEqual(calls[-1][0][1], "status")

    def test_install_rejects_wrong_persisted_revision_or_health(self) -> None:
        self.cache_all()
        for key, value in [("revision", 2), ("pending_health", "healthy")]:
            calls, valid_runner = self.install_runner()

            def drift_runner(argv, **kwargs):
                result = valid_runner(argv, **kwargs)
                if argv[1] != "status" or not any(
                    call[0][1] == "arm-pending" for call in calls
                ):
                    return result
                state = json.loads(result.stdout)
                state[key] = value
                return Result(json.dumps(state) + "\n")

            with self.subTest(key=key), self.assertRaisesRegex(
                lifecycle.NativeAppLifecycleError, "not durably observed"
            ):
                lifecycle.execute_offline_lifecycle_plan(
                    self.plan(),
                    artifact_root=str(self.cache),
                    channel_bin=self.channel,
                    trust_path=str(self.trust),
                    slot_root=str(self.slot_root),
                    watermark_path=str(self.watermark),
                    runner=drift_runner,
                )

    def test_remove_rejects_stdout_success_without_go_tombstone(self) -> None:
        calls = []
        status_reads = 0

        def runner(argv, **kwargs):
            nonlocal status_reads
            calls.append(argv[1])
            if argv[1] == "status":
                status_reads += 1
                return Result(json.dumps({
                    "$schema": "prototype-ordax.runtime-component-activation-state/1",
                    "component_id": "notes",
                    "revision": 12 if status_reads == 1 else 13,
                    "current": {"version": "0.4.3", "source_commit": COMMIT}
                    if status_reads == 1 else None,
                    "previous": None,
                    "pending": None,
                    "rejected": None,
                    "pending_health": "unknown",
                    "user_removed": False,
                    "removed_identity": None,
                }) + "\n")
            if argv[1] == "uninstall-state":
                return Result("\n".join([
                    "RUNTIME_COMPONENT_STATE_UNINSTALLED=YES",
                    "COMPONENT_ID=notes",
                    "REVISION=13",
                    "CURRENT_PRESENT=NO",
                    "APP_DATA_TOUCHED=NO",
                    "SLOT_CACHE_PURGED=NO", "",
                ]))
            self.fail(f"unexpected command: {argv[1]}")

        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError, "not durably observed"
        ):
            lifecycle.execute_offline_lifecycle_plan(
                self.plan("remove", candidate=False),
                channel_bin=self.channel,
                trust_path=str(self.trust),
                slot_root=str(self.slot_root),
                watermark_path=str(self.watermark),
                runner=runner,
            )
        self.assertEqual(calls, ["status", "uninstall-state", "status"])

    def test_remove_replay_after_reinstall_cannot_uninstall_new_generation(self) -> None:
        calls = []
        new_commit = "b" * 40

        def runner(argv, **kwargs):
            calls.append(argv[1])
            self.assertEqual(argv[1], "status", "stale removal must not execute")
            return Result(json.dumps({
                "$schema": "prototype-ordax.runtime-component-activation-state/1",
                "component_id": "notes",
                "revision": 21,
                "current": {"version": "0.4.4", "source_commit": new_commit},
                "previous": None,
                "pending": None,
                "rejected": None,
                "pending_health": "unknown",
            }) + "\n")

        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError, "generation is stale"
        ):
            lifecycle.execute_offline_lifecycle_plan(
                self.plan("remove", candidate=False),
                channel_bin=self.channel,
                trust_path=str(self.trust),
                slot_root=str(self.slot_root),
                watermark_path=str(self.watermark),
                runner=runner,
            )
        self.assertEqual(calls, ["status"])

    def test_install_replay_after_activation_generation_changes_is_rejected_before_writer(self) -> None:
        self.cache_all()
        calls, valid_runner = self.install_runner()

        def changed_runner(argv, **kwargs):
            result = valid_runner(argv, **kwargs)
            if argv[1] == "status":
                state = json.loads(result.stdout)
                state["revision"] = 10
                state["current"] = {"version": "0.4.3", "source_commit": COMMIT}
                return Result(json.dumps(state) + "\n")
            return result

        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError, "generation is stale"
        ):
            lifecycle.execute_offline_lifecycle_plan(
                self.plan(),
                artifact_root=str(self.cache),
                channel_bin=self.channel,
                trust_path=str(self.trust),
                slot_root=str(self.slot_root),
                watermark_path=str(self.watermark),
                runner=changed_runner,
            )
        self.assertEqual([argv[1] for argv, _ in calls], ["status"])

    def test_remove_refuses_pending_or_absent_current_before_uninstall(self) -> None:
        for state in [
            {
                "$schema": "prototype-ordax.runtime-component-activation-state/1",
                "component_id": "notes",
                "revision": 5,
                "current": None,
                "previous": None,
                "pending": None,
                "rejected": None,
                "pending_health": "unknown",
            },
            {
                "$schema": "prototype-ordax.runtime-component-activation-state/1",
                "component_id": "notes",
                "revision": 5,
                "current": {"version": "0.4.3", "source_commit": COMMIT},
                "previous": None,
                "pending": {"version": "0.4.4", "source_commit": "b" * 40},
                "rejected": None,
                "pending_health": "unknown",
            },
        ]:
            calls = []

            def runner(argv, **kwargs):
                calls.append(list(argv))
                return Result(json.dumps(state) + "\n")

            with self.assertRaisesRegex(
                lifecycle.NativeAppLifecycleError,
                "current activation is not removable",
            ):
                lifecycle.execute_offline_lifecycle_plan(
                    self.plan("remove", candidate=False),
                    channel_bin=self.channel,
                    trust_path=str(self.trust),
                    slot_root=str(self.slot_root),
                    watermark_path=str(self.watermark),
                    runner=runner,
                )
            self.assertEqual([argv[1] for argv in calls], ["status"])

    def test_native_plan_validation_normalizes_artifact_identity_failures(self) -> None:
        plan = self.plan()
        plan["candidate"]["artifacts"]["package"]["sha256"] = "not-a-digest"
        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError,
            "artifact identity is invalid",
        ):
            lifecycle.validate_lifecycle_plan(plan)

    def test_activation_precondition_rejects_malformed_or_mismatched_sources(self) -> None:
        for source in [{}, [], 1, "bundled", "slot"]:
            plan = self.plan()
            plan["expectedActivation"]["source"] = source
            with self.subTest(source=source), self.assertRaises(
                lifecycle.NativeAppLifecycleError
            ):
                lifecycle.validate_lifecycle_plan(plan)

    def test_remove_replay_for_same_version_newer_revision_is_rejected(self) -> None:
        calls = []

        def runner(argv, **kwargs):
            calls.append(argv[1])
            self.assertEqual(argv[1], "status")
            return Result(json.dumps({
                "$schema": "prototype-ordax.runtime-component-activation-state/1",
                "component_id": "notes",
                "revision": 21,
                "current": {"version": "0.4.3", "source_commit": COMMIT},
                "previous": None,
                "pending": None,
                "rejected": None,
                "pending_health": "unknown",
            }) + "\n")

        with self.assertRaisesRegex(
            lifecycle.NativeAppLifecycleError, "generation is stale"
        ):
            lifecycle.execute_offline_lifecycle_plan(
                self.plan("remove", candidate=False),
                channel_bin=self.channel,
                trust_path=str(self.trust),
                slot_root=str(self.slot_root),
                watermark_path=str(self.watermark),
                runner=runner,
            )
        self.assertEqual(calls, ["status"])

    def test_native_plan_validation_rejects_authority_or_ui_artifact_smuggling(self) -> None:
        plan = self.plan()
        plan["authority"] = "platform-component-lifecycle"
        with self.assertRaisesRegex(lifecycle.NativeAppLifecycleError, "schema/authority"):
            lifecycle.validate_lifecycle_plan(plan)

        plan = self.plan()
        plan["request"]["artifactUrl"] = "https://example.invalid/app.zip"
        with self.assertRaisesRegex(lifecycle.NativeAppLifecycleError, "fields are not canonical"):
            lifecycle.validate_lifecycle_plan(plan)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Focused regressions for development postboot Base promotion."""

from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "system/services/base-update/dev_postboot_promote.py"


def load_module():
    spec = spec_from_file_location("ordax_dev_postboot_promote_test", MODULE)
    module = module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


promotion = load_module()


class DevelopmentPostbootPromotionTests(unittest.TestCase):
    def test_owner_proof_checks_actual_head_and_request(self):
        artifact, request, current = "a" * 40, "b" * 40, "c" * 40
        with patch.object(promotion._channel, "_git_bytes", return_value=current.encode()), \
             patch.object(promotion._channel, "prove_compatible_source", return_value=True) as check:
            proof = promotion._owner_source_proof(Path("."), artifact, request, current)
            self.assertTrue(proof(artifact, current))
            self.assertEqual([call.args[1:] for call in check.call_args_list],
                             [(artifact, request), (request, current), (artifact, current)])
        with patch.object(promotion._channel, "_git_bytes", return_value=artifact.encode()):
            with self.assertRaisesRegex(promotion.PostbootPromotionError, "checkout changed"):
                promotion._owner_source_proof(Path("."), artifact, request, current)
        with patch.object(promotion._channel, "_git_bytes", return_value=current.encode()), \
             patch.object(promotion._channel, "prove_compatible_source", return_value=False):
            with self.assertRaisesRegex(promotion.PostbootPromotionError, "no longer satisfies"):
                promotion._owner_source_proof(Path("."), artifact, request, current)

    def test_normal_boot_is_not_a_candidate(self):
        with self.assertRaises(promotion.NotCandidateBoot):
            promotion._candidate_identity(
                "quiet splash ordax.mode=normal ordax.base_slot=a"
                .replace(" ordax.base_slot=a", "")
            )

    def test_partial_candidate_identity_fails_closed(self):
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError,
            "candidate boot identity is incomplete",
        ):
            promotion._candidate_identity(
                "quiet ordax.mode=normal ordax.base_candidate=" + "a" * 40
            )

    def test_legacy_candidate_requires_slot_b_and_preserves_a(self):
        layout = {
            "layout": "legacy",
            "stage_active_slot": "legacy",
            "active_slot": "legacy",
            "candidate_slot": "b",
        }
        self.assertEqual(promotion._derive_previous_slot(layout, "b"), "a")
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError,
            "legacy migration candidate must boot from slot b",
        ):
            promotion._derive_previous_slot(layout, "a")

    def test_ab_candidate_preserves_current_slot(self):
        layout = {
            "layout": "ab",
            "stage_active_slot": "a",
            "active_slot": "a",
            "candidate_slot": "b",
        }
        self.assertEqual(promotion._derive_previous_slot(layout, "b"), "a")
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError,
            "candidate slot already equals known-good slot",
        ):
            promotion._derive_previous_slot(layout, "a")


RELEASE_SHA = "a" * 40
SOURCE_SHA = "b" * 40
CANDIDATE_LAYOUT = {
    "layout": "ab",
    "stage_active_slot": "a",
    "active_slot": "a",
    "recovery_slot": "a",
    "candidate_entry_present": True,
    "candidate_slot": "b",
    "candidate_release_sha": RELEASE_SHA,
}
PROMOTED_LAYOUT = {
    "layout": "ab",
    "active_slot": "b",
    "recovery_slot": "a",
    "candidate_entry_present": False,
}
MOUNT_RECORD = {
    "root": "/",
    "filesystem": "vfat",
    "source": "/dev/sda1",
    "options": {"rw", "nosuid", "nodev", "noexec"},
}
PROMOTION_RESULT = {
    "promoted": True,
    "active_slot": "b",
    "recovery_slot": "a",
    "reboot_requested": False,
    "candidate_entry_removed": True,
    "active_slot_record_written": True,
    "boot_refresh_marker_status": "cleared",
}


def _attempt_promotion(extra_patches, *, owner=False, setup=None):
    tmp = Path(tempfile.mkdtemp())
    (tmp / "cmdline").write_text(
        f"quiet ordax.base_candidate={RELEASE_SHA} ordax.base_slot=b"
    )
    for name in ("boot-id", "healthy"):
        (tmp / name).write_text("x")
    if setup is not None:
        setup(tmp)
    patches = [
        patch.object(
            promotion._promote, "parse_cmdline",
            return_value={"release_sha": RELEASE_SHA, "slot": "b"},
        ),
        patch.object(
            promotion._readonly, "readonly_preflight",
            return_value={
                "layout": dict(CANDIDATE_LAYOUT),
                "esp_device": "/dev/sda1",
            },
        ),
        patch.object(
            promotion._promote, "evaluate_health",
            return_value={"boot_id": "boot-1"},
        ),
        patch.object(promotion._promote, "load_json", return_value={}),
        patch.object(
            promotion._discovery, "discover_esp",
            return_value={"esp_device": "/dev/sda1"},
        ),
        *extra_patches,
    ]
    kwargs = {}
    if owner:
        kwargs = {
            "owner_worktree": Path("."),
            "requested_source_sha": SOURCE_SHA,
        }
    for item in patches:
        item.__enter__()
    try:
        return promotion.promote_running_candidate(
            root_source=tmp,
            esp_mount_root=tmp / "esp",
            state_root=tmp,
            cmdline_file=tmp / "cmdline",
            boot_id_file=tmp / "boot-id",
            base_heartbeat_file=tmp / "hb",
            surface_heartbeat_file=tmp / "hs",
            healthy_sha_file=tmp / "healthy",
            source_sha=SOURCE_SHA,
            expected_release_sha=RELEASE_SHA,
            releases_root=tmp / "releases",
            **kwargs,
        )
    finally:
        for item in reversed(patches):
            item.__exit__(None, None, None)

class PostbootPromotionErrorContractTests(unittest.TestCase):
    """promote_running_candidate() must only raise PostbootPromotionError.

    The CLI catches exactly that named type (plus NotCandidateBoot); mount,
    mountinfo and layout failures from the esp_readonly/esp_layout helpers
    and Git evidence failures from dev_channel used to leak their own error
    types past the promotion border — the final unmount failure even leaked
    after the promotion had already committed.
    """

    def _attempt(self, extra_patches, *, owner=False, setup=None):
        return _attempt_promotion(extra_patches, owner=owner, setup=setup)

    def test_mount_failure_is_named(self):
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError, "mount command failed"
        ):
            self._attempt([
                patch.object(
                    promotion._readonly, "_run_mount_command",
                    side_effect=promotion._readonly.EspReadonlyPreflightError(
                        "mount command failed"
                    ),
                ),
            ])

    def test_mount_record_failure_is_named(self):
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError, "mountinfo is unavailable"
        ):
            self._attempt([
                patch.object(
                    promotion._readonly, "_run_mount_command", return_value=None
                ),
                patch.object(
                    promotion._readonly, "_mount_record",
                    side_effect=promotion._readonly.EspReadonlyPreflightError(
                        "mountinfo is unavailable"
                    ),
                ),
            ])

    def test_inspect_layout_failure_is_named(self):
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError, "ESP root is unavailable"
        ):
            self._attempt([
                patch.object(
                    promotion._readonly, "_run_mount_command", return_value=None
                ),
                patch.object(
                    promotion._readonly, "_mount_record",
                    return_value=dict(MOUNT_RECORD),
                ),
                patch.object(
                    promotion._layout, "inspect_layout",
                    side_effect=promotion._layout.EspLayoutError(
                        "ESP root is unavailable"
                    ),
                ),
            ])

    def test_final_unmount_failure_is_named(self):
        def flaky_mount(argv, label):
            if label == "ESP unmount":
                raise promotion._readonly.EspReadonlyPreflightError(
                    "ESP unmount command failed"
                )

        with self.assertRaisesRegex(
            promotion.PostbootPromotionError, "ESP unmount command failed"
        ):
            self._attempt([
                patch.object(
                    promotion._readonly, "_run_mount_command",
                    side_effect=flaky_mount,
                ),
                patch.object(
                    promotion._readonly, "_mount_record",
                    return_value=dict(MOUNT_RECORD),
                ),
                patch.object(
                    promotion._layout, "inspect_layout",
                    return_value=dict(CANDIDATE_LAYOUT),
                ),
                patch.object(
                    promotion._promote, "promote",
                    return_value=dict(PROMOTION_RESULT),
                ),
            ])

    def test_owner_git_revalidation_failure_is_named(self):
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError, "git evidence unavailable"
        ):
            self._attempt(
                [
                    patch.object(
                        promotion, "_owner_source_proof",
                        return_value=lambda release, source: True,
                    ),
                    patch.object(
                        promotion._channel, "_git_bytes",
                        side_effect=promotion._channel.DevBaseChannelError(
                            "git evidence unavailable"
                        ),
                    ),
                    patch.object(
                        promotion._readonly, "_run_mount_command",
                        return_value=None,
                    ),
                    patch.object(
                        promotion._readonly, "_mount_record",
                        return_value=dict(MOUNT_RECORD),
                    ),
                    patch.object(
                        promotion._layout, "inspect_layout",
                        return_value=dict(CANDIDATE_LAYOUT),
                    ),
                ],
                owner=True,
                setup=lambda tmp: (tmp / "boot-refresh-required").write_text(
                    SOURCE_SHA
                ),
            )

    def test_successful_promotion_still_commits(self):
        result = self._attempt([
            patch.object(
                promotion._readonly, "readonly_preflight",
                side_effect=[
                    {
                        "layout": dict(CANDIDATE_LAYOUT),
                        "esp_device": "/dev/sda1",
                    },
                    {
                        "layout": dict(PROMOTED_LAYOUT),
                        "esp_device": "/dev/sda1",
                    },
                ],
            ),
            patch.object(
                promotion._readonly, "_run_mount_command", return_value=None
            ),
            patch.object(
                promotion._readonly, "_mount_record",
                side_effect=[dict(MOUNT_RECORD), None],
            ),
            patch.object(
                promotion._layout, "inspect_layout",
                return_value=dict(CANDIDATE_LAYOUT),
            ),
            patch.object(
                promotion._promote, "promote",
                return_value=dict(PROMOTION_RESULT),
            ),
        ])
        self.assertEqual(result["status"], "promoted")
        self.assertTrue(result["postflight_verified"])
        self.assertTrue(result["mount_released"])


class PostbootReleaseSequenceWiringTests(unittest.TestCase):
    """The postboot caller must feed health["release_sequence"] from the
    candidate's stored signed manifest so promote() persists the
    anti-downgrade floor with the promotion commit. The real
    read_release_sequence() runs in these tests (only load_json is
    restored to the real implementation); the manifest under
    tmp/"releases" is the stored copy it re-derives from.
    """

    def _write_manifest(self, tmp, manifest):
        root = tmp / "releases" / RELEASE_SHA
        root.mkdir(parents=True)
        (root / "release-manifest.json").write_text(json.dumps(manifest))

    def _success_patches(self, promote_patch):
        real_load_json = promotion._promote.load_json

        def load_json_for_manifest(path, **kwargs):
            # The harness mocks load_json (heartbeats); the wiring under
            # test must re-derive the sequence through the real reader.
            if Path(path).name == "release-manifest.json":
                return real_load_json(path, **kwargs)
            return {}

        return [
            patch.object(
                promotion._promote, "load_json",
                side_effect=load_json_for_manifest,
            ),
            patch.object(
                promotion._readonly, "readonly_preflight",
                side_effect=[
                    {
                        "layout": dict(CANDIDATE_LAYOUT),
                        "esp_device": "/dev/sda1",
                    },
                    {
                        "layout": dict(PROMOTED_LAYOUT),
                        "esp_device": "/dev/sda1",
                    },
                ],
            ),
            patch.object(
                promotion._readonly, "_run_mount_command", return_value=None
            ),
            patch.object(
                promotion._readonly, "_mount_record",
                side_effect=[dict(MOUNT_RECORD), None],
            ),
            patch.object(
                promotion._layout, "inspect_layout",
                return_value=dict(CANDIDATE_LAYOUT),
            ),
            promote_patch,
        ]

    def _recording_promote(self, captured, result):
        def fake_promote(**kwargs):
            captured.update(kwargs)
            return result

        return patch.object(
            promotion._promote, "promote", side_effect=fake_promote
        )

    def test_sequenced_manifest_feeds_sequence_into_health(self):
        captured = {}
        result = _attempt_promotion(
            self._success_patches(self._recording_promote(
                captured,
                dict(
                    PROMOTION_RESULT,
                    release_sequence=7,
                    release_sequence_record_written=True,
                ),
            )),
            setup=lambda tmp: self._write_manifest(tmp, {
                "$schema": "prototype-ordax.release-manifest/5",
                "source_commit": RELEASE_SHA,
                "release_id": RELEASE_SHA,
                "release_sequence": 7,
            }),
        )
        self.assertEqual(captured["health"]["release_sequence"], 7)
        self.assertEqual(result["release_sequence"], 7)
        self.assertTrue(result["release_sequence_record_written"])
        self.assertEqual(result["status"], "promoted")

    def test_legacy_manifest_promotes_without_sequence(self):
        captured = {}
        result = _attempt_promotion(
            self._success_patches(self._recording_promote(
                captured, dict(PROMOTION_RESULT)
            )),
            setup=lambda tmp: self._write_manifest(tmp, {
                "$schema": "prototype-ordax.release-manifest/1",
                "source_commit": RELEASE_SHA,
                "release_id": RELEASE_SHA,
            }),
        )
        self.assertNotIn("release_sequence", captured["health"])
        self.assertIsNone(result["release_sequence"])
        self.assertFalse(result["release_sequence_record_written"])
        self.assertEqual(result["status"], "promoted")

    def test_missing_manifest_promotes_without_sequence(self):
        captured = {}
        result = _attempt_promotion(
            self._success_patches(self._recording_promote(
                captured, dict(PROMOTION_RESULT)
            )),
        )
        self.assertNotIn("release_sequence", captured["health"])
        self.assertIsNone(result["release_sequence"])
        self.assertFalse(result["release_sequence_record_written"])
        self.assertEqual(result["status"], "promoted")

    def test_unreadable_stored_manifest_fails_closed(self):
        captured = {}
        with self.assertRaisesRegex(
            promotion.PostbootPromotionError,
            "stored release manifest identity mismatch",
        ):
            _attempt_promotion(
                self._success_patches(self._recording_promote(
                    captured, dict(PROMOTION_RESULT)
                )),
                setup=lambda tmp: self._write_manifest(tmp, {
                    "$schema": "prototype-ordax.release-manifest/5",
                    "source_commit": "c" * 40,
                    "release_id": "c" * 40,
                    "release_sequence": 7,
                }),
            )
        self.assertEqual(captured, {})


if __name__ == "__main__":
    unittest.main()

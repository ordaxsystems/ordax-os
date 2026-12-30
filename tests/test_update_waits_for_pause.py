"""A ready update never cuts a video or a sentence, and never waits forever."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SUPERVISOR = (ROOT / "system/supervisor").read_text(encoding="utf-8")
sys.path.insert(0, str(ROOT / "system/surface/runtime"))

from owner_activity import COPYING_SECONDS, OwnerActivity, copy_running, forget_copy, mark_copy  # noqa: E402

CURRENT, READY, NEWER = "a" * 40, "b" * 40, "c" * 40


def function(name: str) -> str:
    return f"{name}() {{" + SUPERVISOR.split(f"\n{name}() {{", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


class SupervisorPauseTests(unittest.TestCase):
    def run_shell(self, body: str, activity: str | None) -> str:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            if activity is not None:
                (root / "owner-activity").write_text(activity + "\n", encoding="ascii")
            script = (
                "set -eu\nDISTRIBUTION_PROFILE=owner-development OWNER_MANUAL_CHECK=0 NOW=5000\n"
                f"OWNER_ACTIVITY_FILE={root}/owner-activity ATTEMPT_STARTED_EPOCH_FILE={root}/started\n"
                "UPDATE_PAUSE_SECONDS=180 UPDATE_WAIT_LIMIT=1800 UPDATE_WAIT_LIMIT_PLAYING=10800\n"
                "UPDATE_WAITING_SINCE=0 UPDATE_READY_SHA=''\n"
                "monotonic_seconds() { echo $NOW; }\n"
                + function("read_state_value") + function("update_waits_for_pause")
                + "ask() { if update_waits_for_pause; then echo wait; else echo apply; fi; }\n" + body)
            return subprocess.run(["sh", "-c", script], check=True, text=True, capture_output=True).stdout.split()

    def test_use_and_sound_hold_the_update_until_each_limit(self):
        ask = "ask; NOW=6799; ask; NOW=6801; ask; NOW=15799; ask; NOW=15801; ask\n"
        self.assertEqual(self.run_shell(ask, "12"), ["wait", "wait", "apply", "apply", "apply"])
        self.assertEqual(self.run_shell(ask, "playing"), ["wait", "wait", "wait", "wait", "apply"])

    def test_pause_button_unknown_and_other_profiles_apply_at_once(self):
        for activity in ("180", "86400", None, "", "noise"):
            self.assertEqual(self.run_shell("ask\n", activity), ["apply"], activity)
        self.assertEqual(self.run_shell("OWNER_MANUAL_CHECK=1; ask\n", "playing"), ["apply"])
        self.assertEqual(self.run_shell("DISTRIBUTION_PROFILE=stable-mvp; ask\n", "playing"), ["apply"])

    def test_the_wait_sits_between_the_slow_part_and_the_swap(self):
        body = function("apply_remote_checkout")
        gate = body.index("update_waits_for_pause")
        self.assertLess(body.index("--acquire-candidate"), gate)
        self.assertLess(gate, body.index('run_bounded_update_job yes "$PULL_TIMEOUT" "$PULL_BIN"'))
        self.assertIn('[ "$APPLY_MODE" != none ] && update_waits_for_pause', body)

    def test_a_ready_update_is_not_prepared_again_and_is_not_an_error(self):
        poll = function("check_for_update")
        tail = poll[poll.index('    if [ "${UPDATE_READY_SHA:-}" = "$remote_sha" ]'):]
        tail = tail[:tail.index("    set_update_context validating")]
        stubs = (
            f"current={CURRENT}; head={CURRENT}; CHECKOUT_RETRY_FILE=/dev/null/x; LOW_LEVEL_CHANGED=0 APPLY_MODE=reload\n"
            "current_sha() { echo $head; }\nutc_now() { echo now; }\nepoch_now() { echo 1; }\n"
            "write_state_value() { :; }\nset_update_context() { echo $1; }\nwrite_update_state() { :; }\n"
            "log() { :; }\nrecord_checkout_failure() { echo FAILURE; }\n"
            "apply_remote_checkout() { echo prepared; if update_waits_for_pause; then UPDATE_READY_SHA=$2;"
            " CHECKOUT_ERROR=waiting-pause; return 1; fi; head=$2; echo applied; }\n"
            f"poll() {{\n{tail}\n}}\n")
        steps = (f"remote_sha={READY}; poll; poll; remote_sha={NEWER}; poll; NOW=6801; poll;"
                 " echo $UPDATE_WAITING_SINCE\n")
        self.assertEqual(self.run_shell(stubs + steps, "3"), [
            "fetching", "prepared", "waiting-pause",  # first time: everything slow happens now
            "waiting-pause",                           # still in use: nothing is redone
            "fetching", "prepared", "waiting-pause",  # a newer main keeps the same deadline
            "fetching", "prepared", "applied", "0"])


class OwnerActivityTests(unittest.TestCase):
    def test_reports_seconds_since_input_or_playing(self):
        now, playing = [100.0], [False]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "owner-activity")
            activity = OwnerActivity(lambda: playing[0], str(path), lambda: now[0])

            def published() -> str:
                self.assertTrue(activity.publish())
                return path.read_text(encoding="ascii").strip()

            self.assertEqual(published(), "86400")
            self.assertTrue(activity.on_input(object(), object()), "the passive hook must stay installed")
            self.assertEqual(published(), "0")
            now[0] = 340.5
            self.assertEqual(published(), "240")
            playing[0] = True
            self.assertEqual(published(), "playing")
            now[0], playing[0] = 5000, True
            self.assertEqual(published(), "playing")
            now[0], playing[0] = 5015, False
            self.assertEqual(published(), "15", "a silent ad is not a pause")
        self.assertTrue(activity.publish(), "a missing folder never stops the screen")


class DiskCopyPauseTests(unittest.TestCase):
    def test_a_running_copy_holds_the_update_and_a_leftover_mark_does_not(self):
        with tempfile.TemporaryDirectory() as directory:
            mark = os.path.join(directory, "owner-copying")
            self.assertFalse(copy_running(mark))
            mark_copy(mark)
            self.assertTrue(copy_running(mark))
            old = os.stat(mark).st_mtime - COPYING_SECONDS - 5
            os.utime(mark, (old, old))
            self.assertFalse(copy_running(mark))
            mark_copy(mark)
            self.assertTrue(copy_running(mark))
            forget_copy(mark)
            forget_copy(mark)
            self.assertFalse(copy_running(mark))


if __name__ == "__main__":
    unittest.main()

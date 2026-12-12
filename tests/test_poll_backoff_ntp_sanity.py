"""ls-remote poll backoff (main-watch) + NTP step sanity (ordax-network)."""
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WATCH = (ROOT / "system/supervisor").read_text()
NETWORK = (ROOT / "bootstrap/dev-base/ordax-network").read_text()


def extract(text, name):
    match = re.search(rf"^{name}\(\) \{{\n.*?^\}}", text, re.M | re.S)
    assert match, name
    return match.group(0)


class PollBackoffTest(unittest.TestCase):
    def run_backoff(self):
        script = "\n".join([
            "UPDATE_INTERVAL=5",
            extract(WATCH, "retry_backoff_seconds")
            ,extract(WATCH, "remote_poll_interval_seconds"),
            extract(WATCH, "note_remote_check_result"),
            "REMOTE_CHECK_FAILURE_STREAK=0",
            "for i in 1 2 3 4 5 6 7 8 9 10; do",
            '  printf "%s " "$(remote_poll_interval_seconds)"',
            "  note_remote_check_result 1",
            "done",
            "note_remote_check_result 0",
            'printf "reset=%s streak=%s\\n" "$(remote_poll_interval_seconds)" "$REMOTE_CHECK_FAILURE_STREAK"',
        ])
        out = subprocess.run(["sh", "-c", script], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def test_exponential_capped_and_reset(self):
        self.assertEqual(
            self.run_backoff(),
            "5 15 30 60 120 240 300 300 300 300 reset=5 streak=0",
        )

    def test_poll_loop_and_failure_paths_use_backoff(self):
        self.assertIn('wait_poll_interval "$(remote_poll_interval_seconds)"', WATCH)
        self.assertEqual(WATCH.count("note_remote_check_result 1"), 2)
        self.assertEqual(WATCH.count("note_remote_check_result 0"), 1)


class NtpSanityTest(unittest.TestCase):
    def run_sync(self, before, after):
        # Fake busybox: date +%s reads $FAKE_EPOCH file, ntpd sets it to
        # $FAKE_AFTER, date -s @N restores it. sync_clock is extracted
        # verbatim; only the busybox path is redirected to the fake.
        sync = extract(NETWORK, "sync_clock").replace("/bin/busybox", "fake_busybox")
        clock = extract(NETWORK, "clock_epoch").replace("/bin/busybox", "fake_busybox")
        script = "\n".join([
            'FAKE_EPOCH_FILE=$(mktemp)',
            f'printf "%s" {before} >"$FAKE_EPOCH_FILE"',
            "fake_busybox() {",
            '  case "$1" in',
            '    timeout) shift 4; "$@" ;;',
            f'    ntpd) printf "%s" {after} >"$FAKE_EPOCH_FILE" ;;',
            '    date)',
            '      case "$2" in',
            '        +%s) cat "$FAKE_EPOCH_FILE" ;;',
            '        -s) printf "%s" "${3#@}" >"$FAKE_EPOCH_FILE" ;;',
            "      esac ;;",
            "  esac",
            "}",
            "CLOCK_SYNC_TIMEOUT=5",
            clock,
            sync,
            "sync_clock; rc=$?",
            'printf "rc=%s epoch=%s\\n" "$rc" "$(cat "$FAKE_EPOCH_FILE")"',
        ])
        out = subprocess.run(["sh", "-c", script], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout + out.stderr

    def test_plausible_step_accepted(self):
        # RTC in 2015 stepping to 2026: the real notebook case.
        result = self.run_sync(1420070400, 1797050000)
        self.assertIn("rc=0 epoch=1797050000", result)

    def test_absurd_future_rejected_and_restored(self):
        result = self.run_sync(1797050000, 4102444800)  # year 2100
        self.assertIn("rejected-absurd-step", result)
        self.assertIn("rc=1 epoch=1797050000", result)

    def test_absurd_past_rejected_and_restored(self):
        result = self.run_sync(1797050000, 1000000000)  # year 2001
        self.assertIn("rejected-absurd-step", result)
        self.assertIn("rc=1 epoch=1797050000", result)

    def test_years_wrong_plausible_clock_heals(self):
        # RTC plausible but >1 year wrong must not be a permanent barrier:
        # jumps up to 5 years from a plausible clock are accepted.
        result = self.run_sync(1797050000, 1797050000 + 400 * 86400)
        self.assertIn(f"rc=0 epoch={1797050000 + 400 * 86400}", result)
        result = self.run_sync(1797050000, 1797050000 - 3 * 365 * 86400)
        self.assertIn(f"rc=0 epoch={1797050000 - 3 * 365 * 86400}", result)

    def test_absurd_jump_from_plausible_clock_rejected(self):
        # More than 5 years from a plausible clock is still absurd.
        result = self.run_sync(1797050000, 1797050000 + 6 * 365 * 86400)
        self.assertIn("rejected-absurd-step", result)
        self.assertIn("rc=1 epoch=1797050000", result)
        result = self.run_sync(1797050000, 1797050000 - 6 * 365 * 86400)
        self.assertIn("rejected-absurd-step", result)
        self.assertIn("rc=1 epoch=1797050000", result)

    def test_window_moves_no_fixed_expiry(self):
        # 2040 was outside the old fixed 2024-2035 window; the relative
        # window accepts it from a nearby plausible clock and from a
        # dead RTC alike.
        result = self.run_sync(2145916800, 2208988800)  # 2038 -> 2040
        self.assertIn("rc=0 epoch=2208988800", result)
        result = self.run_sync(1420070400, 2208988800)  # dead RTC -> 2040
        self.assertIn("rc=0 epoch=2208988800", result)

    def test_absurd_future_clock_steps_back_to_plausible(self):
        result = self.run_sync(4102444800, 1797050000)  # 2100 -> 2026
        self.assertIn("rc=0 epoch=1797050000", result)

    def test_pre_2020_step_rejected(self):
        result = self.run_sync(1420070400, 1546300800)  # 2015 -> 2019
        self.assertIn("rejected-absurd-step", result)
        self.assertIn("rc=1 epoch=1420070400", result)


if __name__ == "__main__":
    unittest.main()

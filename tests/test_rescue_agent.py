from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "system" / "rescue" / "agent.sh"
LAUNCHER = ROOT / "system" / "surface" / "bin" / "ordax-surface"


class RescueAgentContractTests(unittest.TestCase):
    def test_agent_is_shell_valid_and_provider_read_only(self):
        subprocess.run(["sh", "-n", str(AGENT)], check=True)
        text = AGENT.read_text(encoding="utf-8")
        self.assertIn('RESCUE_BRANCH=${ORDAX_RESCUE_BRANCH:-ordax-rescue}', text)
        self.assertIn('ls-remote --heads origin "refs/heads/$RESCUE_BRANCH"', text)
        self.assertIn('"refs/heads/$RESCUE_BRANCH:refs/remotes/origin/$RESCUE_BRANCH"', text)
        self.assertIn('"$rescue_sha:rescue/command.txt"', text)
        self.assertIn("GIT_TERMINAL_PROMPT=0", text)
        for forbidden in ("curl ", "wget ", "ssh ", "eval ", "source ", "sh -c"):
            self.assertNotIn(forbidden, text)

    def test_protocol_is_closed_and_target_bound_to_current_main(self):
        text = AGENT.read_text(encoding="utf-8")
        self.assertIn("ORDAX_RESCUE_COMMAND_V1", text)
        self.assertIn("noop|clear-rejected|retry-main", text)
        self.assertIn('remote_main_sha()', text)
        self.assertIn('if [ "$remote_sha" != "$target_sha" ]', text)
        self.assertIn('generation=', text)
        self.assertIn('target_sha=', text)
        self.assertNotIn("reset --hard", text)
        self.assertNotIn("checkout ", text)

    def test_retry_main_can_only_clear_rejection_and_cycle_surface(self):
        text = AGENT.read_text(encoding="utf-8")
        self.assertIn('rm -f "$REJECTED_FILE"', text)
        self.assertIn('find_surface_pid()', text)
        self.assertIn('kill "$surface_pid"', text)
        self.assertIn('$WORKTREE/system/surface/bin/ordax-surface', text)
        self.assertNotIn("/bin/busybox reboot", text)
        self.assertNotIn("/bin/busybox poweroff", text)

    def test_rescue_status_is_mirrored_as_bounded_telemetry_only(self):
        text = AGENT.read_text(encoding="utf-8")
        self.assertIn("TELEMETRY_STATUS_FILE=$STATE_DIR/native-state/rescue-status.json", text)
        self.assertIn('{"generation":%s,"action":"%s"}', text)
        self.assertNotIn('"command":', text)

    def test_changed_rescue_agent_restarts_only_matching_persistent_process(self):
        text = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn('/bin/busybox cmp "$RESCUE_SOURCE" "$RESCUE_AGENT"', text)
        self.assertIn("rescue_agent_changed=1", text)
        self.assertIn('terminate_child "$pid" "rescue agent"', text)
        self.assertIn('persistent_agent_pid_matches "$pid" "$RESCUE_AGENT"', text)
        self.assertIn('temporary=$RESCUE_AGENT.tmp.$', text)
        self.assertIn('"/proc/$pid/cmdline"', text)

    def test_surface_copies_agent_into_persistent_state_and_does_not_own_its_lifetime(self):
        text = LAUNCHER.read_text(encoding="utf-8")
        self.assertIn("RESCUE_DIR=$STATE_ROOT/rescue", text)
        self.assertIn("RESCUE_AGENT=$RESCUE_DIR/agent.sh", text)
        self.assertIn('cp "$RESCUE_SOURCE" "$temporary"', text)
        self.assertIn('chmod 700 "$temporary"', text)
        self.assertIn('"$SETSID_BIN" "$RESCUE_AGENT"', text)
        self.assertNotIn('kill "$RESCUE_AGENT"', text)


    def test_command_authored_off_device_parses_and_rejection_is_named(self):
        text = AGENT.read_text(encoding="utf-8")
        functions = text[text.index("is_sha()"):text.index("apply_command()")]
        sha = "a" * 40

        def parse(command):
            script = functions + (
                '\nif parse_command "$1"; then '
                'echo "OK $RESCUE_GENERATION $RESCUE_ACTION"; '
                "else echo REJECT; fi"
            )
            return subprocess.run(
                ["sh", "-c", script, "sh", command],
                capture_output=True, text=True, check=True,
            ).stdout.strip()

        lf = f"ORDAX_RESCUE_COMMAND_V1\ngeneration=007\naction=noop\ntarget_sha={sha}"
        # Leading zeros normalize so telemetry JSON stays valid.
        self.assertEqual(parse(lf), "OK 7 noop")
        # CRLF (Windows checkout / web editor) and UTF-8 BOM parse too.
        self.assertEqual(parse(lf.replace("\n", "\r\n") + "\r"), "OK 7 noop")
        self.assertEqual(parse("\ufeff" + lf), "OK 7 noop")
        self.assertEqual(parse(lf.replace("generation=007", "generation=000")), "REJECT")
        self.assertEqual(parse(lf.replace("action=noop", "action=rm-rf")), "REJECT")
        # Malformed/missing command is logged once per rescue commit.
        self.assertIn("last_rejected_rescue_sha", text)
        self.assertIn("rescue/command.txt missing or malformed", text)


if __name__ == "__main__":
    unittest.main()

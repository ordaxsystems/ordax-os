"""Terminal shell session env: owner home, TERM/LANG, honest timeout."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]
                       / "system" / "surface" / "runtime"))
import native_host_server as host  # noqa: E402


class TerminalShellEnvTest(unittest.TestCase):
    def test_home_is_persistent_user_home_not_host_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "home").mkdir()
            env = {"HOME": "/root", "TERM": "", "LANG": "", "SHELL": "",
                   "PATH": "/usr/bin:/bin"}
            with mock.patch.dict(os.environ, env, clear=True):
                result = host.run_owner_terminal(
                    'echo "HOME=$HOME TERM=$TERM LANG=$LANG SHELL=$SHELL"'
                    ' "PAGER=$PAGER GIT=$GIT_TERMINAL_PROMPT"',
                    cwd=state)
            self.assertEqual(result["exitCode"], 0, result)
            self.assertIn(f"HOME={state / 'home'}", result["stdout"])
            self.assertIn("TERM=xterm-256color", result["stdout"])
            self.assertIn("LANG=C.UTF-8", result["stdout"])
            self.assertIn("SHELL=/bin/sh", result["stdout"])
            self.assertIn("PAGER=cat GIT=0", result["stdout"])
            self.assertFalse(result["timedOut"])

    def test_explicit_owner_env_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp)
            (state / "home").mkdir()
            env = {"HOME": "/root", "ORDAX_USER_HOME": str(state / "home"),
                   "TERM": "screen", "LANG": "pt_BR.UTF-8",
                   "PAGER": "less", "PATH": "/usr/bin:/bin"}
            with mock.patch.dict(os.environ, env, clear=True):
                result = host.run_owner_terminal(
                    'echo "$TERM $LANG $PAGER"', cwd=state)
            self.assertIn("screen pt_BR.UTF-8 less", result["stdout"])

    def test_timeout_keeps_stderr_and_names_real_budget(self):
        result = host.run_owner_terminal(
            "echo out; echo travou >&2; sleep 5", timeout_seconds=1)
        self.assertEqual(result["exitCode"], 124)
        self.assertTrue(result["timedOut"])
        self.assertIn("out", result["stdout"])
        self.assertIn("travou", result["stderr"])
        self.assertIn("tempo esgotado (1s)", result["stderr"])

    def test_invalid_command_and_timeout_are_named(self):
        with self.assertRaisesRegex(ValueError, "terminal-command-invalid"):
            host.run_owner_terminal("echo a\x00b")
        for bad in (0, -1, float("inf"), "30", True):
            with self.assertRaisesRegex(ValueError, "terminal-timeout-invalid"):
                host.run_owner_terminal("true", timeout_seconds=bad)


if __name__ == "__main__":
    unittest.main()

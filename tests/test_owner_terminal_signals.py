#!/usr/bin/env python3
"""Owner terminal: a command killed by a signal is reported honestly.

subprocess reports signal death as a negative returncode (-N). The
terminal result must translate it to the shell convention the owner
knows (exitCode 128 + N) and name the signal, instead of handing back
a negative "exit code" that does not exist.
"""

from __future__ import annotations

import importlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

host = importlib.import_module("native_host_server")


class OwnerTerminalSignalTests(unittest.TestCase):
    def test_segfault_reports_signal_and_shell_exit_code(self) -> None:
        result = host.run_owner_terminal("kill -SEGV $$")
        self.assertEqual(result["signal"], "SIGSEGV")
        self.assertEqual(result["exitCode"], 139)

    def test_kill_reports_sigkill(self) -> None:
        # The OOM killer and `kill -9` land here: the owner must be able
        # to tell "killed" apart from a crash or a plain failure.
        result = host.run_owner_terminal("kill -KILL $$")
        self.assertEqual(result["signal"], "SIGKILL")
        self.assertEqual(result["exitCode"], 137)

    def test_term_reports_sigterm(self) -> None:
        result = host.run_owner_terminal("kill -TERM $$")
        self.assertEqual(result["signal"], "SIGTERM")
        self.assertEqual(result["exitCode"], 143)

    def test_normal_exit_has_no_signal(self) -> None:
        result = host.run_owner_terminal("exit 3")
        self.assertEqual(result["exitCode"], 3)
        self.assertNotIn("signal", result)

    def test_success_has_no_signal(self) -> None:
        result = host.run_owner_terminal("true")
        self.assertEqual(result["exitCode"], 0)
        self.assertNotIn("signal", result)

    def test_signal_name_helper(self) -> None:
        self.assertEqual(host._terminal_signal_name(-11), "SIGSEGV")
        self.assertEqual(host._terminal_signal_name(-9), "SIGKILL")
        self.assertIsNone(host._terminal_signal_name(0))
        self.assertIsNone(host._terminal_signal_name(1))
        self.assertIsNone(host._terminal_signal_name(None))


if __name__ == "__main__":
    unittest.main()

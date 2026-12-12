#!/usr/bin/env python3
"""Owner terminal session cwd: `cd` persists across bounded commands.

Each command still runs in a fresh ``/bin/sh`` (bounded, 30s), but the
shell's final ``$PWD`` is reported in the result as ``cwd`` and the
handler feeds it back as the next command's start. Before this, the
handler hardcoded the state root on every request, so `cd` exited 0
and changed nothing: the next `pwd` always showed the state root.
"""

from __future__ import annotations

import importlib
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "system" / "surface" / "runtime"
if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))

host = importlib.import_module("native_host_server")


class OwnerTerminalCwdTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "subdir").mkdir()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_chain(self, *commands: str) -> dict:
        """Feed each result's cwd into the next call, like the handler."""
        cwd: Path | None = self.root
        result: dict = {}
        for command in commands:
            result = host.run_owner_terminal(command, cwd=cwd)
            cwd = Path(result["cwd"])
        return result

    def test_cd_persists_into_the_next_command(self) -> None:
        result = self.run_chain("cd subdir", "pwd")
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(result["stdout"].strip(), str(self.root / "subdir"))
        self.assertEqual(result["cwd"], str(self.root / "subdir"))

    def test_cd_absolute_and_dotdot(self) -> None:
        result = self.run_chain("cd subdir", "cd ..", "pwd")
        self.assertEqual(result["stdout"].strip(), str(self.root))
        result = self.run_chain("cd /", "pwd")
        self.assertEqual(result["stdout"].strip(), "/")

    def test_failed_cd_keeps_the_previous_directory(self) -> None:
        result = self.run_chain("cd subdir", "cd /nonexistent-ordax-dir")
        self.assertNotEqual(result["exitCode"], 0)
        self.assertEqual(result["cwd"], str(self.root / "subdir"))

    def test_exit_code_and_output_are_the_commands_own(self) -> None:
        result = self.run_chain("cd subdir; echo out; exit 7")
        self.assertEqual(result["exitCode"], 7)
        self.assertEqual(result["stdout"], "out\n")
        self.assertEqual(result["cwd"], str(self.root / "subdir"))

    def test_plain_command_reports_its_start_directory(self) -> None:
        result = host.run_owner_terminal("pwd", cwd=self.root)
        self.assertEqual(result["stdout"].strip(), str(self.root))
        self.assertEqual(result["cwd"], str(self.root))

    def test_timeout_reports_the_start_directory(self) -> None:
        result = host.run_owner_terminal(
            "cd subdir; sleep 5", cwd=self.root, timeout_seconds=1)
        self.assertEqual(result["exitCode"], 124)
        self.assertEqual(result["cwd"], str(self.root))


if __name__ == "__main__":
    unittest.main()

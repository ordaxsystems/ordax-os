"""Terminal result truncation must cut on line boundaries, never mid-line.

The host caps each result at TERMINAL_OUTPUT_LIMIT characters keeping the
tail. A raw slice starts in the middle of a line, so the owner read a
fragment as if it were a whole first line and never knew the beginning
had been dropped. The tail helper drops the partial first line whole and
prepends the truncation marker inside the same limit.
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

LIMIT = host.TERMINAL_OUTPUT_LIMIT
MARKER = host.TERMINAL_OUTPUT_TRUNCATED_MARKER

LONG_COMMAND = "i=1000; while [ $i -lt 10000 ]; do echo linha$i; i=$((i+1)); done"


class TerminalOutputTailTests(unittest.TestCase):
    def test_text_within_limit_is_untouched(self):
        self.assertEqual(host._terminal_output_tail(""), "")
        self.assertEqual(host._terminal_output_tail("a\nb\n"), "a\nb\n")
        exact = "x" * LIMIT
        self.assertEqual(host._terminal_output_tail(exact), exact)

    def test_truncation_starts_on_a_line_boundary_with_marker(self):
        line = "0123456789\n"  # 11 chars
        text = line * 10000  # 110000 chars
        result = host._terminal_output_tail(text)
        self.assertTrue(result.startswith(MARKER))
        body = result[len(MARKER):]
        # Every line of the body is a whole line of the original text.
        self.assertEqual(body, line * (len(body) // len(line)))
        self.assertTrue(text.endswith(body))
        self.assertLessEqual(len(result), LIMIT)

    def test_single_line_longer_than_limit_keeps_its_tail_after_marker(self):
        text = "y" * (LIMIT + 5000)
        result = host._terminal_output_tail(text)
        self.assertTrue(result.startswith(MARKER))
        self.assertTrue(result.endswith("y" * 100))
        self.assertLessEqual(len(result), LIMIT)


class TerminalResultLinesTests(unittest.TestCase):
    def test_long_stdout_first_line_is_whole_and_truncation_is_named(self):
        result = host.run_owner_terminal(LONG_COMMAND)
        out = result["stdout"]
        self.assertLessEqual(len(out), LIMIT)
        lines = out.split("\n")
        self.assertEqual(lines[0] + "\n", MARKER)
        self.assertRegex(lines[1], r"^linha\d{4}$")
        self.assertEqual(lines[-2], "linha9999")
        self.assertEqual(result["exitCode"], 0)

    def test_long_stderr_first_line_is_whole_and_truncation_is_named(self):
        result = host.run_owner_terminal(LONG_COMMAND + " >&2")
        err = result["stderr"]
        self.assertTrue(err.startswith(MARKER))
        self.assertRegex(err[len(MARKER):].split("\n", 1)[0], r"^linha\d{4}$")

    def test_short_output_has_no_marker(self):
        result = host.run_owner_terminal("echo ola")
        self.assertEqual(result["stdout"], "ola\n")
        self.assertEqual(result["stderr"], "")


if __name__ == "__main__":
    unittest.main()

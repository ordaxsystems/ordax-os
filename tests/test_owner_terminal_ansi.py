#!/usr/bin/env python3
"""Owner terminal output is plain text: ANSI/OSC escapes and CR overwrites.

The terminal UI renders the host result with textContent into a <pre> —
it is a text log, not a tty emulator. Before this, escape sequences a
program emitted anyway (forced color, OSC 8 hyperlinks) reached the
owner as literal garbage ("[1;31mERRO[0m") and progress-bar carriage
returns had no overwrite semantics. The host owns the result, so the
host translates it to plain text.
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
plain = host._plain_terminal_output


class PlainTerminalOutputTests(unittest.TestCase):
    def test_sgr_color_codes_removed_text_kept(self) -> None:
        self.assertEqual(
            plain("\x1b[1;31mERRO\x1b[0m falhou\n"), "ERRO falhou\n")

    def test_osc_hyperlink_and_title_removed(self) -> None:
        self.assertEqual(
            plain("\x1b]8;;https://exemplo.com\x07LINK\x1b]8;;\x07\n"),
            "LINK\n")
        self.assertEqual(plain("\x1b]0;titulo\x07texto"), "texto")

    def test_cursor_and_erase_sequences_removed(self) -> None:
        self.assertEqual(plain("\x1b[2J\x1b[Hinicio\x1b[K fim"), "inicio fim")

    def test_carriage_return_keeps_final_overwrite(self) -> None:
        self.assertEqual(
            plain("progresso 10%\rprogresso 90%\nfeito\n"),
            "progresso 90%\nfeito\n")

    def test_other_controls_dropped_tab_and_newline_kept(self) -> None:
        self.assertEqual(plain("a\x07b\x08c\td\x0be\n"), "abc\tde\n")

    def test_plain_text_untouched(self) -> None:
        text = "manutenção — ✓\nsegunda linha\tcom tab\n"
        self.assertEqual(plain(text), text)

    def test_unterminated_escape_at_end_removed(self) -> None:
        self.assertEqual(plain("fim\x1b[31"), "fim")
        self.assertEqual(plain("fim\x1b"), "fim")


class RunOwnerTerminalAnsiTests(unittest.TestCase):
    def test_real_command_output_is_plain(self) -> None:
        result = host.run_owner_terminal(
            "printf '\\033[1;31mERRO\\033[0m falhou\\n'; "
            "printf 'p 10%%\\rp 90%%\\n'; "
            "printf '\\033]8;;https://exemplo.com\\aLINK\\033]8;;\\a\\n' >&2")
        self.assertEqual(result["exitCode"], 0)
        self.assertEqual(result["stdout"], "ERRO falhou\np 90%\n")
        self.assertEqual(result["stderr"], "LINK\n")
        self.assertNotIn("\x1b", result["stdout"] + result["stderr"])


if __name__ == "__main__":
    unittest.main()

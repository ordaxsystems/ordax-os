"""Terminal output decoding: legacy-encoded bytes must not become U+FFFD.

Commands print whatever bytes the tool/file names carry — on the
owner's exFAT stick and with legacy tools that is often
Latin-1/Windows-1252, not UTF-8. Decoding everything as UTF-8 with
``replace`` destroyed every accented byte. The decoder keeps valid
UTF-8 lines exact and falls back per line to Windows-1252.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system" / "surface" / "runtime"))

from native_host_server import _decode_terminal_output, run_owner_terminal


class TerminalOutputDecoding(unittest.TestCase):
    def test_latin1_line_keeps_its_accents(self):
        self.assertEqual(
            _decode_terminal_output("manutenção do café\n".encode("latin-1")),
            "manutenção do café\n")

    def test_utf8_line_stays_exact(self):
        self.assertEqual(
            _decode_terminal_output("ação — coração ✓\n".encode("utf-8")),
            "ação — coração ✓\n")

    def test_mixed_lines_each_decode_in_their_own_encoding(self):
        data = "ação\n".encode("utf-8") + "café\n".encode("latin-1")
        self.assertEqual(_decode_terminal_output(data), "ação\ncafé\n")

    def test_cp1252_smart_quotes_survive(self):
        self.assertEqual(
            _decode_terminal_output(b"\x93ola\x94\n"), "“ola”\n")

    def test_utf8_bom_is_stripped_not_shown(self):
        self.assertEqual(
            _decode_terminal_output(b"\xef\xbb\xbfola\n"), "ola\n")

    def test_undecodable_cp1252_byte_still_becomes_replacement(self):
        self.assertEqual(_decode_terminal_output(b"\x81\n"), "\ufffd\n")

    def test_empty_and_tail_cap_unchanged(self):
        self.assertEqual(_decode_terminal_output(b""), "")
        self.assertEqual(len(_decode_terminal_output(b"a" * 70000)), 65536)

    def test_real_command_with_latin1_output(self):
        result = run_owner_terminal(r"printf 'manuten\347\343o\n'")
        self.assertEqual(result["stdout"], "manutenção\n")
        self.assertEqual(result["exitCode"], 0)

    def test_real_command_with_latin1_stderr(self):
        result = run_owner_terminal(r"printf 'erro \351\n' >&2")
        self.assertEqual(result["stderr"], "erro é\n")


if __name__ == "__main__":
    unittest.main()

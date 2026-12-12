#!/usr/bin/env python3
"""Owner terminal directory listing: Tab completion needs real names.

The terminal endpoint only executed commands, so nothing could list
a directory and the UI completed only words the session had already
typed — a real file name never typed could never be completed. The
host now answers `{action: "list", path?}` with the entries of one
directory, relative paths resolved against the session cwd. These
tests pin the listing contract: dirs-first entries with honest
`directory` flags, named failures, and the cap with `truncated`.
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


class OwnerTerminalListTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "projetos").mkdir()
        (self.root / "projetos" / "notas.txt").write_text("x", encoding="utf-8")
        (self.root / "projetos" / "fotos").mkdir()
        (self.root / "README.md").write_text("x", encoding="utf-8")
        (self.root / ".oculto").write_text("x", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_lists_session_cwd_dirs_first_with_flags(self) -> None:
        result = host.list_owner_terminal_directory(cwd=self.root)
        self.assertEqual(result["schema"], "ordax.owner-terminal-list/1")
        self.assertEqual(result["path"], str(self.root.resolve()))
        self.assertFalse(result["truncated"])
        names = [entry["name"] for entry in result["entries"]]
        self.assertEqual(names, ["projetos", ".oculto", "README.md"])
        flags = {entry["name"]: entry["directory"] for entry in result["entries"]}
        self.assertEqual(flags, {"projetos": True, ".oculto": False, "README.md": False})

    def test_relative_path_resolves_against_session_cwd(self) -> None:
        result = host.list_owner_terminal_directory("projetos", cwd=self.root)
        names = [entry["name"] for entry in result["entries"]]
        self.assertEqual(names, ["fotos", "notas.txt"])
        self.assertEqual(result["path"], str((self.root / "projetos").resolve()))

    def test_absolute_path_ignores_cwd(self) -> None:
        result = host.list_owner_terminal_directory(
            str(self.root / "projetos"), cwd=Path("/"))
        self.assertEqual(result["path"], str((self.root / "projetos").resolve()))

    def test_missing_and_not_a_directory_fail_named(self) -> None:
        with self.assertRaisesRegex(ValueError, "terminal-list-not-found"):
            host.list_owner_terminal_directory("sumiu", cwd=self.root)
        with self.assertRaisesRegex(ValueError, "terminal-list-not-a-directory"):
            host.list_owner_terminal_directory("README.md", cwd=self.root)

    def test_invalid_path_fails_named(self) -> None:
        with self.assertRaisesRegex(ValueError, "terminal-list-path-invalid"):
            host.list_owner_terminal_directory(42, cwd=self.root)
        with self.assertRaisesRegex(ValueError, "terminal-list-path-invalid"):
            host.list_owner_terminal_directory("relativo", cwd=None)
        with self.assertRaisesRegex(ValueError, "terminal-list-path-invalid"):
            host.list_owner_terminal_directory(cwd=None)

    def test_cap_reports_truncated_honestly(self) -> None:
        big = self.root / "grande"
        big.mkdir()
        for index in range(host.TERMINAL_LIST_LIMIT + 5):
            (big / f"f{index:04d}.txt").write_text("x", encoding="utf-8")
        result = host.list_owner_terminal_directory("grande", cwd=self.root)
        self.assertEqual(len(result["entries"]), host.TERMINAL_LIST_LIMIT)
        self.assertTrue(result["truncated"])

    def test_symlink_to_directory_reports_directory(self) -> None:
        link = self.root / "atalho"
        try:
            link.symlink_to(self.root / "projetos", target_is_directory=True)
        except OSError:
            self.skipTest("symlink unavailable")
        result = host.list_owner_terminal_directory(cwd=self.root)
        flags = {entry["name"]: entry["directory"] for entry in result["entries"]}
        self.assertTrue(flags["atalho"])


if __name__ == "__main__":
    unittest.main()

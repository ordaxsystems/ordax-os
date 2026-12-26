"""Every tests/test_*.py must hold tests the Foundation discover can collect.

CI runs ``unittest discover``: a pytest-style module-level ``def test_*``
is silently never executed there, so it may not exist.
"""
import ast
from pathlib import Path
import unittest

TESTS = Path(__file__).resolve().parent


class UnittestCollectionContract(unittest.TestCase):
    def test_no_module_level_test_function(self):
        uncollected = [
            f"{path.name}:{node.name}"
            for path in sorted(TESTS.glob("test_*.py"))
            for node in ast.parse(path.read_text(encoding="utf-8-sig")).body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")
        ]
        self.assertEqual(uncollected, [])


if __name__ == "__main__":
    unittest.main()

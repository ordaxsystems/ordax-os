"""One exact Git path contract for independent CI impact gates.

Each classifier keeps its own policy; this fixture proves that Git output
does not quote or split repository paths and cause an unnecessary heavy build.
"""
import subprocess
from pathlib import Path
import tempfile
import unittest

from tools.ci import independent_surface_impact, portable_qemu_impact


class CiGitDiffExactPathsTests(unittest.TestCase):
    def test_github_output_filename_line_breaks_cannot_add_required_false(self):
        injected = "unsafe\nrequired=false\r\nreason=spoof"
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for index, (module, writer) in enumerate((
                (independent_surface_impact, independent_surface_impact.write_output),
                (portable_qemu_impact, portable_qemu_impact.write_github_output),
            )):
                with self.subTest(module=module.__name__):
                    output = root / f"impact-{index}.txt"
                    result = module.ImpactResult(True, (f"unclassified:{injected}",), (injected,))
                    writer(output, result)
                    lines = output.read_text(encoding="utf-8").splitlines()
                    self.assertEqual(lines[0], "required=true")
                    self.assertIn(r"\nrequired=false\r\nreason=spoof", lines[1])

    def test_utf8_markdown_paths_are_returned_verbatim_by_both_gates(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", str(root), *args], stderr=subprocess.PIPE
                ).decode("utf-8").strip()

            git("init", "-q")
            git("config", "user.name", "CI")
            git("config", "user.email", "ci@example.invalid")
            git("config", "core.quotepath", "true")
            names = ("docs/Guia-á.md", "docs/normal.md")
            for name in names:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("before\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "initial")
            base = git("rev-parse", "HEAD")
            for name in names:
                (root / name).write_text("after\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-qm", "update docs")
            head = git("rev-parse", "HEAD")
            for extractor in (
                independent_surface_impact.changed_paths_between,
                portable_qemu_impact.changed_paths_between,
            ):
                with self.subTest(extractor=extractor.__module__):
                    paths = extractor(base, head, root=root)
                    self.assertEqual(set(paths), set(names))
                    self.assertFalse(any(path.startswith('\"') for path in paths))

    def test_invalid_revision_still_fails_closed(self):
        for extractor in (
            independent_surface_impact.changed_paths_between,
            portable_qemu_impact.changed_paths_between,
        ):
            with self.subTest(extractor=extractor.__module__):
                with self.assertRaises(ValueError):
                    extractor("0" * 40, "f" * 40)


if __name__ == "__main__":
    unittest.main()

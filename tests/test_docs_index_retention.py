"""Docs index completeness + owner-image artifact retention truth.

Root cause guarded here: the dev-base workflow shortened the Owner USB
image artifact retention to 1 day (the image carries the seeded owner
MCP key), but README/USB-DEV-IMAGE kept promising 30 days, and the
"complete" docs index listed only a subset of docs/*.md.  These tests
tie the prose to the workflow and the index to the filesystem so the
drift cannot silently return.
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class DocsIndexRetentionTest(unittest.TestCase):
    def test_index_lists_every_top_level_doc(self):
        index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
        section = index.split("## Índice completo", 1)[1]
        listed = re.findall(r"^- \[`([^`]+\.md)`\]\(([^)]+)\)", section, re.M)
        self.assertEqual([name for name, _ in listed],
                         [target for _, target in listed])
        on_disk = sorted(p.name for p in (ROOT / "docs").glob("*.md")
                         if p.name != "README.md")
        self.assertEqual(sorted(name for name, _ in listed), on_disk)

    def test_index_local_links_resolve(self):
        index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)]+)\)", index):
            path = target.split("#")[0]
            if not path or path.startswith(("http://", "https://", "mailto:")):
                continue
            self.assertTrue((ROOT / "docs" / path).exists(), target)

    def test_owner_image_retention_docs_match_workflow(self):
        workflow = (ROOT / ".github/workflows/dev-base-channel.yml").read_text(
            encoding="utf-8")
        image_step = workflow.split("- name: Upload Owner USB Dev image", 1)[1]
        image_step = image_step.split("- name:", 1)[0]
        match = re.search(r"retention-days:\s*(\d+)", image_step)
        self.assertIsNotNone(match)
        days = match.group(1)
        self.assertEqual(days, "1")  # seeded owner key: shortest retention
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        usb = (ROOT / "docs" / "USB-DEV-IMAGE.md").read_text(encoding="utf-8")
        self.assertIn("retenção de **1 dia**", readme)
        self.assertIn("retained for **1 day only**", usb)
        for text in (readme, usb):
            self.assertNotIn("30 dias", text)
            self.assertNotIn("retained for 30 days", text)


if __name__ == "__main__":
    unittest.main()

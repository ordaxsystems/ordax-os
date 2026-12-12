from pathlib import Path
import unittest
try:
    from area_workflow import workflow_or_area_text
except ImportError:
    from tests.area_workflow import workflow_or_area_text


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_DIR = ROOT / ".github" / "workflows"
FAT32_WORKFLOW = "base-update-fat32-proof"
OWNER_WORKFLOW = "owner-remote-recovery-contract"
OWNER_BASE_UPDATE_DIR = ROOT / "bootstrap" / "base-update" / "owner-development"

BASE_UPDATE_INCLUDE = "      - 'bootstrap/base-update/**'"
OWNER_EXCLUDE = "      - '!bootstrap/base-update/owner-development/**'"
FAT32_SELF_TRIGGER = "      - '.github/workflows/area-tests.yml'"
OWNER_INCLUDE = "      - 'bootstrap/base-update/owner-development/**'"
OWNER_ONLY_FILES = {
    "ordax-remote",
    "owner-recovery-source.json",
    "product-control-plane-origin",
}


class BaseUpdateWorkflowScopeTests(unittest.TestCase):
    def test_owner_only_slice_is_excluded_after_broad_base_update_include(self):
        text = workflow_or_area_text(f".github/workflows/{FAT32_WORKFLOW}.yml")
        ordered_pair = f"{BASE_UPDATE_INCLUDE}\n{OWNER_EXCLUDE}"
        self.assertEqual(text.count(BASE_UPDATE_INCLUDE), 2)
        self.assertEqual(text.count(OWNER_EXCLUDE), 2)
        self.assertEqual(text.count(ordered_pair), 2)

    def test_excluded_owner_directory_contains_only_explicit_owner_inputs(self):
        actual = {
            path.relative_to(OWNER_BASE_UPDATE_DIR).as_posix()
            for path in OWNER_BASE_UPDATE_DIR.rglob("*")
            if path.is_file()
        }
        self.assertEqual(actual, OWNER_ONLY_FILES)

    def test_real_base_update_inputs_and_workflow_self_proof_remain_in_scope(self):
        text = workflow_or_area_text(f".github/workflows/{FAT32_WORKFLOW}.yml")
        for trigger in (
            "      - 'bootstrap/release-acquisition/**'",
            "      - 'system/services/base-update/*.py'",
            "      - 'tools/release-manifest/**'",
            "      - 'tools/release-signing/**'",
            "      - 'docs/contracts/base-update.json'",
            "      - 'tests/test_base_update_*.py'",
            FAT32_SELF_TRIGGER,
        ):
            with self.subTest(trigger=trigger):
                self.assertEqual(text.count(trigger), 2)

    def test_owner_slice_retains_its_own_focused_gate(self):
        text = workflow_or_area_text(f".github/workflows/{OWNER_WORKFLOW}.yml")
        self.assertEqual(text.count(OWNER_INCLUDE), 2)
        self.assertIn("Verify Owner recovery contract and helper policy", text)
        self.assertIn("Verify exact Runtime release bytes", text)


if __name__ == "__main__":
    unittest.main()

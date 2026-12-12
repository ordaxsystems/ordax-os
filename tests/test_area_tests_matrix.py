import importlib.util
import json
import re
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "tools" / "ci" / "area-tests.json"
WORKFLOW = ROOT / ".github" / "workflows" / "area-tests.yml"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


select = load_module("area_tests_select", ROOT / "tools" / "ci" / "area_tests_select.py")
run = load_module("area_tests_run", ROOT / "tools" / "ci" / "area_tests_run.py")
AREAS = json.loads(CONFIG.read_text(encoding="utf-8"))["areas"]
BY_AREA = {a["area"]: a for a in AREAS}


class AreaTestsMatrixTests(unittest.TestCase):
    def test_matrix_shape(self):
        self.assertEqual(len(AREAS), 47)
        self.assertEqual(len(BY_AREA), 47)
        self.assertEqual(sum(len(a["steps"]) for a in AREAS), 115)
        for area in AREAS:
            with self.subTest(area=area["area"]):
                self.assertTrue(area["steps"])
                for step in area["steps"]:
                    self.assertTrue(step["run"].strip())
                # The wrapper file is gone; its self-trigger became the
                # matrix workflow, which re-runs every area via INFRA_PATHS.
                self.assertNotIn(
                    f".github/workflows/{area['area']}.yml", area["paths"]
                )
                self.assertFalse(
                    (ROOT / ".github" / "workflows" / f"{area['area']}.yml").exists()
                )

    def test_families_present(self):
        for prefix, count in (("account-", 9), ("native-", 10), ("memory-", 4)):
            self.assertEqual(
                sum(a["area"].startswith(prefix) for a in AREAS), count, prefix
            )
        self.assertIn("studio-runtime-v2", BY_AREA)
        self.assertIn("studio-runtime-v3", BY_AREA)

    def test_glob_semantics(self):
        self.assertTrue(select.path_selected(["system/**"], ["system/a/b.mjs"]))
        self.assertTrue(select.path_selected(["system/**"], ["system/a.mjs"]))
        self.assertFalse(select.path_selected(["system/*"], ["system/a/b.mjs"]))
        self.assertTrue(select.path_selected(["*.md"], ["README.md"]))
        self.assertFalse(select.path_selected(["*.md"], ["docs/README.md"]))
        self.assertTrue(select.path_selected(["a/**/b.py"], ["a/b.py"]))
        self.assertTrue(select.path_selected(["a/**/b.py"], ["a/x/y/b.py"]))

    def test_negation_last_match_wins(self):
        patterns = ["system/**", "!system/**/*.md"]
        self.assertFalse(select.path_selected(patterns, ["system/a/b.md"]))
        self.assertTrue(select.path_selected(patterns, ["system/a/b.mjs"]))
        self.assertTrue(
            select.path_selected([*patterns, "system/keep.md"], ["system/keep.md"])
        )

    def test_empty_paths_always_selected(self):
        chosen = select.select(
            AREAS, "push", ["unrelated.txt"], ref="refs/heads/main"
        )
        self.assertIn("product-version-governance", {a["area"] for a in chosen})

    def test_path_selection(self):
        chosen = select.select(
            AREAS,
            "push",
            ["tests/test_studio_runtime_v2.mjs"],
            ref="refs/heads/main",
        )
        # product-version-governance has no paths filter: it always runs.
        self.assertEqual(
            [a["area"] for a in chosen],
            ["product-version-governance", "studio-runtime-v2"],
        )

    def test_infra_change_selects_all(self):
        chosen = select.select(
            AREAS, "push", ["tools/ci/area-tests.json"], ref="refs/heads/main"
        )
        self.assertEqual(len(chosen), 47)

    def test_dispatch_respects_no_dispatch(self):
        chosen = select.select(AREAS, "workflow_dispatch", None)
        self.assertTrue(chosen)
        self.assertFalse(any(a.get("no_dispatch") for a in chosen))
        single = select.select(
            AREAS, "workflow_dispatch", None, dispatch_area="studio-runtime-v3"
        )
        self.assertEqual([a["area"] for a in single], ["studio-runtime-v3"])
        blocked = select.select(
            AREAS,
            "workflow_dispatch",
            None,
            dispatch_area="account-close-cleanup-foundation-v2",
        )
        self.assertEqual(blocked, [])

    def test_pr_only_and_pr_paths(self):
        areas = [
            {"area": "pr-only", "paths": ["a.py"], "pr_only": True, "steps": []},
            {
                "area": "split",
                "paths": ["a.py"],
                "pr_paths": ["b.py"],
                "steps": [],
            },
        ]
        push = select.select(areas, "push", ["a.py"], ref="refs/heads/main")
        self.assertEqual([a["area"] for a in push], ["split"])
        pr = select.select(areas, "pull_request", ["b.py"], base_ref="main")
        self.assertEqual([a["area"] for a in pr], ["split"])
        pr_a = select.select(areas, "pull_request", ["a.py"], base_ref="main")
        self.assertEqual([a["area"] for a in pr_a], ["pr-only"])

    def test_push_branch_scope(self):
        chosen = select.select(
            AREAS,
            "push",
            ["system/apps/intelligence-catalog.mjs"],
            ref="refs/heads/integration/capability-fabric-v1-x",
        )
        self.assertTrue(
            all(
                a["area"] == "application-action-capability-foundation"
                or not a["paths"]
                for a in chosen
            )
        )

    def test_workflow_wiring(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("fail-fast: false", text)
        self.assertIn("python3 tools/ci/area_tests_select.py", text)
        self.assertIn("python3 tools/ci/area_tests_run.py", text)
        self.assertIn("contents: read", text)
        self.assertNotIn("secrets.", text)
        # A one-character typo in a pinned action SHA makes every matrix
        # job fail at setup; the pin must match every other workflow.
        pins = set()
        for workflow in (ROOT / ".github" / "workflows").glob("*.yml"):
            pins.update(
                re.findall(
                    r"actions/setup-python@([0-9a-f]{40})",
                    workflow.read_text(encoding="utf-8"),
                )
            )
        self.assertEqual(len(pins), 1, pins)

    def test_runner_expression_substitution(self):
        env = {"AREA_PR_BASE_SHA": "", "AREA_BEFORE": "abc123"}
        self.assertEqual(
            run.substitute(
                "${{ github.event.pull_request.base.sha || github.event.before }}",
                env,
            ),
            "abc123",
        )


if __name__ == "__main__":
    unittest.main()

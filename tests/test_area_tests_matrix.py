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
        self.assertEqual(len(AREAS), 116)
        self.assertEqual(len(BY_AREA), 116)
        self.assertEqual(sum(len(a["steps"]) for a in AREAS), 406)
        for area in AREAS:
            with self.subTest(area=area["area"]):
                self.assertTrue(area["steps"])
                for step in area["steps"]:
                    if step.get("checkout2"):
                        self.assertIn("checkout2", area)
                        continue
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
        for prefix, count in (("account-", 10), ("native-", 14), ("memory-", 4), ("network-", 8), ("space-", 5)):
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
        # Infra changes re-run every push-eligible area; dispatch-only and
        # PR-only areas keep their original trigger scope.
        self.assertEqual(len(chosen), 110)

    def test_dispatch_respects_no_dispatch(self):
        chosen = select.select(AREAS, "workflow_dispatch", None)
        self.assertTrue(chosen)
        self.assertFalse(any(a.get("no_dispatch") for a in chosen))
        self.assertFalse(any(a.get("dispatch_only") for a in chosen))
        named = select.select(
            AREAS, "workflow_dispatch", None,
            dispatch_area="intelligence-windows-candidate",
        )
        self.assertEqual([a["area"] for a in named], ["intelligence-windows-candidate"])
        # The Aura smoke also keeps its original boolean-input gate.
        aura = select.select(
            AREAS, "workflow_dispatch", None,
            dispatch_area="component-trusted-context-aura-webkit-unsigned-smoke",
        )
        self.assertEqual(aura, [])
        aura = select.select(
            AREAS, "workflow_dispatch", None,
            dispatch_area="component-trusted-context-aura-webkit-unsigned-smoke",
            inputs={"aura_webkit_smoke": "true"},
        )
        self.assertEqual(len(aura), 1)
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

    def test_phase2_3_consolidation_shape(self):
        # 98 workflows -> 38: image/foundation/heavy/schedule/secret and
        # ceremony workflows stay; converted wrappers are gone.
        # 38 -> 39: secret-scan.yml, gate automatico de segredos
        # (gitleaks pinado; auditoria documental).
        # 39 -> 40: debt-marker-scan.yml, gate de marcadores de divida
        # (regex canonica case-sensitive; auditoria documental).
        workflows = {p.name for p in (ROOT / ".github/workflows").glob("*.yml")}
        self.assertEqual(len(workflows), 40)
        for kept in (
            "dev-base-channel.yml", "foundation.yml", "area-tests.yml",
            "branch-hygiene.yml", "kernel-lts-update-proposal.yml",
            "public-legal-integrity.yml", "public-network-proof.yml",
            "portable-v2-qemu-boot-proof.yml", "windows-desktop-dev.yml",
            "surface-web-candidate.yml", "independent-base-experiment.yml",
            "independent-surface-runtime.yml", "local-ai-runtime-candidate.yml",
            "kernel-lts-candidate.yml", "portable-release-image.yml",
            "release-agent-refresh.yml", "secret-scan.yml",
            "debt-marker-scan.yml",
        ):
            self.assertIn(kept, workflows)
        for gone in (
            "network-multitenant-proof.yml", "space-lifecycle-authority-v1-proof.yml",
            "release-pipeline.yml", "intelligence-foundation.yml",
            "repository-namespace-transfer-preflight.yml",
        ):
            self.assertNotIn(gone, workflows)
        # DB service molde: 15 postgres:16 areas + 1 postgres:17 (storage).
        self.assertEqual(sum(a.get("db") == "postgres16" for a in AREAS), 15)
        self.assertEqual(
            [a["area"] for a in AREAS if a.get("db") == "postgres17"],
            ["storage-destination-migration-proof"],
        )
        self.assertEqual(sum(len(a.get("artifacts") or []) for a in AREAS), 24)
        # No area may carry a secret reference or write permission: those
        # workflows were deliberately not consolidated.
        for area in AREAS:
            self.assertNotIn("secrets.", json.dumps(area), area["area"])

    def test_draft_gate_and_ready_for_review(self):
        draft = select.select(
            AREAS, "pull_request", ["bootstrap/kernel/source.json"],
            base_ref="main", pr_draft=True,
        )
        self.assertNotIn("kernel-pinned-environment", {a["area"] for a in draft})
        ready = select.select(
            AREAS, "pull_request", ["bootstrap/kernel/source.json"],
            base_ref="main", pr_action="ready_for_review",
        )
        self.assertTrue(ready)
        self.assertTrue(all(a.get("pr_ready_for_review") for a in ready))

    def test_runner_condition_evaluation(self):
        ctx = run.Context({"AREA_EVENT_NAME": "pull_request", "AREA_PR_DRAFT": "true",
                           "AREA_REF": "refs/heads/main", "AREA_REPOSITORY": "ordaxsystems/ordax-os"})
        self.assertFalse(run.evaluate(
            "github.event_name != 'pull_request' || !github.event.pull_request.draft", ctx))
        self.assertTrue(run.evaluate("github.ref == 'refs/heads/main'", ctx))
        ctx.outputs = {"classify": {"required": "true"}}
        self.assertTrue(run.evaluate("steps.classify.outputs.required == 'true'", ctx))
        self.assertTrue(run.evaluate("always()", ctx))
        ctx.failed = True
        self.assertFalse(run.step_runs({"name": "x"}, ctx))
        self.assertTrue(run.step_runs({"name": "x", "if": "always()"}, ctx))
        with self.assertRaises(ValueError):
            run.evaluate("hashFiles('x') == 'y'", ctx)

    def test_runner_outputs_and_artifact_gate(self):
        import os
        import tempfile
        area = {
            "area": "synthetic", "name": "Synthetic", "paths": [],
            "steps": [
                {"name": "emit", "id": "env",
                 "run": "echo image=img-1 >> \"$GITHUB_OUTPUT\""},
                {"name": "use", "env": {"IMG": "${{ steps.env.outputs.image }}"},
                 "run": "test \"$IMG\" = img-1"},
            ],
            "artifacts": [{"name": "art-${{ github.sha }}", "path": "out/",
                           "if": "steps.env.outputs.image == 'other'"}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            output = os.path.join(tmp, "out")
            Path(output).touch()
            env = dict(os.environ, GITHUB_OUTPUT=output, AREA_SHA="abc123",
                       AREA_EVENT_NAME="push")
            self.assertEqual(run.run_area(area, 1, env), 0)
            values = run.parse_output_file(output)
            # Artifact gate false -> empty name, upload step is skipped.
            self.assertEqual(values["artifact1_name"], "")


    def test_workflow_wiring(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("fail-fast: false", text)
        self.assertIn("python3 tools/ci/area_tests_select.py", text)
        self.assertIn("python3 tools/ci/area_tests_run.py", text)
        self.assertIn("contents: read", text)
        self.assertNotIn("secrets.", text)
        self.assertNotIn("contents: write", text)
        for job in ("area:", "area-db:", "area-db17:"):
            self.assertIn(job, text)
        self.assertIn("image: postgres:16", text)
        self.assertIn("image: postgres:17", text)
        self.assertIn("ready_for_review", text)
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

    def test_dependency_download_caches_derived_from_steps(self):
        # Install commands in the verbatim steps are the SSOT: the matrix
        # entry must flag exactly the areas that download dependencies, and
        # every matrix job must carry the matching cache step.
        flagged = {"npm_cache": set(), "bun_cache": set(), "pip_cache": set()}
        for area in AREAS:
            entry = select.matrix_entry(area, {})
            for flag in flagged:
                if entry[flag]:
                    flagged[flag].add(area["area"])
        self.assertEqual(
            flagged["npm_cache"],
            {
                "intelligence-source",
                "intelligence-foundation",
                "public-site-candidate-public-gateway",
                "public-site-candidate-independent-site-consumer",
                "surface-source-consumer",
                "vercel-web-surface",
            },
        )
        self.assertEqual(flagged["bun_cache"], set())
        self.assertEqual(flagged["pip_cache"], {"esp-bootloader-candidate"})
        # pip caching is pointless while the step forbids the pip cache.
        self.assertNotIn("--no-cache-dir", json.dumps(BY_AREA["esp-bootloader-candidate"]))
        text = WORKFLOW.read_text(encoding="utf-8")
        for flag in flagged:
            self.assertEqual(text.count(f"if: matrix.{flag}"), 3, flag)
        self.assertIn("key: ordax-npm-v1-${{ runner.os }}-${{ hashFiles('package-lock.json') }}", text)
        for workflow in ("foundation.yml", "surface-web-candidate.yml"):
            body = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
            self.assertIn("ordax-npm-v1-", body, workflow)
            self.assertLess(body.index("ordax-npm-v1-"), body.index("npm ci"), workflow)

    def test_rolling_caches_do_not_resave_same_fingerprint(self):
        # Rolling keys embed run_id, so cache-hit is never true and an
        # unguarded save uploads a fresh multi-GB entry every run, evicting
        # the other component caches from the repo cache quota. Saving is
        # only useful when the restored entry predates the current
        # fingerprint (or nothing was restored).
        for workflow, step in (
            ("dev-base-channel.yml", "kernel-seed-cache"),
            ("dev-base-channel.yml", "surface-ccache"),
            ("kernel-candidate.yml", "kernel-seed-cache"),
            ("independent-surface-runtime.yml", "surface-ccache"),
        ):
            body = (ROOT / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
            self.assertIn(
                f"!startsWith(steps.{step}.outputs.cache-matched-key, format(",
                body,
                f"{workflow}:{step}",
            )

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

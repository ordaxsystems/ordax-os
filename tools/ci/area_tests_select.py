#!/usr/bin/env python3
"""Select area-test matrix entries for .github/workflows/area-tests.yml.

Replaces the per-area wrapper workflows: each entry in area-tests.json
preserves the paths, timeout, setup and verbatim run steps of the workflow
it replaced. Selection mirrors GitHub `paths:` semantics (glob with `**`,
`*` not crossing `/`, `!` negation, last matching pattern wins).
"""
import json
import os
import re
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "tools" / "ci" / "area-tests.json"
# Changing the matrix machinery itself re-runs every area.
INFRA_PATHS = {
    ".github/workflows/area-tests.yml",
    "tools/ci/area-tests.json",
    "tools/ci/area_tests_select.py",
    "tools/ci/area_tests_run.py",
    "tests/test_area_tests_matrix.py",
}


def load_areas():
    return json.loads(CONFIG.read_text(encoding="utf-8"))["areas"]


@lru_cache(maxsize=None)
def pattern_regex(pattern):
    out = []
    i = 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("/**", i) and i + 3 == len(pattern):
            out.append("(?:/.*)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        elif pattern[i] == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                out.append(re.escape(pattern[i]))
                i += 1
            else:
                out.append(pattern[i : end + 1])
                i = end + 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def path_selected(patterns, changed):
    """GitHub paths-filter: last matching pattern decides; `!` excludes."""
    if not patterns:
        return True
    for path in changed:
        selected = False
        for pattern in patterns:
            negated = pattern.startswith("!")
            body = pattern[1:] if negated else pattern
            if pattern_regex(body).match(path):
                selected = not negated
        if selected:
            return True
    return False


def branch_selected(patterns, branch):
    if not patterns:
        return True
    return any(pattern_regex(p).match(branch or "") for p in patterns)


def select(areas, event, changed, ref="", base_ref="", dispatch_area="",
           pr_draft=False, pr_action="", inputs=None):
    inputs = inputs or {}
    if event == "workflow_dispatch":
        chosen = []
        for a in areas:
            if a.get("no_dispatch"):
                continue
            # Dispatch-only proofs run only when named explicitly, never as
            # part of an empty-area dispatch of every dispatchable area.
            if a.get("dispatch_only") and dispatch_area != a["area"]:
                continue
            if dispatch_area and a["area"] != dispatch_area:
                continue
            required = a.get("requires_input") or {}
            if any(str(inputs.get(k, "")) != v for k, v in required.items()):
                continue
            chosen.append(a)
        return chosen
    if changed is None or INFRA_PATHS & set(changed):
        candidates = list(areas)
    else:
        candidates = []
        for area in areas:
            if event == "pull_request":
                patterns = area.get("pr_paths", area["paths"])
                if not branch_selected(area.get("pr_branches"), base_ref):
                    continue
            else:
                if area.get("pr_only"):
                    continue
                patterns = area["paths"]
                branch = ref.removeprefix("refs/heads/")
                if not branch_selected(area.get("push_branches", ["main"]), branch):
                    continue
            if path_selected(patterns, changed):
                candidates.append(area)
    if event == "push":
        branch = ref.removeprefix("refs/heads/")
        candidates = [
            a
            for a in candidates
            if not a.get("pr_only")
            and branch_selected(a.get("push_branches", ["main"]), branch)
        ]
    if event == "pull_request":
        candidates = [
            a for a in candidates if branch_selected(a.get("pr_branches"), base_ref)
        ]
        # Draft-gated jobs (heavy builds) skip draft PRs; ready_for_review
        # re-runs only the workflows that declared that PR type.
        if pr_draft:
            candidates = [a for a in candidates if not a.get("pr_draft_skip")]
        if pr_action == "ready_for_review":
            candidates = [a for a in candidates if a.get("pr_ready_for_review")]
    return [a for a in candidates if not a.get("dispatch_only")]


def changed_paths(event, env):
    """Changed files for push (before..sha) or PR (base...head); None = all."""
    if event == "push":
        before, sha = env.get("BEFORE", ""), env.get("SHA", "")
        if not before or set(before) == {"0"} or not sha:
            return None
        revs = [f"{before}..{sha}"]
    elif event == "pull_request":
        base, head = env.get("PR_BASE_SHA", ""), env.get("PR_HEAD_SHA", "")
        if not base or not head:
            return None
        revs = [f"{base}...{head}"]
    else:
        return None
    try:
        out = subprocess.run(
            ["git", "diff", "--name-only", "-z", "--no-renames", *revs],
            cwd=ROOT,
            capture_output=True,
            timeout=120,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return [p for p in out.decode("utf-8", "surrogateescape").split("\0") if p]


def substitute(text, area, env):
    """Resolve the GitHub expressions wrappers used in concurrency groups,
    artifact names/paths and second-checkout refs, from select-step env."""
    values = {
        "github.workflow": area["name"],
        "github.ref": env.get("REF", ""),
        "github.event_name": env.get("EVENT_NAME", ""),
        "github.sha": env.get("SHA", ""),
        "github.run_id": env.get("RUN_ID", ""),
        "github.run_number": env.get("RUN_NUMBER", ""),
        "runner.temp": env.get("RUNNER_TEMP", ""),
        "inputs.aura_source_commit": env.get("INPUT_AURA_SOURCE_COMMIT", ""),
        "inputs.aura_package_sha256": env.get("INPUT_AURA_PACKAGE_SHA256", ""),
    }
    def repl(match):
        expr = match.group(1).strip()
        for part in expr.split("||"):
            part = part.strip()
            if part in values and values[part]:
                return values[part]
            if part == "github.event.pull_request.number" and env.get("PR_NUMBER"):
                return env["PR_NUMBER"]
            if part == "github.event.pull_request.head.sha" and env.get("PR_HEAD_SHA"):
                return env["PR_HEAD_SHA"]
            if part.startswith("'") and part.endswith("'"):
                return part[1:-1]
        return values.get(expr, "")
    return re.sub(r"\$\{\{([^}]*)\}\}", repl, str(text))


def matrix_entry(area, env):
    concurrency = area.get("concurrency")
    if concurrency:
        group = substitute(concurrency["group"], area, env)
        cancel = concurrency.get("cancel", False)
        if isinstance(cancel, str):
            cancel = substitute(cancel, area, env) == "true" or (
                "pull_request" in cancel and env.get("EVENT_NAME") == "pull_request"
            ) or (
                "workflow_dispatch" in cancel
                and env.get("EVENT_NAME") == "workflow_dispatch"
            )
    else:
        group = f"area-tests-{area['area']}-{env.get('RUN_ID', 'local')}"
        cancel = False
    runs = "\n".join(step.get("run", "") for step in area["steps"])
    entry = {
        "area": area["area"],
        # Dependency-download caches are derived from the verbatim steps so
        # an area that gains/loses an install command cannot drift from the
        # cache steps in area-tests.yml.
        "npm_cache": bool(re.search(r"\bnpm (?:--prefix \S+ )?(?:ci|run ci)\b", runs)),
        "bun_cache": bool(re.search(r"\bbun install\b", runs)),
        "pip_cache": bool(re.search(r"\bpip install\b", runs)),
        "name": area["name"],
        "timeout": area.get("timeout") or 360,
        "python": area.get("python") or "",
        "node": area.get("node") or "",
        "go": area.get("go") or "",
        "go_version_file": area.get("go_version_file") or "",
        "go_cache_dependency_path": area.get("go_cache_dependency_path") or "",
        "go_cache": bool(area.get("go_cache")),
        "go_repo_gate": "github.repository" in str(area.get("go_if") or ""),
        "bun": area.get("bun") or "",
        "prepare_surface": bool(area.get("prepare_surface")),
        "assemble_surface": bool(area.get("assemble_surface")),
        "assemble_intelligence": bool(area.get("assemble_intelligence")),
        "runs_on": area.get("runs_on") or "ubuntu-24.04",
        "checkout_head": bool(area.get("checkout_head")),
        "fetch_depth": area.get("fetch_depth", 1),
        "concurrency_group": group,
        "concurrency_cancel": bool(cancel),
        "has_phase2": any(s.get("checkout2") for s in area["steps"]),
    }
    checkout2 = area.get("checkout2") or {}
    entry["checkout2_repository"] = substitute(checkout2.get("repository", ""), area, env)
    entry["checkout2_ref"] = substitute(checkout2.get("ref", ""), area, env)
    entry["checkout2_path"] = checkout2.get("path", "")
    artifacts = area.get("artifacts") or []
    for slot in (1, 2, 3):
        art = artifacts[slot - 1] if slot <= len(artifacts) else {}
        name = substitute(art.get("name", ""), area, env)
        if art.get("only_dispatch") and env.get("EVENT_NAME") != "workflow_dispatch":
            name = ""
        entry[f"artifact{slot}_name"] = name
        entry[f"artifact{slot}_path"] = substitute(art.get("path", ""), area, env)
        entry[f"artifact{slot}_if_no_files"] = art.get("if_no_files_found") or "warn"
        entry[f"artifact{slot}_retention"] = art.get("retention_days") or ""
        entry[f"artifact{slot}_hidden"] = bool(art.get("include_hidden_files"))
    return entry


def main():
    env = os.environ
    event = env.get("EVENT_NAME", "")
    areas = load_areas()
    changed = (
        None
        if event == "workflow_dispatch"
        else changed_paths(event, env)
    )
    chosen = select(
        areas,
        event,
        changed,
        ref=env.get("REF", ""),
        base_ref=env.get("BASE_REF", ""),
        dispatch_area=(env.get("INPUT_AREA") or "").strip(),
        pr_draft=env.get("PR_DRAFT") == "true",
        pr_action=env.get("PR_ACTION", ""),
        inputs={"aura_webkit_smoke": env.get("INPUT_AURA_WEBKIT_SMOKE", "")},
    )
    # DB areas run in sibling jobs carrying the exact postgres service the
    # wrappers declared; everything else shares the plain matrix job.
    groups = {"": [], "_db": [], "_db17": []}
    for a in chosen:
        suffix = {"postgres16": "_db", "postgres17": "_db17"}.get(a.get("db"), "")
        groups[suffix].append(matrix_entry(a, env))
    print("Selected areas:", ", ".join(a["area"] for a in chosen) or "(none)")
    output = env.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as fh:
            for suffix, include in groups.items():
                fh.write(f"matrix{suffix}={json.dumps({'include': include})}\n")
                fh.write(f"count{suffix}={len(include)}\n")
    else:
        print(json.dumps(groups, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

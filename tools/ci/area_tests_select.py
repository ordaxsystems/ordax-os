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


def select(areas, event, changed, ref="", base_ref="", dispatch_area=""):
    if event == "workflow_dispatch":
        chosen = [
            a
            for a in areas
            if not a.get("no_dispatch")
            and (not dispatch_area or a["area"] == dispatch_area)
        ]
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
    return candidates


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


def matrix_entry(area, env):
    concurrency = area.get("concurrency")
    if concurrency:
        group = concurrency["group"].replace(
            "${{ github.ref }}", env.get("REF", "")
        )
        cancel = bool(concurrency.get("cancel"))
    else:
        group = f"area-tests-{area['area']}-{env.get('RUN_ID', 'local')}"
        cancel = False
    return {
        "area": area["area"],
        "name": area["name"],
        "timeout": area.get("timeout") or 360,
        "python": area.get("python") or "",
        "node": area.get("node") or "",
        "checkout_head": bool(area.get("checkout_head")),
        "fetch_depth": area.get("fetch_depth", 1),
        "concurrency_group": group,
        "concurrency_cancel": cancel,
    }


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
    )
    include = [matrix_entry(a, env) for a in chosen]
    print("Selected areas:", ", ".join(a["area"] for a in chosen) or "(none)")
    output = env.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as fh:
            fh.write(f"matrix={json.dumps({'include': include})}\n")
            fh.write(f"count={len(include)}\n")
    else:
        print(json.dumps({"include": include}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Run one area's verbatim steps from area-tests.json, in order.

Each step runs as its own `bash -e` process (the GitHub default shell),
stopping at the first failure, mirroring the wrapper workflow it replaced.
Step `env` values may contain the GitHub expressions the wrappers used;
they are substituted from the AREA_* variables the workflow passes in.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "tools" / "ci" / "area-tests.json"

EXPRESSIONS = {
    "${{ github.sha }}": "AREA_SHA",
    "${{ github.ref }}": "AREA_REF",
    "${{ github.event.before }}": "AREA_BEFORE",
    "${{ github.event.pull_request.base.sha }}": "AREA_PR_BASE_SHA",
    "${{ github.event.pull_request.head.sha }}": "AREA_PR_HEAD_SHA",
    "${{ github.event.pull_request.base.sha || github.event.before }}": (
        "AREA_PR_BASE_SHA",
        "AREA_BEFORE",
    ),
    "${{ github.event.pull_request.head.sha || github.sha }}": (
        "AREA_PR_HEAD_SHA",
        "AREA_SHA",
    ),
}


def substitute(value, env):
    for expression, sources in EXPRESSIONS.items():
        if expression in value:
            if isinstance(sources, str):
                sources = (sources,)
            replacement = next((env.get(s, "") for s in sources if env.get(s)), "")
            value = value.replace(expression, replacement)
    return value


def main(argv):
    if len(argv) != 2:
        print("usage: area_tests_run.py <area>", file=sys.stderr)
        return 2
    areas = json.loads(CONFIG.read_text(encoding="utf-8"))["areas"]
    area = next((a for a in areas if a["area"] == argv[1]), None)
    if area is None:
        print(f"unknown area: {argv[1]}", file=sys.stderr)
        return 2
    for step in area["steps"]:
        print(f"::group::{step['name']}", flush=True)
        env = dict(os.environ)
        for key, value in (step.get("env") or {}).items():
            env[key] = substitute(str(value), os.environ)
        result = subprocess.run(
            ["bash", "-e", "-c", step["run"]], cwd=ROOT, env=env
        )
        print("::endgroup::", flush=True)
        if result.returncode != 0:
            print(
                f"AREA_TESTS_FAIL area={area['area']} step={step['name']!r} "
                f"exit={result.returncode}",
                file=sys.stderr,
            )
            return result.returncode
    print(f"AREA_TESTS_PASS area={area['area']} steps={len(area['steps'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

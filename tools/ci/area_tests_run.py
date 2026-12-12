#!/usr/bin/env python3
"""Run one area's verbatim steps from area-tests.json, in order.

Each step runs as its own process (bash -eo pipefail, the GitHub default
shell, or pwsh for Windows steps), mirroring the wrapper workflow it
replaced: a step without a status function in its `if:` is skipped after a
failure, `always()` steps still run, and the first failure is the result.
Step `env`/`run` GitHub expressions are substituted from the AREA_*
variables the workflow passes in, dispatch inputs, and outputs captured
from earlier steps (`steps.<id>.outputs.<name>`, via $GITHUB_OUTPUT).

Areas with a second checkout (external/pinned source) run in two phases:
phase 1 stops at the checkout2 marker and emits its repository/ref as
step outputs for the workflow's checkout step; phase 2 runs the rest.
Artifact name/path outputs are emitted at the end (empty on failure or
when the artifact's own `if:` is false) for the upload steps.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "tools" / "ci" / "area-tests.json"

EXPRESSIONS = {
    "github.sha": "AREA_SHA",
    "github.ref": "AREA_REF",
    "github.event_name": "AREA_EVENT_NAME",
    "github.repository": "AREA_REPOSITORY",
    "github.run_id": "AREA_RUN_ID",
    "github.run_number": "AREA_RUN_NUMBER",
    "github.event.before": "AREA_BEFORE",
    "github.event.pull_request.number": "AREA_PR_NUMBER",
    "github.event.pull_request.base.sha": "AREA_PR_BASE_SHA",
    "github.event.pull_request.head.sha": "AREA_PR_HEAD_SHA",
    "runner.temp": "AREA_RUNNER_TEMP",
    "runner.os": "AREA_RUNNER_OS",
}


class Context:
    def __init__(self, env):
        self.env = env
        self.outputs = {}
        self.inputs = json.loads(env.get("AREA_INPUTS_JSON") or "{}")
        self.failed = False

    def value(self, expr):
        expr = expr.strip()
        if expr in EXPRESSIONS:
            return self.env.get(EXPRESSIONS[expr], "")
        m = re.fullmatch(r"steps\.([\w-]+)\.outputs\.([\w-]+)", expr)
        if m:
            return self.outputs.get(m.group(1), {}).get(m.group(2), "")
        m = re.fullmatch(r"inputs\.([\w-]+)", expr)
        if m:
            return str(self.inputs.get(m.group(1), ""))
        if expr.startswith("'") and expr.endswith("'"):
            return expr[1:-1]
        raise ValueError(f"unsupported expression: {expr!r}")

    def substitute(self, text):
        def repl(match):
            for part in match.group(1).split("||"):
                value = self.value(part)
                if value:
                    return value
            return ""

        return re.sub(r"\$\{\{([^}]*)\}\}", repl, str(text))


TOKEN = re.compile(
    r"\s*(?:(?P<op>&&|\|\||==|!=|!|\(|\))"
    r"|(?P<str>'[^']*')"
    r"|(?P<word>[\w.-]+(?:\([^)]*\))?))"
)


def evaluate(condition, ctx):
    text = str(condition).strip()
    if text.startswith("${{") and text.endswith("}}"):
        text = text[3:-2].strip()
    tokens = []
    pos = 0
    while pos < len(text):
        m = TOKEN.match(text, pos)
        if not m:
            raise ValueError(f"unsupported condition: {condition!r}")
        pos = m.end()
        tokens.append(m.group("op") or m.group("str") or m.group("word"))
    index = 0

    def peek():
        return tokens[index] if index < len(tokens) else None

    def take(expected=None):
        nonlocal index
        token = peek()
        if expected and token != expected:
            raise ValueError(f"unsupported condition: {condition!r}")
        index += 1
        return token

    def truthy(value):
        return value is True or (isinstance(value, str) and value not in ("", "false"))

    def operand():
        token = take()
        if token == "(":
            value = parse_or()
            take(")")
            return value
        if token == "!":
            return not truthy(operand())
        if token in ("always()", "success()", "failure()", "cancelled()"):
            return {
                "always()": True,
                "success()": not ctx.failed,
                "failure()": ctx.failed,
                "cancelled()": False,
            }[token]
        if token == "github.event.pull_request.draft":
            return ctx.env.get("AREA_PR_DRAFT") == "true"
        if token in ("true", "false"):
            return token == "true"
        return ctx.value(token)

    def parse_cmp():
        left = operand()
        if peek() in ("==", "!="):
            op = take()
            right = operand()
            if isinstance(left, bool) or isinstance(right, bool):
                equal = str(left).lower() == str(right).lower()
            else:
                equal = str(left) == str(right)
            return equal if op == "==" else not equal
        return truthy(left)

    def parse_and():
        value = parse_cmp()
        while peek() == "&&":
            take()
            value = parse_cmp() and value
        return value

    def parse_or():
        value = parse_and()
        while peek() == "||":
            take()
            value = parse_and() or value
        return value

    result = parse_or()
    if index != len(tokens):
        raise ValueError(f"unsupported condition: {condition!r}")
    return result


def step_runs(step, ctx):
    condition = step.get("if")
    if not condition:
        return not ctx.failed
    result = evaluate(condition, ctx)
    if not re.search(r"\b(always|success|failure|cancelled)\(\)", str(condition)):
        result = result and not ctx.failed
    return result


def parse_output_file(path):
    values = {}
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^([\w-]+)<<(.+)$", line)
        if m:
            name, delim = m.groups()
            buf = []
            i += 1
            while i < len(lines) and lines[i] != delim:
                buf.append(lines[i])
                i += 1
            values[name] = "\n".join(buf)
        elif "=" in line:
            name, value = line.split("=", 1)
            values[name] = value
        i += 1
    return values


def emit_outputs(env, values):
    target = env.get("GITHUB_OUTPUT")
    if not target:
        return
    with open(target, "a", encoding="utf-8") as fh:
        for name, value in values.items():
            if "\n" in value:
                fh.write(f"{name}<<AREA_EOF\n{value}\nAREA_EOF\n")
            else:
                fh.write(f"{name}={value}\n")


def run_area(area, phase, env):
    ctx = Context(env)
    if env.get("AREA_OUTPUTS_JSON"):
        ctx.outputs = json.loads(env["AREA_OUTPUTS_JSON"])
    steps = area["steps"]
    marker = next((i for i, s in enumerate(steps) if s.get("checkout2")), None)
    if marker is not None:
        steps = steps[:marker] if phase == 1 else steps[marker + 1:]
    elif phase == 2:
        steps = []
    persistent_env = {}
    for key, value in (area.get("env") or {}).items():
        persistent_env[key] = ctx.substitute(value)
    first_failure = 0
    for step in steps:
        if not step_runs(step, ctx):
            print(f"::notice::skipped step {step['name']!r}")
            continue
        print(f"::group::{step['name']}", flush=True)
        step_env = dict(env)
        step_env.update(persistent_env)
        for key, value in (step.get("env") or {}).items():
            step_env[key] = ctx.substitute(value)
        with tempfile.TemporaryDirectory() as tmp:
            output_file = os.path.join(tmp, "output")
            env_file = os.path.join(tmp, "env")
            Path(output_file).touch()
            Path(env_file).touch()
            step_env["GITHUB_OUTPUT"] = output_file
            step_env["GITHUB_ENV"] = env_file
            shell = step.get("shell") or (
                "pwsh" if str(area.get("runs_on", "")).startswith("windows") else "bash"
            )
            command = ctx.substitute(step["run"])
            if shell == "pwsh":
                argv = ["pwsh", "-NoProfile", "-Command", command]
            else:
                argv = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", command]
            cwd = ROOT / (step.get("cwd") or area.get("cwd") or ".")
            result = subprocess.run(argv, cwd=cwd, env=step_env)
            if step.get("id"):
                ctx.outputs[step["id"]] = parse_output_file(output_file)
            persistent_env.update(parse_output_file(env_file))
        print("::endgroup::", flush=True)
        if result.returncode != 0:
            ctx.failed = True
            if not first_failure:
                first_failure = result.returncode
            print(
                f"AREA_TESTS_FAIL area={area['area']} step={step['name']!r} "
                f"exit={result.returncode}",
                file=sys.stderr,
            )
    if marker is not None and phase == 1 and not ctx.failed:
        checkout2 = area.get("checkout2") or {}
        emit_outputs(env, {
            "checkout2_repository": ctx.substitute(checkout2.get("repository", "")),
            "checkout2_ref": ctx.substitute(checkout2.get("ref", "")),
            "area_outputs": json.dumps(ctx.outputs),
        })
    if marker is None or phase == 2:
        values = {}
        for slot, art in enumerate(area.get("artifacts") or [], start=1):
            active = not ctx.failed
            if active and art.get("only_dispatch"):
                active = env.get("AREA_EVENT_NAME") == "workflow_dispatch"
            if active and art.get("if"):
                active = evaluate(art["if"], ctx)
            values[f"artifact{slot}_name"] = ctx.substitute(art["name"]) if active else ""
            values[f"artifact{slot}_path"] = ctx.substitute(art["path"]) if active else ""
        emit_outputs(env, values)
    if first_failure:
        return first_failure
    print(f"AREA_TESTS_PASS area={area['area']} phase={phase} steps={len(steps)}")
    return 0


def substitute(value, env):
    """Back-compat helper for tests: substitute with AREA_* env mapping."""
    ctx = Context(env)
    # Legacy expressions used AREA_* names directly in the env dict.
    legacy = {
        "${{ github.sha }}": "AREA_SHA",
        "${{ github.ref }}": "AREA_REF",
        "${{ github.event.before }}": "AREA_BEFORE",
        "${{ github.event.pull_request.base.sha }}": "AREA_PR_BASE_SHA",
        "${{ github.event.pull_request.head.sha }}": "AREA_PR_HEAD_SHA",
    }
    for expr, key in legacy.items():
        value = value.replace(expr, env.get(key, ""))
    return ctx.substitute(value)


def main(argv):
    if len(argv) not in (2, 3):
        print("usage: area_tests_run.py <area> [phase]", file=sys.stderr)
        return 2
    areas = json.loads(CONFIG.read_text(encoding="utf-8"))["areas"]
    area = next((a for a in areas if a["area"] == argv[1]), None)
    if area is None:
        print(f"unknown area: {argv[1]}", file=sys.stderr)
        return 2
    phase = int(argv[2]) if len(argv) == 3 else 1
    return run_area(area, phase, os.environ)


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""Render a consolidated area entry as workflow-like text for contract tests.

The per-area wrapper workflows were consolidated into the area-tests matrix
(tools/ci/area-tests.json). Tests that asserted on a wrapper's paths, steps,
services or artifacts read the preserved entry through this renderer instead
of the deleted YAML file; every line below comes from the entry itself.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_AREAS = json.loads((ROOT / "tools/ci/area-tests.json").read_text(encoding="utf-8"))["areas"]
_BY_AREA = {a["area"]: a for a in _AREAS}

# Former workflow slug -> area entries that replaced it (split jobs).
CONVERTED = {
    "component-trust-toolkit": ["component-trust-toolkit-toolkit", "component-trust-toolkit-windows-parse"],
    "component-trusted-context": ["component-trusted-context-trusted-context", "component-trusted-context-aura-webkit-unsigned-smoke"],
    "native-app-data": ["native-app-data-native-app-data", "native-app-data-native-state-recovery-gate"],
    "profile-content-trust-toolkit": ["profile-content-trust-toolkit-toolkit", "profile-content-trust-toolkit-windows-parse"],
    "public-site-candidate": ["public-site-candidate-public-gateway", "public-site-candidate-independent-site-consumer"],
    "release-signing": ["release-signing-canonical-receipt-windows", "release-signing-signing-tooling"],
}


def areas_for(slug):
    names = CONVERTED.get(slug, [slug])
    return [_BY_AREA[n] for n in names]


def _render(area):
    lines = [f"name: {area['name']}", f"# area: {area['area']}", "on:"]
    if area.get("dispatch_only"):
        lines.append("  workflow_dispatch:")
    else:
        if not area.get("pr_only"):
            lines.append("  push:")
            lines.append("    branches: [" + ", ".join(area.get("push_branches", ["main"])) + "]")
            lines.append("    paths:")
            lines += [f"      - '{p}'" for p in area["paths"]]
        lines.append("  pull_request:")
        if area.get("pr_ready_for_review"):
            lines.append("    types: [opened, synchronize, reopened, ready_for_review]")
        lines.append("    paths:")
        lines += [f"      - '{p}'" for p in area.get("pr_paths", area["paths"])]
        if not area.get("no_dispatch"):
            lines.append("  workflow_dispatch:")
    lines += ["permissions:", "  contents: read"]
    if area.get("concurrency"):
        lines += ["concurrency:", f"  group: {area['concurrency']['group']}",
                  f"  cancel-in-progress: {str(area['concurrency']['cancel']).lower()}"]
    lines.append("jobs:")
    lines.append(f"  {area['area']}:")
    if area.get("pr_draft_skip"):
        lines.append("    if: github.event_name != 'pull_request' || !github.event.pull_request.draft")
    lines.append(f"    runs-on: {area.get('runs_on', 'ubuntu-24.04')}")
    if area.get("timeout"):
        lines.append(f"    timeout-minutes: {area['timeout']}")
    if area.get("db"):
        image = "postgres:17" if area["db"] == "postgres17" else "postgres:16"
        lines += ["    services:", "      postgres:", f"        image: {image}"]
    if area.get("env"):
        lines.append("    env:")
        lines += [f"      {k}: {v}" for k, v in area["env"].items()]
    lines.append("    steps:")
    lines.append("      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1")
    lines.append("        with:")
    if area.get("checkout_head"):
        lines.append("          ref: ${{ github.event.pull_request.head.sha || github.sha }}")
    lines.append(f"          fetch-depth: {area.get('fetch_depth', 1)}")
    lines.append("          persist-credentials: false")
    if area.get("python"):
        lines.append(f"      - uses: actions/setup-python@ece7cb06caefa5fff74198d8649806c4678c61a1\n        with:\n          python-version: '{area['python']}'")
    if area.get("node"):
        lines.append(f"      - uses: actions/setup-node@249970729cb0ef3589644e2896645e5dc5ba9c38\n        with:\n          node-version: '{area['node']}'")
    if area.get("go") or area.get("go_version_file"):
        lines.append("      - uses: actions/setup-go@b7ad1dad31e06c5925ef5d2fc7ad053ef454303e")
        if area.get("go_if"):
            lines.append(f"        if: {area['go_if']}")
        if area.get("go"):
            lines.append(f"        with:\n          go-version: '{area['go']}'")
        if area.get("go_version_file"):
            lines.append(f"          go-version-file: {area['go_version_file']}")
    if area.get("bun"):
        lines.append(f"      - uses: oven-sh/setup-bun@0c5077e51419868618aeaa5fe8019c62421857d6\n        with:\n          bun-version: '{area['bun']}'")
    if area.get("prepare_surface"):
        lines.append("      - uses: ./.github/actions/prepare-verified-surface")
    if area.get("assemble_surface"):
        lines.append("      - uses: ./.github/actions/assemble-surface")
    if area.get("assemble_intelligence"):
        lines.append("      - uses: ./.github/actions/assemble-intelligence")
    for step in area["steps"]:
        lines.append(f"      - name: {step['name']}")
        if step.get("checkout2"):
            c = area.get("checkout2") or {}
            lines += ["        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
                      "        with:",
                      f"          repository: {c.get('repository', '')}",
                      f"          ref: {c.get('ref', '')}",
                      f"          path: {c.get('path', '')}"]
            continue
        if step.get("id"):
            lines.append(f"        id: {step['id']}")
        if step.get("if"):
            lines.append(f"        if: {step['if']}")
        if step.get("shell"):
            lines.append(f"        shell: {step['shell']}")
        if step.get("cwd") or area.get("cwd"):
            lines.append(f"        working-directory: {step.get('cwd') or area['cwd']}")
        if step.get("env"):
            lines.append("        env:")
            lines += [f"          {k}: {v}" for k, v in step["env"].items()]
        lines.append("        run: |")
        lines += [f"          {line}" if line else "" for line in step["run"].splitlines()]
    for art in area.get("artifacts") or []:
        lines.append("      - uses: actions/upload-artifact@b7c566a772e6b6bfb58ed0dc250532a479d7789f")
        if art.get("only_dispatch"):
            lines.append("        if: github.event_name == 'workflow_dispatch'")
        if art.get("if"):
            lines.append(f"        if: {art['if']}")
        lines += ["        with:", f"          name: {art['name']}", f"          path: {art['path']}"]
        if art.get("if_no_files_found"):
            lines.append(f"          if-no-files-found: {art['if_no_files_found']}")
        if art.get("retention_days"):
            lines.append(f"          retention-days: {art['retention_days']}")
    return "\n".join(lines) + "\n"


def workflow_text(slug):
    return "\n".join(_render(a) for a in areas_for(slug))


def workflow_or_area_text(relative):
    """Text of a kept workflow file, or the rendered area that replaced it."""
    path = ROOT / relative
    if path.exists():
        return path.read_text(encoding="utf-8")
    return workflow_text(Path(relative).stem)

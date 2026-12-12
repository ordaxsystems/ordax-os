// Render a consolidated area entry as workflow-like text for contract tests.
// Mirror of tests/area_workflow.py: every line comes from the entry in
// tools/ci/area-tests.json that replaced the per-area wrapper workflow.
import { readFileSync } from "node:fs";

const AREAS = JSON.parse(
  readFileSync(new URL("../tools/ci/area-tests.json", import.meta.url), "utf8"),
).areas;
const BY_AREA = new Map(AREAS.map((a) => [a.area, a]));
const CONVERTED = {
  "component-trust-toolkit": ["component-trust-toolkit-toolkit", "component-trust-toolkit-windows-parse"],
  "component-trusted-context": ["component-trusted-context-trusted-context", "component-trusted-context-aura-webkit-unsigned-smoke"],
  "native-app-data": ["native-app-data-native-app-data", "native-app-data-native-state-recovery-gate"],
  "profile-content-trust-toolkit": ["profile-content-trust-toolkit-toolkit", "profile-content-trust-toolkit-windows-parse"],
  "public-site-candidate": ["public-site-candidate-public-gateway", "public-site-candidate-independent-site-consumer"],
  "release-signing": ["release-signing-canonical-receipt-windows", "release-signing-signing-tooling"],
};

function render(area) {
  const lines = [`name: ${area.name}`, `# area: ${area.area}`, "on:"];
  if (area.dispatch_only) {
    lines.push("  workflow_dispatch:");
  } else {
    if (!area.pr_only) {
      lines.push("  push:");
      lines.push(`    branches: [${(area.push_branches || ["main"]).join(", ")}]`);
      lines.push("    paths:");
      for (const p of area.paths) lines.push(`      - '${p}'`);
    }
    lines.push("  pull_request:");
    if (area.pr_ready_for_review) {
      lines.push("    types: [opened, synchronize, reopened, ready_for_review]");
    }
    lines.push("    paths:");
    for (const p of area.pr_paths || area.paths) lines.push(`      - '${p}'`);
    if (!area.no_dispatch) lines.push("  workflow_dispatch:");
  }
  lines.push("permissions:", "  contents: read", "jobs:", `  ${area.area}:`);
  if (area.pr_draft_skip) {
    lines.push("    if: github.event_name != 'pull_request' || !github.event.pull_request.draft");
  }
  lines.push(`    runs-on: ${area.runs_on || "ubuntu-24.04"}`);
  if (area.timeout) lines.push(`    timeout-minutes: ${area.timeout}`);
  lines.push("    steps:");
  lines.push("      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1");
  lines.push("        with:");
  if (area.checkout_head) {
    lines.push("          ref: ${{ github.event.pull_request.head.sha || github.sha }}");
  }
  lines.push(`          fetch-depth: ${area.fetch_depth ?? 1}`);
  lines.push("          persist-credentials: false");
  if (area.prepare_surface) lines.push("      - uses: ./.github/actions/prepare-verified-surface");
  if (area.assemble_surface) lines.push("      - uses: ./.github/actions/assemble-surface");
  if (area.assemble_intelligence) lines.push("      - uses: ./.github/actions/assemble-intelligence");
  for (const step of area.steps) {
    lines.push(`      - name: ${step.name}`);
    if (step.checkout2) continue;
    if (step.id) lines.push(`        id: ${step.id}`);
    if (step.if) lines.push(`        if: ${step.if}`);
    if (step.env) {
      lines.push("        env:");
      for (const [k, v] of Object.entries(step.env)) lines.push(`          ${k}: ${v}`);
    }
    lines.push("        run: |");
    for (const line of step.run.split("\n")) lines.push(line ? `          ${line}` : "");
  }
  for (const art of area.artifacts || []) {
    lines.push("      - uses: actions/upload-artifact@b7c566a772e6b6bfb58ed0dc250532a479d7789f");
    lines.push("        with:", `          name: ${art.name}`, `          path: ${art.path}`);
  }
  return lines.join("\n") + "\n";
}

export function workflowText(slug) {
  return (CONVERTED[slug] || [slug]).map((name) => render(BY_AREA.get(name))).join("\n");
}

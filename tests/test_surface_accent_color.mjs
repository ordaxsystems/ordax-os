import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const read = (path) => readFileSync(join(root, path), "utf8");

function walk(dir) {
  return readdirSync(join(root, dir)).flatMap((name) => {
    const path = join(dir, name);
    return statSync(join(root, path)).isDirectory() ? walk(path) : [path];
  });
}

function luminance(hex) {
  const channels = [1, 3, 5].map((index) => parseInt(hex.slice(index, index + 2), 16) / 255);
  const linear = channels.map((channel) =>
    channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4,
  );
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrast(foreground, background) {
  const [high, low] = [luminance(foreground), luminance(background)].sort((a, b) => b - a);
  return (high + 0.05) / (low + 0.05);
}

test("accent color has one owner per sheet", () => {
  assert.match(read("system/surface/ui/tokens.css"), /:root\s*\{\s*accent-color:\s*var\(--ordax-accent\);/);
  assert.match(read("system/surface/ui/meridian.tokens.css"), /accent-color:var\(--md-accent\);/);
  assert.match(
    read("system/surface/workspace/components/store/presentation/styles.css"),
    /body\{[^}]*accent-color:var\(--md-accent\);/,
  );
});

test("every accent-color declaration is a theme token, never auto or hard-coded", () => {
  const declarations = [];
  for (const path of [...walk("system/surface/ui"), ...walk("system/surface/workspace")]) {
    if (!path.endsWith(".css")) continue;
    // Capture the owning selector so a semantic-token exception can be
    // pinned to the one rule that earns it, not granted sheet-wide.
    for (const rule of read(path).matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      for (const match of rule[2].matchAll(/accent-color\s*:\s*([^;}]+)/g)) {
        declarations.push([
          relative(root, join(root, path)),
          rule[1].trim().replace(/\s+/g, " "),
          match[1].trim(),
        ]);
      }
    }
  }
  assert.ok(declarations.length >= 12, `expected owner + local declarations, got ${declarations.length}`);
  // Documented policy (system/surface/README.md): a local accent-color is
  // only for a semantic token that differs from the theme accent, e.g. the
  // spaces meter. --md-amber is that warning token (light/dark/forced-colors
  // values in meridian.tokens.css, contrast-pinned below); it is allowed on
  // exactly the attention meter, whose is-neutral sibling keeps --md-accent.
  // Any other selector, sheet or hard-coded/auto value still fails.
  const attentionMeter = declarations.filter(([, , value]) => value === "var(--md-amber)");
  assert.deepEqual(
    attentionMeter,
    [[
      "system/surface/ui/spaces/presentation/styles.css",
      "[data-meridian] .md-spaces-metric.is-attention meter",
      "var(--md-amber)",
    ]],
    "the --md-amber accent exception is stale or has spread beyond the attention meter",
  );
  for (const [path, selector, value] of declarations) {
    if (value === "var(--md-amber)") continue; // pinned exactly above
    assert.match(
      value,
      /^var\(--(?:ordax-accent|md-accent|md-sage|primary)\)$/,
      `${path} ${selector}: ${value}`,
    );
  }
});

test("accent tokens keep non-text contrast and glyph ink keeps text contrast", () => {
  const pairs = [
    // [accent, canvas/surface, glyph ink]
    ["#a44426", "#f4f2ed", "#fffaf5"],
    ["#a44426", "#fffcf7", "#fffaf5"],
    ["#edaa87", "#202824", "#28251e"],
    ["#edaa87", "#29332c", "#28251e"],
    ["#8dbbff", "#0a0f1f", "#101d38"],
    ["#8dbbff", "#121b2d", "#101d38"],
    ["#235ac0", "#edf3fc", "#ffffff"],
    ["#235ac0", "#ffffff", "#ffffff"],
    // --md-amber paints the attention meter (spaces presentation); glyph ink
    // is unused there, so the ink pair repeats the accent-on-surface check.
    ["#785916", "#f4f2ed", "#f4f2ed"],
    ["#785916", "#fffcf7", "#fffcf7"],
    ["#dec994", "#202824", "#202824"],
    ["#dec994", "#29332c", "#29332c"],
  ];
  for (const [accent, surface, ink] of pairs) {
    assert.ok(contrast(accent, surface) >= 3, `${accent} on ${surface}`);
    assert.ok(contrast(ink, accent) >= 4.5, `${ink} on ${accent}`);
  }
  // The attention meter's amber fill is a non-text indicator: it keeps 3:1
  // against canvas/surface and against its own --md-border track, both schemes.
  for (const [amber, surface] of [
    ["#785916", "#f4f2ed"], ["#785916", "#fffcf7"], ["#785916", "#dcded4"],
    ["#dec994", "#202824"], ["#dec994", "#29332c"], ["#dec994", "#465045"],
  ]) {
    assert.ok(contrast(amber, surface) >= 3, `amber ${amber} on ${surface}`);
  }
  // The pinned values are the tokens the owners actually resolve to.
  const meridian = read("system/surface/ui/meridian.tokens.css");
  const tokens = read("system/surface/ui/tokens.css");
  for (const value of ["#a44426", "#edaa87"]) assert.ok(meridian.includes(`--md-accent:${value}`));
  for (const value of ["#785916", "#dec994"]) assert.ok(meridian.includes(`--md-amber:${value}`));
  assert.match(meridian, /--md-amber:\s*CanvasText;/, "amber must stay a forced-colors system token");
  for (const value of ["#8dbbff", "#235ac0"]) assert.ok(tokens.includes(`--ordax-accent: ${value}`));
});

test("native accent-painted controls exist and inherit the owner policy", () => {
  const sources = [...walk("system/surface/ui"), ...walk("system/surface/workspace")]
    .filter((path) => /\.(?:mjs|js|tsx)$/.test(path))
    .map((path) => read(path))
    .join("\n");
  for (const kind of ["checkbox", "range", "progress", "meter"]) {
    assert.ok(sources.includes(kind), `no ${kind} site inventoried`);
  }
  assert.doesNotMatch(sources, /accent-color\s*:\s*(?:auto|none)/);
});

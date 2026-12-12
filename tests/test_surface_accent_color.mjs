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
    for (const match of read(path).matchAll(/accent-color\s*:\s*([^;}]+)/g)) {
      declarations.push([relative(root, join(root, path)), match[1].trim()]);
    }
  }
  assert.ok(declarations.length >= 12, `expected owner + local declarations, got ${declarations.length}`);
  for (const [path, value] of declarations) {
    assert.match(value, /^var\(--(?:ordax-accent|md-accent|md-sage|primary)\)$/, `${path}: ${value}`);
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
  ];
  for (const [accent, surface, ink] of pairs) {
    assert.ok(contrast(accent, surface) >= 3, `${accent} on ${surface}`);
    assert.ok(contrast(ink, accent) >= 4.5, `${ink} on ${accent}`);
  }
  // The pinned values are the tokens the owners actually resolve to.
  const meridian = read("system/surface/ui/meridian.tokens.css");
  const tokens = read("system/surface/ui/tokens.css");
  for (const value of ["#a44426", "#edaa87"]) assert.ok(meridian.includes(`--md-accent:${value}`));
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

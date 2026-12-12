import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("../system/surface/", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

function walk(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

test("inventory: every native and custom bar site is accounted for", () => {
  const files = walk(root).filter((path) => /\.(mjs|js|tsx|ts)$/.test(path));
  const text = files.map((path) => readFileSync(path, "utf8")).join("\n");
  assert.equal((text.match(/<progress\b/g) ?? []).length, 1);
  assert.equal((text.match(/<meter\b/g) ?? []).length, 1);
  assert.equal((text.match(/role="progressbar"/g) ?? []).length, 2);
  assert.equal((text.match(/aria-valuetext/g) ?? []).length, 6); // 3 bars + 3 audio volume slider syncs
});

test("native progress and meter are themed by all three owners", () => {
  for (const [path, scope] of [
    ["ui/tokens.css", ""],
    ["ui/meridian.tokens.css", "[data-meridian] "],
    ["workspace/components/store/presentation/styles.css", ""],
  ]) {
    const css = read(path);
    for (const pseudo of [
      "progress::-webkit-progress-bar",
      "progress::-webkit-progress-value",
      "progress::-moz-progress-bar",
      "meter::-webkit-meter-bar",
      "meter::-webkit-meter-optimum-value",
      "meter::-webkit-meter-suboptimum-value",
      "meter::-webkit-meter-even-less-good-value",
      "meter::-moz-meter-bar",
    ]) {
      assert.ok(css.includes(`${scope}${pseudo}`), `${path} missing ${scope}${pseudo}`);
    }
    assert.match(css, /accent-color:\s*var\(--(?:ordax|md)-/);
  }
});

test("custom bars expose a value or hide behind adjacent text", () => {
  const system = read("ui/system-overview-controls.mjs");
  assert.match(system, /setAttribute\("role", "meter"\)/);
  for (const attr of ["aria-label", "aria-valuemin", "aria-valuemax", "aria-valuenow", "aria-valuetext"]) {
    assert.ok(system.includes(`setAttribute("${attr}"`), `system meter missing ${attr}`);
  }
  const sidebar = read("ui/sidebar-account.mjs");
  // Integrated owner behavior: the unavailable storage track is a named
  // img (announces the unavailable state), never a role-less labelled
  // track and never a 0% meter.
  assert.match(sidebar, /storage-track storage-unavailable" data-sidebar-storage role="img" aria-label=/);
  const results = read("workspace/components/intelligence/results.tsx");
  assert.ok(results.includes('aria-valuetext={formatDemoPercent(locale, pct)}'));
  assert.ok(results.includes('<i aria-hidden="true"><b style='));
  const store = read("workspace/components/store/presentation/app.js");
  assert.ok(store.includes('aria-valuetext="${percent}%"'));
});

test("values are clamped and percent readouts stay out of accessible names", () => {
  const journey = read("ui/journeys/view.mjs");
  assert.match(journey, /Number\.isFinite\(frame\.phase\) \? Math\.min\(100, Math\.max\(0, frame\.phase\)\) : null/);
  assert.ok(journey.includes('<span aria-hidden="true">${phase}%</span>'));
  assert.ok(journey.includes('value="${phase}" max="100">${phase}%'));
  const spaces = read("ui/spaces/presentation/styles.css");
  assert.match(spaces, /\.is-attention meter::-webkit-meter-optimum-value\{background:var\(--md-amber\)\}/);
  assert.match(spaces, /\.is-neutral meter::-webkit-meter-optimum-value\{background:var\(--md-accent\)\}/);
  assert.ok(read("README.md").includes("## Progress and meter rule"));
});

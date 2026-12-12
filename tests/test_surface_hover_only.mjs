import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), "utf8");

function cssFiles(dir) {
  const out = [];
  for (const entry of readdirSync(join(root, dir))) {
    const path = join(dir, entry);
    if (statSync(join(root, path)).isDirectory()) out.push(...cssFiles(path));
    else if (path.endsWith(".css")) out.push(path);
  }
  return out;
}

// Hover may restyle (background, color, border, transform) but must never be
// the only way content or an action appears: no reveal properties on :hover
// unless the same rule also matches a non-hover state class driven by
// focus/click (the Intelligence bars pair :hover with .on).
test("no :hover rule reveals content by itself", () => {
  const reveal = /(^|;)\s*(display|visibility|opacity|pointer-events|clip-path|max-height)\s*:/;
  const offenders = [];
  for (const file of [...cssFiles("system/surface/ui"), ...cssFiles("system/surface/workspace")]) {
    const css = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
    for (const match of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const selector = match[1].trim().replace(/\s+/g, " ");
      if (!selector.includes(":hover") || !reveal.test(match[2])) continue;
      if (selector.includes(".on")) continue;
      offenders.push(`${file}: ${selector}`);
    }
  }
  assert.deepEqual(offenders, []);
});

// The daily-sales tip is information: it must be reachable by touch/click,
// not only mouseenter/focus, and must not stay stale after leaving.
test("intelligence bar tip is touch-reachable and clears on leave", () => {
  const results = read("system/surface/workspace/components/intelligence/results.tsx");
  const bars = results.slice(results.indexOf('className="oi-bars"'));
  const line = bars.slice(0, bars.indexOf("\n"));
  assert.ok(line.includes("onMouseEnter"), "hover still shows the tip");
  assert.ok(line.includes("onFocus"), "keyboard focus still shows the tip");
  assert.ok(line.includes("onClick"), "touch/click shows the tip");
  assert.ok(line.includes("onMouseLeave"), "leaving the chart clears the tip");
  assert.ok(line.includes("onBlur"), "leaving by keyboard clears the tip");
});

// Sidebar hints are the one tooltip surface: they must open on focus too,
// not only pointer hover.
test("sidebar hint opens on focus, not only hover", () => {
  const hints = read("system/surface/ui/sidebar-hints.mjs");
  assert.ok(hints.includes('addEventListener("pointerover"'));
  assert.ok(hints.includes('addEventListener("focusin"'));
});

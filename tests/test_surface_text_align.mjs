import assert from "node:assert/strict";
import test from "node:test";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");

// Unsafe centering clipped content past the scroll origin: .oi-center
// (overflow:auto, justify-content:center, ~498px of orb+composer in a
// 400px window) lost its top ~49px unreachable; the first-run steps rail
// (overflow:auto, justify-content:flex-end, ~924px of steps in 600px)
// lost its first steps; the zoomed document sheet (transform scale from
// center) lost its left ~80px at 200% in a 400px canvas. Scrollable and
// fixed-height centered owners now declare `safe` alignment, and the
// document zoom keeps layout box == visual box.
function sheets() {
  const found = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(root, dir), { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) walk(path);
      else if (extname(entry.name) === ".css") found.push(path);
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  return found;
}
const rules = (css) =>
  [...css.replace(/\/\*.*?\*\//gs, "").matchAll(/([^{}]+)\{([^{}]*)\}/g)].map(
    (m) => [m[1].trim(), m[2]],
  );

test("scrollable first-run owners align safe", () => {
  const css = read("system/surface/ui/first-run.css");
  assert.match(css, /align-content:\s*safe center/);
  assert.match(css, /justify-content:\s*safe flex-end/);
  assert.match(css, /justify-content:\s*safe center/);
  assert.match(css, /place-items:\s*safe center/);
});

test("scrollable and fixed-height workspace centers align safe and scroll", () => {
  const css = read("system/surface/workspace/styles.css");
  for (const selector of [".oi-center", ".oi-doc-canvas", ".web-browser-home",
    ".web-ai-conversation", ".web-studio-idle", ".oi-lightbox"]) {
    const rule = rules(css).find(([sel]) => sel === selector);
    assert.ok(rule, selector);
    assert.match(rule[1], /(justify-content|align-items|place-items):\s*safe (center|flex-end)/, selector);
    assert.match(rule[1], /overflow:\s*auto/, selector);
  }
  const central = read("system/surface/workspace/components/central/styles.css");
  assert.match(central, /hero-content \{[^}]*justify-content:\s*safe center; overflow: auto;/s);
});

test("document zoom keeps layout box equal to visual box", () => {
  const css = read("system/surface/workspace/styles.css");
  assert.match(css, /\.oi-doc-sheet\{[^}]*transform-origin:top left;/s);
  const tsx = read("system/surface/workspace/components/intelligence/results.tsx");
  assert.match(tsx, /marginRight: `\$\{280 \* \(zoom \/ 100 - 1\)\}px`/);
  assert.match(tsx, /marginBottom: `\$\{280 \* 4 \/ 3 \* \(zoom \/ 100 - 1\)\}px`/);
});

test("no scrollable container centers or end-aligns unsafely, no justified text", () => {
  for (const path of sheets()) {
    for (const [selector, body] of rules(read(path))) {
      assert.doesNotMatch(body, /text-align:\s*justify/, `${path} ${selector}`);
      if (!/overflow(?:-[xy])?:\s*(auto|scroll)/.test(body)) continue;
      for (const [, prop, value] of body.matchAll(
        /(justify-content|align-items|align-content|justify-items|place-items|place-content)\s*:\s*([^;}]+)/g,
      )) {
        const v = value.trim();
        if (["center", "flex-end", "end"].includes(v)) {
          assert.fail(`${path} ${selector}: ${prop}: ${v} in scrollable container must be safe`);
        }
      }
    }
  }
  assert.match(read("system/surface/README.md"), /## Text-align rule/);
});

import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import { prefersReducedMotion } from "../system/surface/ui/motion-preference.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (relative) => readFileSync(path.join(root, relative), "utf8");

function fakeWindow({ saved = "standard", system = false } = {}) {
  return {
    document: { documentElement: { dataset: { ordaxMotion: saved } } },
    matchMedia: (query) => ({
      matches: query === "(prefers-reduced-motion: reduce)" ? system : false,
    }),
  };
}

test("reduced motion owner honors saved preference and system setting, either wins", () => {
  assert.equal(prefersReducedMotion(fakeWindow({ saved: "reduced", system: false })), true);
  assert.equal(prefersReducedMotion(fakeWindow({ saved: "standard", system: true })), true);
  assert.equal(prefersReducedMotion(fakeWindow({ saved: "reduced", system: true })), true);
  assert.equal(prefersReducedMotion(fakeWindow({ saved: "standard", system: false })), false);
  assert.equal(prefersReducedMotion(undefined), false);
  assert.equal(prefersReducedMotion({}), false);
});

test("Intelligence staged timers read reduced motion through the single owner", () => {
  const session = read("system/surface/workspace/components/intelligence/session.tsx");
  assert.match(session, /from '\.\.\/\.\.\/\.\.\/ui\/motion-preference\.mjs'/);
  assert.match(session, /prefersReducedMotion\(window\)/);
  assert.doesNotMatch(session, /matchMedia/);
});

test("duration tokens are zeroed by both reduced-motion sources", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /@media \(prefers-reduced-motion: reduce\) \{\s*:root \{\s*--ordax-motion-fast: 0ms;/);
  assert.match(tokens, /\[data-ordax-motion="reduced"\] \{\s*--ordax-motion-fast: 0ms;\s*--ordax-motion-base: 0ms;\s*--ordax-motion-slow: 0ms;/);
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /@media \(prefers-reduced-motion: reduce\) \{\s*\[data-meridian\][^}]*--md-duration:0ms;/);
  assert.match(meridian, /\[data-ordax-motion="reduced"\] \[data-meridian\][^}]*--md-duration:0ms;/);
});

test("inventory: every animation/transition sheet is reduced-motion covered or declared", () => {
  // Sheets without their own prefers-reduced-motion block are covered by
  // the tokens.css global policy (they only render inside the
  // [data-ordax-motion] root / document element) or are example-only.
  // A new sheet must join one of those groups deliberately.
  const declaredCovered = new Set([
    "system/surface/ui/meridian.css",
    "system/surface/ui/settings.css",
    "system/surface/ui/spaces/presentation/styles.css",
  ]);
  const uncovered = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir, { withFileTypes: true })) {
      const full = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(full);
      else if (entry.name.endsWith(".css")) {
        const text = readFileSync(full, "utf8");
        if (/(animation|transition)\s*:/.test(text) && !text.includes("prefers-reduced-motion")) {
          uncovered.push(path.relative(root, full));
        }
      }
    }
  };
  walk(path.join(root, "system/surface"));
  assert.deepEqual(uncovered.sort(), [...declaredCovered].sort());
});

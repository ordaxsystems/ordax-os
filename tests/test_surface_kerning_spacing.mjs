import assert from "node:assert/strict";
import test from "node:test";
import { readdirSync, readFileSync } from "node:fs";
import { dirname, extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const read = (path) => readFileSync(resolve(root, path), "utf8");

// The embedded Inter subset ships GPOS kern pairs and a tnum feature whose
// digits all advance 1328 units, but font-kerning defaulted to each host's
// auto policy and tabular-nums was opt-in per spot (15 declarations), so
// live numbers danced wherever nobody remembered: at 11px a tray clock is
// 9.8px narrower at 11:11 than at 00:00 with proportional digits (one
// advances 833 units, zero 1292). One policy in the token owners makes
// pair spacing and digit advance deterministic in every host.
const KERNING = /font-kerning\s*:\s*normal\s*;/;
const TABULAR = /font-variant-numeric\s*:[^;}]*tabular-nums[^;}]*;/;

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

test("token owner enables kerning and tabular digits for document and controls", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /html\s*\{[^}]*font-kerning\s*:\s*normal\s*;/s);
  assert.match(tokens, /html\s*\{[^}]*font-variant-numeric\s*:\s*tabular-nums\s*;/s);
  assert.match(
    tokens,
    /input[^{]*textarea[^{]*select[^{]*button[^{]*\{[^}]*font-kerning\s*:\s*normal\s*;[^}]*font-variant-numeric\s*:\s*tabular-nums\s*;/s,
  );
});

test("meridian and standalone store owners declare the same policy", () => {
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\]\s*\{[^}]*font-kerning\s*:\s*normal\s*;/s);
  assert.match(meridian, /\[data-meridian\]\s*\{[^}]*font-variant-numeric\s*:\s*tabular-nums\s*;/s);
  const store = read("system/surface/workspace/components/store/presentation/styles.css");
  assert.match(store, /body\s*\{[^}]*font-kerning\s*:\s*normal\s*;/s);
  assert.match(store, /body\s*\{[^}]*font-variant-numeric\s*:\s*tabular-nums\s*;/s);
  assert.match(
    store,
    /button[^{]*input[^{]*select[^{]*textarea[^{]*\{[^}]*font-kerning\s*:\s*normal\s*;[^}]*font-variant-numeric\s*:\s*tabular-nums\s*;/s,
  );
});

test("no Surface sheet disables kerning or returns to proportional digits", () => {
  const all = sheets();
  assert.ok(all.length > 20, `expected the Surface sheets, got ${all.length}`);
  for (const sheet of all) {
    const css = read(sheet).replace(/\/\*[\s\S]*?\*\//g, "");
    for (const match of css.matchAll(/font-kerning\s*:\s*([^;}]+)/g)) {
      assert.equal(match[1].trim(), "normal", `${sheet} changes kerning: ${match[0]}`);
    }
    for (const match of css.matchAll(/font-variant-numeric\s*:\s*([^;}]+)/g)) {
      assert.match(
        match[1],
        /tabular-nums/,
        `${sheet} declares numeric variants without tabular digits: ${match[0]}`,
      );
      assert.doesNotMatch(match[1], /proportional-nums/, `${sheet} re-enables dancing digits`);
    }
    assert.doesNotMatch(
      css,
      /font-feature-settings\s*:[^;}]*"(kern|tnum)"\s*(off|0)/,
      `${sheet} disables the kern/tnum feature`,
    );
  }
});

test("uppercase labels always carry tracking and the rule is documented", () => {
  let uppercase = 0;
  for (const sheet of sheets()) {
    const css = read(sheet).replace(/\/\*[\s\S]*?\*\//g, "");
    for (const rule of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (/text-transform\s*:\s*uppercase/.test(rule[2])) {
        uppercase += 1;
        assert.match(
          rule[2],
          /letter-spacing\s*:/,
          `${sheet} has bare uppercase without tracking: ${rule[1].trim().slice(-80)}`,
        );
      }
    }
  }
  assert.ok(uppercase >= 20, `expected the uppercase inventory, got ${uppercase}`);
  const readme = read("system/surface/README.md");
  assert.match(readme, /## Kerning and spacing rule/);
  assert.match(readme, /font-kerning: normal/);
  assert.match(readme, /font-variant-numeric: tabular-nums/);
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /@font-face\s*\{[^}]*font-family:\s*"Inter"/s);
  assert.ok(KERNING.test(tokens) && TABULAR.test(tokens));
});

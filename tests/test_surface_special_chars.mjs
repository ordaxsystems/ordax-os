import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");

// The shipped Inter is a latin subset (230 glyphs): its unicode-range in
// tokens.css excludes every symbol/dingbat/arrow the Surface renders
// literally (→ ✓ ⏻ ⌘ ⬡ …) and any special character the user types
// (math, Greek, geometric shapes). Those glyphs only render through the
// fallback chain, so every canonical stack must name a symbol family
// before the generic sans-serif instead of trusting the host default.
const SYMBOL_FAMILIES = [
  "Noto Sans",
  "Noto Sans Symbols 2",
  "Noto Sans Symbols",
  "Segoe UI Symbol",
  "Apple Symbols",
  "DejaVu Sans",
];

const STACK_OWNERS = [
  "system/surface/ui/tokens.css",
  "system/surface/ui/meridian.tokens.css",
  "system/surface/ui/color-palettes.css",
  "system/surface/workspace/styles.css",
];

function stackDeclarations(css) {
  return [...css.matchAll(/--[\w-]*font[\w-]*\s*:\s*([^;]+);/g)]
    .map((m) => m[1].trim())
    .filter((value) => value.includes("Inter"));
}

test("every canonical stack names symbol families before the generic", () => {
  let stacks = 0;
  for (const owner of STACK_OWNERS) {
    for (const stack of stackDeclarations(read(owner))) {
      stacks += 1;
      const generic = stack.lastIndexOf("sans-serif");
      assert.ok(generic > 0, `${owner}: stack without generic: ${stack}`);
      for (const family of SYMBOL_FAMILIES) {
        const at = stack.indexOf(family);
        assert.ok(at > 0 && at < generic, `${owner}: "${family}" missing before sans-serif in: ${stack}`);
      }
    }
  }
  assert.equal(stacks, 6, `expected 6 canonical Inter stacks, found ${stacks}`);
});

test("literal glyphs outside the Inter unicode-range are inventoried", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const range = tokens.match(/unicode-range:\s*([^;]+);/)[1];
  const ranges = range.split(",").map((part) => {
    const [a, b] = part.trim().replace("U+", "").split("-").map((h) => parseInt(h, 16));
    return [a, b ?? a];
  });
  const inRange = (cp) => ranges.some(([a, b]) => cp >= a && cp <= b);

  const outside = new Set();
  const walk = (dir) => {
    for (const entry of fs.readdirSync(path.join(root, dir), { withFileTypes: true })) {
      const rel = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(rel);
      else if (/\.(mjs|js|tsx|ts|css|html)$/.test(entry.name)) {
        for (const ch of read(rel)) {
          const cp = ch.codePointAt(0);
          // Box-drawing chars only appear in CSS comments, never rendered.
          if (cp > 127 && !inRange(cp) && !(cp >= 0x2500 && cp <= 0x257f)) outside.add(ch);
        }
      }
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  walk("system/services/i18n");

  // The rendered set the symbol fallback exists for. A new literal glyph
  // outside the subset must be added here deliberately, with coverage.
  assert.deepEqual(
    [...outside].sort(),
    ["　", "Φ", "←", "→", "↗", "↻", "⇧", "≤", "⌂", "⌄", "⌕", "⌘", "⌫", "⏻", "◇", "◈", "□", "▣", "▶", "☾", "⚖", "✓", "✕", "✦", "❄", "⬡", "📁", "📄"].sort(),
  );
});

test("special-character entry is never filtered", () => {
  let files = 0;
  const walk = (dir) => {
    for (const entry of fs.readdirSync(path.join(root, dir), { withFileTypes: true })) {
      const rel = path.join(dir, entry.name);
      if (entry.isDirectory()) walk(rel);
      else if (/\.(mjs|js|tsx|ts)$/.test(entry.name)) {
        files += 1;
        const text = read(rel);
        assert.ok(!text.includes("beforeinput"), `${rel}: beforeinput interception`);
        assert.ok(!/\bpattern\s*=/.test(text), `${rel}: pattern attribute filters input`);
      }
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  assert.ok(files > 100, `inventory too small: ${files}`);
});

test("special characters rule is documented", () => {
  const readme = read("system/surface/README.md");
  assert.ok(readme.includes("Special characters rule"), "README missing the rule");
  assert.ok(readme.includes("Noto Sans Symbols 2"), "README missing the symbol family");
});

import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (rel) => readFileSync(join(root, rel), "utf8");

const owners = [
  ["system/surface/ui/tokens.css", /input,\s*textarea,\s*\[contenteditable\]\s*\{[^}]*caret-color:\s*currentColor;/],
  ["system/surface/ui/meridian.tokens.css", /\[data-meridian\] :is\(input, textarea, \[contenteditable\]\)\s*\{[^}]*caret-color:\s*currentColor;/],
  ["system/surface/workspace/components/store/presentation/styles.css", /input,textarea,\[contenteditable\]\{\s*caret-color:currentColor\s*\}/],
];

test("caret policy has one owner per sheet pinned to field ink", () => {
  for (const [rel, pattern] of owners) {
    assert.match(read(rel), pattern, rel);
  }
  assert.match(read("system/surface/README.md"), /## Caret rule/);
});

test("no sheet overrides the caret back to host auto or invisible", () => {
  const sheets = [];
  const walk = (dir) => {
    for (const entry of readdirSync(dir)) {
      const path = join(dir, entry);
      if (statSync(path).isDirectory()) walk(path);
      else if (entry.endsWith(".css")) sheets.push(path);
    }
  };
  walk(join(root, "system/surface/ui"));
  walk(join(root, "system/surface/workspace"));
  assert.ok(sheets.length >= 32, `expected the Surface sheets, got ${sheets.length}`);
  let declarations = 0;
  for (const sheet of sheets) {
    for (const match of readFileSync(sheet, "utf8").matchAll(/caret-color\s*:\s*([^;}\n]+)/g)) {
      declarations += 1;
      assert.equal(match[1].trim(), "currentColor", `${sheet}: ${match[0]}`);
    }
  }
  assert.equal(declarations, owners.length);
});

const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const luminance = (c) => {
  const f = (v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]);
};
const ratio = (a, b) => {
  const [x, y] = [luminance(hex(a)), luminance(hex(b))].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
};

test("field ink the caret follows stays visible on its surfaces", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const meridian = read("system/surface/ui/meridian.tokens.css");
  const values = (css, name) =>
    [...css.matchAll(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, "g"))].map((m) => m[1]);
  const ordaxText = values(tokens, "--ordax-text");
  const mdInk = values(meridian, "--md-ink");
  assert.ok(ordaxText.length >= 2 && mdInk.length >= 2);
  // Dark ink on dark field, light ink on light field, md pairs, and the
  // dark first-run concept field whose ink a host-auto black caret would miss.
  assert.ok(ratio(ordaxText[0], "#111827") >= 4.5, ordaxText[0]);
  assert.ok(ratio(ordaxText[1], "#f8fbff") >= 4.5, ordaxText[1]);
  assert.ok(ratio(mdInk[0], "#f4f2ed") >= 4.5, mdInk[0]);
  assert.ok(ratio(mdInk[1], "#202824") >= 4.5, mdInk[1]);
  assert.ok(ratio("#f5f2e8", "#16201f") >= 4.5);
  assert.ok(ratio("#000000", "#16201f") < 2, "host-auto black caret is the defect");
});

test("textual fields keep the text cursor from the owner", () => {
  const tokens = read("system/surface/ui/tokens.css");
  assert.match(tokens, /input\[type="password"\][\s\S]*?textarea,\s*\[contenteditable\]\s*\{\s*cursor:\s*text;/);
});

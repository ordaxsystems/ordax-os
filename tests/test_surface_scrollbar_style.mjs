import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (rel) => readFileSync(join(root, rel), "utf8");

// One owner per sheet. The thumb token is ink, not border: the border
// tokens measure below 3:1 against their surfaces in light themes, and a
// host-auto thumb ignores the saved theme/high-contrast choice.
const owners = [
  ["system/surface/ui/tokens.css", /scrollbar-color:\s*var\(--ordax-faint\) transparent;/g, 2],
  ["system/surface/ui/meridian.tokens.css", /scrollbar-color:var\(--md-muted\) transparent;/g, 1],
  ["system/surface/workspace/components/store/presentation/styles.css", /scrollbar-color:var\(--md-muted\) transparent/g, 1],
];

test("scrollbar thumb has one themed owner per sheet", () => {
  for (const [rel, pattern, count] of owners) {
    assert.equal([...read(rel).matchAll(pattern)].length, count, rel);
  }
  assert.match(read("system/surface/README.md"), /## Scrollbar style rule/);
});

test("no other sheet declares a scrollbar color or returns to host auto", () => {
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
  const allowed = new Set(owners.map(([rel]) => join(root, rel)));
  let declarations = 0;
  for (const sheet of sheets) {
    for (const match of readFileSync(sheet, "utf8").matchAll(/scrollbar-color\s*:\s*([^;}\n]+)/g)) {
      declarations += 1;
      assert.ok(allowed.has(sheet), `${sheet}: ${match[0]}`);
      assert.match(match[1].trim(), /^var\(--(ordax-faint|md-muted)\) transparent$/, `${sheet}: ${match[0]}`);
    }
  }
  assert.equal(declarations, 4);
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
const values = (css, name) =>
  [...css.matchAll(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, "g"))].map((m) => m[1]);

test("thumb token stays at least 3:1 on canvas and surface in both schemes", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const meridian = read("system/surface/ui/meridian.tokens.css");
  const faint = values(tokens, "--ordax-faint");
  const muted = values(meridian, "--md-muted");
  assert.ok(faint.length >= 2 && muted.length >= 2);
  // Ordax dark faint on bg/panel, light faint on bg/panel.
  assert.ok(ratio(faint[0], "#0a0f1f") >= 3, faint[0]);
  assert.ok(ratio(faint[0], "#161f33") >= 3, faint[0]);
  assert.ok(ratio(faint[1], "#edf3fc") >= 3, faint[1]);
  assert.ok(ratio(faint[1], "#ffffff") >= 3, faint[1]);
  // Meridian light muted on canvas/surface, dark muted likewise.
  assert.ok(ratio(muted[0], "#f4f2ed") >= 3, muted[0]);
  assert.ok(ratio(muted[0], "#fffcf7") >= 3, muted[0]);
  assert.ok(ratio(muted[1], "#202824") >= 3, muted[1]);
  assert.ok(ratio(muted[1], "#29332c") >= 3, muted[1]);
  // The border tokens this replaces do not clear the bar in light themes.
  assert.ok(ratio("#a5b5d0", "#ffffff") < 3, "ordax light border is the defect");
});

test("width stays with scroller owners: only thin or hidden declarations", () => {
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
  let widths = 0;
  for (const sheet of sheets) {
    for (const match of readFileSync(sheet, "utf8").matchAll(/scrollbar-width\s*:\s*([^;}\n]+)/g)) {
      widths += 1;
      assert.ok(["thin", "none"].includes(match[1].trim()), `${sheet}: ${match[0]}`);
    }
    for (const match of readFileSync(sheet, "utf8").matchAll(/::-webkit-scrollbar\s*\{([^}]*)\}/g)) {
      assert.match(match[1], /display:\s*none/, `${sheet}: ${match[0]}`);
    }
  }
  assert.ok(widths >= 8, `expected scroller width owners, got ${widths}`);
});

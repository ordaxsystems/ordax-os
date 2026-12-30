import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";

const root = new URL("..", import.meta.url).pathname;
const read = (rel) => readFileSync(join(root, rel), "utf8");

const owners = [
  ["system/surface/ui/tokens.css", /input::placeholder,\s*textarea::placeholder\s*\{[^}]*color:\s*var\(--ordax-muted\);[^}]*opacity:\s*1;/],
  ["system/surface/ui/meridian.tokens.css", /\[data-meridian\] :is\(input, textarea\)::placeholder\s*\{[^}]*color:\s*var\(--ordax-placeholder, var\(--md-muted\)\);[^}]*opacity:\s*1;/],
  ["system/surface/workspace/components/store/presentation/styles.css", /input::placeholder,textarea::placeholder\{\s*color:var\(--md-muted\);\s*opacity:1\s*\}/],
];

test("placeholder policy has one owner per sheet at full opacity", () => {
  for (const [rel, pattern] of owners) {
    assert.match(read(rel), pattern, rel);
  }
});

test("no placeholder rule lowers opacity below the owner policy", () => {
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
  let rules = 0;
  for (const sheet of sheets) {
    for (const match of readFileSync(sheet, "utf8").matchAll(/::placeholder\s*\{([^}]*)\}/g)) {
      rules += 1;
      const opacity = match[1].match(/opacity\s*:\s*([0-9.]+)/);
      assert.ok(!opacity || Number(opacity[1]) === 1, `${sheet}: ${match[0]}`);
    }
  }
  assert.ok(rules >= 7, `expected owner + local placeholder rules, got ${rules}`);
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

test("muted placeholder tokens stay readable at full opacity", () => {
  const tokens = read("system/surface/ui/tokens.css");
  const meridian = read("system/surface/ui/meridian.tokens.css");
  const values = (css, name) =>
    [...css.matchAll(new RegExp(`${name}:\\s*(#[0-9a-f]{6})`, "g"))].map((m) => m[1]);
  const ordaxMuted = values(tokens, "--ordax-muted");
  const mdMuted = values(meridian, "--md-muted");
  assert.ok(ordaxMuted.length >= 4 && mdMuted.length >= 2);
  // Dark muted on dark surface, light/HC muted on light surface, md pairs.
  assert.ok(ratio(ordaxMuted[0], "#121b2d") >= 4.5, ordaxMuted[0]);
  assert.ok(ratio(ordaxMuted[1], "#f1f6fd") >= 4.5, ordaxMuted[1]);
  assert.ok(ratio(mdMuted[0], "#fbfcfa") >= 4.5, mdMuted[0]);
  assert.ok(ratio(mdMuted[1], "#0c272e") >= 4.5, mdMuted[1]);
});

test("placeholder sites keep a label or aria-label, never placeholder alone", () => {
  const sites = [
    "system/surface/ui/desktop-shell.mjs",
    "system/surface/ui/settings-overview-controls.mjs",
    "system/surface/ui/space-switcher-controls.mjs",
    "system/surface/workspace/components/store/presentation/template.html",
  ];
  for (const rel of sites) {
    assert.match(read(rel), /aria-label/, rel);
  }
  assert.match(read("system/surface/README.md"), /## Placeholder rule/);
});

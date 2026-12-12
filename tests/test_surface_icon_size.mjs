import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

// Icon size rule: glyph and icon-box dimensions are rem, never px, so icons
// follow accessibility.text-scale (root font-size) instead of freezing at the
// default size while the label beside them grows. Lucide `size` is a rem
// string for the same reason. An icon svg never flex-shrinks: a squeezed
// glyph in a narrow row reads as a smaller, off-size icon.

const surfaceRoot = fileURLToPath(new URL("../system/surface/", import.meta.url));

function walk(dir, exts) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(path, exts));
    else if (exts.some((ext) => entry.name.endsWith(ext))) out.push(path);
  }
  return out;
}

const cssFiles = walk(surfaceRoot, [".css"]);
const codeFiles = walk(surfaceRoot, [".tsx", ".ts", ".mjs", ".js"]);

const iconSelector = /svg|icon|glyph|emblem|symbol|avatar|brand-mark|app-mark|space-marker|boot-mark/i;
const dimensionProps = /(?<![\w-])(width|height|min-width|min-height|max-width|max-height|flex-basis|flex|padding|padding-inline|padding-block)\s*:\s*([^;}]+)/g;

function iconRules() {
  const rules = [];
  for (const file of cssFiles) {
    const text = readFileSync(file, "utf8").replace(/\/\*.*?\*\//gs, "");
    for (const [, selector, body] of text.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const sel = selector.replace(/\s+/g, " ").trim();
      if (iconSelector.test(sel)) rules.push({ file, sel, body });
    }
  }
  return rules;
}

test("icon dimensions are rem, not px, in every Surface sheet", () => {
  const rules = iconRules();
  assert.ok(rules.length > 200, `icon rule inventory too small: ${rules.length}`);
  const offenders = [];
  for (const { file, sel, body } of rules) {
    if (sel.includes("subscription-mark")) continue; // product image, not an icon
    for (const [, prop, value] of body.matchAll(dimensionProps)) {
      if (/\dpx\b/.test(value)) offenders.push(`${file} ${sel} { ${prop}: ${value.trim()} }`);
    }
  }
  assert.deepEqual(offenders, []);
});

test("lucide size props are rem strings, never bare px numbers", () => {
  let usages = 0;
  const offenders = [];
  for (const file of codeFiles) {
    const text = readFileSync(file, "utf8");
    for (const [, size] of text.matchAll(/<[A-Z][\w.]*[^>]*?\bsize=\{(\d+)\}/gs)) {
      usages += 1;
      offenders.push(`${file} size={${size}}`);
    }
    usages += [...text.matchAll(/\bsize="[\d.]+rem"/g)].length;
  }
  assert.ok(usages > 40, `lucide size inventory too small: ${usages}`);
  assert.deepEqual(offenders, []);
});

test("icon svg never flex-shrinks in the owner sheets", () => {
  const owners = [
    ["ui/tokens.css", /svg\s*\{[^}]*flex-shrink:\s*0/],
    ["ui/meridian.tokens.css", /\[data-meridian\] svg\s*\{[^}]*flex-shrink:\s*0/],
    ["workspace/components/store/presentation/styles.css", /svg\s*\{[^}]*flex-shrink:\s*0/],
  ];
  for (const [rel, pattern] of owners) {
    const text = readFileSync(join(surfaceRoot, rel), "utf8");
    assert.match(text, pattern, `${rel} must own svg flex-shrink: 0`);
  }
});

test("width-only icon rules declare both dimensions", () => {
  const rules = iconRules();
  const find = (needle) => rules.find(({ sel }) => sel.includes(needle));
  const chevron = find(".desktop-menu-item > svg:last-child");
  assert.ok(chevron, "desktop menu chevron rule exists");
  assert.match(chevron.body, /(?<![\w-])width\s*:/);
  assert.match(chevron.body, /(?<![\w-])height\s*:/, "chevron height must not fall back to the 24px attribute");
  const menuIcon = find(".desktop-menu-item > svg:first-child");
  assert.ok(menuIcon, "desktop menu leading icon rule exists (no 24px default beside 11px text)");
  assert.match(menuIcon.body, /(?<![\w-])width\s*:/);
  assert.match(menuIcon.body, /(?<![\w-])height\s*:/);
  const battery = rules.filter(({ sel }) => sel === ".ordax-tray-battery-icon svg");
  assert.equal(battery.length, 1);
  assert.match(battery[0].body, /(?<![\w-])height\s*:/, "battery glyph height is explicit (28x16 viewBox)");
});

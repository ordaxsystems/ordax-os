import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const surface = path.join(root, "system/surface");
const read = (rel) => fs.readFileSync(path.join(root, rel), "utf8");

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else if (/\.(css|mjs|tsx)$/.test(entry.name)) out.push(full);
  }
  return out;
}
const files = walk(surface);
const text = new Map(files.map((f) => [path.relative(surface, f), fs.readFileSync(f, "utf8")]));

function luminance(hex) {
  const v = [1, 3, 5].map((i) => parseInt(hex.substr(i, 2), 16) / 255)
    .map((x) => (x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
}
function contrast(a, b) {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}
function mix(a, b, p) {
  const pa = [1, 3, 5].map((i) => parseInt(a.substr(i, 2), 16));
  const pb = [1, 3, 5].map((i) => parseInt(b.substr(i, 2), 16));
  return "#" + pa.map((x, i) => Math.round(x * p + pb[i] * (1 - p)).toString(16).padStart(2, "0")).join("");
}
function token(block, name) {
  const m = block.match(new RegExp(`${name}:(#[0-9a-f]{6})`, "i"));
  assert.ok(m, `token ${name} present`);
  return m[1];
}

test("switch off-track token clears 3:1 against panel and thumb in both themes", () => {
  const tokens = read("system/surface/ui/meridian.tokens.css");
  assert.match(tokens, /--md-switch-off-track:color-mix\(in srgb,var\(--md-muted\) 75%,var\(--md-surface\)\)/);
  const [light, dark] = tokens.split('[data-theme="dark"]');
  for (const block of [light, dark]) {
    const surfaceColor = token(block, "--md-surface");
    const muted = token(block, "--md-muted");
    const offTrack = mix(muted, surfaceColor, 0.75);
    assert.ok(contrast(offTrack, surfaceColor) >= 3,
      `off-track ${offTrack} vs surface ${surfaceColor} = ${contrast(offTrack, surfaceColor).toFixed(2)}`);
    // The hairline this replaces must stay below the floor, proving the probe bites.
    assert.ok(contrast(token(block, "--md-border"), surfaceColor) < 3);
  }
  // Every painted off-track consumes the token, never the hairline.
  assert.match(text.get("ui/journeys/settings.css"), /\.wm-switch\{[^}]*background:var\(--md-switch-off-track\)/);
  assert.doesNotMatch(text.get("ui/journeys/settings.css"), /\.wm-switch\{[^}]*background:var\(--md-border\)/);
  const radix = text.get("workspace/components/ui/switch.tsx");
  assert.match(radix, /data-\[state=unchecked\]:bg-\[var\(--md-switch-off-track\)\]/);
  assert.doesNotMatch(radix, /bg-input/);
});

test("switch thumb rests at inline start and mirrors travel in RTL", () => {
  const firstRun = text.get("ui/first-run.css");
  assert.doesNotMatch(firstRun, /ordax-first-run-switch::after \{[^}]*\bleft:/);
  assert.match(firstRun, /ordax-first-run-switch::after \{[^}]*inset-inline-start:5px/);
  assert.match(firstRun, /inset-inline-start:calc\(3 \* var\(--fr-u\)\)/);
  assert.match(firstRun, /\[dir="rtl"\][^\n]*ordax-first-run-switch\[data-enabled="true"\]::after \{ transform:translateX\(-30px\)/);
  assert.match(firstRun, /\[dir="rtl"\][^\n]*translateX\(calc\(-18 \* var\(--fr-u\)\)\)/);
  assert.match(text.get("ui/journeys/settings.css"),
    /\[dir=rtl\] \[aria-checked=true\]>\.wm-switch::after\{transform:translateX\(-14px\)\}/);
  assert.match(text.get("workspace/components/ui/switch.tsx"),
    /rtl:data-\[state=checked\]:-translate-x-4/);
});

test("checkbox/radio have one owner per sheet with size floor and themed accent", () => {
  const owners = [
    ["system/surface/ui/tokens.css", "--ordax-accent"],
    ["system/surface/ui/meridian.tokens.css", "--md-accent"],
    ["system/surface/workspace/components/store/presentation/styles.css", "--md-accent"],
  ];
  for (const [rel, accent] of owners) {
    const css = read(rel);
    const rule = css.match(/input\[type="checkbox"\][\s\S]*?\{([^}]*)\}/);
    assert.ok(rule, `${rel} owns checkbox`);
    for (const decl of ["width:1.125rem", "height:1.125rem", "flex-shrink:0", "margin:0",
      `accent-color:var(${accent})`, "cursor:pointer"]) {
      assert.ok(rule[1].replace(/\s+/g, "").includes(decl.replace(/\s+/g, "")),
        `${rel} owner declares ${decl}`);
    }
    assert.match(css, /input\[type="checkbox"\]:disabled/);
  }
  // Inventory: every native checkbox site is label-wrapped (target + name),
  // except owner-notes, which names the box by its task title.
  let sites = 0;
  for (const [rel, body] of text) {
    if (rel.endsWith(".css")) continue;
    sites += (body.match(/type\s*=\s*["']checkbox["']|\.type\s*=\s*["']checkbox["']/g) ?? []).length;
  }
  // The account's boxes come from one builder, always inside its label.
  assert.match(text.get("ui/account-overview-controls.mjs"), /label\.append\(input, node\(documentObject, "span", "", text\)\)/);
  assert.equal(sites, 10, "checkbox inventory changed; re-audit label wrapping");
  assert.match(text.get("ui/owner-notes-controls.mjs"),
    /checkbox\.setAttribute\("aria-label", task\.title\)/);
});

test("every switch paints the state it announces", () => {
  // role=switch sites must carry aria-checked in the same file.
  for (const [rel, body] of text) {
    if (rel.endsWith(".css")) continue;
    if (/role["']?\s*[:=]\s*["']switch["']|setAttribute\("role", "switch"\)/.test(body)) {
      assert.match(body, /aria-checked/, `${rel} switch announces checked state`);
    }
  }
  // Painted on-state is keyed to the announced state, not a parallel class.
  assert.match(text.get("ui/journeys/settings.css"), /\[aria-checked=true\]>\.wm-switch\{background:var\(--md-sage\)\}/);
  assert.match(text.get("workspace/components/ui/switch.tsx"), /data-\[state=checked\]:bg-primary/);
  assert.match(read("system/surface/README.md"), /## Checkbox and switch rule/);
});

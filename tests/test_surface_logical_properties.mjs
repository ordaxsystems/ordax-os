import assert from "node:assert/strict";
import test from "node:test";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

async function cssFiles(dir) {
  const out = [];
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...await cssFiles(full));
    else if (entry.name.endsWith(".css")) out.push(full);
  }
  return out;
}

async function surfaceCss() {
  const files = [
    ...await cssFiles(path.join(root, "system/surface/ui")),
    ...await cssFiles(path.join(root, "system/surface/workspace")),
  ];
  const byFile = new Map();
  for (const file of files) {
    byFile.set(path.relative(root, file), await readFile(file, "utf8"));
  }
  return byFile;
}

// Text/layout spacing and alignment must use logical properties so an RTL
// locale mirrors without a second stylesheet. The one physical survivor is
// the account shell offset pair (.account-main margin-left + its narrow
// reset), which is paired with the physically anchored .desktop-sidebar;
// converting one side alone would overlap content in RTL.
test("Surface CSS keeps text/layout spacing logical", async () => {
  const physical = /\b(?:margin|padding|border)-(?:left|right)\s*:|text-align\s*:\s*(?:left|right)\b/g;
  const offenders = [];
  for (const [file, css] of await surfaceCss()) {
    for (const match of css.matchAll(physical)) {
      const before = css.slice(Math.max(0, match.index - 400), match.index);
      if (/\.account-main\{[^}]*$/.test(before)) continue;
      offenders.push(`${file}: ${match[0]}`);
    }
  }
  assert.deepEqual(offenders, []);
});

test("forward glyphs and the first-run switch mirror in RTL", async () => {
  const read = (rel) => readFile(path.join(root, rel), "utf8");
  const [meridian, sidebar, workspace, firstRun, icons, localization] = await Promise.all([
    read("system/surface/ui/meridian.css"),
    read("system/surface/ui/sidebar-layout.css"),
    read("system/surface/workspace/styles.css"),
    read("system/surface/ui/first-run.css"),
    read("system/surface/ui/meridian/icons.mjs"),
    read("system/surface/ui/document-localization.mjs"),
  ]);
  // dir is driven by the locale profile, never hardcoded per surface.
  assert.match(localization, /documentElement\.dir = profile\.direction/);
  // Native glyphs carry their name so direction can target only forward ones.
  assert.match(icons, /data-icon="\$\{name\}"/);
  assert.match(meridian, /\[dir="rtl"\] svg\[data-icon="arrow"\], \[dir="rtl"\] svg\[data-icon="chevron"\] \{ transform:scaleX\(-1\); \}/);
  assert.match(sidebar, /\[dir="rtl"\] \.ordax-product-sidebar :is\(\.account-chevron,\.ordax-space-switcher-chevron\)/);
  assert.match(workspace, /\[dir="rtl"\] :is\(\.lucide-chevron-right,\.lucide-chevron-left,\.lucide-arrow-right,\.lucide-arrow-left\)\{transform:scaleX\(-1\)\}/);
  // The switch knob anchors at inline-start, so its travel must flip sign.
  assert.match(firstRun, /\[dir="rtl"\][^{]*ordax-first-run-switch\[data-enabled="true"\]::after \{ transform:translateX\(-30px\); \}/);
  assert.match(firstRun, /\[dir="rtl"\][^{]*ordax-first-run-switch\[data-enabled="true"\]::after \{ transform:translateX\(calc\(-18 \* var\(--fr-u\)\)\); \}/);
});

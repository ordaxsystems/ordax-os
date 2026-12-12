// Color-filter / color-vision sweep trap: the Surface has no color-filter
// port, preference, section or copy promising daltonism correction, so no
// filter can promise what it does not do and no color state can silently
// disappear behind a filter that does not exist. The one real owner is the
// photo editor's black-and-white edit (canvas grayscale on save), which is
// an image edit, not a display color-vision promise.
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

function walk(dir, out = []) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) walk(full, out);
    else out.push(full);
  }
  return out;
}

const surfaceFiles = [
  ...walk(path.join(root, "system/surface/ui")),
  ...walk(path.join(root, "system/surface/workspace")),
];
assert.ok(surfaceFiles.length > 100, "surface inventory must not be empty");

const filterIdentifiers = [
  "colorFilter", "color-filter", "dalton", "colorblind", "color-blind",
  "deuteran", "protan", "tritan", "achromat", "grayscale", "greyscale",
  "monochrome", "invertColors", "hue-rotate",
];

let checks = 0;

// 1. No color-filter identifier anywhere in the mounted Surface.
for (const file of surfaceFiles) {
  const text = fs.readFileSync(file, "utf8").toLowerCase();
  for (const term of filterIdentifiers) {
    // Photo-editor B/W edit: real canvas owner, not a color-vision promise.
    if (term === "grayscale"
        && path.relative(root, file) === "system/surface/ui/owner-apps-controls.mjs") continue;
    assert.ok(
      !text.includes(term.toLowerCase()),
      `${path.relative(root, file)} must not promise a color filter (${term}) without an owner`,
    );
  }
}
checks += 1;

// 2. Accessibility preferences are exactly contrast/motion/text-scale;
//    contrast copy names separators/secondary text/focus, never color
//    correction, in the preference owner.
const accessibility = fs.readFileSync(
  path.join(root, "system/services/preferences/accessibility.mjs"),
  "utf8",
);
const preferenceIds = [...accessibility.matchAll(/"(accessibility\.[a-z-]+)"/g)]
  .map((match) => match[1]);
assert.deepEqual(
  [...new Set(preferenceIds)].sort(),
  ["accessibility.contrast", "accessibility.motion", "accessibility.text-scale"],
);
assert.ok(accessibility.includes("separadores, texto secundário e foco"));
for (const term of filterIdentifiers) {
  assert.ok(!accessibility.toLowerCase().includes(term.toLowerCase()));
}
checks += 1;

// 3. Catalog copy in every locale makes no color-filter promise.
const catalogFiles = walk(path.join(root, "system/services/i18n/catalog"));
assert.ok(catalogFiles.length > 0);
const copyPromises = [
  "dalton", "colorblind", "filtro de cor", "color filter", "farbfilter",
  "filtre de couleur", "filtro de color", "deuteran", "protan", "tritan",
];
for (const file of catalogFiles) {
  const text = fs.readFileSync(file, "utf8").toLowerCase();
  for (const term of copyPromises) {
    assert.ok(
      !text.includes(term),
      `${path.relative(root, file)} must not promise a color filter (${term})`,
    );
  }
}
checks += 1;

console.log(`test_surface_color_filters_sweep: ${checks}/${checks} PASS`);

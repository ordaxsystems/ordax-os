import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { listPreferenceDefinitions } from "../system/services/preferences/catalog.mjs";
import {
  COLOR_THEME_OPTIONS,
  resolveColorAppearance,
} from "../system/services/preferences/color-palette.mjs";

// Wallpaper/personalization sweep guard: the wallpaper is fixed brand art,
// not a user choice. There is no wallpaper preference, settings section or
// catalog promise in the mounted Surface, text over the image always sits
// on a scheme scrim (dropped entirely under high contrast), and the theme
// miniature previews the same material the choice applies (paper/ink).

const root = fileURLToPath(new URL("..", import.meta.url));

function walk(dir, out = []) {
  for (const entry of readdirSync(dir)) {
    const path = join(dir, entry);
    if (statSync(path).isDirectory()) walk(path, out);
    else out.push(path);
  }
  return out;
}

const read = (relative) => readFileSync(join(root, relative), "utf8");

test("wallpaper is not promised as a choice without a preference owner", () => {
  const ids = listPreferenceDefinitions().map((definition) => definition.id);
  assert.equal(ids.some((id) => /wallpaper|background/.test(id)), false);

  const scanned = [
    ...walk(join(root, "system/services/preferences")),
    ...walk(join(root, "system/services/i18n/catalog")),
    join(root, "system/surface/ui/settings-overview-controls.mjs"),
    join(root, "system/surface/workspace/components/central/settings.tsx"),
  ].filter((path) => /\.(mjs|tsx|ts)$/.test(path));
  const offenders = scanned
    .filter((path) => /wallpaper|papel de parede/i.test(readFileSync(path, "utf8")))
    .map((path) => path.slice(root.length));
  // Localized Web-shell preview copy lives in the web-shell catalogs; it
  // declares itself session-only below and owns no preference.
  assert.deepEqual(offenders, [
    "system/services/i18n/catalog/web-shell-locales.mjs",
    "system/services/i18n/catalog/web-shell.mjs",
  ]);

  // The only user-facing wallpaper copy is declared non-product: the
  // unmounted Web shell preview says session-only, and the store theme
  // package is an illustrative catalog example.
  const webPreview = read("system/surface/workspace/components/web/app-content.tsx");
  assert.match(webPreview, /web\.shell\.settingsApp\.wallpaper/);
  assert.match(webPreview, /web\.shell\.settingsApp\.previewNote/);
  const webShellCatalog = read("system/services/i18n/catalog/web-shell.mjs");
  assert.match(webShellCatalog, /"web\.shell\.settingsApp\.wallpaper": "Papel de parede"/);
  assert.match(webShellCatalog, /apenas nesta sessão/);
  const compositions = walk(join(root, "system/composition"))
    .filter((path) => /\.(tsx|ts|mjs|html)$/.test(path))
    .map((path) => readFileSync(path, "utf8"))
    .join("\n");
  assert.equal(compositions.includes("WebShell"), false);
  const catalog = read("system/surface/workspace/lib/store/catalog.mjs");
  const aurora = catalog.split("\n").find((line) => line.includes("id: 'aurora'"));
  assert.match(aurora, /illustrative: true/);
});

test("text over the fixed wallpaper keeps its scrim and high-contrast exit", () => {
  const tokens = read("system/surface/ui/tokens.css");
  // Dark and light schemes each define a scrim and a wallpaper opacity.
  assert.equal(tokens.match(/--ordax-wallpaper-scrim:/g).length >= 2, true);
  assert.match(tokens, /\[data-ordax-theme="light"\][\s\S]*?--ordax-wallpaper-opacity: 0\.65;/);
  // High contrast removes the image instead of dimming text over it.
  assert.match(tokens, /\[data-ordax-contrast="high"\] \{\s*--ordax-wallpaper-opacity: 0;/);

  const central = read("system/surface/ui/central.css");
  assert.match(central, /ordax-web-wallpaper\.jpg/);
  assert.match(central, /linear-gradient\(90deg, rgb\(14 20 17 \/ 94%\)/);
  // Central glass is an alias of the concept token, and high contrast
  // turns that token near-opaque in tokens.css (same block, both strengths).
  assert.match(central, /--ct-glass:var\(--ordax-concept-glass\);/);
  assert.match(
    tokens,
    /\[data-ordax-contrast="high"\] \{[^}]*--ordax-concept-glass: rgb\(4 18 24 \/ 96%\);[^}]*--ordax-concept-glass-strong: rgb\(4 18 24 \/ 98%\);/,
  );
  // The wallpaper itself goes solid under high contrast: Central paints
  // the concept solid token, whose value is the opaque canvas color.
  assert.match(tokens, /--ordax-concept-solid: #031017;/);
  assert.match(
    central,
    /\[data-ordax-contrast="high"\][^{]*\{[^}]*background:linear-gradient\(0deg, var\(--ordax-concept-solid\), var\(--ordax-concept-solid\)\);/,
  );
});

test("theme miniature previews the material each choice applies", () => {
  assert.deepEqual(
    COLOR_THEME_OPTIONS.map((option) => option.value),
    ["light", "dark"],
  );
  // A saved "native" choice from before still resolves to the dark look.
  assert.deepEqual(resolveColorAppearance({ "surface.color-palette": "native" }), {
    colorTheme: "native",
    scheme: "dark",
  });
  for (const relative of [
    "system/surface/workspace/components/central/settings.tsx",
  ]) {
    assert.match(read(relative), /light['"]?\s*\?\s*['"]paper['"]\s*:\s*['"]ink['"]/);
  }
  assert.match(read("system/surface/ui/settings-overview-controls.mjs"), /kit\.preview\(option\.value\)/);
  assert.match(read("system/surface/ui/section-page.css"), /\.ordax-page-preview\[data-scheme="light"\]/);
  const meridian = read("system/surface/ui/meridian.tokens.css");
  assert.match(meridian, /\[data-meridian\]\[data-theme="dark"\], \[data-meridian\]\[data-theme="native"\]/);
  assert.match(meridian, /\[data-material-preview="ink"\]/);
});
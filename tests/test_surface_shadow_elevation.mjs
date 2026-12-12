import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), "utf8");
const tokens = read("system/surface/ui/tokens.css");
const meridian = read("system/surface/ui/meridian.tokens.css");
const palettes = read("system/surface/ui/color-palettes.css");
const meridianCss = read("system/surface/ui/meridian.css");

// Alpha of the first colour in a shadow token value, as a 0..1 fraction.
function alphaOf(value) {
  const rgba = value.match(/rgba\([^)]*,\s*([\d.]+)\)/);
  if (rgba) return Number(rgba[1]);
  const hex8 = value.match(/#[0-9a-f]{6}([0-9a-f]{2})\b/i);
  if (hex8) return parseInt(hex8[1], 16) / 255;
  const hex4 = value.match(/#[0-9a-f]{3}([0-9a-f])\b/i);
  if (hex4) return parseInt(hex4[1] + hex4[1], 16) / 255;
  const pct = value.match(/\/\s*([\d.]+)%\)/);
  if (pct) return Number(pct[1]) / 100;
  throw new Error(`no alpha in shadow value: ${value}`);
}

function tokenValues(css, name) {
  return [...css.matchAll(new RegExp(`${name}\\s*:\\s*([^;]+);`, "g"))].map((m) => m[1].trim());
}

test("ordax shadow tokens stay visible on both canvases", () => {
  const [dark, light] = tokenValues(tokens, "--ordax-shadow");
  const [darkSoft, lightSoft] = tokenValues(tokens, "--ordax-shadow-soft");
  // Black on the near-black dark canvas needs far more alpha than tinted
  // shadow on the light canvas to read as elevation at all.
  assert.ok(alphaOf(dark) >= 0.5, `dark shadow alpha ${alphaOf(dark)}`);
  assert.ok(alphaOf(darkSoft) >= 0.3, `dark soft alpha ${alphaOf(darkSoft)}`);
  assert.ok(alphaOf(light) >= 0.18, `light shadow alpha ${alphaOf(light)}`);
  assert.ok(alphaOf(lightSoft) >= 0.12, `light soft alpha ${alphaOf(lightSoft)}`);
});

test("meridian shadow tokens stay visible on both canvases", () => {
  const [light, dark] = tokenValues(meridian, "--md-shadow");
  const [lightSmall, darkSmall] = tokenValues(meridian, "--md-shadow-small");
  assert.ok(alphaOf(light) >= 0.2, `md light shadow alpha ${alphaOf(light)}`);
  assert.ok(alphaOf(lightSmall) >= 0.1, `md light small alpha ${alphaOf(lightSmall)}`);
  assert.ok(alphaOf(dark) >= 0.55, `md dark shadow alpha ${alphaOf(dark)}`);
  assert.ok(alphaOf(darkSmall) >= 0.22, `md dark small alpha ${alphaOf(darkSmall)}`);
});

test("palette panel/search shadows are not near-transparent", () => {
  const panels = tokenValues(palettes, "--shadow-panel").filter((v) => !v.includes("var(") && v !== "none");
  const searches = tokenValues(palettes, "--shadow-search").filter((v) => !v.includes("var(") && v !== "none");
  assert.equal(panels.length, 2);
  for (const panel of panels) assert.ok(alphaOf(panel) >= 0.09, `panel alpha ${alphaOf(panel)}`);
  for (const search of searches) assert.ok(alphaOf(search) >= 0.14, `search alpha ${alphaOf(search)}`);
});

test("inactive meridian window sits lower than the active one", () => {
  const inactive = meridianCss.match(/\.ordax-window\)\[data-active="false"\]\s*\{([^}]*)\}/)[1];
  const active = meridianCss.match(/\.ordax-window\)\[data-active="true"\]\s*\{([^}]*)\}/)[1];
  assert.match(inactive, /box-shadow:var\(--md-shadow-small\)/);
  assert.doesNotMatch(inactive, /--md-window-shadow/);
  assert.match(active, /--md-window-shadow/);
});

test("executable inventory: shadow tokens only defined by their owners", () => {
  const owners = new Set([
    "system/surface/ui/tokens.css",
    "system/surface/ui/meridian.tokens.css",
    "system/surface/ui/color-palettes.css",
    "system/surface/ui/meridian.css",
    "system/surface/workspace/styles.css",
  ]);
  const found = [];
  const walk = (dir) => {
    for (const entry of readdirSync(new URL(`../${dir}`, import.meta.url), { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) walk(path);
      else if (entry.name.endsWith(".css")) {
        const css = read(path);
        // A forced-colors/high-contrast `none` override invents no alpha.
        if (/--(?:ordax-shadow|md-shadow|shadow-panel|shadow-search|desktop-shadow)\s*:(?!\s*none\b)/.test(css)) found.push(path);
      }
    }
  };
  walk("system/surface");
  for (const path of found) assert.ok(owners.has(path), `shadow token defined outside owner: ${path}`);
});

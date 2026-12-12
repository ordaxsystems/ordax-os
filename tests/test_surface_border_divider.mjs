import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const read = (p) => readFileSync(join(root, p), "utf8");
const tokens = read("system/surface/ui/tokens.css");
const meridian = read("system/surface/ui/meridian.tokens.css");
const palettes = read("system/surface/ui/color-palettes.css");
const central = read("system/surface/ui/central.css");
const firstRun = read("system/surface/ui/first-run.css");

function hex(h) {
  h = h.replace("#", "");
  const rgb = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  return h.length === 8 ? [...rgb, parseInt(h.slice(6), 16) / 255] : [...rgb, 1];
}
function over(fg, bg) {
  return fg.slice(0, 3).map((c, i) => c * fg[3] + bg[i] * (1 - fg[3]));
}
function mix(a, b, p) {
  return a.map((c, i) => c * p + b[i] * (1 - p));
}
function lum(rgb) {
  const f = (c) => {
    c /= 255;
    return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
}
function ratio(a, b) {
  const x = lum(a), y = lum(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}
function oklch(L, C, H, a = 1) {
  const hr = (H * Math.PI) / 180, aa = C * Math.cos(hr), bb = C * Math.sin(hr);
  const l = Math.pow(L + 0.3963377774 * aa + 0.2158037573 * bb, 3);
  const m = Math.pow(L - 0.1055613458 * aa - 0.0638541728 * bb, 3);
  const s = Math.pow(L - 0.0894841775 * aa - 1.291485548 * bb, 3);
  const enc = (c) => 255 * Math.min(1, Math.max(0, c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055));
  return [
    enc(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
    enc(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
    enc(-0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s),
    a,
  ];
}
function tokenValues(css, name) {
  return [...css.matchAll(new RegExp(`${name}\\s*:\\s*([^;]+);`, "g"))].map((m) => m[1].trim());
}

test("essential control borders clear 3:1 in every owner theme", () => {
  // OrdaX strong = 70% border + 30% text, declared for dark and light.
  const strongDecls = tokenValues(tokens, "--ordax-border-strong").filter((v) => v.includes("color-mix"));
  assert.equal(strongDecls.length, 2);
  for (const decl of strongDecls) assert.match(decl, /var\(--ordax-border\) 70%, var\(--ordax-text\)/);
  const ordax = [
    { border: "#43516e", text: "#e3f0ff", surfaces: ["#0a0f1f", "#161f33", "#121b2d"] },
    { border: "#a5b5d0", text: "#14213b", surfaces: ["#edf3fc", "#ffffff", "#f1f6fd"] },
  ];
  for (const theme of ordax) {
    const strong = mix(hex(theme.border), hex(theme.text), 0.7);
    for (const surface of theme.surfaces) {
      assert.ok(ratio(strong, hex(surface)) >= 3, `ordax strong vs ${surface}: ${ratio(strong, hex(surface)).toFixed(2)}`);
    }
  }
  // Meridian strong = 50% border + 50% ink in both themes.
  assert.match(meridian, /--md-border-strong:color-mix\(in srgb,var\(--md-border\) 50%,var\(--md-ink\)\)/);
  const md = [
    { border: "#dcded4", ink: "#282c29", surfaces: ["#f4f2ed", "#fffcf7", "#eae7df"] },
    { border: "#465045", ink: "#eeeede", surfaces: ["#202824", "#29332c", "#333e35"] },
  ];
  for (const theme of md) {
    const strong = mix(hex(theme.border), hex(theme.ink), 0.5);
    for (const surface of theme.surfaces) {
      assert.ok(ratio(strong, hex(surface)) >= 3, `md strong vs ${surface}: ${ratio(strong, hex(surface)).toFixed(2)}`);
    }
  }
  // Palette strong in light and dark.
  const paletteStrong = tokenValues(palettes, "--border-strong").filter((v) => v.startsWith("oklch"));
  assert.equal(paletteStrong.length, 2);
  const light = oklch(0.62, 0.01, 85);
  for (const surface of [oklch(0.971, 0.003, 85), oklch(0.994, 0.002, 85), oklch(0.953, 0.004, 85)]) {
    assert.ok(ratio(light, surface) >= 3, `palette light strong ${ratio(light, surface).toFixed(2)}`);
  }
  const dark = oklch(0.54, 0.012, 175);
  for (const surface of [oklch(0.16, 0.012, 175), oklch(0.205, 0.012, 175), oklch(0.24, 0.012, 175)]) {
    assert.ok(ratio(dark, surface) >= 3, `palette dark strong ${ratio(dark, surface).toFixed(2)}`);
  }
  // Rail trigger border and glass search/select lines.
  assert.ok(ratio(hex("#747a72"), hex("#272e2b")) >= 3);
  assert.ok(ratio(hex("#6b7468"), hex("#17211b")) >= 3);
  // Concept lines are canonical in tokens.css; central/first-run alias them.
  assert.match(tokens, /--ordax-concept-glass-line: rgb\(255 255 255 \/ 35%\);/);
  assert.match(central, /--ct-glass-line:var\(--ordax-concept-glass-line\);/);
  assert.match(firstRun, /--fr-glass-line:var\(--ordax-concept-glass-line\);/);
  assert.ok(ratio(over([255, 255, 255, 0.35], [20, 27, 23]), [20, 27, 23]) >= 3);
});

test("decorative dividers keep a visible floor instead of vanishing", () => {
  const soft = tokenValues(tokens, "--ordax-border-soft");
  assert.deepEqual(soft, [
    "rgba(158, 187, 235, 0.35)",
    "rgba(65, 92, 139, 0.45)",
    "rgba(30, 55, 95, 0.55)",
    "rgba(180, 212, 255, 0.5)",
    // High-contrast (saved + system) repeats the light pair; forced
    // colors remaps the soft divider to CanvasText.
    "rgba(30, 55, 95, 0.55)",
    "rgba(180, 212, 255, 0.5)",
    "CanvasText",
  ]);
  assert.ok(ratio(over([158, 187, 235, 0.35], hex("#161f33")), hex("#161f33")) >= 1.8);
  assert.ok(ratio(over([65, 92, 139, 0.45], hex("#ffffff")), hex("#ffffff")) >= 1.8);
  assert.match(tokens, /--ordax-concept-line: rgb\(255 255 255 \/ 20%\);/);
  assert.match(tokens, /--ordax-concept-panel-line: rgb\(226 231 225 \/ 28%\);/);
  assert.match(central, /--ct-line:var\(--ordax-concept-line\);/);
  assert.match(firstRun, /--fr-line:var\(--ordax-concept-line\);/);
  assert.ok(ratio(over([255, 255, 255, 0.2], [20, 27, 23]), [20, 27, 23]) >= 1.8);
  // Chip border was white at 55% on a near-white card (1.01:1).
  assert.match(palettes, /--chip-border: oklch\(0\.75 0\.01 85\)/);
  assert.ok(ratio(oklch(0.75, 0.01, 85), oklch(0.994, 0.002, 85)) >= 1.8);
  assert.ok(ratio(over(oklch(0.55, 0.01, 175, 0.7), oklch(0.205, 0.012, 175)), oklch(0.205, 0.012, 175)) >= 1.8);
});

function cssFiles(dir) {
  const out = [];
  for (const entry of readdirSync(join(root, dir))) {
    const path = join(dir, entry);
    if (statSync(join(root, path)).isDirectory()) out.push(...cssFiles(path));
    else if (entry.endsWith(".css")) out.push(path);
  }
  return out;
}

test("no mounted field rule borders itself with a hairline token", () => {
  const plain = /border(-color)?\s*:[^;]*var\(--(md-border|ordax-border|border|chip-border)\)/;
  const offenders = [];
  let fieldRules = 0;
  for (const file of [...cssFiles("system/surface/ui"), ...cssFiles("system/surface/workspace/components")]) {
    const css = read(file).replace(/\/\*[\s\S]*?\*\//g, "");
    for (const match of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      const selector = match[1].trim();
      if (selector.includes("kbd")) continue;
      if (!/\b(input|select|textarea)\b|search|field/.test(selector)) continue;
      if (/border/.test(match[2])) fieldRules += 1;
      if (plain.test(match[2])) offenders.push(`${file}: ${selector.slice(-80)}`);
    }
  }
  assert.ok(fieldRules >= 25, `field rules inventoried: ${fieldRules}`);
  assert.deepEqual(offenders, []);
});

test("dividers are single-owner hairlines, never doubled hr elements", () => {
  let hrCount = 0;
  let lastChildRemovals = 0;
  const walk = (dir) => {
    for (const entry of readdirSync(join(root, dir))) {
      const path = join(dir, entry);
      if (statSync(join(root, path)).isDirectory()) walk(path);
      else if (/\.(mjs|tsx|ts|html)$/.test(entry)) {
        hrCount += (read(path).match(/<hr\b|createElement\(["']hr["']\)/g) || []).length;
      } else if (entry.endsWith(".css")) {
        lastChildRemovals += (read(path).match(/:last-child[^{}]*\{[^}]*border[^}]*:\s*0/g) || []).length;
      }
    }
  };
  walk("system/surface/ui");
  walk("system/surface/workspace");
  assert.equal(hrCount, 0);
  assert.ok(lastChildRemovals >= 5, `last-child divider removals: ${lastChildRemovals}`);
});

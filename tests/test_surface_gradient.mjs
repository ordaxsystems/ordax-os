// Gradient rule: a gradient that carries text must keep that text legible at
// its weakest stop, over the brightest (or darkest) image it can cover.
// Decorative gradients (grid, vignette, masks, progress, brand fill) carry no
// text and are inventoried, not floored.
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL('..', import.meta.url));
const read = (p) => readFileSync(join(root, p), 'utf8');

function walk(dir, out = []) {
  for (const name of readdirSync(join(root, dir))) {
    const rel = `${dir}/${name}`;
    if (statSync(join(root, rel)).isDirectory()) walk(rel, out);
    else if (/\.(css|mjs|js|tsx|ts|html)$/.test(name)) out.push(rel);
  }
  return out;
}

const lum = ([r, g, b]) => {
  const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
};
const comp = (fg, a, bg) => fg.map((v, i) => v * a + bg[i] * (1 - a));
const contrast = (a, b) => {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};
const hex = (s) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));
const WHITE = [255, 255, 255];
const BLACK = [0, 0, 0];

// Alphas declared inside one named declaration, in order.
function alphas(css, marker) {
  const at = css.indexOf(marker);
  assert.notEqual(at, -1, `missing ${marker}`);
  const next = css.indexOf('-gradient(', at + marker.length);
  const decl = css.slice(at, Math.min(css.indexOf(';', at), next === -1 ? css.length : next));
  return [...decl.matchAll(/\/\s*(\d+(?:\.\d+)?)%|rgba\([^)]*,\s*(0?\.\d+)\)|color-mix\(in srgb,\s*var\(--[\w-]+\)\s*(\d+(?:\.\d+)?)%/g)]
    .map((m) => Number(m[1] ?? m[3] ?? Number(m[2]) * 100));
}

test('inventory: every gradient in ui+workspace is counted', () => {
  const files = [...walk('system/surface/ui'), ...walk('system/surface/workspace')];
  let total = 0;
  for (const f of files) total += (read(f).match(/(?:linear|radial|conic)-gradient\s*\(/g) ?? []).length;
  assert.ok(total >= 70, `gradient inventory shrank to ${total}`);
});

test('image scrims keep small text at 4.5:1 over a white image', () => {
  // [file, marker, scrim rgb, weakest text rgb, floor %]
  const cases = [
    ['system/surface/ui/central.css', 'linear-gradient(90deg, rgb(14 20 17', [14, 20, 17], hex('#cfc6b8'), 74],
    ['system/surface/ui/tokens.css', '--ordax-wallpaper-scrim: linear-gradient(90deg, rgba(10, 15, 31', [10, 15, 31], hex('#b8c7df'), 74],
  ];
  for (const [file, marker, scrim, text, floor] of cases) {
    const stops = alphas(read(file), marker);
    assert.ok(stops.length >= 3, `${marker}: stops ${stops}`);
    assert.ok(Math.min(...stops) >= floor, `${marker}: weakest stop ${Math.min(...stops)}% < ${floor}%`);
    assert.ok(contrast(text, comp(scrim, Math.min(...stops) / 100, WHITE)) >= 4.5,
      `${marker}: muted contrast over white image below 4.5:1`);
  }
  // Loading, first run and lock stand on the ring ground, not on a picture: its muted
  // text must clear every light at full strength over the lighter end of the ground.
  const ground = read('system/surface/ui/tokens.css').match(/--ordax-ring-ground:([^;]*);/)[1];
  assert.doesNotMatch(ground, /url\(/);
  const lights = [...ground.matchAll(/rgb\((\d+) (\d+) (\d+) \/ (\d+)%\)/g)];
  assert.equal(lights.length, 3);
  let lit = hex('#06231f');
  for (const [, r, g, b, a] of lights) lit = comp([+r, +g, +b], a / 100, lit);
  assert.ok(contrast(hex('#c3d0cf'), lit) >= 4.5, `muted on the lit ground ${contrast(hex('#c3d0cf'), lit)}`);
});

test('hero overlay and spaces cover floors hold in both themes', () => {
  const palettes = read('system/surface/ui/color-palettes.css');
  const light = alphas(palettes, '--hero-overlay: linear-gradient(90deg, oklch(0.97');
  const dark = alphas(palettes, '--hero-overlay: linear-gradient(90deg, oklch(0.15');
  assert.ok(Math.min(...light) >= 74, `light hero overlay ${light}`);
  assert.ok(Math.min(...dark) >= 70, `dark hero overlay ${dark}`);
  // Light foreground over a black image, dark foreground over a white one.
  assert.ok(contrast([45, 50, 45], comp([247, 246, 240], Math.min(...light) / 100, BLACK)) >= 4.5);
  assert.ok(contrast([250, 250, 245], comp([38, 43, 42], Math.min(...dark) / 100, WHITE)) >= 4.5);
  const spaces = alphas(read('system/surface/ui/spaces/presentation/styles.css'),
    '.md-spaces-hero.has-cover .md-spaces-hero-identity::before');
  assert.ok(Math.min(...spaces) >= 94, `spaces cover scrim ${spaces}`);
  // md-muted needs 94% surface over black (light) / 82% over white (dark).
  assert.ok(contrast(hex('#676b63'), comp(hex('#fbfcfa'), 0.94, BLACK)) >= 4.5);
  assert.ok(contrast(hex('#abbfbf'), comp(hex('#0c272e'), 0.94, WHITE)) >= 4.5);
});

test('space cards, ready tiles and tinted radials keep muted text legible', () => {
  const firstRun = read('system/surface/ui/first-run.mjs');
  const card = alphas(firstRun, 'linear-gradient(180deg, rgb(8 14 15');
  assert.ok(card[1] >= 74 && card[2] >= 92, `space card gradient ${card}`);
  assert.ok(contrast(hex('#e1ded4'), comp([8, 14, 15], card[1] / 100, WHITE)) >= 4.5);
  const tile = alphas(firstRun, 'linear-gradient(0deg,rgb(7 13 17');
  assert.ok(tile[0] >= 88 && tile[1] >= 74, `ready tile gradient ${tile}`);
  // Accent tint over the light panel: muted drops below 4.5:1 past 20%.
  for (const [file, marker] of [
    ['system/surface/ui/store.css', 'radial-gradient(ellipse at 90% 35%'],
  ]) {
    const stops = alphas(read(file), marker);
    assert.ok(stops[0] <= 18, `${marker}: accent tint ${stops[0]}%`);
    assert.ok(contrast(hex('#4d5e7b'), comp(hex('#235ac0'), stops[0] / 100, hex('#f8fbff'))) >= 4.5);
  }
  // Journey soft tints are diluted to half so md-muted stays >= 4.5:1 in light.
  const journeys = read('system/surface/ui/journeys/styles.css');
  for (const marker of ['radial-gradient(ellipse at 15% 10%', 'radial-gradient(ellipse at 95% 0%']) {
    const stops = alphas(journeys, marker);
    assert.ok(stops[0] <= 50, `${marker}: soft tint ${stops[0]}%`);
  }
  assert.ok(contrast(hex('#676b63'), comp(hex('#f8e3c8'), 0.5, hex('#eef3f1'))) >= 4.5);
});

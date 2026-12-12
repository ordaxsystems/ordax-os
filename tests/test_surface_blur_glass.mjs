// Blur/glass sweep trap: text-bearing glass keeps a contrast floor over any
// backdrop, and backdrop blur radius stays capped (cost scales area x radius,
// and several glass surfaces stack over the same wallpaper).
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

const root = new URL('..', import.meta.url).pathname;
const read = (p) => readFileSync(join(root, p), 'utf8');

function cssFiles(dir) {
  return readdirSync(join(root, dir), { recursive: true })
    .filter((f) => String(f).endsWith('.css'))
    .map((f) => join(dir, String(f)));
}
const mounted = [...cssFiles('system/surface/ui'),
  'system/surface/workspace/components/central/styles.css',
  'system/surface/workspace/components/store/presentation/styles.css'];

function lum([r, g, b]) {
  const f = (v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
const contrast = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
const hex = (s) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));
const over = (fg, alpha, bg) => fg.map((v, i) => v * alpha + bg[i] * (1 - alpha));

test('glass tokens keep >=85% alpha so muted text clears 4.5:1 over white', () => {
  // The concept palette is canonical in tokens.css; Central and First Run
  // consume it through aliases, so the alpha floor lives on the owner token.
  const tokens = read('system/surface/ui/tokens.css');
  const declarations = [...tokens.matchAll(/--ordax-concept-glass: rgb\((\d+) (\d+) (\d+) \/ (\d+)%\);/g)];
  assert.ok(declarations.length >= 1, 'concept-glass token present');
  for (const glass of declarations) {
    assert.ok(Number(glass[4]) >= 85, `concept-glass alpha ${glass[4]}% < 85%`);
  }
  const [glass] = declarations;
  const muted = hex(tokens.match(/--ordax-concept-muted: (#[0-9a-f]{6});/)[1]);
  const comp = over([+glass[1], +glass[2], +glass[3]], +glass[4] / 100, [255, 255, 255]);
  assert.ok(contrast(muted, comp) >= 4.5, `concept muted over bright backdrop ${contrast(muted, comp).toFixed(2)}:1`);

  assert.match(read('system/surface/ui/central.css'), /--ct-glass:var\(--ordax-concept-glass\);/);
  assert.match(read('system/surface/ui/first-run.css'), /--fr-glass:var\(--ordax-concept-glass\);/);
});

test('backdrop blur radius is capped at 20px in mounted sheets', () => {
  for (const file of mounted) {
    for (const m of read(file).matchAll(/backdrop-filter:[^;}]*blur\((\d+)px\)/g)) {
      assert.ok(Number(m[1]) <= 20, `${file}: blur(${m[1]}px) over cap`);
    }
    for (const m of read(file).matchAll(/--ct-blur:blur\((\d+)px\)/g)) {
      assert.ok(Number(m[1]) <= 20, `${file}: --ct-blur ${m[1]}px over cap`);
    }
  }
});

test('saturate boost stays modest (extra backdrop pass)', () => {
  for (const file of mounted) {
    for (const m of read(file).matchAll(/backdrop-filter:[^;}]*saturate\((\d+)%\)/g)) {
      assert.ok(Number(m[1]) <= 125, `${file}: saturate(${m[1]}%) over cap`);
    }
    for (const m of read(file).matchAll(/--ct-blur:[^;}]*saturate\((\d+)%\)/g)) {
      assert.ok(Number(m[1]) <= 125, `${file}: --ct-blur saturate ${m[1]}% over cap`);
    }
  }
});

test('inventory: backdrop-filter owners are the known mounted sheets', () => {
  const owners = mounted.filter((f) => /backdrop-filter:(?!\s*none\b)/.test(read(f))).sort();
  assert.deepEqual(owners, [
    'system/surface/ui/central.css',
    'system/surface/ui/first-run.css',
    'system/surface/ui/local-session-lock.css',
    'system/surface/workspace/components/central/styles.css',
    'system/surface/workspace/components/store/presentation/styles.css',
  ]);
});

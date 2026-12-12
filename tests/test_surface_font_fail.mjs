import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (relative) => fs.readFileSync(path.join(root, relative), 'utf8');

const tokens = read('system/surface/ui/tokens.css');
const store = read('system/surface/workspace/components/store/presentation/styles.css');

// Inter metrics measured from the vendored WOFF2: unitsPerEm 2048,
// ascent 1984, descent -494, x-height 1118. Each local fallback's
// size-adjust scales its x-height to Inter's; overrides are Inter's
// ascent/descent normalized by that scale.
const FALLBACKS = [
  ['Arial', '105.27%', '92.02%', '22.92%'],
  ['Liberation Sans', '103.33%', '93.75%', '23.35%'],
  ['Noto Sans', '101.85%', '95.11%', '23.68%'],
  ['DejaVu Sans', '99.82%', '97.03%', '24.16%'],
];

function fallbackFaces(css) {
  return [...css.matchAll(/@font-face\s*\{[^}]*font-family:\s*"?Inter Fallback"?;[^}]*\}/g)]
    .map((match) => match[0]);
}

test('both Inter owners declare swap and the same metric fallback faces', () => {
  for (const css of [tokens, store]) {
    assert.match(css, /font-display:\s*swap/);
    const faces = fallbackFaces(css);
    assert.equal(faces.length, FALLBACKS.length);
    for (const [family, sizeAdjust, ascent, descent] of FALLBACKS) {
      const face = faces.find((candidate) => candidate.includes(`local("${family}")`));
      assert.ok(face, `missing Inter Fallback face for ${family}`);
      assert.ok(face.includes(`size-adjust: ${sizeAdjust}`) || face.includes(`size-adjust:${sizeAdjust}`));
      assert.ok(face.includes(`ascent-override: ${ascent}`) || face.includes(`ascent-override:${ascent}`));
      assert.ok(face.includes(`descent-override: ${descent}`) || face.includes(`descent-override:${descent}`));
      assert.match(face, /line-gap-override:\s*0%/);
    }
  }
});

test('every canonical stack names Inter Fallback right after Inter', () => {
  const stacks = [
    [tokens, /--ordax-font:\s*Inter, "Inter Fallback", system-ui/],
    [tokens, /--ordax-font-display:\s*Inter, "Inter Fallback", system-ui/],
    [read('system/surface/ui/meridian.tokens.css'), /--md-font:Inter,"Inter Fallback",system-ui/],
    [read('system/surface/ui/color-palettes.css'), /--os-font: 'Inter', 'Inter Fallback', -apple-system/],
    [read('system/surface/workspace/styles.css'), /--font-sans: 'Inter', 'Inter Fallback', system-ui/],
    [read('system/surface/workspace/styles.css'), /--font-display: 'Inter', 'Inter Fallback', system-ui/],
  ];
  for (const [css, pattern] of stacks) assert.match(css, pattern);
});

test('raw-tree hosts preload the vendored WOFF2 before their stylesheets', () => {
  const hosts = [
    ['system/composition/native/index.html', '../../surface/ui/fonts/inter-latin-wght-normal.woff2'],
    ['system/composition/web/store-preview/index.html', '../../../surface/ui/fonts/inter-latin-wght-normal.woff2'],
  ];
  for (const [relative, href] of hosts) {
    const html = read(relative);
    const preload = `<link rel="preload" href="${href}" as="font" type="font/woff2" crossorigin`;
    assert.ok(html.includes(preload), `${relative} must preload the Inter WOFF2`);
    assert.ok(html.indexOf(preload) < html.indexOf('rel="stylesheet"'),
      `${relative} preload must precede stylesheets`);
    // The preloaded path must resolve to the vendored font file.
    const resolved = path.resolve(root, path.dirname(relative), href);
    assert.ok(fs.existsSync(resolved), `${href} must resolve from ${relative}`);
  }
});

test('inventory: no other @font-face owner lacks swap or metric fallback', () => {
  const owners = [];
  for (const base of ['system/surface/ui', 'system/surface/workspace']) {
    const walk = (dir) => {
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        const full = path.join(dir, entry.name);
        if (entry.isDirectory()) walk(full);
        else if (entry.name.endsWith('.css')) {
          const css = fs.readFileSync(full, 'utf8');
          if (css.includes('@font-face')) owners.push([path.relative(root, full), css]);
        }
      }
    };
    walk(path.join(root, base));
  }
  assert.deepEqual(owners.map(([file]) => file).sort(), [
    'system/surface/ui/tokens.css',
    'system/surface/workspace/components/store/presentation/styles.css',
  ]);
  for (const [file, css] of owners) {
    assert.match(css, /font-display:\s*swap/, `${file} must swap, never hide text`);
    assert.equal(fallbackFaces(css).length, FALLBACKS.length,
      `${file} must carry the metric fallback faces`);
  }
});

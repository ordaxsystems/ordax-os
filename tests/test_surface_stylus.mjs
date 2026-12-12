import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
const root = new URL('..', import.meta.url).pathname;
const read = (p) => readFileSync(join(root, p), 'utf8');
let pass = 0; const check = (name, fn) => { fn(); pass++; console.log('ok', name); };

const files = [];
const walk = (d) => { for (const e of readdirSync(join(root, d))) { const p = `${d}/${e}`;
  if (statSync(join(root, p)).isDirectory()) walk(p);
  else if (/\.(mjs|js|ts|tsx|css|html)$/.test(p)) files.push(p); } };
walk('system/surface/ui'); walk('system/surface/workspace'); walk('system/composition');

check('no ink surface consumes pressure/tilt/twist or promises a stylus', () => {
  assert.ok(files.length >= 190, `inventory saw ${files.length} files`);
  for (const f of files) {
    const src = read(f);
    assert.ok(!/\.pressure\b|tilt[XY]\b|\btwist\b|stylus/i.test(src),
      `${f}: stylus-only signal consumed without an ink owner`);
    // Offscreen export/capture canvases (photo rotate/flip save, screenshot
    // frame grab) are not ink surfaces: no pointer drawing reaches them.
    // Any other canvas is a drawing surface and needs an ink owner first.
    const offscreenCanvas = [
      'system/surface/ui/owner-apps-controls.mjs',
      'system/surface/ui/owner-media-controls.mjs',
    ].includes(f);
    assert.ok(!/<canvas\b/.test(src),
      `${f}: canvas element in markup; pressure/tilt need an owner first`);
    if (!offscreenCanvas) {
      assert.ok(!/createElement\(['"]canvas['"]\)|\.getContext\(/.test(src),
        `${f}: canvas drawing surface appeared; pressure/tilt need an owner first`);
    }
  }
});
check('sidebar hints suppress touch only, pen hover shows like mouse', () => {
  const src = read('system/surface/ui/sidebar-hints.mjs');
  assert.match(src, /event\.pointerType === "touch"/);
  assert.ok(!/pointerType === "pen"|pointerType !== "mouse"/.test(src),
    'pen hover must not be excluded from hints');
});
check('native drag is primary-button only and both drag owners cancel', () => {
  const native = read('system/surface/ui/surface.mjs');
  assert.match(native, /event\.button !== 0/);
  assert.match(native, /onPointerCancel/);
  assert.match(read('system/surface/workspace/components/web/window.tsx'), /onPointerCancel/);
});
check('pen hover is never gated away and barrel button leaks no vendor menu', () => {
  for (const f of files.filter((p) => p.endsWith('.css'))) {
    const src = read(f);
    assert.ok(!/\(\s*(any-)?hover\s*:/.test(src), `${f}: hover-media gating appeared`);
    assert.ok(!/cursor\s*:\s*none/.test(src), `${f}: cursor:none hides pen hover`);
  }
  assert.match(read('system/surface/ui/surface.mjs'),
    /onContextMenu = \(event\) => \{\s*event\.preventDefault\(\);/);
});
console.log(`STYLUS ${pass}/4`);

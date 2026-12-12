import assert from 'node:assert/strict';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
const root = new URL('..', import.meta.url).pathname;
const read = (p) => readFileSync(join(root, p), 'utf8');
let pass = 0; const check = (name, fn) => { fn(); pass++; console.log('ok', name); };

check('every touch-action keeps pinch-zoom available', () => {
  const css = [];
  const walk = (d) => { for (const e of readdirSync(join(root, d))) { const p = `${d}/${e}`;
    if (statSync(join(root, p)).isDirectory()) walk(p); else if (p.endsWith('.css')) css.push(p); } };
  walk('system/surface');
  let seen = 0;
  for (const f of css) for (const m of read(f).matchAll(/touch-action\s*:\s*([^;}]+)/g)) {
    seen++; const v = m[1].trim();
    assert.ok(v === 'auto' || v === 'manipulation' || v.includes('pinch-zoom'),
      `${f}: touch-action:${v} blocks pinch`);
  }
  assert.ok(seen >= 5, `inventory saw ${seen} touch-action declarations`);
});
check('viewport metas never disable scaling', () => {
  for (const f of ['system/composition/native/index.html','system/composition/web/index.html',
                   'system/composition/web/store-preview/index.html']) {
    const meta = read(f).match(/<meta name="viewport"[^>]*>/)[0];
    assert.ok(!/user-scalable\s*=\s*(no|0)|maximum-scale/.test(meta), `${f}: ${meta}`);
  }
});
check('dock wheel ignores ctrl/meta pinch-wheel', () => {
  const src = read('system/services/surface/dock-navigation.mjs');
  assert.match(src, /scrollDockFromWheel[\s\S]*?event\.ctrlKey \|\| event\.metaKey/);
});
check('drag owners cancel on pointercancel (pinch takeover)', () => {
  assert.match(read('system/surface/ui/surface.mjs'), /onPointerCancel/);
  assert.match(read('system/surface/workspace/components/web/window.tsx'), /onPointerCancel/);
});
console.log(`PINCH ${pass}/4`);

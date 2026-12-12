import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { windowReducer } from '../system/surface/workspace/lib/web/windows.ts';
import { desktopReducer, initialDesktopState } from '../system/surface/workspace/components/central/desktop-state.ts';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const W = (appId, mode, previousMode = 'normal') => ({ id: `web-${appId}`, appId, x: 10, y: 10, width: 50, height: 50, mode, previousMode, layer: 1 });
const act = (state, type, appId) => windowReducer(state, appId ? { type, appId } : { type });

test('restore returns to the mode the window came from, never invented maximized', () => {
  let s = act([W('a', 'normal')], 'compact', 'a');
  assert.equal(act(s, 'restore', 'a')[0].mode, 'normal');
  s = act([W('a', 'maximized')], 'compact', 'a');
  assert.equal(act(s, 'restore', 'a')[0].mode, 'maximized');
  s = act([W('a', 'compact')], 'minimize', 'a');
  assert.equal(act(s, 'restore', 'a')[0].mode, 'compact');
  s = act([W('a', 'immersive', 'normal')], 'compact', 'a');
  assert.equal(act(s, 'restore', 'a')[0].mode, 'normal');
  // Compact reached via immersive from compact still expands.
  s = act([W('a', 'immersive', 'compact')], 'compact', 'a');
  assert.equal(act(s, 'restore', 'a')[0].mode, 'maximized');
});

test('compact-all tiles visible windows only and preserves return modes', () => {
  const s = act([W('a', 'minimized', 'maximized'), W('b', 'immersive', 'maximized'), W('c', 'maximized'), W('d', 'normal')], 'compact-all');
  assert.deepEqual(s.map(w => [w.mode, w.previousMode]), [
    ['minimized', 'maximized'], ['compact', 'maximized'], ['compact', 'maximized'], ['compact', 'normal'],
  ]);
  assert.equal(act(s, 'restore', 'd').find(w => w.appId === 'd').mode, 'normal');
});

test('arrange tiles normal/maximized windows; compact strip survives show-desktop by design', () => {
  const s = act([W('a', 'maximized'), W('b', 'compact'), W('c', 'normal')], 'arrange');
  assert.equal(s[0].mode, 'normal');
  assert.equal(s[1].mode, 'compact');
  assert.ok(s[0].x + s[0].width <= 100 && s[2].x + s[2].width <= 100);
  const d = act([W('a', 'compact'), W('b', 'normal')], 'desktop');
  assert.deepEqual(d.map(w => w.mode), ['compact', 'minimized']);
});

test('Central compact restore uses expandedMode; no snap/tiling promise in Surface copy or code', () => {
  let s = desktopReducer(initialDesktopState, { type: 'open', title: 'Aura' });
  s = desktopReducer(s, { type: 'maximize', title: 'Aura' }); // maximized -> normal
  s = desktopReducer(s, { type: 'compact', title: 'Aura' });
  s = desktopReducer(s, { type: 'restore', title: 'Aura' });
  assert.equal(s.windows[0].mode, 'normal');
  const dirs = ['system/surface/ui', 'system/surface/workspace'];
  const files = [];
  for (const dir of dirs) {
    const walk = p => { for (const e of fs.readdirSync(p, { withFileTypes: true })) { const f = path.join(p, e.name); if (e.isDirectory()) walk(f); else if (/\.(mjs|ts|tsx)$/.test(e.name)) files.push(f); } };
    walk(path.join(root, dir));
  }
  assert.ok(files.length > 100);
  for (const file of files) {
    const text = fs.readFileSync(file, 'utf8');
    assert.ok(!/\b(snapWindow|windowSnap|tiling|tileWindows|splitScreen)\b/.test(text), `${path.relative(root, file)} promises snap/tiling without a port`);
  }
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { windowReducer } from '../system/surface/workspace/lib/web/windows.ts';

const win = { id: 'web-store', appId: 'store', x: 8, y: 8, width: 66, height: 75, mode: 'normal', previousMode: 'normal', layer: 1 };
const geometry = (patch) => windowReducer([win], { type: 'geometry', appId: 'store', x: win.x, y: win.y, width: win.width, height: win.height, ...patch })[0];

test('growing past the right/bottom edge stops at the edge instead of shifting the window', () => {
  const grown = geometry({ width: 120, height: 120 });
  assert.equal(grown.x, 8);
  assert.equal(grown.y, 8);
  assert.equal(grown.width, 92);
  assert.equal(grown.height, 92);
});

test('moving with unchanged size still clamps position inside the stage', () => {
  const moved = geometry({ x: 90, y: 90 });
  assert.equal(moved.x, 34);
  assert.equal(moved.y, 25);
  assert.equal(moved.width, 66);
  assert.equal(moved.height, 75);
});

test('minimum size holds and non-finite geometry is rejected whole', () => {
  const shrunk = geometry({ width: 1, height: 1 });
  assert.equal(shrunk.width, 26);
  assert.equal(shrunk.height, 25);
  assert.deepEqual(geometry({ x: NaN, width: NaN }), win);
  assert.deepEqual(geometry({ height: Infinity }), win);
});

test('resize grip cancels with Escape and meets the minimum target size', () => {
  const source = readFileSync(new URL('../system/surface/workspace/components/web/window.tsx', import.meta.url), 'utf8');
  assert.match(source, /e\.key === 'Escape' && drag\.current\?\.resize/);
  const css = readFileSync(new URL('../system/surface/workspace/styles.css', import.meta.url), 'utf8');
  const grip = css.match(/\.web-window-resize\{[^}]*\}/)?.[0] ?? '';
  assert.match(grip, /width:24px;height:24px/);
});

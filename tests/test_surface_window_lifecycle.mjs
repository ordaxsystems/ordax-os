import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { desktopReducer, initialDesktopState } from '../system/surface/workspace/components/central/desktop-state.ts';
import { windowReducer } from '../system/surface/workspace/lib/web/windows.ts';

// Window lifecycle sweep: minimize/restore/maximize/compact/close must return
// the mode and geometry the window had, in every shell that owns window state.

const web = (state, type, appId = 'files', extra = {}) => windowReducer(state, { type, appId, ...extra });

test('web window: normal -> compact -> restore returns normal with its geometry', () => {
  let state = web([], 'open');
  state = web(state, 'maximize');
  state = web(state, 'geometry', 'files', { x: 20, y: 15, width: 50, height: 50 });
  state = web(state, 'compact');
  state = web(state, 'restore');
  assert.equal(state[0].mode, 'normal');
  assert.deepEqual(
    { x: state[0].x, y: state[0].y, width: state[0].width, height: state[0].height },
    { x: 20, y: 15, width: 50, height: 50 },
  );
});

test('web window: maximized -> compact -> restore returns maximized', () => {
  let state = web([], 'open');
  state = web(state, 'compact');
  state = web(state, 'restore');
  assert.equal(state[0].mode, 'maximized');
});

test('web window: compact-all preserves each window mode for restore', () => {
  let state = web([], 'open', 'files');
  state = web(state, 'maximize', 'files');
  state = web(state, 'open', 'store');
  state = windowReducer(state, { type: 'compact-all' });
  state = web(state, 'restore', 'files');
  state = web(state, 'restore', 'store');
  assert.equal(state.find(win => win.appId === 'files').mode, 'normal');
  assert.equal(state.find(win => win.appId === 'store').mode, 'maximized');
});

test('web window: minimize from compact restores to compact, minimize keeps mode', () => {
  let state = web([], 'open');
  state = web(state, 'compact');
  state = web(state, 'minimize');
  state = web(state, 'restore');
  assert.equal(state[0].mode, 'compact');

  state = web([], 'open');
  state = web(state, 'maximize');
  state = web(state, 'minimize');
  state = web(state, 'restore');
  assert.equal(state[0].mode, 'normal');
});

test('web window: arrange resets the return mode to normal', () => {
  let state = web([], 'open');
  state = web(state, 'compact');
  state = web(state, 'restore');
  state = windowReducer(state, { type: 'arrange' });
  assert.equal(state[0].mode, 'normal');
  state = web(state, 'maximize');
  state = web(state, 'maximize');
  assert.equal(state[0].mode, 'normal');
});

test('central window: minimize/restore and maximize round-trip keep mode', () => {
  const d = (state, type, title) => desktopReducer(state, { type, title });
  let state = d(initialDesktopState, 'open', 'A');
  state = d(state, 'maximize', 'A');
  assert.equal(state.windows[0].mode, 'normal');
  state = d(state, 'minimize', 'A');
  state = d(state, 'open', 'A');
  assert.equal(state.windows[0].mode, 'normal');
  assert.equal(state.active, 'A');
  state = d(state, 'compact', 'A');
  state = d(state, 'restore', 'A');
  assert.equal(state.windows[0].mode, 'normal');
});

test('native window: persisted position is render-clamped inside the layer', async () => {
  const [surface, css] = await Promise.all([
    readFile(new URL('../system/surface/ui/surface.mjs', import.meta.url), 'utf8'),
    readFile(new URL('../system/surface/ui/surface.css', import.meta.url), 'utf8'),
  ]);
  // The stored coordinate is a custom property, never a raw left/top: a
  // position saved on a larger display must not render offscreen after a
  // viewport/monitor shrink, and the stored geometry stays untouched.
  assert.match(surface, /--ordax-window-x/);
  assert.match(surface, /--ordax-window-y/);
  assert.doesNotMatch(surface, /windowNode\.style\.left = /);
  assert.doesNotMatch(surface, /windowNode\.style\.top = /);
  assert.match(css, /\[data-positioned="true"\][^}]*left:\s*clamp\(/s);
  assert.match(css, /\[data-positioned="true"\][^}]*top:\s*clamp\(/s);
});

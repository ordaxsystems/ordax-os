import test from 'node:test';
import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import { scrollDockFromWheel } from '../system/services/surface/dock-navigation.mjs';

const dock = () => ({ scrollWidth: 2000, clientWidth: 400, scrollLeft: 500 });
const wheel = (deltaX, deltaY, modifiers = {}) => ({
  deltaX, deltaY, deltaMode: 0, ...modifiers,
  prevented: false, preventDefault() { this.prevented = true; },
});

test('trackpad inertia stream moves the dock 1:1 with no amplification or smoothing', () => {
  const target = dock();
  const stream = [120, 90, 64, 42, 26, 15, 8, 4];
  for (const delta of stream) {
    const event = wheel(delta, 0);
    assert.equal(scrollDockFromWheel(event, target), true);
    assert.equal(event.prevented, true);
  }
  assert.equal(target.scrollLeft, 500 + stream.reduce((sum, delta) => sum + delta, 0));
});

test('natural-scroll direction is preserved: delta sign is never inverted on either axis', () => {
  for (const [deltaX, deltaY, expected] of [[-80, 10, 420], [80, -10, 580], [5, -80, 420], [5, 80, 580]]) {
    const target = dock();
    assert.equal(scrollDockFromWheel(wheel(deltaX, deltaY), target), true);
    assert.equal(target.scrollLeft, expected);
  }
});

test('pinch (ctrl/meta wheel) and momentum at the edge are never trapped by the dock', () => {
  for (const modifiers of [{ ctrlKey: true }, { metaKey: true }]) {
    const target = dock();
    const pinch = wheel(0, -60, modifiers);
    assert.equal(scrollDockFromWheel(pinch, target), false);
    assert.equal(pinch.prevented, false);
    assert.equal(target.scrollLeft, 500);
  }
  const atEdge = { scrollWidth: 900, clientWidth: 400, scrollLeft: 500 };
  const momentum = wheel(30, 2);
  assert.equal(scrollDockFromWheel(momentum, atEdge), false);
  assert.equal(momentum.prevented, false);
});

test('inventory: two wheel listeners in one owner, no gesture handler, no smooth re-animation', async () => {
  const roots = ['system/surface/ui', 'system/surface/workspace'];
  const files = [];
  const walk = async (dir) => {
    for (const entry of await readdir(new URL(`../${dir}/`, import.meta.url), { withFileTypes: true })) {
      const path = `${dir}/${entry.name}`;
      if (entry.isDirectory()) await walk(path);
      else if (/\.(mjs|js|ts|tsx|css)$/.test(entry.name)) files.push(path);
    }
  };
  for (const root of roots) await walk(root);
  assert.ok(files.length > 100, 'inventory covers the Surface');

  const wheelListeners = [];
  for (const file of files) {
    const source = await readFile(new URL(`../${file}`, import.meta.url), 'utf8');
    assert.doesNotMatch(source, /gesturestart|gesturechange|GestureEvent/,
      `${file} must not claim trackpad gestures the platform owns`);
    assert.doesNotMatch(source, /scroll-behavior\s*:\s*smooth|behavior\s*:\s*['"]smooth['"]/,
      `${file} must not re-animate native trackpad inertia`);
    for (const match of source.matchAll(/addEventListener\(['"]wheel['"]/g)) {
      wheelListeners.push(file);
      assert.match(source, /scrollDockFromWheel/, `${file} delegates wheel to the shared dock owner`);
    }
  }
  assert.equal(wheelListeners.length, 2, 'exactly the Native and Web dock listeners');

  const meridian = await readFile(new URL('../system/surface/ui/meridian.css', import.meta.url), 'utf8');
  assert.match(meridian, /meridian-native-dock[^}]*overscroll-behavior-inline:\s*contain/,
    'dock contains inline overscroll so a swipe does not chain into browser navigation');
  assert.match(meridian, /meridian-native-dock[^}]*touch-action:[^;}]*pan-x/,
    'dock keeps horizontal panning for two-finger trackpad scroll');
});

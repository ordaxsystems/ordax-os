import test from 'node:test';
import assert from 'node:assert/strict';
import { readdir, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { scrollDockFromWheel } from '../system/services/surface/dock-navigation.mjs';

const wheel = (deltaX, deltaY, deltaMode = 0, modifiers = {}) => ({
  deltaX, deltaY, deltaMode, ...modifiers,
  prevented: false,
  preventDefault() { this.prevented = true; },
});
const dock = (scrollLeft = 0) => ({ scrollWidth: 900, clientWidth: 360, scrollLeft });

test('precision sub-pixel wheel deltas accumulate in the dock instead of chaining to the page', () => {
  const target = dock();
  for (let index = 0; index < 10; index += 1) {
    const event = wheel(0, 0.3);
    assert.equal(scrollDockFromWheel(event, target), true);
    assert.equal(event.prevented, true);
  }
  assert.ok(Math.abs(target.scrollLeft - 3) < 1e-9);

  const horizontal = dock();
  assert.equal(scrollDockFromWheel(wheel(0.3, 0), horizontal), true);
  assert.equal(horizontal.scrollLeft, 0.3);

  // The last fraction of a pixel at the edge is still consumed; only a dock
  // already at the edge lets the next event through to the page.
  const edge = dock(539.7);
  assert.equal(scrollDockFromWheel(wheel(0, 120), edge), true);
  assert.equal(edge.scrollLeft, 540);
  const beyond = wheel(0, 120);
  assert.equal(scrollDockFromWheel(beyond, edge), false);
  assert.equal(beyond.prevented, false);
});

test('a substantial horizontal component against the vertical one keeps its direction', () => {
  const left = dock(200);
  assert.equal(scrollDockFromWheel(wheel(-80, 100), left), true);
  assert.equal(left.scrollLeft, 120);

  const right = dock(200);
  assert.equal(scrollDockFromWheel(wheel(80, -100), right), true);
  assert.equal(right.scrollLeft, 280);

  // Same-sign diagonals and negligible horizontal noise keep the dominant axis.
  const diagonal = dock(200);
  assert.equal(scrollDockFromWheel(wheel(60, 80), diagonal), true);
  assert.equal(diagonal.scrollLeft, 280);
  const noisy = dock(200);
  assert.equal(scrollDockFromWheel(wheel(-1, 120), noisy), true);
  assert.equal(noisy.scrollLeft, 320);
});

test('pinch zoom is never consumed and line/page deltas keep their speed', () => {
  for (const modifiers of [{ ctrlKey: true }, { metaKey: true }, { altKey: true }]) {
    const target = dock();
    const event = wheel(0, 120, 0, modifiers);
    assert.equal(scrollDockFromWheel(event, target), false);
    assert.equal(event.prevented, false);
    assert.equal(target.scrollLeft, 0);
  }

  const line = dock();
  assert.equal(scrollDockFromWheel(wheel(0, 3, 1), line), true);
  assert.equal(line.scrollLeft, 48);
  const page = dock();
  assert.equal(scrollDockFromWheel(wheel(0, 1, 2), page), true);
  assert.equal(page.scrollLeft, 360);
  const shift = dock();
  assert.equal(scrollDockFromWheel(wheel(0, 120, 0, { shiftKey: true }), shift), true);
  assert.equal(shift.scrollLeft, 120);
});

test('wheel mapping fails closed on unusable geometry and every wheel listener uses the shared owner', async () => {
  for (const target of [
    { scrollWidth: Number.NaN, clientWidth: 360, scrollLeft: 10 },
    { scrollWidth: 900, clientWidth: Number.NaN, scrollLeft: 10 },
    { scrollWidth: 900, clientWidth: 360, scrollLeft: Number.NaN },
    { scrollWidth: 300, clientWidth: 300, scrollLeft: 0 },
  ]) {
    const event = wheel(0, 120);
    assert.equal(scrollDockFromWheel(event, target), false);
    assert.equal(event.prevented, false);
  }
  const nanDelta = dock();
  assert.equal(scrollDockFromWheel(wheel(Number.NaN, 120), nanDelta), true);
  assert.equal(nanDelta.scrollLeft, 120);

  // Executable inventory: the only wheel listeners in the Surface are the
  // Native and Web docks, both delegating to the shared owner above.
  const roots = ['system/surface/ui', 'system/surface/workspace'];
  const listeners = [];
  for (const root of roots) {
    const entries = await readdir(new URL(`../${root}`, import.meta.url), { recursive: true });
    for (const entry of entries) {
      if (!/\.(mjs|js|tsx|ts)$/.test(entry)) continue;
      const source = await readFile(new URL(`../${join(root, entry)}`, import.meta.url), 'utf8');
      for (const match of source.matchAll(/addEventListener\(\s*['"]wheel['"]/g)) {
        listeners.push(`${join(root, entry)}:${match.index}`);
        assert.match(source, /scrollDockFromWheel/,
          `${join(root, entry)} delegates wheel handling to the shared dock owner`);
      }
    }
  }
  assert.equal(listeners.length, 2, `expected the Native and Web dock wheel listeners, found ${listeners}`);
});

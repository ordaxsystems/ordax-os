import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createMeridianContextStateCache } from '../system/surface/ui/meridian-home-context.mjs';
import { deriveAuthorizedSpaces } from '../system/services/spaces/authorized-view.mjs';

const read = (path) => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const identity = { state: 'signed-in', subjectId: 'subject-a' };
const spaceA = { id: 'a', name: 'A', kind: 'work', state: 'active', ownerId: 'subject-a' };
const spaceB = { id: 'b', name: 'B', kind: 'work', state: 'active', ownerId: 'subject-a' };

test('switching Space preserves each Space presentation and returning restores it', () => {
  const cache = createMeridianContextStateCache();
  const initial = { windows: [], view: 'central' };
  const layoutA = { windows: [{ title: 'Conta' }], view: 'desktop' };
  const layoutB = { windows: [{ title: 'Loja' }], view: 'central' };
  assert.equal(cache.read(identity, spaceA, initial), initial);
  cache.write(identity, spaceA, layoutA);
  assert.equal(cache.read(identity, spaceB, initial), initial, 'other Space starts from its own layout');
  cache.write(identity, spaceB, layoutB);
  assert.equal(cache.read(identity, spaceA, initial), layoutA, 'returning restores Space A windows');
  assert.equal(cache.read(identity, null, initial), initial, 'no-Space context is its own scope');
});

test('a different subject or sign-out owns no cached Space layout', () => {
  const cache = createMeridianContextStateCache();
  const initial = { windows: [] };
  cache.write(identity, spaceA, { windows: [{ title: 'Conta' }] });
  const other = { state: 'signed-in', subjectId: 'subject-b' };
  assert.equal(cache.read(other, spaceA, initial), initial);
  cache.write(other, spaceA, { windows: [{ title: 'Loja' }] });
  assert.equal(cache.read(identity, spaceA, initial), initial, 'previous subject layout was dropped');
  cache.write(identity, spaceA, { windows: [{ title: 'Conta' }] });
  assert.equal(cache.read({ state: 'signed-out' }, spaceA, initial), initial);
  assert.equal(cache.read(identity, spaceA, initial), initial, 'sign-out dropped the cache');
});

test('deleted or archived selected Space is never the active indicator', () => {
  const selection = { state: 'selected', subjectId: 'subject-a', selectedSpace: spaceA };
  for (const spaces of [[spaceB], [{ ...spaceA, state: 'archived' }], []]) {
    const view = deriveAuthorizedSpaces(identity, { state: 'ready', spaces }, selection);
    assert.equal(view.activeSpace, null);
  }
});

test('Central restores cached layout and lands focus visibly after a switch', () => {
  const central = read('system/surface/workspace/components/central/central.tsx');
  assert.match(central, /createMeridianContextStateCache/);
  assert.match(central, /initialPresentation=\{cache\.read\(identity, authorized\.activeSpace, initialPresentation\)\}/);
  assert.match(central, /useReducer\(desktopReducer, initialPresentation\.windows\)/);
  assert.match(central, /document\.activeElement !== document\.body/);
  assert.match(central, /data-home-space-picker-select/);
  const picker = read('system/surface/workspace/components/central/home-space-picker.tsx');
  assert.match(picker, /data-home-space-picker-select=""/);
  const switcher = read('system/surface/ui/space-switcher-controls.mjs');
  assert.match(switcher, /selectionPort\.select\(match\.id\);\s+selectionFailed = false;\s+close\(true\);/,
    'native switch returns focus to the stable trigger');
});

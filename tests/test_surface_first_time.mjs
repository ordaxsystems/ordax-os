import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

test('home space picker empty state names the next step, not a dead select', () => {
  const picker = read('system/surface/workspace/components/central/home-space-picker.tsx');
  assert.match(picker, /choices\.length === 0[\s\S]*shell\.home\.spacePicker\.empty/);
  assert.match(picker, /shell\.home\.spacePicker\.emptyDetail/);
  assert.match(picker, /shell\.home\.spacePicker\.consult/);
});

test('example and demo surfaces stay labeled where they render', () => {
  const journeys = read('system/surface/ui/journeys/settings-mount.mjs');
  assert.match(journeys, /meridian\.text\.0650/); // example journeys + real controls below
  assert.match(journeys, /meridian\.text\.0648/); // Example · no device operations
  const intelligence = read('system/surface/workspace/components/intelligence/surface.tsx');
  assert.match(intelligence, /web\.aura\.surface\.compact\.foot/); // Simulation · AI not connected
  assert.match(intelligence, /web\.aura\.surface\.demoCommands\.title/); // Demo commands
  const home = read('system/surface/workspace/components/central/meridian-home.tsx');
  assert.match(home, /webHome\.projects\.emptyDetail/);
  const store = read('system/surface/workspace/components/store/presentation/app.js');
  assert.match(store, /Exemplo de apresentação/);
  assert.match(store, /dados desta página são demonstrativos/);
});

test('first-time rule is documented', () => {
  assert.match(read('system/surface/README.md'), /## First-time rule/);
});

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import * as colorPalette from '../system/services/preferences/color-palette.mjs';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');

function fakeElement() {
  const attributes = new Map();
  return {
    attributes,
    getAttribute: (name) => attributes.get(name) ?? null,
    setAttribute: (name, value) => attributes.set(name, String(value)),
    removeAttribute: (name) => attributes.delete(name),
  };
}

test('color appearance projects onto the document element for body-level overlays', () => {
  assert.equal(typeof colorPalette.applyColorAppearance, 'function',
    'color-palette owner must expose the shared document projection');
  const element = fakeElement();
  // Boot, lock, first-run and the settings-journey dialog are appended to
  // <body>, outside the Surface root: only the document element reaches them.
  colorPalette.applyColorAppearance(element, {
    'appearance.theme': 'dark',
    'surface.color-palette': 'standard',
  });
  assert.equal(element.getAttribute('data-theme'), 'dark');
  assert.equal(element.getAttribute('data-ordax-theme'), 'dark');
  assert.equal(element.getAttribute('data-ordax-palette'), 'standard');
  colorPalette.applyColorAppearance(element, {
    'appearance.theme': 'light',
    'surface.color-palette': 'native',
  });
  assert.equal(element.getAttribute('data-theme'), 'native');
  assert.equal(element.getAttribute('data-ordax-theme'), 'dark');
  assert.equal(element.getAttribute('data-ordax-palette'), 'native');
  colorPalette.applyColorAppearance(element, {
    'appearance.theme': 'light',
    'surface.color-palette': 'standard',
  });
  assert.equal(element.getAttribute('data-theme'), 'light');
  assert.equal(element.getAttribute('data-ordax-theme'), 'light');
});

test('every shell applies the theme to the document element, early and on switch', () => {
  const surface = read('system/surface/ui/surface.mjs');
  assert.match(surface, /applyColorAppearance\(documentElement, state\.preferences\)/,
    'Native render must project the theme onto <html>, not only the Surface root');
  assert.match(surface, /applyAccessibilityPreferences\(documentElement, state\.preferences\)/,
    'Native contrast/motion must reach body-level overlays too, via the validated owner');
  const provider = read('system/surface/workspace/components/central/preferences-context.tsx');
  assert.match(provider, /applyColorAppearance\(root, snapshot\)/,
    'Web provider must use the same projection owner');
  const webMain = read('system/composition/web/main.tsx');
  assert.match(webMain, /applyColorAppearance\(document\.documentElement, preferences\.getSnapshot\(\)\)/,
    'Web boot screen must not flash the default theme before the workspace mounts');
  const nativeMain = read('system/composition/native/main.mjs');
  assert.match(nativeMain, /applyColorAppearance\(document\.documentElement,/,
    'Native boot/lock/first-run must receive the persisted theme once the store resolves');
  // The journey dialog reads the document element; that read is only correct
  // while every shell projects there.
  const journey = read('system/surface/ui/journeys/settings-mount.mjs');
  assert.match(journey, /doc\.documentElement\.getAttribute\('data-ordax-theme'\)/);
});

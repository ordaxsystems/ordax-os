import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createPreferenceRuntime } from '../system/services/preferences/runtime.mjs';
import { resolveColorAppearance, selectColorTheme } from '../system/services/preferences/color-palette.mjs';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');

function countingRuntime(seed = {}) {
  const saves = [];
  const runtime = createPreferenceRuntime({
    schema: 'ordax.preference-store/1',
    load: () => ({ ...seed }),
    save: snapshot => { saves.push({ ...snapshot }); return true; },
  });
  return { runtime, saves };
}

test('every color choice is one save and one notification round', () => {
  for (const from of ['light', 'dark', 'native']) {
    for (const to of ['light', 'dark', 'native']) {
      const { runtime, saves } = countingRuntime();
      selectColorTheme(runtime, from);
      saves.length = 0;
      let notifications = 0;
      const unsubscribe = runtime.subscribe(() => { notifications += 1; });
      notifications = 0;
      selectColorTheme(runtime, to);
      unsubscribe();
      assert.equal(resolveColorAppearance(runtime.getSnapshot()).colorTheme, to, `${from} -> ${to}`);
      assert.ok(saves.length <= 1, `${from} -> ${to} saved ${saves.length} times`);
      assert.ok(notifications <= 1, `${from} -> ${to} notified ${notifications} times`);
      if (saves.length === 1) {
        assert.equal(resolveColorAppearance(saves[0]).colorTheme, to, `${from} -> ${to} persisted half a choice`);
      }
      runtime.dispose();
    }
  }
});

test('a failed save never persists half a color choice', () => {
  let attempts = 0;
  const persisted = [];
  const runtime = createPreferenceRuntime({
    schema: 'ordax.preference-store/1',
    load: () => ({ 'appearance.theme': 'dark', 'surface.color-palette': 'native' }),
    save: snapshot => { attempts += 1; if (attempts === 1) return false; persisted.push({ ...snapshot }); return true; },
  });
  selectColorTheme(runtime, 'light');
  assert.equal(attempts, 1);
  assert.equal(persisted.length, 0);
  assert.equal(runtime.getPersistenceSnapshot(), 'session-only');
  assert.equal(resolveColorAppearance(runtime.getSnapshot()).colorTheme, 'light');
  runtime.dispose();
});

test('an invalid batch entry leaves the snapshot untouched', () => {
  const { runtime, saves } = countingRuntime();
  const before = runtime.getSnapshot();
  assert.throws(() => runtime.setMany([
    ['appearance.theme', 'dark'],
    ['surface.color-palette', 'sepia'],
  ]), TypeError);
  assert.equal(runtime.getSnapshot(), before);
  assert.equal(saves.length, 0);
  assert.throws(() => selectColorTheme(runtime, 'sepia'), /Unsupported/);
  assert.equal(runtime.getSnapshot(), before);
  runtime.dispose();
});

test('color options are an exclusive radio choice in both owners', () => {
  const native = read('../system/surface/ui/settings-overview-controls.mjs');
  const kit = read('../system/surface/ui/page-kit.mjs');
  assert.match(native, /radio: theme/);
  assert.match(kit, /setAttribute\("role", radio \? "radiogroup" : "group"\)/);
  assert.match(kit, /element\.setAttribute\("role", "radio"\)/);
  assert.match(kit, /element\.setAttribute\("aria-checked", String\(selected\)\)/);
  assert.match(kit, /element\.tabIndex = selected \? 0 : -1/);
  assert.match(native, /ArrowRight/);
  const central = read('../system/surface/workspace/components/central/settings.tsx');
  assert.match(central, /role="radiogroup" aria-label=\{t\('web\.settings\.appearance\.materialAria'\)\}/);
  assert.match(central, /role="radio" aria-checked=\{colorTheme===option\.value\}/);
  assert.doesNotMatch(central, /aria-pressed=\{colorTheme===option\.value\}/);
  const css = read('../system/surface/ui/journeys/settings.css');
  assert.match(css, /\.wm-material-option\[aria-checked=true\]/);
  const surface = read('../system/surface/ui/surface.mjs');
  assert.match(surface, /selectColorTheme\(preferences, nextScheme\)/);
  assert.doesNotMatch(surface, /COLOR_PALETTE_PREFERENCE_ID/);
  const readme = read('../system/surface/README.md');
  assert.match(readme, /## Color choice rule/);
});

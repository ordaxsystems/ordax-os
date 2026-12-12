import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { appearancePreference } from '../system/services/preferences/appearance.mjs';
import {
  COLOR_THEME_OPTIONS,
  resolveColorAppearance,
  selectColorTheme,
} from '../system/services/preferences/color-palette.mjs';

const ROOT = fileURLToPath(new URL('..', import.meta.url));

function walk(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? walk(path) : [path];
  });
}

test('theme choice is explicit: Claro, Escuro or OrdaX USB, never a system promise', () => {
  assert.deepEqual(appearancePreference.options.map((option) => option.value), ['light', 'dark']);
  assert.equal(appearancePreference.defaultValue, 'light');
  assert.deepEqual(COLOR_THEME_OPTIONS.map((option) => option.value), ['light', 'dark', 'native']);
  assert.throws(() => appearancePreference.validate('system'), /Unsupported appearance theme/);
  assert.throws(() => appearancePreference.validate('auto'), /Unsupported appearance theme/);
  let writes = 0;
  assert.throws(
    () => selectColorTheme({ set: () => { writes++; } }, 'system'),
    /Unsupported Surface color theme/,
  );
  assert.equal(writes, 0, 'an unpromised system choice fails closed before any write');
});

test('changing the system scheme cannot override or relabel the saved choice', () => {
  // The resolver takes no system input: the same snapshot resolves identically
  // before and after a host light/dark change, so the selected option in
  // Settings always names the scheme actually projected.
  for (const [snapshot, expected] of [
    [{ 'appearance.theme': 'light', 'surface.color-palette': 'standard' }, { colorTheme: 'light', scheme: 'light' }],
    [{ 'appearance.theme': 'dark', 'surface.color-palette': 'standard' }, { colorTheme: 'dark', scheme: 'dark' }],
    [{ 'appearance.theme': 'light', 'surface.color-palette': 'native' }, { colorTheme: 'native', scheme: 'dark' }],
  ]) {
    let systemScheme = 'dark';
    const before = resolveColorAppearance(snapshot);
    systemScheme = 'light';
    const after = resolveColorAppearance(snapshot);
    assert.equal(systemScheme, 'light');
    assert.deepEqual(before, expected);
    assert.deepEqual(after, expected);
  }
});

test('inventory: no Surface owner consumes the system color scheme', () => {
  const roots = [
    'system/surface/ui',
    'system/surface/workspace',
    'system/composition',
    'system/services/preferences',
  ];
  const files = roots.flatMap((root) => walk(join(ROOT, root)))
    .filter((path) => /\.(?:mjs|js|ts|tsx|css|html)$/.test(path));
  assert.ok(files.length > 150, `inventory covers the Surface (${files.length} files)`);
  const systemSchemeConsumers = [];
  const matchMediaQueries = [];
  for (const path of files) {
    const source = readFileSync(path, 'utf8');
    if (source.includes('prefers-color-scheme')) systemSchemeConsumers.push(path);
    // Any quote style: a double-quoted query (motion-preference.mjs) once
    // escaped this inventory, which then reported reduced-motion missing
    // and would have missed a double-quoted prefers-color-scheme consumer.
    for (const match of source.matchAll(/matchMedia\s*(?:\?\.)?\s*\(\s*(['"`])((?:(?!\1).)+)\1\s*\)/g)) {
      matchMediaQueries.push(match[2]);
    }
  }
  assert.deepEqual(systemSchemeConsumers, [], 'no owner may silently follow the system scheme');
  assert.deepEqual(
    [...new Set(matchMediaQueries)].sort(),
    ['(pointer: coarse)', '(prefers-reduced-motion: reduce)'],
    'matchMedia stays with pointer and reduced-motion, never theme',
  );
});

test('inventory: Settings presents exactly the three explicit options in every locale', () => {
  const settings = readFileSync(join(ROOT, 'system/surface/ui/settings-overview-controls.mjs'), 'utf8');
  const presentation = settings.match(/"appearance\.theme": Object\.freeze\(\{([\s\S]*?)\n  \}\),/);
  assert.ok(presentation, 'appearance presentation block exists');
  assert.deepEqual(
    [...presentation[1].matchAll(/^\s{6}(\w+): Object\.freeze\(\{/gm)].map((match) => match[1]),
    ['light', 'dark', 'native'],
  );
  const catalogs = [
    'system/services/i18n/catalog/settings.mjs',
    'system/services/i18n/catalog/settings-preference-locales.mjs',
  ].map((path) => readFileSync(join(ROOT, path), 'utf8')).join('\n');
  const optionKeys = [...catalogs.matchAll(/"settings\.preference\.appearance\.option\.(\w+)(?:\.description)?":/g)]
    .map((match) => match[1]);
  assert.deepEqual([...new Set(optionKeys)].sort(), ['dark', 'light', 'native']);
  assert.equal(optionKeys.length, 30, 'label + description for 3 options in 5 locales');
  for (const host of ['native', 'web']) {
    const html = readFileSync(join(ROOT, `system/composition/${host}/index.html`), 'utf8');
    assert.match(html, /<meta name="color-scheme" content="light dark"\s*\/?>/,
      `${host} declares support for both explicit schemes, not system following`);
  }
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import {
  HOME_SHORTCUTS,
  HOME_SHORTCUTS_PREFERENCE_ID as id,
  homeShortcutsPreference,
  readFavoriteShortcutIds,
  setFavoriteShortcutValue,
} from '../system/services/preferences/home-shortcuts.mjs';
import { listPreferenceDefinitions } from '../system/services/preferences/catalog.mjs';
import { recoverPreferenceSnapshot } from '../system/services/preferences/catalog.mjs';

const root = new URL('..', import.meta.url).pathname;

function walk(dir) {
  return readdirSync(dir).flatMap(name => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

test('unchecking every offered favorite reaches the empty selection', () => {
  let value = homeShortcutsPreference.defaultValue;
  for (const shortcut of HOME_SHORTCUTS) {
    value = setFavoriteShortcutValue(value, shortcut.id, false);
  }
  assert.equal(value, '');
  assert.deepEqual(readFavoriteShortcutIds(value), []);
  // Aura is never offered, so it can never linger as an invisible selection.
  assert.equal(HOME_SHORTCUTS.some(shortcut => shortcut.id === 'intelligence'), false);
  assert.throws(() => setFavoriteShortcutValue('', 'intelligence', true), TypeError);
});

test('legacy stored values carrying Aura canonicalize without losing other choices', () => {
  assert.equal(homeShortcutsPreference.validate('files,intelligence,store'), 'files,store');
  assert.equal(homeShortcutsPreference.validate('intelligence'), '');
  const snapshot = recoverPreferenceSnapshot({ [id]: 'intelligence,terminal', 'appearance.theme': 'dark' });
  assert.equal(snapshot[id], 'terminal');
  assert.equal(snapshot['appearance.theme'], 'dark');
  for (const value of ['intelligence,intelligence', 'files,unknown']) {
    assert.throws(() => homeShortcutsPreference.validate(value), TypeError);
  }
});

test('keyboard shortcuts stay fixed: no rebind port, preference or promise', () => {
  const files = [
    ...walk(join(root, 'system/surface/ui')),
    ...walk(join(root, 'system/surface/workspace')),
  ];
  const offenders = files.filter(path =>
    /rebind|keybinding|hotkey|customiz\w*\s+(keyboard\s+)?shortcut|shortcut\w*\s+customiz/i
      .test(readFileSync(path, 'utf8')));
  assert.deepEqual(offenders, []);
  // The only shortcut preference is the favorite-shortcut selection.
  assert.deepEqual(
    listPreferenceDefinitions().map(definition => definition.id)
      .filter(preferenceId => /shortcut|keyboard|keybinding/.test(preferenceId)),
    [id],
  );
  // Settings has no keyboard-shortcuts section to promise customization.
  const sectionsOwner = [
    'system/surface/ui/settings-sections.mjs',
    'system/surface/ui/settings-overview-controls.mjs',
  ].find(path => existsSync(join(root, path)));
  const sections = readFileSync(join(root, sectionsOwner), 'utf8');
  assert.equal(/id:\s*["'](keyboard|shortcuts)["']/.test(sections), false);
});

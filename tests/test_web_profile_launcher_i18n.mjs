import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { translateSurfaceMessage, loadSurfaceLocale } from '../system/services/i18n/surface.mjs';
await Promise.all(['es-ES','de-DE','fr-FR'].map((l) => loadSurfaceLocale(l)));
import {
  WEB_PROFILE_LAUNCHER_SOURCE_MESSAGES,
  WEB_PROFILE_LAUNCHER_ENGLISH_MESSAGES,
} from '../system/services/i18n/catalog/web-profile-launcher.mjs';
import {
  WEB_PROFILE_LAUNCHER_SPANISH_MESSAGES,
  WEB_PROFILE_LAUNCHER_GERMAN_MESSAGES,
  WEB_PROFILE_LAUNCHER_FRENCH_MESSAGES,
} from '../system/services/i18n/catalog/web-profile-launcher-locales.mjs';

const read = path => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const TABLES = {
  'pt-BR': WEB_PROFILE_LAUNCHER_SOURCE_MESSAGES,
  'en-US': WEB_PROFILE_LAUNCHER_ENGLISH_MESSAGES,
  'es-ES': WEB_PROFILE_LAUNCHER_SPANISH_MESSAGES,
  'de-DE': WEB_PROFILE_LAUNCHER_GERMAN_MESSAGES,
  'fr-FR': WEB_PROFILE_LAUNCHER_FRENCH_MESSAGES,
};

test('profile, space-apps, launcher and page copy is exact in every locale', () => {
  const keys = Object.keys(WEB_PROFILE_LAUNCHER_SOURCE_MESSAGES).sort();
  assert.ok(keys.length >= 54, `expected the full label set, got ${keys.length}`);
  for (const [locale, table] of Object.entries(TABLES)) {
    assert.deepEqual(Object.keys(table).sort(), keys, locale);
    for (const key of keys) {
      assert.equal(typeof table[key], 'string', `${locale} ${key}`);
      assert.ok(table[key].trim(), `${locale} ${key} empty`);
      // Placeholder parity: interpolation must not drop or invent values.
      const placeholders = value => [...value.matchAll(/\{(\w+)\}/g)].map(m => m[1]).sort();
      assert.deepEqual(placeholders(table[key]), placeholders(WEB_PROFILE_LAUNCHER_SOURCE_MESSAGES[key]),
        `${locale} ${key} placeholders`);
    }
  }
});

test('headings and aria labels resolve per locale, not hardcoded Portuguese', () => {
  assert.equal(translateSurfaceMessage('pt-BR', 'webLauncher.title'), 'Recursos do ambiente');
  assert.equal(translateSurfaceMessage('en-US', 'webLauncher.title'), 'Environment resources');
  assert.equal(translateSurfaceMessage('en-US', 'account.section.profiles.title'), 'Professional profiles');
  assert.equal(translateSurfaceMessage('en-US', 'webSpaceApps.title'), 'Space applications');
  assert.equal(translateSurfaceMessage('en-US', 'webPages.pageAria', { name: 'Projects' }), 'Projects page');
  assert.equal(translateSurfaceMessage('pt-BR', 'webPages.pageAria', { name: 'Projetos' }), 'Página Projetos');
  assert.match(translateSurfaceMessage('de-DE', 'webProfile.count', { visible: 2, total: 5 }), /2.*5/);
  assert.notEqual(translateSurfaceMessage('fr-FR', 'webLauncher.searchAria'),
    translateSurfaceMessage('pt-BR', 'webLauncher.searchAria'));
});

test('components read copy through the catalog and search in the active locale', () => {
  const files = {
    'system/surface/workspace/components/central/profile-catalog.tsx': 'webProfile.',
    'system/surface/workspace/components/central/space-profile-apps.tsx': 'webSpaceApps.',
    'system/surface/workspace/components/web/launcher.tsx': 'webLauncher.',
    'system/surface/workspace/components/web/pages.tsx': 'webPages.',
  };
  for (const [path, prefix] of Object.entries(files)) {
    const source = read(path);
    assert.match(source, /useWebI18n/, path);
    assert.ok(source.includes(prefix), `${path} uses ${prefix}*`);
    assert.doesNotMatch(source, /toLocaleLowerCase\('pt-BR'\)/, `${path} search locale`);
    // No accented hardcoded copy left in JSX text/attributes.
    assert.doesNotMatch(source, /[À-ÿ]/, `${path} hardcoded accented copy`);
  }
});

test('translator falls back to source locale outside the preferences composition', () => {
  // Canonical preview and SSR tests render these panels without
  // WebPreferencesProvider; the hook must not throw there.
  const context = read('system/surface/workspace/components/central/preferences-context.tsx');
  assert.match(context, /export function useWebI18n/);
  assert.match(context, /port\?\.subscribe \?\? \(\(\) => \(\) => \{\}\)/);
  assert.doesNotMatch(context.match(/export function useWebI18n[\s\S]*?(?=\n\}|$)/)?.[0] ?? '',
    /throw new Error/);
});

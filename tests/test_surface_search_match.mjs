import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { foldSearchText, matchesSearchQuery } from '../system/services/surface/search-match.mjs';
import { filterStoreEntries } from '../system/surface/ui/store-overview-controls.mjs';
import { searchCatalog } from '../system/surface/workspace/lib/store/catalog.mjs';
import { filterSpaces } from '../system/surface/ui/spaces/presentation/view.mjs';

test('shared search rule folds accents and case in the given locale', () => {
  assert.equal(foldSearchText('  Configurações  '), 'configuracoes');
  assert.equal(matchesSearchQuery('Espaços', 'espacos'), true);
  assert.equal(matchesSearchQuery('ESPAÇOS', 'espaços'), true);
  assert.equal(matchesSearchQuery('Straße', 'STRASSE', 'de-DE'), false);
});

test('every query token must match, in any order, with any spacing', () => {
  assert.equal(matchesSearchQuery('Minha conta', 'conta minha'), true);
  assert.equal(matchesSearchQuery('Minha conta', 'minha  conta'), true);
  assert.equal(matchesSearchQuery('Minha conta', '  conta   minha  '), true);
  assert.equal(matchesSearchQuery('Minha conta', 'conta outra'), false);
  assert.equal(matchesSearchQuery('Minha conta', ''), true);
  assert.equal(matchesSearchQuery('Minha conta', '   '), true);
});

test('store, catalog and spaces searches share the token rule', () => {
  const entries = [
    { appId: 'files', title: 'Arquivos', state: 'installed' },
    { appId: 'settings', title: 'Configurações', state: 'installed' },
  ];
  assert.deepEqual(
    filterStoreEntries(entries, 'discover', 'files arquivos').map((e) => e.appId),
    ['files'],
  );
  assert.deepEqual(
    filterStoreEntries(entries, 'discover', 'configuracoes').map((e) => e.appId),
    ['settings'],
  );
  assert.deepEqual(searchCatalog('portugal portugues').map((i) => i.id), ['pt-pt']);
  assert.deepEqual(searchCatalog('sincronizacao arquivos').map((i) => i.id), ['dropbox']);
  const data = {
    spaces: [{
      id: 'a', name: 'Espaço Pessoal', description: 'Documentos da família',
      profile: 'Pessoal', dashboard: {},
    }],
  };
  assert.equal(filterSpaces(data, { spacesQuery: 'familia documentos' }).length, 1);
  assert.equal(filterSpaces(data, { spacesQuery: 'espaco' }).length, 1);
});

test('mounted search surfaces use the shared rule, not a local copy', async () => {
  const surfaces = [
    'system/surface/ui/surface.mjs',
    'system/surface/ui/space-switcher-controls.mjs',
    'system/surface/ui/store-overview-controls.mjs',
    'system/surface/ui/spaces/presentation/view.mjs',
    'system/surface/workspace/components/central/config.ts',
    'system/surface/workspace/components/central/desktop.tsx',
    'system/surface/workspace/lib/store/catalog.mjs',
  ];
  for (const path of surfaces) {
    const source = await readFile(new URL(`../${path}`, import.meta.url), 'utf8');
    assert.match(source, /search-match\.mjs/, `${path} must import the shared search rule`);
    assert.doesNotMatch(
      source, /\.normalize\(["']NFD["']\)/,
      `${path} must not keep a local accent-folding copy`,
    );
  }
});

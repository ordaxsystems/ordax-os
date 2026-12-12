import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { createSpacesView } from '../system/surface/ui/spaces/presentation/view.mjs';
import { createSpaceExamples } from '../system/surface/ui/spaces/presentation/examples.mjs';

const root = new URL('..', import.meta.url).pathname;
const read = p => readFileSync(join(root, p), 'utf8');

function walk(dir, out = []) {
  for (const name of readdirSync(join(root, dir))) {
    const rel = join(dir, name);
    if (statSync(join(root, rel)).isDirectory()) walk(rel, out);
    else if (/\.(mjs|js|tsx|ts)$/.test(name)) out.push(rel);
  }
  return out;
}

test('visible sort controls inventory: only Spaces toggle and Store select own a sort order', () => {
  const files = [...walk('system/surface/ui'), ...walk('system/surface/workspace')];
  const owners = files.filter(f => /spaces-sort|id="sort"|ui\.sort|spacesSort/.test(read(f)));
  assert.deepEqual(owners.sort(), [
    'system/surface/ui/spaces/presentation/mount.mjs',
    'system/surface/ui/spaces/presentation/view.mjs',
    'system/surface/workspace/components/store/presentation/app.js',
  ]);
  for (const f of files) assert.ok(!read(f).includes('aria-sort'), `${f}: no sortable table header may appear without this sweep`);
});

test('Spaces sort button names the current order in the active locale and the status announces it', () => {
  for (const [locale, label, visible] of [
    ['pt-BR', 'Ordenar espaços: Nome A–Z', 'Nome A–Z'],
    ['en-US', 'Sort spaces: Name A–Z', 'Name A–Z'],
    ['es-ES', 'Ordenar Spaces: Nombre A–Z', 'Nombre A–Z'],
    ['de-DE', 'Spaces sortieren: Name A–Z', 'Name A–Z'],
    ['fr-FR', 'Trier les Spaces : Nom A–Z', 'Nom A–Z'],
  ]) {
    const { spacesView } = createSpacesView(locale);
    const { spaceExamples } = createSpaceExamples(locale);
    const html = spacesView(
      { spaces: spaceExamples, activeSpace: spaceExamples[0].id },
      { spacesQuery: '', spacesCategory: '', spacesSort: 'name', spaceFavorites: {} },
    );
    assert.ok(html.includes(`aria-label="${label}"`), `${locale}: aria-label must be localized, got ${html.match(/data-action="spaces-sort"[^>]*/)?.[0]}`);
    assert.ok(!html.includes(': nome"') && !html.includes(': recentes"'), `${locale}: no hardcoded Portuguese sort word`);
    const status = html.match(/md-spaces-result[^>]*>(.*?)<\/p>/s)?.[1] ?? '';
    assert.ok(status.includes(label), `${locale}: role=status must announce the order, got "${status}"`);
    assert.ok(html.includes(`> ${visible}</button>`) || html.includes(visible), `${locale}: visible label stays`);
  }
});

test('Spaces ordering is deterministic on ties', () => {
  const view = read('system/surface/ui/spaces/presentation/view.mjs');
  assert.match(view, /a\.name\.localeCompare\(b\.name, locale\) \|\| String\(a\.id\)/);
  assert.match(view, /recent \?\? 100\) - \(b\.dashboard\?\.recent \?\? 100\) \|\| a\.name\.localeCompare/);
});

test('Store sort is visible wherever it applies and the result status names the order', () => {
  const app = read('system/surface/workspace/components/store/presentation/app.js');
  // Providers/agents tabs apply sorted(values) too: the control must render there, not only on models.
  assert.ok(app.includes("}else controls+=`<div class=\"filter-selects\">${sortSelect()}</div>`;"),
    'providers/agents must show the sort control that orders them');
  assert.ok(app.includes('<p class="result-count" role="status">${values.length} recursos nesta seleção · ordenados por ${sortLabel()}</p>'));
  assert.ok(app.includes('<p class="result-count" role="status">${result.length} resultados · ordenados por ${sortLabel()}</p>'));
  // Deterministic ties; undated items stay last under "Mais recentes".
  assert.match(app, /a\.name\.localeCompare\(b\.name,locale,\{sensitivity:'base',numeric:true\}\)\|\|a\.id\.localeCompare\(b\.id\)/);
  assert.match(app, /\(b\.preview\.date\?\?''\)\.localeCompare\(a\.preview\.date\?\?''\)\|\|a\.name\.localeCompare/);
  const items = [{ id: 'z', name: 'Z', preview: {} }, { id: 'a', name: 'A', preview: { date: '2026-10-12' } }];
  const byDate = [...items].sort((x, y) => (y.preview.date ?? '').localeCompare(x.preview.date ?? ''));
  assert.equal(byDate[0].id, 'a', 'dated item precedes undated under Mais recentes');
});

import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createPreferencePersistence } from '../system/services/preferences/runtime.mjs';
import { PREFERENCE_STORE_SCHEMA } from '../system/contracts/preference-store.mjs';

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const settings = read('system/surface/workspace/components/central/settings.tsx');
const favorites = read('system/surface/workspace/components/central/favorite-shortcuts.tsx');
const nativeSettings = read('system/surface/ui/settings-overview-controls.mjs');
const readme = read('system/surface/README.md');

test('persistence owner exposes four distinct confirmation states', async () => {
  let resolveWrite;
  const persistence = createPreferencePersistence({
    schema: PREFERENCE_STORE_SCHEMA,
    load: () => ({}),
    save: () => new Promise((resolve) => { resolveWrite = resolve; }),
  });
  assert.equal(persistence.getSnapshot(), 'not-written');
  persistence.save({});
  assert.equal(persistence.getSnapshot(), 'pending');
  resolveWrite(true);
  await new Promise((resolve) => setTimeout(resolve, 0));
  assert.equal(persistence.getSnapshot(), 'saved');
  persistence.dispose();

  const refused = createPreferencePersistence({
    schema: PREFERENCE_STORE_SCHEMA,
    load: () => ({}),
    save: () => false,
  });
  refused.save({});
  assert.equal(refused.getSnapshot(), 'session-only');
  refused.dispose();
});

test('Web Settings claims saved only after the write is confirmed', () => {
  // Already fixed in the staged base, better than a local string: Web
  // Settings renders the shared persistence messages only for the three
  // non-neutral states, so not-written shows no status line at all and
  // pending can never read as saved.
  assert.match(settings, /\['pending','saved','session-only'\]\.includes\(persistence\)/);
  assert.match(settings, /t\(`settings\.preference\.persistence\.\$\{persistence\}`\)/);
  assert.doesNotMatch(settings, /Preferências salvas neste navegador/);
  const catalog = read('system/services/i18n/catalog/settings.mjs');
  assert.match(catalog, /"settings\.preference\.persistence\.pending": "Aplicado nesta sessão · aguardando confirmação/);
  assert.match(catalog, /"settings\.preference\.persistence\.saved": "Alterações confirmadas e salvas/);
  assert.match(catalog, /"settings\.preference\.persistence\.session-only": "Aplicado nesta sessão, mas a gravação no dispositivo não foi confirmada\."/);
});

test('favorite shortcuts mirror the same confirmation states', () => {
  assert.match(favorites, /persistence === 'session-only'/);
  assert.match(favorites, /persistence === 'saved' \? 'Alterações salvas neste navegador\.'/);
  assert.match(favorites, /persistence === 'pending' \? 'Aplicado nesta sessão · aguardando confirmação/);
  assert.match(favorites, /'As escolhas são salvas neste navegador ao marcar ou desmarcar\.'/);
});

test('native Settings and the README keep the success-state rule', () => {
  assert.match(nativeSettings, /\["pending", "saved", "session-only"\]\.includes\(persistence\)/);
  assert.match(nativeSettings, /settings\.preference\.persistence\.\$\{persistence\}/);
  assert.match(readme, /Success state rule/);
  assert.match(readme, /not-written.*pending.*saved.*session-only/s);
});

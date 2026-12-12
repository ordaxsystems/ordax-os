import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { translateSurfaceMessage, loadSurfaceLocale } from '../system/services/i18n/surface.mjs';
await Promise.all(['es-ES','de-DE','fr-FR'].map((l) => loadSurfaceLocale(l)));

const read = (path) => readFileSync(new URL(`../${path}`, import.meta.url), 'utf8');
const LOCALES = ['pt-BR', 'en-US', 'es-ES', 'de-DE', 'fr-FR'];

// Regression: the Web home Space picker and Store catalog summary rendered
// hardcoded pt-BR copy in every locale because they never consulted the
// regional locale preference or the Surface message catalog.
test('home space picker and catalog summary resolve copy through the catalog', () => {
  const picker = read('system/surface/workspace/components/central/home-space-picker.tsx');
  const summary = read('system/surface/workspace/components/store/catalog-summary.tsx');
  const labels = read('system/surface/workspace/components/store/app-status-labels.ts');
  for (const source of [picker, summary]) {
    assert.match(source, /useWebI18n/);
  }
  assert.match(summary, /storeAppStatusLabel\([^)]*, t\)/);
  assert.match(labels, /store\.state\./);
  // No user-facing pt-BR literal may return to these components.
  for (const literal of [
    'SEU CONTEXTO', 'Nenhum Space nesta conta', 'Gerenciar meus Spaces',
    'Sem conexão. Os aplicativos', 'Catálogo oficial indisponível',
    'Estado verificado dos aplicativos', 'Motivo do bloqueio', 'Na Loja:',
    'Estado indisponível', 'Disponível na Loja',
  ]) {
    assert.ok(!picker.includes(literal) && !summary.includes(literal) && !labels.includes(literal),
      `hardcoded copy returned: ${literal}`);
  }
});

test('picker and catalog copy is exact in every locale, not merely non-empty', () => {
  const expected = {
    'shell.home.spacePicker.label': {
      'pt-BR': 'SEU CONTEXTO', 'en-US': 'YOUR CONTEXT', 'es-ES': 'TU CONTEXTO',
      'de-DE': 'DEIN KONTEXT', 'fr-FR': 'VOTRE CONTEXTE',
    },
    'shell.home.spacePicker.choose': {
      'pt-BR': 'Escolher um Space', 'en-US': 'Choose a Space', 'es-ES': 'Elegir un Space',
      'de-DE': 'Space auswählen', 'fr-FR': 'Choisir un Space',
    },
    'store.catalogSummary.aria': {
      'pt-BR': 'Estado verificado dos aplicativos', 'en-US': 'Verified app status',
      'es-ES': 'Estado verificado de las aplicaciones',
      'de-DE': 'Geprüfter Status der Apps', 'fr-FR': 'État vérifié des applications',
    },
    'store.state.update-available': {
      'pt-BR': 'Atualização disponível', 'en-US': 'Update available',
      'es-ES': 'Actualización disponible', 'de-DE': 'Update verfügbar',
      'fr-FR': 'Mise à jour disponible',
    },
  };
  for (const [messageId, byLocale] of Object.entries(expected)) {
    for (const locale of LOCALES) {
      assert.equal(translateSurfaceMessage(locale, messageId), byLocale[locale],
        `${locale}/${messageId}`);
    }
  }
});

test('catalog summary interpolation and plural copy render per locale', () => {
  assert.equal(
    translateSurfaceMessage('pt-BR', 'store.catalogSummary.moreMany', { count: '3' }),
    'Mais 3 aplicativos no catálogo oficial. Consulte a Loja.');
  assert.equal(
    translateSurfaceMessage('en-US', 'store.catalogSummary.moreOne'),
    '1 more app in the official catalog. Check the Store.');
  assert.equal(
    translateSurfaceMessage('de-DE', 'store.catalogSummary.blockedReason', { reason: 'Signatur' }),
    'Grund für die Sperrung: Signatur');
  assert.equal(
    translateSurfaceMessage('fr-FR', 'store.catalogSummary.availableVersion', { version: '2.0' }),
    'Dans la boutique : 2.0');
});

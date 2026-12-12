import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { loadSurfaceLocale, translateSurfaceMessage } from '../system/services/i18n/surface.mjs';
await Promise.all(['es-ES','de-DE','fr-FR'].map((l)=>loadSurfaceLocale(l)));

const read = (path) => readFileSync(fileURLToPath(new URL(`../${path}`, import.meta.url)), 'utf8');
const navigation = read('system/surface/workspace/components/central/meridian-navigation.tsx');
const config = read('system/surface/workspace/components/central/config.ts');

test('web Meridian navigation labels resolve in every locale', () => {
  const expected = {
    'pt-BR': ['Espaços', 'Navegação e aplicativos', 'Ecossistema'],
    'en-US': ['Spaces', 'Navigation and apps', 'Ecosystem'],
    'es-ES': ['Espacios', 'Navegación y aplicaciones', 'Ecosistema'],
    'de-DE': ['Bereiche', 'Navigation und Apps', 'Ökosystem'],
    'fr-FR': ['Espaces', 'Navigation et applications', 'Écosystème'],
  };
  for (const [locale, [spaces, title, ecosystem]] of Object.entries(expected)) {
    assert.equal(translateSurfaceMessage(locale, 'shell.destination.spaces'), spaces);
    assert.equal(translateSurfaceMessage(locale, 'desktopShell.navTitle'), title);
    assert.equal(translateSurfaceMessage(locale, 'desktopShell.groupEcosystem'), ecosystem);
    assert.match(
      translateSurfaceMessage(locale, 'shell.nav.dockRestore', { app: 'X', state: 'Y' }),
      /X.*Y/,
    );
  }
});

test('web navigation presents localized labels without renaming window identity', () => {
  // Presentation goes through the catalog, keyed by messageId.
  assert.match(config, /messageId:railMessageIds\[item\.key\]/);
  assert.match(config, /messageId:'app\.settings\.title'/);
  assert.match(navigation, /destinationLabel\(item\)/);
  assert.match(navigation, /windowLabel\(window\.title\)/);
  // Identity stays canonical: opening and dispatching never use a label.
  assert.match(config, /target: 'Configurações'/);
  assert.match(navigation, /open\(item\.target\?\?item\.name\)/);
  assert.match(navigation, /dispatch\(\{type:window\.minimized\?'open':'focus',title:window\.title\}\)/);
  // Search matches both the canonical name and the localized label.
  assert.match(navigation, /name:item\.name\+' '\+destinationLabel\(item\)/);
});

test('web navigation has no hardcoded Portuguese presentation strings left', () => {
  for (const literal of [
    '>Ecossistema<', '>Mais destinos<', 'SEU SPACE', 'Escolher contexto',
    'Sessão do navegador', 'Contexto sob seu controle',
    '<DialogTitle>Aplicativos', 'Nenhum destino encontrado',
    'aria-label="Navegação', 'aria-label="Buscar', 'title="Buscar · Ctrl K"',
    "'Ativo'", "'Minimizado'", 'Restaurar janela', 'Estado do sistema: Web',
  ]) {
    assert.ok(!navigation.includes(literal), `hardcoded presentation remains: ${literal}`);
  }
});

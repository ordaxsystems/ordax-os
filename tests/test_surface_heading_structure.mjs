import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { createJourneyScenarios } from '../system/surface/ui/journeys/scenarios.mjs';
import { createSettingsJourneyCatalog } from '../system/surface/ui/journeys/settings-catalog.mjs';
import { createJourneyView } from '../system/surface/ui/journeys/view.mjs';
import { newStoryboard } from '../system/surface/ui/journeys/navigation.mjs';

const read = path => readFileSync(new URL(path, import.meta.url), 'utf8');
const headingLevels = html => [...html.matchAll(/<h([1-6])\b[^>]*?(?:aria-level="([1-6])")?[^>]*>/g)]
  .map(match => Number(match[2] ?? match[1]));

test('journey dialog headings descend from the panel title without level overrides', () => {
  const { storyboards, systemFixture } = createJourneyScenarios('pt-BR');
  const { settingsJourneyTopics } = createSettingsJourneyCatalog('pt-BR');
  const { journeyView } = createJourneyView('pt-BR');
  const data = { spaces: [], projects: [], files: [], devices: [], profiles: [], store: [], activeSpace: null };
  const ui = { windows: [], pendingDraftCount: 0, lab: { topics: settingsJourneyTopics, system: systemFixture } };
  for (const kind of ['identity', 'recovery', 'settings', 'update', 'storage', 'power']) {
    const definition = storyboards[kind];
    const state = newStoryboard(definition, kind === 'settings' ? 'network' : '');
    // settings-mount renders the panel title as h2 above the journey body.
    const levels = headingLevels(`<h2>${definition.label}</h2>${journeyView(kind, definition, state, data, ui)}`);
    assert.ok(levels.length >= 2, kind);
    for (let index = 1; index < levels.length; index += 1) {
      assert.ok(levels[index] <= levels[index - 1] + 1, `${kind}: ${levels.join('>')}`);
    }
    assert.ok(!levels.includes(1), `${kind}: dialog must not claim the page h1`);
  }
  assert.doesNotMatch(read('../system/surface/ui/journeys/view.mjs'), /aria-level/);
});

test('window titles are the h2 under the home h1 in every shell', () => {
  assert.match(read('../system/surface/ui/surface.mjs'), /element\("h2", "ordax-window-title-text"/);
  assert.match(read('../system/surface/workspace/components/central/window-layer.tsx'), /<h2 className="desktop-window-title-text"/);
  assert.match(read('../system/surface/workspace/components/web/window.tsx'), /<h2 className="web-window-title-text"/);
});

test('embedded surfaces do not claim a second h1 or a nested main', () => {
  const intelligence = read('../system/surface/workspace/components/intelligence/surface.tsx');
  assert.match(intelligence, /presentation === 'panel' \? <h2>OrdaX/);
  const settings = read('../system/surface/workspace/components/central/settings.tsx');
  assert.doesNotMatch(settings, /<h1[\s>]/);
  const storeApp = read('../system/surface/workspace/components/store/presentation/app.js');
  assert.match(storeApp, /const pageTitleTag=embedded\?'h2':'h1'/);
  assert.doesNotMatch(read('../system/surface/workspace/components/store/presentation/template.html'), /<main\b/);
});

test('repeated landmarks carry accessible names', () => {
  assert.match(read('../system/surface/workspace/components/web/shell.tsx'), /<aside className="web-sidebar" aria-label=/);
  assert.match(read('../system/surface/workspace/components/web/app-content.tsx'), /<nav className="web-studio-explorer" aria-label=/);
  assert.match(read('../system/surface/ui/journeys/view.mjs'), /<aside class="md-account-intro" aria-labelledby="md-account-intro-title">/);
  assert.match(read('../system/surface/workspace/components/store/presentation/app.js'), /<aside class="detail-sidebar" aria-labelledby="detail-sidebar-title">/);
});

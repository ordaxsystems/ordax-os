import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

// Color-only sweep: a state distinguished only by dot/border/link color must
// also be reachable as text (accessible name, adjacent copy or underline).
const read = (path) => readFile(new URL(`../${path}`, import.meta.url), 'utf8');

test('web dock state is in the accessible name, not only in the dot color', async () => {
  const shell = await read('system/surface/workspace/components/web/shell.tsx');
  assert.match(shell, /const dockState = t\(!win \? 'shell\.nav\.dockState\.pinned'/);
  assert.match(shell, /aria-label=\{dockLabel\}/);
  assert.match(shell, /aria-current=\{active === id \? 'true' : undefined\}/);
  assert.doesNotMatch(shell, /' · ' \+ win\.mode/);
});

test('central dock state label is in the accessible name, not only in the title', async () => {
  const nav = await read('system/surface/workspace/components/central/meridian-navigation.tsx');
  // Accessible name carries the localized state label via catalog ids
  // (pt-BR sources: 'Restaurar janela {title} · {state}' etc.).
  assert.match(nav, /aria-label=\{window\?t\(window\.minimized\?'web\.central\.dock\.restoreAria':selected\?'web\.central\.dock\.activeAria':'web\.central\.dock\.focusAria',\{title:displayCentralName\(t,window\.title\),state:label\}\)/);
});

test('legal links are underlined without hover or focus', async () => {
  for (const [path, selector] of [
    ['system/surface/ui/first-run.css', '.ordax-first-run-legal-links a {'],
    ['system/surface/ui/account.css', '.ordax-account-registration-legal-links a {'],
  ]) {
    const css = await read(path);
    const rule = css.slice(css.indexOf(selector), css.indexOf('}', css.indexOf(selector)));
    assert.match(rule, /text-decoration: underline;/, `${path} legal links need a non-color cue`);
  }
});

test('status dots keep adjacent state text', async () => {
  const settings = await read('system/surface/ui/settings-overview-controls.mjs');
  assert.match(settings, /ordax-settings-network-dot/);
  assert.match(settings, /state: t\(stateMessageId\)/);
  const notifications = await read('system/surface/ui/notification-center-controls.mjs');
  assert.match(notifications, /notifications\.level\.\$\{entry\.level\}/);
  assert.match(notifications, /markRead\.hidden = entry\.read;/);
  const account = await read('system/surface/ui/account-overview-controls.mjs');
  assert.match(account, /"ordax-account-status",\s+sessionLabel\(sessionSnapshot, t\)/);
});

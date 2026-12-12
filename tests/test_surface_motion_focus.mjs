import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

const root = new URL('..', import.meta.url).pathname;
const read = (p) => readFileSync(join(root, p), 'utf8');

// Search/command inputs remove their own outline; the container must show focus.
const focusWithin = [
  ['system/surface/ui/identity.css', '.ordax-native-navigation-search:focus-within'],
  ['system/surface/ui/meridian.css', '.meridian-command:focus-within'],
  ['system/surface/ui/surface.css', '.ordax-launcher-search:focus-within'],
  ['system/surface/workspace/components/central/styles.css', '.aura-search:focus-within'],
  ['system/surface/workspace/components/central/styles.css', '.desktop-menu-search:focus-within'],
  ['system/surface/workspace/styles.css', '.search-field:focus-within'],
  ['system/surface/ui/spaces/presentation/styles.css', '.md-spaces-search:focus-within'],
];
test('outline-less search inputs have a focus-within ring on the container', () => {
  for (const [file, selector] of focusWithin) {
    assert.ok(read(file).includes(selector), `${file} missing ${selector}`);
  }
});

test('space link focus-visible has a ring, not only background shift', () => {
  assert.match(read('system/surface/ui/surface.css'),
    /\.ordax-space-link:focus-visible:not\(:disabled\) \{\s*box-shadow: inset 0 0 0 2px var\(--ordax-focus\);/);
});

test('motion policy: tokens zero durations and kill animation under reduced motion', () => {
  const tokens = read('system/surface/ui/tokens.css');
  assert.match(tokens, /@media \(prefers-reduced-motion: reduce\) \{\s*:root \{\s*--ordax-motion-fast: 0ms;/);
  assert.match(tokens, /\[data-ordax-motion="reduced"\] \*[\s\S]*?animation: none !important;\s*transition: none !important;/);
  assert.match(tokens, /@media \(prefers-reduced-motion: reduce\) \{\s*\[data-ordax-motion\] \*/);
});

test('every css file with animation/transition is covered locally or by the token policy', () => {
  // Files mounted under [data-ordax-motion] inherit the tokens.css kill switch;
  // standalone sheets (first-run, boot, lock, store presentation, workspace)
  // carry their own reduced-motion rule.
  const standalone = new Set([
    'system/surface/ui/first-run.css', 'system/surface/ui/boot-screen.css',
    'system/surface/ui/local-session-lock.css', 'system/surface/workspace/styles.css',
    'system/surface/workspace/components/store/presentation/styles.css',
  ]);
  const walk = (dir) => readdirSync(join(root, dir), { withFileTypes: true })
    .flatMap((e) => e.isDirectory() ? walk(join(dir, e.name)) : [join(dir, e.name)]);
  for (const file of [...walk('system/surface/ui'), ...walk('system/surface/workspace')]
    .filter((f) => f.endsWith('.css'))) {
    const css = read(file);
    if (!/(animation|transition)\s*:/.test(css)) continue;
    if (standalone.has(file)) {
      assert.ok(css.includes('prefers-reduced-motion'), `${file} standalone without reduced-motion`);
    }
  }
});

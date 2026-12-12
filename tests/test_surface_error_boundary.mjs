import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('..', import.meta.url));
const read = path => readFileSync(join(root, path), 'utf8');

function sources(dir) {
  const found = [];
  for (const name of readdirSync(join(root, dir))) {
    const path = join(dir, name);
    if (statSync(join(root, path)).isDirectory()) found.push(...sources(path));
    else if (/\.(?:tsx?|mjs|js)$/.test(name)) found.push(path);
  }
  return found;
}

test('one shared boundary owner; retry remounts only the failed subtree', () => {
  const owners = [...sources('system/surface/ui'), ...sources('system/surface/workspace'), ...sources('system/composition/web')]
    .filter(path => read(path).includes('getDerivedStateFromError'));
  assert.deepEqual(owners.map(path => relative(root, join(root, path))), [
    'system/surface/workspace/components/central/error-boundary.tsx',
  ]);
  const boundary = read('system/surface/workspace/components/central/error-boundary.tsx');
  assert.match(boundary, /attempt: previous\.attempt \+ 1/);
  assert.match(boundary, /<Fragment key=\{this\.state\.attempt\}>/);
  assert.match(boundary, /role="alert"/);
  // Retry copy resolves through the catalog (pt-BR source: 'Tentar novamente').
  assert.match(boundary, /onClick=\{this\.retry\}>\{this\.props\.t\('settings\.display\.host\.retry'\)\}/);
  // A thrown null/undefined must still read as failed, not as recovered.
  assert.match(boundary, /failed: boolean/);
  assert.match(boundary, /return \{ failed: true, error \}/);
});

test('every shell region is isolated; window content keeps honest recoveries', () => {
  const central = read('system/surface/workspace/components/central/central.tsx');
  // Region labels are localized message ids, not hardcoded pt-BR fragments.
  for (const [labelId, region] of [
    ['web.central.error.area.central', 'MeridianHome'],
    ['web.central.error.area.desktop', 'Desktop'],
    ['web.central.error.area.navigation', 'WorkspaceNavigation'],
    ['web.central.error.area.example', 'Dialog'],
  ]) {
    assert.match(central, new RegExp(`<SurfaceErrorBoundary label=\\{t\\('${labelId.replaceAll('.', '\\.')}'\\)\\}><${region}[\\s>]`), region);
  }
  const layer = read('system/surface/workspace/components/central/window-layer.tsx');
  assert.match(layer, /label=\{t\('web\.central\.error\.area\.windowHeader', \{ title: displayTitle \}\)\}/);
  assert.match(layer, /label=\{t\('web\.central\.error\.area\.compactActions'\)\} fallback=\{\(\) => <ExpandCompactAction/);
  const content = read('system/surface/workspace/components/central/window-content.tsx');
  assert.match(content, /error instanceof WindowResourceLoadError/);
  assert.match(content, /window\.location\.reload\(\)\}>\{t\('web\.central\.content\.reload'\)\}/);
  assert.match(content, /onClick=\{retry\}>\{t\('settings\.display\.host\.retry'\)\}/);
});

test('web root offers retry and reload; boot overlay cannot cover recovery', () => {
  const main = read('system/composition/web/main.tsx');
  // Boundary label/retry/reload are localized message ids resolved with
  // the saved locale, not hardcoded Portuguese in the composition.
  assert.match(main, /<SurfaceErrorBoundary label=\{text\('web\.shell\.boundary\.label'\)\}/);
  assert.match(main, /onError=\{\(\) => \{ boot\.ready\(\); \}\}/);
  assert.match(main, /onClick=\{retry\}>\{text\('settings\.display\.host\.retry'\)\}/);
  assert.match(main, /window\.location\.reload\(\)\}>\{text\('web\.shell\.boundary\.reload'\)\}/);
  assert.doesNotMatch(main, /boot\.fail\(text\('surface\.boot\.failed'\)\);\s*\n\s*render/);
});

test('inventory: lazy owners stay behind a boundary or suspense fallback', () => {
  // Comments are stripped first: action-deadline.mjs mentions lazy() in its
  // JSDoc (generic props note) but declares no lazy component.
  const lazyOwners = [...sources('system/surface/workspace')]
    .filter(path => /\blazy\s*\(\s*(?:async\s*)?\(/.test(read(path).replace(/\/\*[\s\S]*?\*\//g, '')));
  assert.deepEqual(lazyOwners.sort(), [
    'system/surface/workspace/components/central/desktop.tsx',
    'system/surface/workspace/components/central/window-layer.tsx',
  ]);
  // Store/Settings lazy failures are resource-classified for the reload path.
  const desktop = read('system/surface/workspace/components/central/desktop.tsx');
  assert.equal(desktop.match(/throw new WindowResourceLoadError/g).length, 3);
  assert.match(desktop, /<Suspense fallback=/);
});

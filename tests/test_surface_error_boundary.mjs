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
  assert.match(boundary, /onClick=\{this\.retry\}>Tentar novamente/);
  // A thrown null/undefined must still read as failed, not as recovered.
  assert.match(boundary, /failed: boolean/);
  assert.match(boundary, /return \{ failed: true, error \}/);
});

test('every shell region is isolated; window content keeps honest recoveries', () => {
  const central = read('system/surface/workspace/components/central/central.tsx');
  for (const [label, region] of [
    ['a Central', 'MeridianHome'],
    ['a área de trabalho', 'Desktop'],
    ['a navegação', 'WorkspaceNavigation'],
    ['o exemplo', 'Dialog'],
  ]) {
    assert.match(central, new RegExp(`<SurfaceErrorBoundary label="${label}"><${region}[\\s>]`), region);
  }
  const layer = read('system/surface/workspace/components/central/window-layer.tsx');
  assert.match(layer, /label=\{'o cabeçalho de ' \+ window\.title\}/);
  assert.match(layer, /label="as ações compactas" fallback=\{\(\) => <ExpandCompactAction/);
  const content = read('system/surface/workspace/components/central/window-content.tsx');
  assert.match(content, /error instanceof WindowResourceLoadError/);
  assert.match(content, /window\.location\.reload\(\)\}>Recarregar página/);
  assert.match(content, /onClick=\{retry\}>Tentar novamente/);
});

test('web root offers retry and reload; boot overlay cannot cover recovery', () => {
  const main = read('system/composition/web/main.tsx');
  assert.match(main, /<SurfaceErrorBoundary label="a interface"/);
  assert.match(main, /onError=\{\(\) => \{ boot\.ready\(\); \}\}/);
  assert.match(main, /onClick=\{retry\}>Tentar novamente/);
  assert.match(main, /window\.location\.reload\(\)\}>Recarregar página/);
  assert.doesNotMatch(main, /boot\.fail\(text\('surface\.boot\.failed'\)\);\s*\n\s*render/);
});

test('inventory: lazy owners stay behind a boundary or suspense fallback', () => {
  const lazyOwners = [...sources('system/surface/workspace')]
    .filter(path => /\blazy\s*\(/.test(read(path)));
  assert.deepEqual(lazyOwners.sort(), [
    'system/surface/workspace/components/central/desktop.tsx',
    'system/surface/workspace/components/central/window-layer.tsx',
  ]);
  // Store/Settings lazy failures are resource-classified for the reload path.
  const desktop = read('system/surface/workspace/components/central/desktop.tsx');
  assert.equal(desktop.match(/throw new WindowResourceLoadError/g).length, 3);
  assert.match(desktop, /<Suspense fallback=/);
});

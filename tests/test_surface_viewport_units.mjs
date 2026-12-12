import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';

const root = new URL('..', import.meta.url).pathname;
const cssRoots = ['system/surface/ui', 'system/surface/workspace'];
const hosts = [
  'system/composition/native/index.html',
  'system/composition/web/index.html',
  'system/composition/web/store-preview/index.html',
];

function cssFiles(dir) {
  return readdirSync(join(root, dir), { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return cssFiles(path);
    return entry.name.endsWith('.css') ? [path] : [];
  });
}

const files = cssRoots.flatMap(cssFiles);
const sources = new Map(files.map((file) => [file, readFileSync(join(root, file), 'utf8')]));

test('hosts declare viewport-fit=cover so safe-area insets resolve', () => {
  const usesSafeArea = [...sources.values()].some((css) => css.includes('env(safe-area-inset-'));
  assert.equal(usesSafeArea, true, 'inventory premise: surface CSS uses safe-area insets');
  for (const host of hosts) {
    const html = readFileSync(join(root, host), 'utf8');
    const meta = html.match(/<meta[^>]*name="viewport"[^>]*>/);
    assert.ok(meta, `${host}: viewport meta present`);
    assert.match(meta[0], /viewport-fit=cover/, `${host}: safe-area insets are 0 without viewport-fit=cover`);
  }
});

test('full-height vh declarations are paired with a dvh declaration', () => {
  const offenders = [];
  for (const [file, css] of sources) {
    for (const chunk of css.split('}')) {
      const open = chunk.lastIndexOf('{');
      if (open < 0) continue;
      const selector = chunk.slice(0, open).trim().split('\n').pop().trim();
      const declarations = chunk.slice(open + 1).split(';').map((d) => d.trim()).filter(Boolean);
      declarations.forEach((declaration, index) => {
        const match = declaration.match(/^(min-height|max-height|height)\s*:\s*(.+)$/);
        if (!match) return;
        const [, property, value] = match;
        // clamp() spacing/sizing intentionally uses stable vh; only
        // viewport-sized heights jump or overflow with browser chrome.
        if (value.includes('clamp(')) return;
        if (!/(?<![a-z])[\d.]+vh\b/.test(value)) return;
        const paired = declarations.slice(index + 1).some((later) => {
          const laterMatch = later.match(new RegExp(`^${property}\\s*:\\s*(.+)$`));
          return laterMatch && /[\d.]+dvh\b/.test(laterMatch[1]);
        });
        if (!paired) offenders.push(`${file} ${selector} { ${declaration} }`);
      });
    }
  }
  assert.deepEqual(offenders, [], `vh height without dvh pair:\n${offenders.join('\n')}`);
});

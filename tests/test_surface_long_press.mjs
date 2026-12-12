import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';

const root = new URL('..', import.meta.url).pathname;
const read = (path) => readFileSync(join(root, path), 'utf8');

function walk(dir, extensions) {
  const out = [];
  for (const entry of readdirSync(join(root, dir))) {
    const path = join(dir, entry);
    if (statSync(join(root, path)).isDirectory()) out.push(...walk(path, extensions));
    else if (extensions.some((ext) => entry.endsWith(ext))) out.push(path);
  }
  return out;
}

const CHROME = [
  'button', 'a', 'label', 'summary', 'nav',
  '[role="button"]', '[role="tab"]', '[role="menuitem"]', '[role="option"]',
  '[role="switch"]', '[role="checkbox"]', '[role="radio"]',
  '[role="navigation"]', '[role="toolbar"]', '[role="tablist"]',
  '[role="menu"]', '[role="menubar"]',
  '[data-window-titlebar]', 'img', 'svg',
];

function policyBlock(css, scope) {
  const start = css.indexOf('Long-press policy');
  assert.notEqual(start, -1, 'long-press policy present');
  return css.slice(start);
}

test('long-press policy covers chrome in both token owners', () => {
  const tokens = policyBlock(read('system/surface/ui/tokens.css'));
  const meridian = policyBlock(read('system/surface/ui/meridian.tokens.css'));
  for (const selector of CHROME) {
    assert.ok(tokens.includes(selector), `tokens.css covers ${selector}`);
    assert.ok(meridian.includes(`[data-meridian] ${selector}`), `meridian covers ${selector}`);
  }
  for (const css of [tokens, meridian]) {
    assert.match(css, /user-select:\s*none/);
    assert.match(css, /-webkit-touch-callout:\s*none/);
    assert.match(css, /-webkit-user-drag:\s*none/);
  }
});

test('editable fields keep long-press edit menu and selection', () => {
  for (const path of ['system/surface/ui/tokens.css', 'system/surface/ui/meridian.tokens.css']) {
    const css = policyBlock(read(path));
    assert.match(css, /input[^{]*textarea[^{]*\[contenteditable\]/s, path);
    assert.match(css, /user-select:\s*text/);
    assert.match(css, /-webkit-touch-callout:\s*default/);
  }
});

test('content text is not blanket-unselectable', () => {
  for (const path of ['system/surface/ui/tokens.css', 'system/surface/ui/meridian.tokens.css']) {
    const css = policyBlock(read(path));
    assert.doesNotMatch(css, /(^|[\s,])(body|main|p|li|h1|h2|h3|\*)\s*[,{][^}]*user-select:\s*none/s, path);
  }
});

test('inventory: callout/drag policy has only the two token owners, no long-press promise', () => {
  const cssFiles = [
    ...walk('system/surface/ui', ['.css']),
    ...walk('system/surface/workspace', ['.css']),
  ];
  const calloutOwners = cssFiles.filter((path) => /touch-callout|user-drag/.test(read(path)));
  assert.deepEqual(calloutOwners.sort(), [
    'system/surface/ui/meridian.tokens.css',
    'system/surface/ui/tokens.css',
  ]);
  const sources = [
    ...walk('system/surface/ui', ['.mjs']),
    ...walk('system/surface/workspace', ['.tsx', '.ts', '.js']),
    ...walk('system/services/i18n', ['.mjs']),
  ];
  for (const path of sources) {
    assert.doesNotMatch(
      read(path),
      /long.?press|press and hold|pressione e segure|toque e segure|segure para/i,
      `${path} must not promise a long-press action`,
    );
  }
});

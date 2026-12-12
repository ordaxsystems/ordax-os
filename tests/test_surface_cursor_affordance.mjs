import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => readFileSync(path.join(root, rel), 'utf8');

const OWNERS = [
  'system/surface/ui/tokens.css',
  'system/surface/ui/meridian.tokens.css',
  'system/surface/workspace/components/store/presentation/styles.css',
];
const POINTER =
  ':is(button, a[href], summary, label[for], select, input[type="checkbox"], ' +
  'input[type="radio"], input[type="range"], input[type="file"], ' +
  '[role="button"], [role="tab"], [role="menuitem"], [role="option"], [role="switch"])' +
  ':not(:disabled):not([aria-disabled="true"])';
const TEXT =
  ':is(input:not([type]), input[type="text"], input[type="search"], ' +
  'input[type="password"], input[type="email"], input[type="url"], ' +
  'input[type="tel"], input[type="number"], textarea, [contenteditable="true"])' +
  ':not(:disabled)';
const DISABLED =
  ':is(button, a[href], summary, label[for], select, input, textarea, ' +
  '[role="button"], [role="tab"], [role="menuitem"], [role="option"], [role="switch"])' +
  ':is(:disabled, [aria-disabled="true"])';

function cssFiles(dir) {
  const out = [];
  for (const entry of readdirSync(path.join(root, dir), { withFileTypes: true })) {
    const rel = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...cssFiles(rel));
    else if (entry.name.endsWith('.css')) out.push(rel);
  }
  return out;
}

test('each sheet owner declares the cursor policy once', () => {
  for (const owner of OWNERS) {
    const css = read(owner);
    assert.equal(css.split('Cursor-affordance rule').length - 1, 1, `${owner}: one policy`);
    assert.ok(css.includes(POINTER), `${owner}: enabled interactive is pointer`);
    assert.ok(css.includes(TEXT), `${owner}: text entry is text`);
    assert.ok(css.includes(DISABLED), `${owner}: disabled is not-allowed`);
    assert.match(css, /\[aria-busy="true"\]\s*\{\s*cursor: progress;/, `${owner}: busy is progress`);
    // Disabled must come after pointer so the same element never keeps the
    // enabled affordance in its disabled state.
    assert.ok(css.indexOf(DISABLED) > css.indexOf(POINTER), `${owner}: disabled wins by order`);
  }
  assert.match(read(OWNERS[1]), /\[data-meridian\] :is\(button/, 'meridian scope is prefixed');
});

test('the dragging titlebar says move, maximized default, live drag grabbing', () => {
  for (const owner of OWNERS.slice(0, 2)) {
    const css = read(owner);
    assert.match(css, /\[data-window-titlebar\]\s*\{\s*cursor: move;/, `${owner}: titlebar move`);
    assert.match(
      css,
      /\[data-maximized="true"\] \[data-window-titlebar\]\s*\{\s*cursor: default;/,
      `${owner}: maximized cannot move`,
    );
    assert.match(
      css,
      /\[data-dragging="true"\] \[data-window-titlebar\]\s*\{\s*cursor: grabbing;/,
      `${owner}: live drag grabbing`,
    );
  }
  // The host really drags from the titlebar and marks the live drag.
  const surface = read('system/surface/ui/surface.mjs');
  assert.match(surface, /closest\("\[data-window-titlebar\]"\)/);
  assert.match(surface, /dataset\.dragging = "true"/);
  assert.match(surface, /dataset\.maximized = String\(windowState\.maximized\)/);
});

test('inventory: no sheet hides the cursor or contradicts the policy', () => {
  const files = [...cssFiles('system/surface/ui'), ...cssFiles('system/surface/workspace')];
  assert.ok(files.length >= 30, 'inventory covers the Surface sheets');
  let declarations = 0;
  for (const file of files) {
    const css = read(file).replace(/\/\*[\s\S]*?\*\//g, '');
    for (const declaration of css.match(/cursor\s*:\s*[^;}]+/g) ?? []) {
      declarations += 1;
      assert.doesNotMatch(declaration, /cursor\s*:\s*none/, `${file}: cursor never hidden`);
    }
    // A disabled rule may still say default only where the owner policy
    // outranks it; it must never say pointer.
    for (const rule of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (!/:disabled/.test(rule[1].replace(/:not\(:disabled\)/g, ''))) continue;
      assert.doesNotMatch(rule[2], /cursor\s*:\s*pointer/, `${file}: disabled is never pointer`);
    }
  }
  assert.ok(declarations >= 100, 'inventory sees the per-point declarations');
});

test('the rule is documented with the Surface owners', () => {
  const readme = read('system/surface/README.md');
  assert.match(readme, /## Cursor-affordance rule/);
  assert.match(readme, /ui\/tokens\.css/);
  assert.match(readme, /ui\/meridian\.tokens\.css/);
  assert.match(readme, /data-dragging/);
});

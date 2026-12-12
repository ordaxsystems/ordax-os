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
const PRESS_SELECTOR =
  ':is(button, a[href], summary, [role="button"], [role="tab"], [role="menuitem"], [role="option"])' +
  ':active:not(:disabled):not([aria-disabled="true"])';

function cssFiles(dir) {
  const out = [];
  for (const entry of readdirSync(path.join(root, dir), { withFileTypes: true })) {
    const rel = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...cssFiles(rel));
    else if (entry.name.endsWith('.css')) out.push(rel);
  }
  return out;
}

test('each sheet owner silences the vendor tap flash once, where it inherits', () => {
  for (const owner of OWNERS) {
    const css = read(owner);
    const declarations = css.match(/-webkit-tap-highlight-color\s*:\s*[^;}]+/g) ?? [];
    assert.equal(declarations.length, 1, `${owner}: exactly one tap-highlight declaration`);
    assert.match(declarations[0], /transparent/, `${owner}: flash is transparent`);
  }
  assert.match(read(OWNERS[0]), /html\s*\{[^}]*-webkit-tap-highlight-color:\s*transparent/);
  assert.match(read(OWNERS[1]), /\[data-meridian\]\s*\{[^}]*-webkit-tap-highlight-color:\s*transparent/);
  assert.match(read(OWNERS[2]), /body\s*\{[^}]*-webkit-tap-highlight-color:\s*transparent/);
});

test('press feedback is the themed :active overlay, never hover or the host flash', () => {
  for (const owner of OWNERS) {
    const css = read(owner);
    assert.ok(css.includes(PRESS_SELECTOR), `${owner}: guarded press selector`);
    assert.match(
      css,
      /box-shadow:\s*inset 0 0 0 999px color-mix\(in srgb,\s*currentColor 14%,\s*transparent\)/,
      `${owner}: radius-following currentColor overlay`,
    );
    assert.match(css, /forced-colors:\s*active/, `${owner}: forced-colors press state`);
    assert.match(css, /outline:\s*2px solid Highlight/, `${owner}: Highlight press outline`);
  }
});

test('inventory: no sheet reintroduces a coloured tap flash or unguarded press state', () => {
  const files = [
    ...cssFiles('system/surface/ui'),
    ...cssFiles('system/surface/workspace'),
  ];
  assert.ok(files.length >= 30, 'inventory covers the Surface sheets');
  let flashes = 0;
  for (const file of files) {
    const css = read(file).replace(/\/\*[\s\S]*?\*\//g, '');
    for (const declaration of css.match(/-webkit-tap-highlight-color\s*:\s*[^;}]+/g) ?? []) {
      flashes += 1;
      assert.match(declaration, /transparent/, `${file}: tap flash must stay transparent`);
    }
    // A press rule that also matches disabled controls would report feedback
    // for an action that cannot run.
    for (const rule of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
      if (!/:active(?![-\w])/.test(rule[1]) || rule[1].includes('@media')) continue;
      if (/forced-colors/.test(rule[1])) continue;
      assert.ok(
        rule[1].includes(':not(:disabled)') || rule[1].includes('desktop-shortcut'),
        `${file}: unguarded :active rule ${rule[1].trim().slice(0, 80)}`,
      );
    }
  }
  assert.ok(flashes >= OWNERS.length, 'owners are part of the inventory');
});

test('the rule is documented with the Surface owners', () => {
  const readme = read('system/surface/README.md');
  assert.match(readme, /## Tap-highlight rule/);
  assert.match(readme, /ui\/tokens\.css/);
  assert.match(readme, /ui\/meridian\.tokens\.css/);
  assert.match(readme, /aria-disabled/);
});

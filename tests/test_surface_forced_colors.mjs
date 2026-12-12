import assert from 'node:assert/strict';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL('..', import.meta.url));
const read = (p) => readFileSync(join(root, p), 'utf8');
const forcedBlock = (css) => {
  const start = css.indexOf('@media (forced-colors: active)');
  assert.notEqual(start, -1, 'missing forced-colors block');
  return css.slice(start);
};

// Token owners remap semantic colors to system colors under forced colors;
// components keep consuming tokens and never opt out of forcing.
const owners = [
  ['system/surface/ui/tokens.css', ['--ordax-selected-bg: Highlight', '--ordax-focus: Highlight',
    '--ordax-text: CanvasText', '--ordax-button-bg: ButtonFace', '--ordax-wallpaper-opacity: 0']],
  ['system/surface/ui/meridian.tokens.css', ['--md-accent-soft: Highlight', '--md-focus: Highlight',
    '--md-ink: CanvasText', '--md-rail-selected: Highlight']],
  ['system/surface/ui/color-palettes.css', ['--accent: Highlight', '--foreground: CanvasText',
    '--primary: ButtonFace', '--active-chip: Highlight']],
  ['system/surface/workspace/styles.css', ['--accent: Highlight', '--foreground: CanvasText',
    '--primary: ButtonFace']],
];
test('every token owner remaps semantic tokens to system colors', () => {
  for (const [file, tokens] of owners) {
    const block = forcedBlock(read(file));
    for (const token of tokens) assert.ok(block.includes(token), `${file} missing ${token}`);
  }
});

test('focus and selected state keep an outline under forced colors', () => {
  const block = forcedBlock(read('system/surface/ui/tokens.css'));
  assert.match(block, /:focus-visible \{\s*outline: 2px solid Highlight !important;/);
  for (const state of ['[aria-selected="true"]', '[aria-pressed="true"]', '[aria-current]']) {
    assert.ok(block.includes(state), `missing state outline for ${state}`);
  }
});

test('background-only switches gain a system-color border', () => {
  assert.match(forcedBlock(read('system/surface/ui/first-run.css')),
    /\.ordax-first-run-switch \{\s*border: 2px solid ButtonText;/);
  assert.match(forcedBlock(read('system/surface/ui/journeys/settings.css')),
    /\.wm-switch \{ border: 1px solid ButtonText;/);
});

test('forced-color-adjust opt-out stays limited to the brand symbol', () => {
  const offenders = [];
  const walk = (dir) => {
    for (const entry of readdirSync(join(root, dir), { withFileTypes: true })) {
      const path = join(dir, entry.name);
      if (entry.isDirectory()) walk(path);
      else if (entry.name.endsWith('.css') && /forced-color-adjust\s*:/.test(read(path))) offenders.push(path.replaceAll('\\', '/'));
    }
  };
  walk('system/surface/ui');
  walk('system/surface/workspace');
  assert.deepEqual(offenders, ['system/surface/ui/brand/symbol.css']);
});

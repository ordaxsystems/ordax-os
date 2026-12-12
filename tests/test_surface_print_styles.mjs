// Print contract: the Surface is a dark, fixed-viewport shell. A browser
// print drops backgrounds by default, so without an @media print block in
// each CSS owner the paper gets near-white text on white, clipped to one
// viewport with the shell chrome included. Both owners must remap their
// semantic tokens to paper values, unclip the layout and hide chrome.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const root = process.env.ORDAX_PRINT_ROOT
  ?? join(dirname(fileURLToPath(import.meta.url)), '..');

function printBlock(path) {
  const css = readFileSync(join(root, path), 'utf8');
  const start = css.indexOf('@media print');
  assert.notEqual(start, -1, `${path} has no @media print block`);
  return css.slice(start);
}

test('native shell print remaps tokens to dark text on white paper', () => {
  const block = printBlock('system/surface/ui/surface.css');
  assert.match(block, /--ordax-text:\s*#000000/);
  assert.match(block, /--ordax-bg:\s*#ffffff/);
  assert.match(block, /body\s*\{[^}]*overflow:\s*visible/);
  assert.match(block, /\.ordax-shell\s*\{[^}]*height:\s*auto/);
  assert.match(block, /\.ordax-rail[^{]*\{[^}]*display:\s*none/);
  assert.match(block, /\.ordax-statusbar[^{]*\{[^}]*display:\s*none/);
});

test('workspace print remaps tokens to dark text on white paper', () => {
  const block = printBlock('system/surface/workspace/styles.css');
  assert.match(block, /--foreground:\s*#000000/);
  assert.match(block, /--background:\s*#ffffff/);
  assert.match(block, /overflow:\s*visible/);
  assert.match(block, /\.topbar[^{]*\{[^}]*display:\s*none/);
  assert.match(block, /\.web-window-titlebar[^{]*\{[^}]*display:\s*none/);
});

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (p) => fs.readFileSync(path.join(root, p), 'utf8');

test('prose fields declare spellcheck true explicitly', () => {
  const memory = read('system/surface/ui/memory-review-controls.mjs');
  assert.equal(memory.match(/setAttribute\("spellcheck", "true"\)/g)?.length, 2);
  assert.match(read('system/surface/ui/journeys/view.mjs'), /<textarea[^>]*spellcheck="true"/);
  assert.match(read('system/surface/workspace/components/intelligence/surface.tsx'), /<textarea[^>]*spellCheck=\{true\}/);
  // Single-line prose input: no checking by default, so the declaration is the fix.
  assert.match(read('system/surface/workspace/components/intelligence/aura-content.tsx'), /<input spellCheck=\{true\}/);
});

test('proper-name fields declare spellcheck false', () => {
  assert.match(read('system/surface/ui/account-overview-controls.mjs'), /nameInput\.setAttribute\("spellcheck", "false"\)/);
  assert.match(read('system/surface/ui/spaces/presentation/mount.mjs'), /name="spaceName"[^>]*spellcheck="false"/);
  assert.match(read('system/surface/ui/first-run.mjs'), /input\.setAttribute\("spellcheck", "false"\);\s*\n\s*input\.value = deviceNameDraft/);
});

test('checking language is the synced document language, never pinned per field', () => {
  assert.match(read('system/surface/ui/document-localization.mjs'), /documentElement\.lang = profile\.locale/);
  assert.match(read('system/surface/ui/first-run.mjs'), /documentObject\.documentElement\.lang = profile\.locale/);
  for (const p of [
    'system/surface/ui/memory-review-controls.mjs',
    'system/surface/ui/journeys/view.mjs',
    'system/surface/workspace/components/intelligence/surface.tsx',
    'system/surface/workspace/components/intelligence/aura-content.tsx',
  ]) assert.doesNotMatch(read(p), /\slang\s*=/, p); // field attribute, not utterance.lang
});

test('inventory: every spellcheck declaration in ui+workspace is classified', () => {
  const dirs = ['system/surface/ui', 'system/surface/workspace'];
  const found = [];
  const walk = (d) => {
    for (const e of fs.readdirSync(path.join(root, d), { withFileTypes: true })) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (/\.(mjs|js|tsx|html)$/.test(e.name)) {
        const hits = read(p).match(/spellcheck|spellCheck/g)?.length ?? 0;
        if (hits) found.push(`${p}:${hits}`);
      }
    }
  };
  dirs.forEach(walk);
  // Pre-existing false (launcher query, first-run e-mail, settings Wi-Fi
  // secret, devtools code/editor, terminal input) + 5 prose true + 3
  // proper-name false. A new editable field must classify here.
  assert.deepEqual(found.sort(), [
    'system/surface/ui/account-overview-controls.mjs:1',
    'system/surface/ui/desktop-shell.mjs:1',
    'system/surface/ui/devtools-controls.mjs:2',
    'system/surface/ui/first-run.mjs:2',
    'system/surface/ui/journeys/view.mjs:1',
    'system/surface/ui/memory-review-controls.mjs:2',
    'system/surface/ui/settings-overview-controls.mjs:1',
    'system/surface/ui/spaces/presentation/mount.mjs:1',
    'system/surface/ui/terminal-controls.mjs:1',
    'system/surface/workspace/components/intelligence/aura-content.tsx:1',
    'system/surface/workspace/components/intelligence/surface.tsx:1',
  ]);
});

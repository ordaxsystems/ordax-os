import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createRouteHistory } from '../system/surface/workspace/components/store/presentation/history.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
let passed = 0;
const check = (name, fn) => { fn(); passed += 1; console.log(`ok ${name}`); };

// Back restores the entry snapshot; forward restores its own.
check('back-forward-snapshots', () => {
  const history = createRouteHistory();
  history.seed('#apps');
  history.save({ query: 'studio', focusItem: 'studio' });
  history.push('#item=studio');
  assert.equal(history.consume('#item=studio').hash, '#item=studio');
  history.save({ detailTab: 'requirements' });
  const back = history.visit('#apps');
  assert.equal(back.direction, 'back');
  assert.equal(back.entry.snapshot.query, 'studio');
  const forward = history.visit('#item=studio');
  assert.equal(forward.direction, 'forward');
  assert.equal(forward.entry.snapshot.detailTab, 'requirements');
});

// In-app back moves within the stack: no duplicate entry, no trap, and a
// detail-to-detail origin is one jump back.
check('in-app-back-no-duplicate', () => {
  const history = createRouteHistory();
  history.seed('#apps');
  history.push('#item=a'); history.consume('#item=a');
  history.push('#item=b'); history.consume('#item=b');
  assert.equal(history.backDistance('#apps'), 2);
  assert.equal(history.back(2).hash, '#apps');
  assert.equal(history.length, 3);
  assert.equal(history.visit('#item=a').direction, 'forward');
});

// A new navigation after going back truncates forward entries, and a
// manual hash edit is a new entry rather than a phantom back.
check('push-truncates-forward', () => {
  const history = createRouteHistory();
  history.seed('#apps');
  history.push('#item=a'); history.consume('#item=a');
  history.visit('#apps');
  history.push('#models'); history.consume('#models');
  assert.equal(history.length, 2);
  assert.equal(history.visit('#bogus').direction, 'new');
  assert.equal(history.current().snapshot, null);
});

// history.state ids disambiguate back from forward when the same hash is
// on both sides of the current entry.
check('state-id-disambiguates', () => {
  const history = createRouteHistory();
  const first = history.seed('#apps');
  history.save({ query: 'studio' });
  history.push('#item=a'); history.consume('#item=a');
  history.push('#apps'); history.consume('#apps');
  history.save({ query: '' });
  const back = history.visit('#apps', first.id);
  assert.equal(back.direction, 'back');
  assert.equal(back.entry.snapshot.query, 'studio');
});

// Executable inventory: the Store presentation is the only history owner
// in ui+workspace; no popstate/pushState owner exists elsewhere.
check('history-owner-inventory', () => {
  const owners = [];
  const walk = dir => {
    for (const name of fs.readdirSync(dir)) {
      const file = path.join(dir, name);
      if (fs.statSync(file).isDirectory()) walk(file);
      else if (/\.(mjs|js|tsx?)$/.test(name)) {
        const text = fs.readFileSync(file, 'utf8');
        if (/hashchange|popstate|pushState|replaceState|history\.(back|forward|go)\b/.test(text)) {
          owners.push(path.relative(root, file));
        }
      }
    }
  };
  walk(path.join(root, 'system/surface/ui'));
  walk(path.join(root, 'system/surface/workspace'));
  assert.deepEqual(owners, [
    'system/surface/workspace/components/store/presentation/app.js',
    'system/surface/workspace/components/store/presentation/history.mjs',
  ]);
  const app = fs.readFileSync(path.join(root, owners[0]), 'utf8');
  assert.match(app, /createRouteHistory/);
  assert.match(app, /history\.go\(-distance\)/);
  assert.match(app, /routeHistory\.save\(snapshotUi/);
});

console.log(`test_surface_history_back: ${passed}/5`);

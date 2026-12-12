import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runWorkspaceActionWithDeadline, WORKSPACE_ACTION_TIMEOUT_MS } from '../system/surface/workspace/lib/action-deadline.mjs';

const read = path => readFileSync(new URL('../' + path, import.meta.url), 'utf8');
const members = read('system/surface/workspace/components/central/space-members-panel.tsx');
const primitives = read('system/surface/workspace/components/central/primitives.tsx');
const desktop = read('system/surface/workspace/components/central/desktop.tsx');
const profileCatalog = read('system/surface/workspace/components/central/profile-catalog.tsx');
const profileApps = read('system/surface/workspace/components/central/space-profile-apps.tsx');
const windowLayer = read('system/surface/workspace/components/central/window-layer.tsx');

test('workspace deadline returns fast values and names a hung action', async () => {
  assert.equal(WORKSPACE_ACTION_TIMEOUT_MS, 30_000);
  assert.equal(await runWorkspaceActionWithDeadline(async () => 'ok', 50), 'ok');
  await assert.rejects(
    runWorkspaceActionWithDeadline(() => new Promise(() => {}), 20),
    error => error?.name === 'TimeoutError',
  );
  await assert.rejects(
    runWorkspaceActionWithDeadline(() => { throw new Error('sync'); }, 50),
    /sync/,
  );
});

test('late settle after the deadline is ignored without unhandled rejection', async () => {
  let resolveLate;
  const hung = runWorkspaceActionWithDeadline(
    () => new Promise(resolve => { resolveLate = resolve; }), 20,
  );
  await assert.rejects(hung, error => error?.name === 'TimeoutError');
  resolveLate('late');
  await new Promise(resolve => setTimeout(resolve, 30));

  let rejectLate;
  const hungReject = runWorkspaceActionWithDeadline(
    () => new Promise((_, reject) => { rejectLate = reject; }), 20,
  );
  await assert.rejects(hungReject, error => error?.name === 'TimeoutError');
  rejectLate(new Error('late failure'));
  await new Promise(resolve => setTimeout(resolve, 30));
});

test('every awaited workspace port action runs through the deadline owner', () => {
  const wraps = source => (source.match(/runWorkspaceActionWithDeadline\(/g) || []).length;
  // Members: list, capability read, capability revalidation, 4 actions.
  assert.equal(wraps(members), 7);
  for (const line of members.split('\n')) {
    if (/\bawait\b/.test(line) && !/reloadRemoteState|readCapability\(spaceId\)|Promise\.all/.test(line)) {
      assert.match(line, /runWorkspaceActionWithDeadline/, line);
    }
  }
  // Account panel identity actions + connection refresh.
  assert.equal(wraps(primitives), 2);
  assert.match(primitives, /runWorkspaceActionWithDeadline\(\(\) => session\.actions\.execute\(action\)\)/);
  assert.match(primitives, /runWorkspaceActionWithDeadline\(\(\) => session\.refresh\(\)\)/);
  // Spaces refresh names its failure and disables while pending.
  assert.match(desktop, /runWorkspaceActionWithDeadline\(\(\) => session\.refresh\(\)\)/);
  assert.match(desktop, /disabled=\{offline \|\| loading \|\| refreshPending\}/);
  // Profile catalog reads abort the fetch after naming the failure.
  for (const source of [profileCatalog, profileApps]) {
    assert.equal(wraps(source), 1);
    assert.match(source, /runWorkspaceActionWithDeadline\(\(\) => readCatalog\(controller\.signal\)\)/);
    assert.match(source, /controller\.abort\(\)/);
  }
});

test('lazy workspace resources cannot suspend forever', () => {
  assert.match(desktop, /runWorkspaceActionWithDeadline\(\(\) => import\('\.\.\/store\/meridian-store'\)\)/);
  assert.match(desktop, /runWorkspaceActionWithDeadline\(\(\) => import\('\.\/settings'\)\)/);
  assert.match(windowLayer, /runWorkspaceActionWithDeadline\(\(\) => import\('\.\/compact-actions'\)\)/);
  for (const source of [desktop, windowLayer]) {
    for (const line of source.split('\n')) {
      if (/lazy\(\(\) => import\(/.test(line)) assert.fail('bare lazy import: ' + line);
    }
  }
});

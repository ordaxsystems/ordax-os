'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const { mkdtempSync, readFileSync, existsSync, rmSync, writeFileSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const {
  DESKTOP_INSTANCE_SCHEMA,
  DESKTOP_INSTANCE_LEDGER_SCHEMA,
  DESKTOP_INSTANCE_LEDGER_FILENAME,
  DESKTOP_CATALOG,
  computeDesktopCatalogDigest,
  validateDesktopInstanceBinding,
  validateDesktopInstance,
  validateLedgerEntry,
  openDesktopInstanceLedger,
  createDesktopInstance,
} = require('./desktop-instance.cjs');

const UUID = '123e4567-e89b-42d3-a456-426614174000';
const OTHER_UUID = '123e4567-e89b-42d3-a456-426614174001';
// The binding in these tests uses the real catalog digest: the instance
// always binds the digest it computes from DESKTOP_CATALOG.
const DIGEST = computeDesktopCatalogDigest();
const BINDING = Object.freeze({ instanceId: UUID, catalogDigest: DIGEST, createdAt: '2026-12-07T10:00:00.000Z' });

function userData(t) {
  const dir = mkdtempSync(join(tmpdir(), 'ordax-desktop-instance-'));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}
function readLedger(dir) {
  return readFileSync(join(dir, DESKTOP_INSTANCE_LEDGER_FILENAME), 'utf8')
    .trim().split('\n').map(line => JSON.parse(line));
}

test('Desktop catalog digest is deterministic and changes with the catalog', () => {
  const digest = computeDesktopCatalogDigest();
  assert.match(digest, /^[a-f0-9]{64}$/);
  assert.equal(computeDesktopCatalogDigest(), digest, 'same catalog, same digest');
  assert.equal(computeDesktopCatalogDigest([...DESKTOP_CATALOG].reverse()), digest,
    'entry order does not change the digest');
  const changed = computeDesktopCatalogDigest([
    ...DESKTOP_CATALOG,
    { name: 'ordax.future.thing', schema: 'ordax.future-thing/1' },
  ]);
  assert.notEqual(changed, digest, 'a new capability changes the digest');
  assert.throws(() => computeDesktopCatalogDigest([]), /must not be empty/);
  assert.throws(() => computeDesktopCatalogDigest([
    ...DESKTOP_CATALOG,
    { name: 'ordax.surface.status', schema: 'ordax.other/1' },
  ]), /unique/);
  assert.throws(() => computeDesktopCatalogDigest([
    { name: 'ordax.surface.status', schema: 'not-a-schema' },
  ]));
  assert.ok(DESKTOP_CATALOG.every(entry => Object.isFrozen(entry)));
});

test('Desktop instance is one UUID per boot, bound to the catalog digest', t => {
  const dir = userData(t);
  const logs = [];
  const instance = createDesktopInstance({
    userData: dir, app: 'OrdaX OS Desktop Dev', version: '0.1.0-alpha.21',
    pid: 8024, log: message => logs.push(message),
    now: () => Date.parse('2026-12-07T10:00:00.000Z'),
    randomUUIDImpl: () => UUID,
  });
  assert.equal(instance.schema, DESKTOP_INSTANCE_SCHEMA);
  assert.equal(instance.instanceId, UUID);
  assert.equal(instance.catalogDigest, computeDesktopCatalogDigest());
  assert.equal(instance.createdAt, '2026-12-07T10:00:00.000Z');
  assert.deepEqual(instance.getBinding(), BINDING);
  // The created handle carries ledger helpers too; only the 7-key record
  // is a valid instance.
  const { schema, app, version, pid, instanceId, catalogDigest, createdAt } = instance;
  assert.deepEqual(validateDesktopInstance(
    { schema, app, version, pid, instanceId, catalogDigest, createdAt }), {
    schema: DESKTOP_INSTANCE_SCHEMA, app: 'OrdaX OS Desktop Dev',
    version: '0.1.0-alpha.21', pid: 8024, instanceId: UUID,
    catalogDigest: computeDesktopCatalogDigest(),
    createdAt: '2026-12-07T10:00:00.000Z',
  });
  assert.equal(instance.ledgerPath, join(dir, DESKTOP_INSTANCE_LEDGER_FILENAME));
  assert.equal(logs.length, 0, 'a clean boot logs nothing: ' + logs.join(' | '));
});

test('Desktop instance creation records instance-created in the ledger', t => {
  const dir = userData(t);
  const instance = createDesktopInstance({
    userData: dir, app: 'OrdaX OS Desktop Dev', version: '0.1.0-alpha.21',
    pid: 8024, now: () => Date.parse('2026-12-07T10:00:00.000Z'),
    randomUUIDImpl: () => UUID,
  });
  assert.equal(instance.record('instance-created'), true);
  assert.equal(instance.record('host-bound',
    { url: 'http://127.0.0.1:61030', port: 61030, mode: 'installed', pid: 9100 }), true);
  assert.equal(instance.record('intelligence-consult',
    { requestId: 'a'.repeat(32), intent: 'ask', state: 'completed',
      outcome: 'completed', durationMs: 1234, engineId: 'llama.cpp-7ab4ee7b',
      modelId: 'qwen3.5-0.8b-q4_0' }), true);
  assert.equal(instance.record('instance-ended', { reason: 'application-quit' }), true);
  const entries = readLedger(dir);
  assert.deepEqual(entries.map(entry => entry.kind), [
    'instance-created', 'host-bound', 'intelligence-consult', 'instance-ended',
  ]);
  assert.ok(entries.every(entry =>
    entry.schema === DESKTOP_INSTANCE_LEDGER_SCHEMA &&
    entry.instanceId === UUID &&
    entry.at === '2026-12-07T10:00:00.000Z'));
  assert.deepEqual(entries[2], {
    schema: DESKTOP_INSTANCE_LEDGER_SCHEMA, at: '2026-12-07T10:00:00.000Z',
    instanceId: UUID, kind: 'intelligence-consult', requestId: 'a'.repeat(32),
    intent: 'ask', state: 'completed', outcome: 'completed', durationMs: 1234,
    engineId: 'llama.cpp-7ab4ee7b', modelId: 'qwen3.5-0.8b-q4_0',
  });
  assert.deepEqual(entries.map(entry => validateLedgerEntry(entry)), entries);
});

test('Desktop instance ledger never records credentials or invalid entries', t => {
  const dir = userData(t);
  const logs = [];
  const ledger = openDesktopInstanceLedger({
    userData: dir, binding: BINDING, log: message => logs.push(message),
    now: () => Date.parse('2026-12-07T10:00:00.000Z'),
  });
  assert.equal(ledger.record('instance-created'), true);
  assert.equal(ledger.record('not-a-kind'), false);
  assert.equal(ledger.record('host-bound', { token: 'deadbeef' }), false);
  assert.equal(ledger.record('host-bound', { nested: { authorization: 'Bearer x' } }), false);
  assert.equal(ledger.record('host-bound', { url: 'http://127.0.0.1:61030' }), true);
  const entries = readLedger(dir);
  assert.equal(entries.length, 2);
  assert.ok(!JSON.stringify(entries).match(/deadbeef|Bearer/),
    'a credential-looking detail never reaches the ledger');
  assert.ok(logs.length >= 3, 'every ignored entry is logged: ' + logs.join(' | '));
});

test('Desktop instance ledger rotates past its size budget', t => {
  const dir = userData(t);
  const logs = [];
  const ledger = openDesktopInstanceLedger({
    userData: dir, binding: BINDING, log: message => logs.push(message),
    now: () => Date.parse('2026-12-07T10:00:00.000Z'),
  });
  // Fill the ledger past 512 KiB with one long diagnostic detail each.
  const padding = 'x'.repeat(8000);
  for (let i = 0; i < 70; i++)
    assert.equal(ledger.record('host-bound', { note: padding, n: i }), true);
  assert.equal(existsSync(join(dir, DESKTOP_INSTANCE_LEDGER_FILENAME + '.1')), true,
    'the full ledger rotates to a single backup generation');
  assert.ok(readFileSync(join(dir, DESKTOP_INSTANCE_LEDGER_FILENAME), 'utf8').length > 0,
    'a fresh ledger starts after rotation');
  assert.equal(logs.length, 0, 'rotation logs nothing on success: ' + logs.join(' | '));
});

test('Desktop instance validation rejects bad bindings and bad instances', () => {
  assert.deepEqual(validateDesktopInstanceBinding(BINDING), BINDING);
  assert.equal(validateDesktopInstanceBinding(null), null);
  assert.throws(() => validateDesktopInstanceBinding(
    { ...BINDING, instanceId: 'not-a-uuid' }));
  assert.throws(() => validateDesktopInstanceBinding(
    { ...BINDING, catalogDigest: 'xyz' }));
  assert.throws(() => validateDesktopInstanceBinding(
    { ...BINDING, createdAt: 'yesterday' }));
  assert.throws(() => validateDesktopInstanceBinding(
    { instanceId: UUID, catalogDigest: DIGEST }));
  assert.throws(() => validateDesktopInstance(
    { schema: DESKTOP_INSTANCE_SCHEMA, app: 'x', version: '0.1.0', pid: 1,
      instanceId: UUID, catalogDigest: DIGEST, createdAt: '2026-12-07T10:00:00.000Z',
      extra: true }));
  assert.throws(() => openDesktopInstanceLedger(
    { userData: '/tmp', binding: null }));
  assert.throws(() => openDesktopInstanceLedger(
    { userData: '/tmp', binding: { ...BINDING, instanceId: OTHER_UUID.slice(0, 8) } }));
  assert.throws(() => createDesktopInstance(
    { userData: '/tmp', app: 'x', version: '0.1.0', pid: 0 }));
  assert.throws(() => createDesktopInstance(
    { userData: '/tmp', app: 'x', version: '0.1.0', pid: 1, randomUUIDImpl: 'no' }));
});

test('Desktop instance ledger and health snapshot reject the same credential keys', t => {
  // Parity guard: the credential-key rule is one rule in two modules.
  // If either module relaxes it, this test fails until both agree again.
  const { validateDesktopHealth } = require('./desktop-health.cjs');
  const dir = userData(t);
  const ledger = openDesktopInstanceLedger({
    userData: dir, binding: BINDING, log: () => {},
    now: () => Date.parse('2026-12-07T10:00:00.000Z'),
  });
  const bad = { token: 'x', cookie: 'x', secret: 'x', password: 'x',
    credential: 'x', authorization: 'x' };
  for (const key of Object.keys(bad)) {
    assert.equal(ledger.record('host-bound', { [key]: 'x' }), false,
      'ledger must reject ' + key);
  }
  const health = {
    schema: 'ordax.desktop-health/1', app: 'OrdaX OS Desktop Dev',
    version: '0.1.0-alpha.21', pid: 8024, activeSha: null, sourceSha: null,
    host: null, native: { state: 'starting' }, surface: { state: 'starting' },
    window: null, instance: null, session: null,
    previousInstanceUnclean: null, stages: [],
    updatedAt: '2026-12-07T10:00:00.000Z',
  };
  for (const key of Object.keys(bad)) {
    assert.throws(() => validateDesktopHealth({
      ...health,
      stages: [{ stage: 'boot-start', at: '2026-12-07T10:00:00.000Z', [key]: 'x' }],
    }), /credential/, 'health must reject ' + key);
  }
  // And a plain diagnostic detail passes in both.
  assert.equal(ledger.record('host-bound', { url: 'http://127.0.0.1:61030' }), true);
  assert.doesNotThrow(() => validateDesktopHealth({
    ...health,
    stages: [{ stage: 'boot-start', at: '2026-12-07T10:00:00.000Z', mode: 'installed' }],
  }));
});

test('Desktop instance ledger writer works from the Native host binding', t => {
  // The Native host child never creates an instance; it reopens the ledger
  // for the binding the Electron main process passed through the environment.
  const dir = userData(t);
  const main = createDesktopInstance({
    userData: dir, app: 'OrdaX OS Desktop Dev', version: '0.1.0-alpha.21',
    pid: 8024, now: () => Date.parse('2026-12-07T10:00:00.000Z'),
    randomUUIDImpl: () => UUID,
  });
  assert.equal(main.record('instance-created'), true);
  const child = openDesktopInstanceLedger({
    userData: dir, binding: main.getBinding(), log: () => {},
    now: () => Date.parse('2026-12-07T10:01:00.000Z'),
  });
  assert.equal(child.record('intelligence-consult',
    { requestId: 'b'.repeat(32), intent: 'ask', state: 'accepted' }), true);
  const entries = readLedger(dir);
  assert.equal(entries.length, 2);
  assert.equal(entries[1].at, '2026-12-07T10:01:00.000Z');
  assert.equal(entries[1].instanceId, UUID);
});

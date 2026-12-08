'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const { mkdtempSync, writeFileSync, readFileSync, existsSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const {
  DESKTOP_MAIN_HEARTBEAT_INTERVAL_MS,
  detectPreviousInstanceUnclean,
  createDesktopMainHeartbeat,
} = require('./desktop-main-heartbeat.cjs');
const { DESKTOP_INSTANCE_LEDGER_FILENAME } = require('./desktop-instance.cjs');

const CURRENT = '123e4567-e89b-42d3-a456-426614174000';
const PREVIOUS = 'eeb7aa0e-80da-46b9-bcef-b5f8634e1c61';
const OLDER = '55d481b7-80db-4f0b-b3ca-cceee54429a4';
const T0 = '2026-12-07T23:39:08.000Z';
const T1 = '2026-12-07T23:46:02.000Z';
const T2 = '2026-12-08T03:34:34.000Z';
const NOW = Date.parse('2026-12-08T06:00:00.000Z');
function entry(instanceId, kind, at, detail = {}) {
  return { schema: 'ordax.desktop-instance-ledger/1', at, instanceId, kind, ...detail };
}
function ledgerDir(t, files = {}) {
  const userData = mkdtempSync(join(tmpdir(), 'ordax-main-heartbeat-'));
  t.after(() => rmSync(userData, { recursive: true, force: true }));
  for (const [name, lines] of Object.entries(files)) {
    const text = lines.map(line =>
      typeof line === 'string' ? line : JSON.stringify(line)).join('\n') + '\n';
    writeFileSync(join(userData, name), text, 'utf8');
  }
  return userData;
}
function check(t, userData, currentInstanceId = CURRENT) {
  const logs = [];
  const result = detectPreviousInstanceUnclean({
    userData, currentInstanceId, log: message => logs.push(message), now: () => NOW,
  });
  return { result, logs };
}

test('detects the PID 3016 case: previous instance created and bound, never ended', t => {
  const userData = ledgerDir(t, {
    [DESKTOP_INSTANCE_LEDGER_FILENAME]: [
      entry(PREVIOUS, 'instance-created', T0),
      entry(PREVIOUS, 'host-bound', T1, { pid: 10044 }),
      entry(CURRENT, 'instance-created', '2026-12-08T04:59:14.000Z'),
    ],
  });
  const { result } = check(t, userData);
  assert.equal(result.unclean, true);
  assert.equal(result.instanceId, PREVIOUS);
  assert.equal(result.lastEventKind, 'host-bound');
  assert.equal(result.lastEventAt, T1);
  assert.equal(result.detectedAt, '2026-12-08T06:00:00.000Z');
  assert.equal(result.reason, 'unclean');
});

test('reports clean when the previous instance ended', t => {
  const userData = ledgerDir(t, {
    [DESKTOP_INSTANCE_LEDGER_FILENAME]: [
      entry(PREVIOUS, 'instance-created', T0),
      entry(PREVIOUS, 'host-bound', T1),
      entry(PREVIOUS, 'instance-ended', T2, { reason: 'application-quit' }),
      entry(CURRENT, 'instance-created', '2026-12-08T04:59:14.000Z'),
    ],
  });
  const { result } = check(t, userData);
  assert.equal(result.unclean, false);
  assert.equal(result.reason, 'clean');
  assert.equal(result.instanceId, null);
});

test('reports the newest previous instance when an older one ended cleanly', t => {
  const userData = ledgerDir(t, {
    [DESKTOP_INSTANCE_LEDGER_FILENAME]: [
      entry(OLDER, 'instance-created', '2026-12-07T10:00:00.000Z'),
      entry(OLDER, 'instance-ended', '2026-12-07T11:00:00.000Z', { reason: 'all-windows-closed' }),
      entry(PREVIOUS, 'instance-created', T0),
      entry(CURRENT, 'instance-created', '2026-12-08T04:59:14.000Z'),
    ],
  });
  const { result } = check(t, userData);
  assert.equal(result.unclean, true);
  assert.equal(result.instanceId, PREVIOUS);
  assert.equal(result.lastEventKind, 'instance-created');
});

test('reports no-previous-instance when the ledger has only this boot', t => {
  const userData = ledgerDir(t, {
    [DESKTOP_INSTANCE_LEDGER_FILENAME]: [
      entry(CURRENT, 'instance-created', '2026-12-08T04:59:14.000Z'),
    ],
  });
  const { result } = check(t, userData);
  assert.equal(result.unclean, false);
  assert.equal(result.reason, 'no-previous-instance');
});

test('reports no-ledger on a first boot without a ledger file', t => {
  const userData = ledgerDir(t, {});
  const { result } = check(t, userData);
  assert.equal(result.unclean, false);
  assert.equal(result.reason, 'no-ledger');
});

test('skips corrupt lines and still detects the unclean instance', t => {
  const userData = ledgerDir(t, {
    [DESKTOP_INSTANCE_LEDGER_FILENAME]: [
      'this is not json',
      JSON.stringify({ schema: 'ordax.other/1', at: T0, instanceId: PREVIOUS, kind: 'instance-created' }),
      entry(PREVIOUS, 'instance-created', T0),
      '{bad json',
      entry(PREVIOUS, 'host-bound', T1),
      entry(CURRENT, 'instance-created', '2026-12-08T04:59:14.000Z'),
    ],
  });
  const { result, logs } = check(t, userData);
  assert.equal(result.unclean, true);
  assert.equal(result.instanceId, PREVIOUS);
  assert.ok(logs.some(message => /skipped 3 invalid line/.test(message)),
    'corrupt lines are counted in the log: ' + logs.join(' | '));
});

test('reads the rotated .1 ledger when the previous instance is only there', t => {
  const userData = ledgerDir(t, {
    [DESKTOP_INSTANCE_LEDGER_FILENAME + '.1']: [
      entry(PREVIOUS, 'instance-created', T0),
      entry(PREVIOUS, 'host-bound', T1),
    ],
    [DESKTOP_INSTANCE_LEDGER_FILENAME]: [
      entry(CURRENT, 'instance-created', '2026-12-08T04:59:14.000Z'),
    ],
  });
  const { result } = check(t, userData);
  assert.equal(result.unclean, true);
  assert.equal(result.instanceId, PREVIOUS);
  assert.equal(result.lastEventKind, 'host-bound');
});

test('never throws on an unreadable ledger', t => {
  const logs = [];
  const result = detectPreviousInstanceUnclean({
    userData: 'C:\\nonexistent\\user-data', currentInstanceId: CURRENT,
    log: message => logs.push(message), now: () => NOW,
    readFile: () => { throw Error('access denied'); },
    exists: () => true,
  });
  assert.equal(result.unclean, false);
  assert.equal(result.reason, 'unreadable');
  assert.ok(logs.some(message => /unreadable/.test(message)));
});

test('detection fails fast on programming errors, not in production', () => {
  assert.throws(() => detectPreviousInstanceUnclean({ userData: '' }), /userData/);
  assert.throws(() => detectPreviousInstanceUnclean({
    userData: 'x', currentInstanceId: 'no',
  }), /instance id/);
  assert.doesNotThrow(() => detectPreviousInstanceUnclean({
    userData: 'C:\\nonexistent\\user-data', currentInstanceId: null,
    log: () => {}, readFile: readFileSync, exists: existsSync,
  }));
});

function heartbeatHarness(options = {}) {
  const logs = [];
  const clock = { now: 0 };
  const timers = [];
  let timerId = 0;
  const heartbeat = createDesktopMainHeartbeat({
    log: options.log ?? (message => logs.push(message)),
    instanceId: 'instanceId' in options ? options.instanceId : CURRENT, pid: 8952,
    intervalMs: options.intervalMs, now: () => clock.now,
    setIntervalImpl: (fn, ms) => {
      const id = ++timerId;
      timers.push({ id, fn, ms });
      return { id, unref: () => {} };
    },
    clearIntervalImpl: (timer) => {
      const index = timers.findIndex(entry => entry.id === timer.id);
      if (index >= 0) timers.splice(index, 1);
    },
  });
  return { heartbeat, logs, clock, timers };
}

test('heartbeat logs pid, instance and uptime every interval, and stops cleanly', () => {
  const { heartbeat, logs, clock, timers } = heartbeatHarness();
  assert.equal(heartbeat.start(), true);
  assert.equal(heartbeat.start(), false, 'a second start is a no-op');
  assert.equal(timers.length, 1);
  assert.equal(timers[0].ms, DESKTOP_MAIN_HEARTBEAT_INTERVAL_MS);
  assert.equal(timers[0].ms, 30000);
  heartbeat.tick();
  assert.deepEqual(logs, [
    'Desktop main heartbeat: pid=8952 instance=' + CURRENT + ' uptime=0s',
  ]);
  clock.now = 65000;
  timers[0].fn();
  assert.equal(logs[1],
    'Desktop main heartbeat: pid=8952 instance=' + CURRENT + ' uptime=65s');
  assert.equal(heartbeat.stop(), true);
  assert.equal(timers.length, 0);
  assert.equal(heartbeat.stop(), false, 'a second stop is a no-op');
  heartbeat.tick();
  assert.equal(logs.length, 2, 'no beat after stop');
});

test('heartbeat honors a custom interval and logs unknown without an instance', () => {
  const { heartbeat, logs, timers } = heartbeatHarness({ intervalMs: 5000, instanceId: null });
  assert.equal(heartbeat.start(), true);
  assert.equal(timers[0].ms, 5000);
  heartbeat.tick();
  assert.equal(logs[0], 'Desktop main heartbeat: pid=8952 instance=unknown uptime=0s');
});

test('heartbeat never throws when logging fails', () => {
  const { heartbeat } = heartbeatHarness({ log: () => { throw Error('log gone'); } });
  assert.equal(heartbeat.start(), true);
  assert.doesNotThrow(() => heartbeat.tick());
  assert.equal(heartbeat.stop(), true);
});

test('heartbeat fails fast on programming errors', () => {
  assert.throws(() => createDesktopMainHeartbeat({ log: () => {}, pid: 0 }), /process id/);
  assert.throws(() => createDesktopMainHeartbeat({
    log: () => {}, instanceId: 'no', pid: 1,
  }), /instance id/);
  assert.throws(() => createDesktopMainHeartbeat({
    log: () => {}, pid: 1, intervalMs: 0,
  }), /interval/);
});

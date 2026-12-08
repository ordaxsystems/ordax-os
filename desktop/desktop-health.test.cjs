'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const { mkdtempSync, readFileSync, existsSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const {
  DESKTOP_HEALTH_SCHEMA,
  DESKTOP_HEALTH_FILENAME,
  DESKTOP_HEALTH_STAGES,
  validateDesktopHealth,
  createDesktopHealthRecorder,
} = require('./desktop-health.cjs');

const SHA = 'a'.repeat(40);
const OTHER_SHA = 'b'.repeat(40);
const WINDOW = Object.freeze({
  hwnd: '0xE067E', pid: 8024, visible: true, minimized: false,
  maximized: false, fullscreen: false, focused: true,
  bounds: { x: 100, y: 100, width: 1350, height: 820 },
  normalBounds: { x: 100, y: 100, width: 1350, height: 820 },
});
function recorder(t, options = {}) {
  const userData = mkdtempSync(join(tmpdir(), 'ordax-desktop-health-'));
  t.after(() => rmSync(userData, { recursive: true, force: true }));
  const logs = [];
  const clock = { now: Date.parse('2026-12-07T10:00:00.000Z') };
  const timers = [];
  let timerId = 0;
  const health = createDesktopHealthRecorder({
    userData, app: 'OrdaX OS Desktop Dev', version: '0.1.0-alpha.21',
    pid: 8024, log: message => logs.push(message), now: () => clock.now,
    setTimeoutImpl: (fn) => {
      const id = ++timerId;
      timers.push({ id, fn });
      return id;
    },
    clearTimeoutImpl: (id) => {
      const index = timers.findIndex(entry => entry.id === id);
      if (index >= 0) timers.splice(index, 1);
    },
    readWindow: options.readWindow ?? null,
    ...options.overrides,
  });
  return { userData, health, logs, clock, timers,
    read: () => JSON.parse(readFileSync(join(userData, DESKTOP_HEALTH_FILENAME), 'utf8')) };
}
test('Desktop health recorder publishes version, SHAs, host and boot stages without a window', t => {
  const { health, read, userData } = recorder(t);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.BOOT_START), true);
  assert.equal(health.update({
    activeSha: SHA, sourceSha: OTHER_SHA,
    host: { url: 'http://127.0.0.1:61030', port: 61030, mode: 'installed', pid: 9100 },
    native: { state: 'ready' }, surface: { state: 'ready' },
  }), true);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.SURFACE_READY), true);
  const published = read();
  assert.equal(published.schema, DESKTOP_HEALTH_SCHEMA);
  assert.equal(published.app, 'OrdaX OS Desktop Dev');
  assert.equal(published.version, '0.1.0-alpha.21');
  assert.equal(published.pid, 8024);
  assert.equal(published.activeSha, SHA);
  assert.equal(published.sourceSha, OTHER_SHA);
  assert.deepEqual(published.host,
    { url: 'http://127.0.0.1:61030', port: 61030, mode: 'installed', pid: 9100 });
  assert.deepEqual(published.native, { state: 'ready' });
  assert.deepEqual(published.surface, { state: 'ready' });
  assert.equal(published.window, null);
  assert.equal(published.instance, null);
  assert.equal(published.previousInstanceUnclean, null);
  assert.deepEqual(published.stages.map(entry => entry.stage),
    ['boot-start', 'surface-ready']);
  assert.ok(published.stages.every(entry => entry.at === '2026-12-07T10:00:00.000Z'));
  assert.equal(published.updatedAt, '2026-12-07T10:00:00.000Z');
  assert.deepEqual(validateDesktopHealth(published), published);
  assert.equal(existsSync(join(userData, DESKTOP_HEALTH_FILENAME + '.tmp')), false,
    'the atomic write leaves no temp file behind');
});

test('Desktop health recorder publishes the instance binding', t => {
  const { health, read } = recorder(t);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.BOOT_START), true);
  assert.equal(read().instance, null);
  const binding = { instanceId: '123e4567-e89b-42d3-a456-426614174000',
    catalogDigest: 'a'.repeat(64), createdAt: '2026-12-07T10:00:00.000Z' };
  assert.equal(health.update({ instance: binding }), true);
  assert.deepEqual(read().instance, binding);
  assert.equal(health.update({ instance: { ...binding, instanceId: 'no' } }), false);
  assert.deepEqual(read().instance, binding,
    'a bad binding never replaces the good one');
});

test('Desktop health recorder publishes the login attestation', t => {
  const { health, read } = recorder(t);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.BOOT_START), true);
  assert.equal(read().session, null);
  const session = { schema: 'ordax.desktop-session/1', accountAuthenticated: true,
    pinUnlocked: false, subjectFingerprint: 'c'.repeat(64),
    attestedAt: '2026-12-07T10:00:00.000Z' };
  assert.equal(health.update({ session }), true);
  assert.deepEqual(read().session, session);
  assert.equal(health.update({ session: { ...session, subjectFingerprint: 'no' } }), false);
  assert.deepEqual(read().session, session,
    'a bad attestation never replaces the good one');
  assert.equal(health.update({ session: { ...session, email: 'owner@example.invalid' } }), false);
  assert.deepEqual(read().session, session,
    'personal data never reaches the snapshot');
});

test('Desktop health recorder publishes the previous instance unclean report', t => {
  const { health, read } = recorder(t);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.BOOT_START), true);
  assert.equal(read().previousInstanceUnclean, null);
  const report = { instanceId: 'eeb7aa0e-80da-46b9-bcef-b5f8634e1c61',
    lastEventKind: 'host-bound', lastEventAt: '2026-12-07T23:46:02.000Z',
    detectedAt: '2026-12-08T06:00:00.000Z' };
  assert.equal(health.update({ previousInstanceUnclean: report }), true);
  assert.deepEqual(read().previousInstanceUnclean, report);
  assert.equal(health.update({ previousInstanceUnclean: { ...report, instanceId: 'no' } }), false);
  assert.deepEqual(read().previousInstanceUnclean, report,
    'a bad report never replaces the good one');
  assert.equal(health.update({ previousInstanceUnclean: { ...report, lastEventKind: 'crashed' } }), false);
  assert.deepEqual(read().previousInstanceUnclean, report,
    'only a real ledger kind is accepted');
  assert.equal(health.update({ previousInstanceUnclean: null }), true);
  assert.equal(read().previousInstanceUnclean, null,
    'a clean boot clears the report');
});

test('Desktop health recorder carries the live window snapshot on every write', t => {
  const current = { ...WINDOW };
  const { health, read, timers } = recorder(t, { readWindow: () => ({ ...current }) });
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.BOOT_START), true);
  assert.deepEqual(read().window, WINDOW);
  current.minimized = true;
  current.visible = false;
  current.focused = false;
  current.hwnd = '0xE067E';
  health.requestWindowRefresh();
  health.requestWindowRefresh();
  assert.equal(timers.length, 1, 'window moves debounce into one write');
  timers[0].fn();
  const published = read();
  assert.equal(published.window.minimized, true);
  assert.equal(published.window.visible, false);
  assert.equal(published.window.focused, false);
  assert.equal(published.window.hwnd, '0xE067E');
});

test('Desktop health recorder never fails the boot on invalid stages, fields or credentials', t => {
  const { health, read, logs } = recorder(t);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.BOOT_START), true);
  assert.equal(health.record('not-a-stage'), false);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.HOST_FAILED, { token: 'deadbeef' }), false);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.HOST_FAILED, { reason: 'exited', code: 1 }), true);
  assert.equal(health.update({ activeSha: 'not-a-sha' }), false);
  assert.equal(health.update({ host: { url: 'http://example.com/', port: 80, mode: 'installed', pid: 1 } }), false);
  assert.equal(health.update({ unknownField: true }), false);
  assert.equal(health.update({ surface: { state: 'ready' } }), true);
  const published = read();
  assert.deepEqual(published.stages.map(entry => entry.stage),
    ['boot-start', 'host-failed']);
  assert.deepEqual(published.stages[1], {
    stage: 'host-failed', at: '2026-12-07T10:00:00.000Z', reason: 'exited', code: 1,
  });
  assert.equal(published.activeSha, null);
  assert.equal(published.host, null);
  assert.deepEqual(published.surface, { state: 'ready' });
  assert.ok(logs.length >= 4, 'every ignored write is logged: ' + logs.join(' | '));
  assert.ok(!JSON.stringify(published).match(/deadbeef/),
    'a credential-looking stage detail never reaches the snapshot');
});

test('Desktop health stage detail cannot clobber the stage name or timestamp', t => {
  const { health, read } = recorder(t);
  assert.equal(health.record(DESKTOP_HEALTH_STAGES.HOST_FAILED,
    { stage: 'not reached', reason: 'exited', code: 1 }), true);
  const published = read();
  assert.equal(published.stages.length, 1);
  assert.equal(published.stages[0].stage, 'host-failed');
  assert.equal(published.stages[0].at, '2026-12-07T10:00:00.000Z');
  assert.equal(published.stages[0].reason, 'exited');
  assert.equal(published.stages[0].code, 1);
});

test('Desktop health validation rejects tampered snapshots and bad window handles', () => {
  const valid = {
    schema: DESKTOP_HEALTH_SCHEMA, app: 'OrdaX OS Desktop Dev',
    version: '0.1.0-alpha.21', pid: 8024, activeSha: SHA, sourceSha: null,
    host: null, native: { state: 'starting' }, surface: { state: 'starting' },
    window: WINDOW, instance: null, session: null,
    previousInstanceUnclean: null, stages: [],
    updatedAt: '2026-12-07T10:00:00.000Z',
  };
  assert.deepEqual(validateDesktopHealth(valid), valid);
  assert.throws(() => validateDesktopHealth({ ...valid, schema: 'ordax.other/1' }));
  assert.throws(() => validateDesktopHealth({ ...valid, version: 'yesterday' }));
  assert.throws(() => validateDesktopHealth({ ...valid, activeSha: 'xyz' }));
  assert.throws(() => validateDesktopHealth({
    ...valid, window: { ...WINDOW, hwnd: 'E067E' },
  }), /Invalid Desktop health window/);
  assert.throws(() => validateDesktopHealth({
    ...valid, window: { ...WINDOW, bounds: { x: 0, y: 0, width: 0, height: 10 } },
  }));
  assert.throws(() => validateDesktopHealth({
    ...valid, stages: [{ stage: 'boot-start', at: 'not-a-date' }],
  }));
  assert.throws(() => validateDesktopHealth({
    ...valid, host: { url: 'http://127.0.0.1:61030', port: 99999, mode: 'installed', pid: 1 },
  }));
  assert.throws(() => validateDesktopHealth({
    ...valid, instance: { instanceId: 'no', catalogDigest: 'a'.repeat(64),
      createdAt: '2026-12-07T10:00:00.000Z' },
  }));
  assert.deepEqual(validateDesktopHealth({
    ...valid, instance: { instanceId: '123e4567-e89b-42d3-a456-426614174000',
      catalogDigest: 'a'.repeat(64), createdAt: '2026-12-07T10:00:00.000Z' },
  }).instance, { instanceId: '123e4567-e89b-42d3-a456-426614174000',
    catalogDigest: 'a'.repeat(64), createdAt: '2026-12-07T10:00:00.000Z' });
  assert.throws(() => validateDesktopHealth({
    ...valid, session: { schema: 'ordax.desktop-session/1',
      accountAuthenticated: true, pinUnlocked: true,
      subjectFingerprint: 'not-a-fingerprint', attestedAt: '2026-12-07T10:00:00.000Z' },
  }));
  assert.deepEqual(validateDesktopHealth({
    ...valid, session: { schema: 'ordax.desktop-session/1',
      accountAuthenticated: true, pinUnlocked: false,
      subjectFingerprint: 'c'.repeat(64), attestedAt: '2026-12-07T10:00:00.000Z' },
  }).session, { schema: 'ordax.desktop-session/1',
    accountAuthenticated: true, pinUnlocked: false,
    subjectFingerprint: 'c'.repeat(64), attestedAt: '2026-12-07T10:00:00.000Z' });
  assert.throws(() => validateDesktopHealth({
    ...valid, previousInstanceUnclean: { instanceId: 'no',
      lastEventKind: 'host-bound', lastEventAt: '2026-12-07T23:46:02.000Z',
      detectedAt: '2026-12-08T06:00:00.000Z' },
  }));
  assert.throws(() => validateDesktopHealth({
    ...valid, previousInstanceUnclean: { instanceId: 'eeb7aa0e-80da-46b9-bcef-b5f8634e1c61',
      lastEventKind: 'crashed', lastEventAt: '2026-12-07T23:46:02.000Z',
      detectedAt: '2026-12-08T06:00:00.000Z' },
  }));
  assert.deepEqual(validateDesktopHealth({
    ...valid, previousInstanceUnclean: { instanceId: 'eeb7aa0e-80da-46b9-bcef-b5f8634e1c61',
      lastEventKind: 'host-bound', lastEventAt: '2026-12-07T23:46:02.000Z',
      detectedAt: '2026-12-08T06:00:00.000Z' },
  }).previousInstanceUnclean, { instanceId: 'eeb7aa0e-80da-46b9-bcef-b5f8634e1c61',
    lastEventKind: 'host-bound', lastEventAt: '2026-12-07T23:46:02.000Z',
    detectedAt: '2026-12-08T06:00:00.000Z' });
});

test('Desktop health constructor fails fast on programming errors, not in production', t => {
  const userData = mkdtempSync(join(tmpdir(), 'ordax-desktop-health-'));
  t.after(() => rmSync(userData, { recursive: true, force: true }));
  assert.throws(() => createDesktopHealthRecorder({ userData, app: 'x', version: 'bad', pid: 1 }));
  assert.throws(() => createDesktopHealthRecorder({ userData, app: 'x', version: '0.1.0', pid: 0 }));
  assert.throws(() => createDesktopHealthRecorder({ userData, app: 'x', version: '0.1.0', pid: 1, readWindow: 'no' }));
  assert.doesNotThrow(() => createDesktopHealthRecorder({
    userData, app: 'x', version: '0.1.0-alpha.21', pid: 1, log: () => {},
  }));
});

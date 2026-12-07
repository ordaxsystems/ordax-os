'use strict';
const assert = require('node:assert/strict');
const test = require('node:test');
const { createHash } = require('node:crypto');
const {
  DESKTOP_SESSION_SCHEMA,
  validateDesktopSession,
  subjectFingerprint,
  createDesktopSessionAttestation,
} = require('./desktop-session.cjs');

const SUBJECT = '0197a1b2-1111-4222-8333-444455556666';
const FINGERPRINT = createHash('sha256').update(SUBJECT, 'utf8').digest('hex');
const AT = '2026-12-07T22:30:00.000Z';
function attestation(overrides = {}) {
  return createDesktopSessionAttestation({
    getNativeUrl: () => 'http://127.0.0.1:61030',
    getLocalSessionToken: () => 'a'.repeat(64),
    fetchImpl: async (url) => {
      if (url.endsWith('/auth/session')) {
        return { status: 200, json: async () => ({
          $schema: 'prototype-ordax.public-identity-session/1',
          authenticated: true, status: 'authenticated', provider: 'ordax',
          subject: SUBJECT, email: 'owner@example.invalid',
        }) };
      }
      return { status: 200, json: async () => ({
        schema: 'ordax.local-session/1', state: 'unlocked',
        credentialConfigured: true,
        protectionScope: 'surface-session-not-storage-encryption',
      }) };
    },
    log: () => {},
    now: () => Date.parse(AT),
    ...overrides,
  });
}

test('Desktop session attestation reports account + PIN with a subject fingerprint, never the subject', async () => {
  const read = await attestation().read();
  assert.deepEqual(read, {
    schema: DESKTOP_SESSION_SCHEMA,
    accountAuthenticated: true,
    pinUnlocked: true,
    subjectFingerprint: FINGERPRINT,
    attestedAt: AT,
  });
  assert.equal(JSON.stringify(read).includes(SUBJECT), false,
    'the account subject never leaves the Desktop');
  assert.equal(JSON.stringify(read).includes('owner@example.invalid'), false,
    'the account email never leaves the Desktop');
  assert.equal(subjectFingerprint(SUBJECT), FINGERPRINT);
  assert.equal(subjectFingerprint(''), null);
  assert.equal(subjectFingerprint(null), null);
});

test('Desktop session attestation reports anonymous and locked states distinctly', async () => {
  const anonymous = await attestation({ fetchImpl: async (url) => {
    if (url.endsWith('/auth/session')) {
      return { status: 200, json: async () => ({
        $schema: 'prototype-ordax.public-identity-session/1',
        authenticated: false, status: 'anonymous', provider: 'unconfigured',
        accountCloseEnabled: false,
      }) };
    }
    return { status: 200, json: async () => ({
      schema: 'ordax.local-session/1', state: 'locked',
      credentialConfigured: true,
      protectionScope: 'surface-session-not-storage-encryption',
    }) };
  } }).read();
  assert.deepEqual(anonymous, {
    schema: DESKTOP_SESSION_SCHEMA,
    accountAuthenticated: false,
    pinUnlocked: false,
    subjectFingerprint: null,
    attestedAt: AT,
  });
});

test('Desktop session attestation fails closed when the Native host is unreachable or lies', async () => {
  const down = await attestation({
    fetchImpl: async () => { throw Error('connection refused'); },
  }).read();
  assert.deepEqual(down, {
    schema: DESKTOP_SESSION_SCHEMA,
    accountAuthenticated: false,
    pinUnlocked: false,
    subjectFingerprint: null,
    attestedAt: AT,
  });
  const lying = await attestation({
    fetchImpl: async (url) => {
      if (url.endsWith('/auth/session')) {
        return { status: 200, json: async () => ({
          $schema: 'prototype-ordax.public-identity-session/1',
          authenticated: true, status: 'authenticated', provider: 'ordax',
          subject: SUBJECT, email: 'x',
        }) };
      }
      return { status: 503, json: async () => ({}) };
    },
  }).read();
  assert.equal(lying.accountAuthenticated, true);
  assert.equal(lying.pinUnlocked, false,
    'an unreadable PIN state is locked, never assumed unlocked');
  assert.equal(lying.subjectFingerprint, FINGERPRINT);
  const noUrl = await attestation({ getNativeUrl: () => null }).read();
  assert.equal(noUrl.accountAuthenticated, false);
  assert.equal(noUrl.pinUnlocked, false);
});

test('Desktop session attestation validation rejects tampered snapshots', () => {
  const valid = {
    schema: DESKTOP_SESSION_SCHEMA, accountAuthenticated: true,
    pinUnlocked: true, subjectFingerprint: FINGERPRINT, attestedAt: AT,
  };
  assert.deepEqual(validateDesktopSession(valid), valid);
  assert.equal(validateDesktopSession(null), null);
  assert.throws(() => validateDesktopSession({ ...valid, schema: 'ordax.other/1' }));
  assert.throws(() => validateDesktopSession({ ...valid, subjectFingerprint: SUBJECT }));
  assert.throws(() => validateDesktopSession({ ...valid, subjectFingerprint: 'xyz' }));
  assert.throws(() => validateDesktopSession({ ...valid, attestedAt: 'yesterday' }));
  assert.throws(() => validateDesktopSession({ ...valid, email: 'owner@example.invalid' }));
  assert.throws(() => validateDesktopSession({ ...valid, subject: SUBJECT }));
  assert.throws(() => createDesktopSessionAttestation({}));
  assert.throws(() => createDesktopSessionAttestation({
    getNativeUrl: () => 'http://127.0.0.1:1', getLocalSessionToken: 'no',
  }));
});

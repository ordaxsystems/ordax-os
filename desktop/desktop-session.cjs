'use strict';
// Single owner for the Desktop login attestation (D2).
//
// The Electron main process reads its own Native host loopback — the account
// session (GET /auth/session) and the local PIN session
// (GET /__ordax/native/local-session) — and publishes the result as a
// `ordax.desktop-session/1` attestation in desktop-health.json. The Product
// Runtime forwards it in its presence/heartbeat; the gateway stores it,
// projects it on ordax_targets and, behind the PRODUCT_DESKTOP_LOGIN_REQUIRED
// flag, requires it before enqueueing device actions.
//
// The attestation carries NO credential and NO personal data: the account
// subject becomes a SHA-256 fingerprint, the email never leaves the Desktop,
// and the tokens that gate the loopback routes are never written anywhere.
// Anything unreadable fails closed as "not authenticated / locked", never as
// "unknown means logged in".
const { createHash } = require('node:crypto');

const DESKTOP_SESSION_SCHEMA = 'ordax.desktop-session/1';
const ACCOUNT_SESSION_SCHEMA = 'prototype-ordax.public-identity-session/1';
const LOCAL_SESSION_SCHEMA = 'ordax.local-session/1';
const ACCOUNT_SESSION_PATH = '/auth/session';
const LOCAL_SESSION_PATH = '/__ordax/native/local-session';
const LOCAL_SESSION_TOKEN_HEADER = 'x-ordax-local-session-token';
const SHA256_HEX = /^[0-9a-f]{64}$/;
const FETCH_TIMEOUT_MS = 5000;

function isPlainObject(value) {
  return value !== null && typeof value === 'object' &&
    !Array.isArray(value) && Object.getPrototypeOf(value) === Object.prototype;
}
function isIsoString(value) {
  return typeof value === 'string' && Number.isFinite(Date.parse(value));
}
// A subject fingerprint binds the attestation to one account without ever
// carrying the subject (or email) itself. Null when anonymous or unknown.
function subjectFingerprint(subject) {
  if (typeof subject !== 'string' || !subject) return null;
  return createHash('sha256').update(subject, 'utf8').digest('hex');
}
function validateDesktopSession(value) {
  if (value === null) return null;
  if (!isPlainObject(value) || value.schema !== DESKTOP_SESSION_SCHEMA ||
      typeof value.accountAuthenticated !== 'boolean' ||
      typeof value.pinUnlocked !== 'boolean' ||
      !(value.subjectFingerprint === null ||
        (typeof value.subjectFingerprint === 'string' &&
          SHA256_HEX.test(value.subjectFingerprint))) ||
      !isIsoString(value.attestedAt))
    throw Error('Invalid Desktop login attestation');
  if (Object.keys(value).length !== 5)
    throw Error('Invalid Desktop login attestation');
  return Object.freeze({
    schema: DESKTOP_SESSION_SCHEMA,
    accountAuthenticated: value.accountAuthenticated,
    pinUnlocked: value.pinUnlocked,
    subjectFingerprint: value.subjectFingerprint,
    attestedAt: value.attestedAt,
  });
}

// Reads the two Desktop sessions from the Native host loopback. The account
// route is loopback-only by itself; the local-session route needs the launch
// token the Electron main process already holds. Every failure — host down,
// non-200, malformed body, timeout — fails closed as not authenticated and
// locked, and is logged without ever including a token, cookie or subject.
function createDesktopSessionAttestation({
  getNativeUrl, getLocalSessionToken, fetchImpl = globalThis.fetch,
  log = () => {}, now = Date.now,
} = {}) {
  if (typeof getNativeUrl !== 'function')
    throw TypeError('Desktop session attestation requires the Native host URL reader');
  if (typeof getLocalSessionToken !== 'function')
    throw TypeError('Desktop session attestation requires the local session token reader');
  if (typeof fetchImpl !== 'function')
    throw TypeError('Desktop session attestation requires a fetch implementation');
  if (typeof log !== 'function' || typeof now !== 'function')
    throw TypeError('Desktop session attestation requires log and clock functions');
  const timeoutSignal = () => {
    if (typeof AbortSignal?.timeout === 'function') return AbortSignal.timeout(FETCH_TIMEOUT_MS);
    return undefined;
  };
  const readAccountSession = async () => {
    const base = getNativeUrl();
    if (typeof base !== 'string' || !base) return null;
    let response;
    try {
      response = await fetchImpl(base + ACCOUNT_SESSION_PATH,
        { method: 'GET', redirect: 'error', cache: 'no-store', signal: timeoutSignal() });
    } catch (error) {
      log('Desktop account session read failed: ' + String(error?.message ?? error));
      return null;
    }
    if (response?.status !== 200) return null;
    let value;
    try { value = await response.json(); } catch { return null; }
    if (!isPlainObject(value) || value.$schema !== ACCOUNT_SESSION_SCHEMA) return null;
    if (value.authenticated !== true) return { authenticated: false, subject: null };
    if (typeof value.subject !== 'string' || !value.subject) return null;
    return { authenticated: true, subject: value.subject };
  };
  const readLocalSession = async () => {
    const base = getNativeUrl();
    const token = getLocalSessionToken();
    if (typeof base !== 'string' || !base) return null;
    if (typeof token !== 'string' || !SHA256_HEX.test(token)) {
      log('Desktop local session read skipped: no valid launch token');
      return null;
    }
    let response;
    try {
      response = await fetchImpl(base + LOCAL_SESSION_PATH, {
        method: 'GET',
        headers: { [LOCAL_SESSION_TOKEN_HEADER]: token },
        redirect: 'error', cache: 'no-store', signal: timeoutSignal(),
      });
    } catch (error) {
      log('Desktop local session read failed: ' + String(error?.message ?? error));
      return null;
    }
    if (response?.status !== 200) return null;
    let value;
    try { value = await response.json(); } catch { return null; }
    if (!isPlainObject(value) || value.schema !== LOCAL_SESSION_SCHEMA ||
        typeof value.state !== 'string') return null;
    return { unlocked: value.state === 'unlocked' };
  };
  const read = async () => {
    const attestedAt = new Date(now()).toISOString();
    const account = await readAccountSession();
    const local = await readLocalSession();
    return validateDesktopSession({
      schema: DESKTOP_SESSION_SCHEMA,
      accountAuthenticated: account?.authenticated === true,
      pinUnlocked: local?.unlocked === true,
      subjectFingerprint: account?.authenticated === true
        ? subjectFingerprint(account.subject) : null,
      attestedAt,
    });
  };
  return Object.freeze({ read });
}
module.exports = {
  DESKTOP_SESSION_SCHEMA,
  ACCOUNT_SESSION_PATH,
  LOCAL_SESSION_PATH,
  validateDesktopSession,
  subjectFingerprint,
  createDesktopSessionAttestation,
};

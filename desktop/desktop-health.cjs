'use strict';
// Single owner for the machine-readable Desktop health snapshot.
//
// The Electron main process writes desktop-health.json into its userData on
// every boot and on every relevant state change; the Product Runtime (and
// through it the MCP) reads that file with its existing computer file tools.
// No second channel, no token: this snapshot never carries launch tokens,
// observation tokens, cookies or any credential, only the app identity,
// source SHAs, loopback host address, live window state, the login
// attestation (account + PIN, subject as a SHA-256 fingerprint), the
// previous-instance unclean-shutdown report (instance id + last known
// event, no credentials) and boot stages with timestamps.
//
// The window entry mirrors the Forge binding principle (instance + versioned
// state): the live window is identified by its native handle, owning PID and
// versioned schema, so the MCP discovers the window without guessing by
// title. The schema, stage names and validation live here and nowhere else.
// The boot code, the host starter and the tests import these constants;
// never hand-copy the schema string or a stage name into main.cjs,
// host.cjs or a test.
const { join } = require('node:path');
const { writeFileSync, renameSync, rmSync } = require('node:fs');
const { validateDesktopInstanceBinding, LEDGER_KINDS } = require('./desktop-instance.cjs');
const { validateDesktopSession } = require('./desktop-session.cjs');

const DESKTOP_HEALTH_SCHEMA = 'ordax.desktop-health/1';
const DESKTOP_HEALTH_FILENAME = 'desktop-health.json';
const DESKTOP_HEALTH_MAX_BYTES = 64 * 1024;
const DESKTOP_HEALTH_MAX_STAGES = 64;

// Canonical boot stages, in the order a healthy boot emits them. A stage
// name is a code, not prose: the MCP and the log both match on it.
const DESKTOP_HEALTH_STAGES = Object.freeze({
  BOOT_START: 'boot-start',
  HOST_LISTENER_READY: 'host-listener-ready',
  HOST_HTTP_READY: 'host-http-ready',
  HOST_FAILED: 'host-failed',
  HOST_EXITED: 'host-exited',
  SURFACE_MOUNTED: 'surface-mounted',
  SURFACE_READY: 'surface-ready',
  CANDIDATE_COMMITTED: 'candidate-committed',
  BOOT_FAILED: 'boot-failed',
  SHUTDOWN_REQUESTED: 'shutdown-requested',
});
const STAGE_NAMES = new Set(Object.values(DESKTOP_HEALTH_STAGES));
const NATIVE_STATES = new Set(['starting', 'ready', 'failed', 'exited']);
const SURFACE_STATES = new Set(['starting', 'mounted', 'ready', 'failed']);
const HOST_MODES = new Set(['installed', 'vite-fallback']);

const SHA40 = /^[0-9a-f]{40}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const VERSION = /^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/;
const LOOPBACK_URL = /^http:\/\/127\.0\.0\.1:([1-9][0-9]{0,4})$/;
const HWND = /^0x[0-9A-F]+$/;

function isPlainObject(value) {
  return value !== null && typeof value === 'object' &&
    !Array.isArray(value) && Object.getPrototypeOf(value) === Object.prototype;
}
function isIsoString(value) {
  return typeof value === 'string' && Number.isFinite(Date.parse(value));
}
function isIntRect(value) {
  return isPlainObject(value) &&
    ['x', 'y', 'width', 'height'].every(key =>
      Number.isSafeInteger(value[key])) &&
    value.width > 0 && value.height > 0;
}
// Stage detail is diagnostic data only. Reject anything that cannot survive
// a JSON round-trip, anything nested too deep, and any key that could smuggle
// a credential into the snapshot.
function assertJsonSafe(value, depth = 0) {
  if (depth > 4) throw Error('Desktop health detail is nested too deep');
  if (value === null || typeof value === 'string' || typeof value === 'boolean')
    return;
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw Error('Desktop health detail must be finite');
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) assertJsonSafe(item, depth + 1);
    return;
  }
  if (isPlainObject(value)) {
    for (const [key, item] of Object.entries(value)) {
      if (/token|cookie|secret|password|credential|authorization/i.test(key))
        throw Error('Desktop health detail must never carry a credential field');
      assertJsonSafe(item, depth + 1);
    }
    return;
  }
  throw Error('Desktop health detail must be JSON data');
}
function validateHost(value) {
  if (value === null) return null;
  if (!isPlainObject(value) || Object.keys(value).length !== 4 ||
      typeof value.url !== 'string' || !LOOPBACK_URL.test(value.url) ||
      !Number.isSafeInteger(value.port) || value.port < 1 || value.port > 65535 ||
      Number(value.url.match(LOOPBACK_URL)[1]) !== value.port ||
      !HOST_MODES.has(value.mode) ||
      !(value.pid === null || (Number.isSafeInteger(value.pid) && value.pid > 0)))
    throw Error('Invalid Desktop health host');
  return Object.freeze({ url: value.url, port: value.port, mode: value.mode, pid: value.pid });
}
function validateStateField(value, states, field) {
  if (!isPlainObject(value) || Object.keys(value).length !== 1 ||
      !states.has(value.state))
    throw Error('Invalid Desktop health ' + field + ' state');
  return Object.freeze({ state: value.state });
}
function validateWindow(value) {
  if (value === null) return null;
  if (!isPlainObject(value) || Object.keys(value).length !== 9 ||
      !(value.hwnd === null || (typeof value.hwnd === 'string' && HWND.test(value.hwnd))) ||
      !Number.isSafeInteger(value.pid) || value.pid <= 0 ||
      typeof value.visible !== 'boolean' ||
      typeof value.minimized !== 'boolean' ||
      typeof value.maximized !== 'boolean' ||
      typeof value.fullscreen !== 'boolean' ||
      typeof value.focused !== 'boolean' ||
      !(value.bounds === null || isIntRect(value.bounds)) ||
      !(value.normalBounds === null || isIntRect(value.normalBounds)))
    throw Error('Invalid Desktop health window');
  return Object.freeze({
    hwnd: value.hwnd, pid: value.pid, visible: value.visible,
    minimized: value.minimized, maximized: value.maximized,
    fullscreen: value.fullscreen, focused: value.focused,
    bounds: value.bounds === null ? null : Object.freeze({ ...value.bounds }),
    normalBounds: value.normalBounds === null ? null : Object.freeze({ ...value.normalBounds }),
  });
}
function validateStage(value) {
  if (!isPlainObject(value) || typeof value.stage !== 'string' ||
      !STAGE_NAMES.has(value.stage) || !isIsoString(value.at))
    throw Error('Invalid Desktop health stage');
  const detail = { ...value };
  delete detail.stage;
  delete detail.at;
  assertJsonSafe(detail);
  return Object.freeze({ stage: value.stage, at: value.at, ...detail });
}
// The previous-instance report is the boot-time verdict of
// detectPreviousInstanceUnclean (desktop-main-heartbeat.cjs): null when
// the previous instance ended cleanly or there was none, otherwise the
// instance id plus the last event it is known to have written. It carries
// no credential and no log line, only ids and timestamps.
function validatePreviousInstanceUnclean(value) {
  if (value === null) return null;
  if (!isPlainObject(value) || Object.keys(value).length !== 4 ||
      typeof value.instanceId !== 'string' || !UUID.test(value.instanceId) ||
      typeof value.lastEventKind !== 'string' || !LEDGER_KINDS.has(value.lastEventKind) ||
      !isIsoString(value.lastEventAt) || !isIsoString(value.detectedAt))
    throw Error('Invalid Desktop previous instance report');
  return Object.freeze({ instanceId: value.instanceId,
    lastEventKind: value.lastEventKind, lastEventAt: value.lastEventAt,
    detectedAt: value.detectedAt });
}
function validateDesktopHealth(value) {
  if (!isPlainObject(value) || value.schema !== DESKTOP_HEALTH_SCHEMA ||
      typeof value.app !== 'string' || !value.app ||
      typeof value.version !== 'string' || !VERSION.test(value.version) ||
      !Number.isSafeInteger(value.pid) || value.pid <= 0 ||
      !(value.activeSha === null || (typeof value.activeSha === 'string' &&
        SHA40.test(value.activeSha))) ||
      !(value.sourceSha === null || (typeof value.sourceSha === 'string' &&
        SHA40.test(value.sourceSha))) ||
      !isIsoString(value.updatedAt) || !Array.isArray(value.stages) ||
      value.stages.length > DESKTOP_HEALTH_MAX_STAGES)
    throw Error('Invalid Desktop health snapshot');
  const keys = Object.keys(value);
  if (keys.length !== 15 || !['schema', 'app', 'version', 'pid', 'activeSha',
    'sourceSha', 'host', 'native', 'surface', 'window', 'instance', 'session',
    'previousInstanceUnclean', 'stages', 'updatedAt'].every(k => keys.includes(k)))
    throw Error('Invalid Desktop health snapshot');
  return Object.freeze({
    schema: DESKTOP_HEALTH_SCHEMA,
    app: value.app,
    version: value.version,
    pid: value.pid,
    activeSha: value.activeSha,
    sourceSha: value.sourceSha,
    host: validateHost(value.host),
    native: validateStateField(value.native, NATIVE_STATES, 'native'),
    surface: validateStateField(value.surface, SURFACE_STATES, 'surface'),
    window: validateWindow(value.window),
    instance: validateDesktopInstanceBinding(value.instance),
    session: validateDesktopSession(value.session),
    previousInstanceUnclean: validatePreviousInstanceUnclean(value.previousInstanceUnclean),
    stages: Object.freeze(value.stages.map(validateStage)),
    updatedAt: value.updatedAt,
  });
}

// Health is observability, never a boot dependency: a write failure is
// logged and the boot continues, and an invalid stage or field is ignored
// instead of throwing into the Electron boot path. Only the constructor
// arguments are validated strictly, so a programming error fails fast in
// tests instead of silently publishing a wrong snapshot.
function createDesktopHealthRecorder({
  userData, app, version, pid, log = () => {}, now = Date.now,
  setTimeoutImpl = setTimeout, clearTimeoutImpl = clearTimeout,
  readWindow = null,
} = {}) {
  if (typeof userData !== 'string' || !userData)
    throw TypeError('Desktop health requires the Electron userData directory');
  if (typeof app !== 'string' || !app)
    throw TypeError('Desktop health requires the application name');
  if (typeof version !== 'string' || !VERSION.test(version))
    throw TypeError('Desktop health requires a valid application version');
  if (!Number.isSafeInteger(pid) || pid <= 0)
    throw TypeError('Desktop health requires the owning process id');
  if (typeof log !== 'function' || typeof now !== 'function' ||
      typeof setTimeoutImpl !== 'function' || typeof clearTimeoutImpl !== 'function')
    throw TypeError('Desktop health requires log, clock and timer functions');
  if (readWindow !== null && typeof readWindow !== 'function')
    throw TypeError('Desktop health window reader must be a function');
  const path = join(userData, DESKTOP_HEALTH_FILENAME);
  const snapshot = {
    schema: DESKTOP_HEALTH_SCHEMA,
    app, version, pid,
    activeSha: null,
    sourceSha: null,
    host: null,
    native: { state: 'starting' },
    surface: { state: 'starting' },
    window: null,
    instance: null,
    session: null,
    previousInstanceUnclean: null,
    stages: [],
    updatedAt: new Date(now()).toISOString(),
  };
  let timer = null;
  const isoNow = () => new Date(now()).toISOString();
  const refreshWindow = () => {
    if (typeof readWindow !== 'function') return;
    let current = null;
    try { current = readWindow(); } catch (error) {
      log('Desktop health window read failed: ' + String(error?.message ?? error));
      return;
    }
    if (current === null) return;
    try { snapshot.window = validateWindow(current); }
    catch (error) {
      log('Desktop health window ignored: ' + String(error?.message ?? error));
    }
  };
  const write = () => {
    refreshWindow();
    snapshot.updatedAt = isoNow();
    let text;
    try {
      text = JSON.stringify(validateDesktopHealth(snapshot), null, 2) + '\n';
    } catch (error) {
      log('Desktop health snapshot invalid: ' + String(error?.message ?? error));
      return false;
    }
    if (Buffer.byteLength(text, 'utf8') > DESKTOP_HEALTH_MAX_BYTES) {
      log('Desktop health snapshot exceeds size budget; not published');
      return false;
    }
    const tmp = path + '.tmp';
    try {
      writeFileSync(tmp, text, { encoding: 'utf8', flag: 'w', mode: 0o600 });
      renameSync(tmp, path);
      return true;
    } catch (error) {
      try { rmSync(tmp, { force: true }); } catch {}
      log('Desktop health write failed: ' + String(error?.message ?? error));
      return false;
    }
  };
  const record = (stage, detail = {}) => {
    if (typeof stage !== 'string' || !STAGE_NAMES.has(stage)) {
      log('Desktop health stage ignored: ' + String(stage));
      return false;
    }
    // The stage name and timestamp are authoritative: a detail key must
    // never clobber them. The host-failed detail used to carry its own
    // `stage` field ('not reached'), which overwrote the stage name and
    // silently dropped every real host failure from the snapshot.
    let entry;
    try {
      entry = validateStage({ ...(isPlainObject(detail) ? detail : {}), stage, at: isoNow() });
    } catch (error) {
      log('Desktop health stage ignored: ' + String(error?.message ?? error));
      return false;
    }
    snapshot.stages.push(entry);
    while (snapshot.stages.length > DESKTOP_HEALTH_MAX_STAGES) {
      const index = snapshot.stages[0].stage === DESKTOP_HEALTH_STAGES.BOOT_START ? 1 : 0;
      snapshot.stages.splice(index, 1);
    }
    return write();
  };
  const update = (patch = {}) => {
    if (!isPlainObject(patch)) {
      log('Desktop health update ignored: patch must be an object');
      return false;
    }
    let changed = false;
    for (const key of ['activeSha', 'sourceSha']) {
      if (!(key in patch)) continue;
      const value = patch[key];
      if (value === null || (typeof value === 'string' && SHA40.test(value))) {
        snapshot[key] = value;
        changed = true;
      } else {
        log('Desktop health ' + key + ' ignored: not a source SHA');
      }
    }
    for (const [key, validate] of [
      ['host', validateHost],
      ['native', value => validateStateField(value, NATIVE_STATES, 'native')],
      ['surface', value => validateStateField(value, SURFACE_STATES, 'surface')],
      ['window', validateWindow],
      ['instance', validateDesktopInstanceBinding],
      ['session', validateDesktopSession],
      ['previousInstanceUnclean', validatePreviousInstanceUnclean],
    ]) {
      if (!(key in patch)) continue;
      try {
        snapshot[key] = validate(patch[key]);
        changed = true;
      } catch (error) {
        log('Desktop health ' + key + ' ignored: ' + String(error?.message ?? error));
      }
    }
    const unknown = Object.keys(patch).filter(key =>
      !['activeSha', 'sourceSha', 'host', 'native', 'surface', 'window',
        'instance', 'session', 'previousInstanceUnclean'].includes(key));
    if (unknown.length) log('Desktop health update ignored unknown fields: ' + unknown.join(','));
    if (!changed) return false;
    return write();
  };
  // Window moves and resizes fire continuously while dragging; persist only
  // once after a quiet period, like the window-layout persistence.
  const requestWindowRefresh = () => {
    if (timer !== null) clearTimeoutImpl(timer);
    timer = setTimeoutImpl(() => {
      timer = null;
      write();
    }, 500);
    timer?.unref?.();
  };
  const getSnapshot = () => JSON.parse(JSON.stringify(
    validateDesktopHealth({ ...snapshot, stages: [...snapshot.stages] })));
  return Object.freeze({ record, update, requestWindowRefresh, getSnapshot, write });
}
module.exports = {
  DESKTOP_HEALTH_SCHEMA,
  DESKTOP_HEALTH_FILENAME,
  DESKTOP_HEALTH_MAX_BYTES,
  DESKTOP_HEALTH_MAX_STAGES,
  DESKTOP_HEALTH_STAGES,
  validateDesktopHealth,
  validatePreviousInstanceUnclean,
  createDesktopHealthRecorder,
};

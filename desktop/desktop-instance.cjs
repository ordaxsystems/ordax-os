'use strict';
// Single owner for the Desktop instance binding (P0 #4).
//
// Mirrors the Forge binding principle — instance + catalog digest + ledger —
// adapted to the Desktop: one Electron process is one instance per boot.
// Forge binds a gateway agent instance UUID to transport receipts (request
// id, attempt id, instance id) plus a verified SHA-256 digest of the actual
// effect, recorded as immutable events; the Desktop binds a per-boot
// instance UUID to a SHA-256 digest of its canonical capability catalog,
// and records instance lifecycle plus Intelligence consult receipts
// (ids and outcome only, never prompts or responses) in an append-only
// JSONL ledger in userData.
//
// The instance id is new on every boot and never persisted across boots:
// persisting it would let a dead instance be replayed. The catalog digest
// changes whenever the claimed capability set changes, so the Runtime (and
// through it the MCP) can tell whether the Desktop it talks to offers the
// capabilities it expects. The health snapshot publishes the binding
// (instanceId, catalogDigest, createdAt); the ledger is the audit trail.
//
// This module never carries a credential: ledger event detail is filtered
// by the same key rule desktop-health.cjs uses (token/cookie/secret/
// password/credential/authorization). The two validators are kept in sync
// by a parity test; do not relax either one without the other.
const { appendFileSync, renameSync, rmSync, statSync } = require('node:fs');
const { join } = require('node:path');
const { createHash, randomUUID } = require('node:crypto');

const DESKTOP_INSTANCE_SCHEMA = 'ordax.desktop-instance/1';
const DESKTOP_INSTANCE_LEDGER_SCHEMA = 'ordax.desktop-instance-ledger/1';
const DESKTOP_INSTANCE_LEDGER_FILENAME = 'desktop-instance-ledger.jsonl';
const DESKTOP_INSTANCE_MAX_BYTES = 512 * 1024;

// Canonical Desktop capability catalog. Only capabilities with a versioned
// schema constant in this repo are claimed; Files, the observation routes
// and Local AI have no versioned schema here (routes are paths, Files has
// no schema, Local AI is OpenAI-compatible), so they are not in the digest.
// The schema ids are labels: the schema definitions live in their contract
// files (system/contracts/*, surface-runtime-bridge.mjs). A cross-check
// test (tests/test_desktop_instance_catalog.mjs) asserts the exported ones
// still match; the digest itself detects any change to this list.
const DESKTOP_CATALOG = Object.freeze([
  Object.freeze({ name: 'ordax.surface.status', schema: 'ordax.desktop-surface-state/1' }),
  Object.freeze({ name: 'ordax.surface.open', schema: 'ordax.desktop-surface-command/1' }),
  Object.freeze({ name: 'ordax.surface.project-links', schema: 'ordax.desktop-project-links/1' }),
  Object.freeze({ name: 'ordax.intelligence.respond', schema: 'ordax.desktop-intelligence-request/1' }),
  Object.freeze({ name: 'ordax.intelligence.snapshot', schema: 'ordax.intelligence/1' }),
  Object.freeze({ name: 'ordax.desktop.health', schema: 'ordax.desktop-health/1' }),
  Object.freeze({ name: 'ordax.desktop.instance', schema: 'ordax.desktop-instance/1' }),
]);

const LEDGER_KINDS = new Set([
  'instance-created',
  'host-bound',
  'intelligence-consult',
  'instance-ended',
]);

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const SHA256 = /^[a-f0-9]{64}$/;
const SCHEMA_ID = /^[a-z0-9.-]+\/[0-9]+$/;

function isPlainObject(value) {
  return value !== null && typeof value === 'object' &&
    !Array.isArray(value) && Object.getPrototypeOf(value) === Object.prototype;
}
function isIsoString(value) {
  return typeof value === 'string' && Number.isFinite(Date.parse(value));
}
// Ledger detail is diagnostic data only: reject anything that cannot
// survive a JSON round-trip, anything nested too deep, and any key that
// could smuggle a credential into the ledger.
function assertLedgerJsonSafe(value, depth = 0) {
  if (depth > 4) throw Error('Desktop instance ledger detail is nested too deep');
  if (value === null || typeof value === 'string' || typeof value === 'boolean')
    return;
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) throw Error('Desktop instance ledger detail must be finite');
    return;
  }
  if (Array.isArray(value)) {
    for (const item of value) assertLedgerJsonSafe(item, depth + 1);
    return;
  }
  if (isPlainObject(value)) {
    for (const [key, item] of Object.entries(value)) {
      if (/token|cookie|secret|password|credential|authorization/i.test(key))
        throw Error('Desktop instance ledger detail must never carry a credential field');
      assertLedgerJsonSafe(item, depth + 1);
    }
    return;
  }
  throw Error('Desktop instance ledger detail must be JSON data');
}
function canonicalCatalogJson(catalog) {
  if (!Array.isArray(catalog) || catalog.length === 0)
    throw Error('Desktop capability catalog must not be empty');
  const entries = catalog.map(entry => {
    if (!isPlainObject(entry) || Object.keys(entry).length !== 2 ||
        typeof entry.name !== 'string' || !entry.name ||
        typeof entry.schema !== 'string' || !SCHEMA_ID.test(entry.schema))
      throw Error('Desktop capability catalog entry is invalid');
    return { name: entry.name, schema: entry.schema };
  });
  const names = new Set(entries.map(entry => entry.name));
  if (names.size !== entries.length)
    throw Error('Desktop capability catalog names must be unique');
  entries.sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0));
  return JSON.stringify(entries);
}
function computeDesktopCatalogDigest(catalog = DESKTOP_CATALOG) {
  return createHash('sha256').update(canonicalCatalogJson(catalog), 'utf8').digest('hex');
}
function validateDesktopInstanceBinding(value) {
  if (value === null) return null;
  if (!isPlainObject(value) || Object.keys(value).length !== 3 ||
      typeof value.instanceId !== 'string' || !UUID.test(value.instanceId) ||
      typeof value.catalogDigest !== 'string' || !SHA256.test(value.catalogDigest) ||
      !isIsoString(value.createdAt))
    throw Error('Invalid Desktop instance binding');
  return Object.freeze({
    instanceId: value.instanceId,
    catalogDigest: value.catalogDigest,
    createdAt: value.createdAt,
  });
}
function validateDesktopInstance(value) {
  if (!isPlainObject(value) || value.schema !== DESKTOP_INSTANCE_SCHEMA ||
      typeof value.app !== 'string' || !value.app ||
      typeof value.version !== 'string' || !value.version ||
      !Number.isSafeInteger(value.pid) || value.pid <= 0)
    throw Error('Invalid Desktop instance');
  const binding = validateDesktopInstanceBinding({
    instanceId: value.instanceId,
    catalogDigest: value.catalogDigest,
    createdAt: value.createdAt,
  });
  const keys = Object.keys(value);
  if (keys.length !== 7 || !['schema', 'app', 'version', 'pid', 'instanceId',
    'catalogDigest', 'createdAt'].every(k => keys.includes(k)))
    throw Error('Invalid Desktop instance');
  return Object.freeze({
    schema: DESKTOP_INSTANCE_SCHEMA,
    app: value.app,
    version: value.version,
    pid: value.pid,
    instanceId: binding.instanceId,
    catalogDigest: binding.catalogDigest,
    createdAt: binding.createdAt,
  });
}
function validateLedgerEntry(value) {
  if (!isPlainObject(value) || value.schema !== DESKTOP_INSTANCE_LEDGER_SCHEMA ||
      !isIsoString(value.at) ||
      typeof value.instanceId !== 'string' || !UUID.test(value.instanceId) ||
      typeof value.kind !== 'string' || !LEDGER_KINDS.has(value.kind))
    throw Error('Invalid Desktop instance ledger entry');
  const detail = { ...value };
  delete detail.schema;
  delete detail.at;
  delete detail.instanceId;
  delete detail.kind;
  assertLedgerJsonSafe(detail);
  return Object.freeze({ schema: value.schema, at: value.at,
    instanceId: value.instanceId, kind: value.kind, ...detail });
}

// Append-only ledger writer. The binding is the same triple the health
// snapshot publishes (instanceId, catalogDigest, createdAt): in the
// Electron main process it comes from createDesktopInstance, in the Native
// host child it comes from the ORDAX_DESKTOP_INSTANCE_* environment.
// Rotation is a single backup generation:
// past 512 KiB the current file becomes .1 (replacing the previous .1)
// and a fresh file starts. A write failure is reported, never thrown:
// observability must never fail the boot or a consult.
function openDesktopInstanceLedger({
  userData, binding, log = () => {}, now = Date.now,
} = {}) {
  if (typeof userData !== 'string' || !userData)
    throw TypeError('Desktop instance ledger requires the userData directory');
  const valid = validateDesktopInstanceBinding(binding ?? null);
  if (valid === null)
    throw TypeError('Desktop instance ledger requires a valid instance binding');
  const path = join(userData, DESKTOP_INSTANCE_LEDGER_FILENAME);
  const rotateIfNeeded = () => {
    let size = 0;
    try { size = statSync(path).size; } catch { return; }
    if (size <= DESKTOP_INSTANCE_MAX_BYTES) return;
    try {
      rmSync(path + '.1', { force: true });
      renameSync(path, path + '.1');
    } catch (error) {
      log('Desktop instance ledger rotation failed: ' + String(error?.message ?? error));
    }
  };
  const record = (kind, detail = {}) => {
    // Reserved keys belong to the entry envelope, never to the caller:
    // a detail must not be able to overwrite the instance, the time or
    // the kind the ledger stamps.
    const { schema: _schema, at: _at, instanceId: _instanceId, kind: _kind,
      ...safe } = isPlainObject(detail) ? detail : {};
    let entry;
    try {
      entry = validateLedgerEntry({
        schema: DESKTOP_INSTANCE_LEDGER_SCHEMA,
        at: new Date(now()).toISOString(),
        instanceId: valid.instanceId,
        kind,
        ...safe,
      });
    } catch (error) {
      log('Desktop instance ledger entry ignored: ' + String(error?.message ?? error));
      return false;
    }
    try {
      rotateIfNeeded();
      appendFileSync(path, JSON.stringify(entry) + '\n', { encoding: 'utf8', flag: 'a', mode: 0o600 });
      return true;
    } catch (error) {
      log('Desktop instance ledger write failed: ' + String(error?.message ?? error));
      return false;
    }
  };
  return Object.freeze({
    path,
    binding: valid,
    get catalogDigest() { return valid.catalogDigest; },
    record,
  });
}
function createDesktopInstance({
  userData, app, version, pid, log = () => {}, now = Date.now,
  randomUUIDImpl = randomUUID,
} = {}) {
  if (typeof userData !== 'string' || !userData)
    throw TypeError('Desktop instance requires the userData directory');
  if (typeof app !== 'string' || !app)
    throw TypeError('Desktop instance requires the application name');
  if (typeof version !== 'string' || !version)
    throw TypeError('Desktop instance requires the application version');
  if (!Number.isSafeInteger(pid) || pid <= 0)
    throw TypeError('Desktop instance requires the owning process id');
  if (typeof log !== 'function' || typeof now !== 'function' ||
      typeof randomUUIDImpl !== 'function')
    throw TypeError('Desktop instance requires log, clock and UUID functions');
  const instance = validateDesktopInstance({
    schema: DESKTOP_INSTANCE_SCHEMA,
    app,
    version,
    pid,
    instanceId: randomUUIDImpl(),
    catalogDigest: computeDesktopCatalogDigest(),
    createdAt: new Date(now()).toISOString(),
  });
  const ledger = openDesktopInstanceLedger({
    userData,
    binding: {
      instanceId: instance.instanceId,
      catalogDigest: instance.catalogDigest,
      createdAt: instance.createdAt,
    },
    log,
    now,
  });
  const getBinding = () => Object.freeze({
    instanceId: instance.instanceId,
    catalogDigest: instance.catalogDigest,
    createdAt: instance.createdAt,
  });
  return Object.freeze({
    ...instance,
    catalog: DESKTOP_CATALOG,
    ledgerPath: ledger.path,
    getBinding,
    record: ledger.record,
  });
}
module.exports = {
  DESKTOP_INSTANCE_SCHEMA,
  DESKTOP_INSTANCE_LEDGER_SCHEMA,
  LEDGER_KINDS,
  DESKTOP_INSTANCE_LEDGER_FILENAME,
  DESKTOP_INSTANCE_MAX_BYTES,
  DESKTOP_CATALOG,
  computeDesktopCatalogDigest,
  validateDesktopInstanceBinding,
  validateDesktopInstance,
  validateLedgerEntry,
  openDesktopInstanceLedger,
  createDesktopInstance,
};

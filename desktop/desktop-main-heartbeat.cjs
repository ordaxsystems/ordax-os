'use strict';
// Main-process heartbeat and previous-instance unclean-shutdown detection.
//
// The Native child already has a boot heartbeat (#2702), but the Electron
// main process itself had no pulse of its own: when the app died without
// a shutdown line (PID 3016, 2026-12-08, instance eeb7aa0e), the only
// evidence was the absence of `instance-ended` in the ledger. This module
// closes that gap in two ways, both observability-only:
//
// 1. A periodic heartbeat line in desktop.log (every 30 s): pid, instance
//    id and uptime. A missing pulse after a missing `instance-ended` is
//    the evidence of an unclean death; a present pulse proves the main
//    process was alive at that time.
// 2. A boot-time check of the instance ledger: if the most recent previous
//    instance has an `instance-created` but no `instance-ended`, the boot
//    reports it (log line + health snapshot field) instead of silently
//    starting over. The ledger is never rewritten: detection is read-only.
//
// Nothing here may fail the boot or a shutdown: detection never throws on
// unreadable or corrupt ledger data (it reports `unclean: false` with a
// reason), and the heartbeat never throws from its timer callback.
const { existsSync, readFileSync } = require('node:fs');
const { join } = require('node:path');
const {
  DESKTOP_INSTANCE_LEDGER_FILENAME,
  validateLedgerEntry,
} = require('./desktop-instance.cjs');

const DESKTOP_MAIN_HEARTBEAT_INTERVAL_MS = 30 * 1000;
// The ledger rotates at 512 KiB into a single .1 backup; reading the tail
// of both files is bounded and far more than any boot needs to decide.
const DESKTOP_MAIN_HEARTBEAT_LEDGER_MAX_BYTES = 1024 * 1024;
const DESKTOP_MAIN_HEARTBEAT_LEDGER_ROTATED_SUFFIX = '.1';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

// Read a ledger file as text, or null when it cannot be read. Only the tail
// is kept: a rotated ledger is append-only, so the newest events are at the
// end, and a corrupt head can never hide them.
function readLedgerTail(path, readFile) {
  let text;
  try {
    const raw = readFile(path);
    text = Buffer.isBuffer(raw) ? raw.toString('utf8') : String(raw);
  } catch {
    return null;
  }
  if (text.length > DESKTOP_MAIN_HEARTBEAT_LEDGER_MAX_BYTES) {
    text = text.slice(-DESKTOP_MAIN_HEARTBEAT_LEDGER_MAX_BYTES);
    const newline = text.indexOf('\n');
    text = newline >= 0 ? text.slice(newline + 1) : '';
  }
  return text;
}
function parseLedgerEvents(text) {
  const events = [];
  let skipped = 0;
  for (const line of text.split('\n')) {
    const trimmed = line.trim();
    if (!trimmed) continue;
    let parsed;
    try {
      parsed = JSON.parse(trimmed);
    } catch {
      skipped += 1;
      continue;
    }
    try {
      events.push(validateLedgerEntry(parsed));
    } catch {
      skipped += 1;
    }
  }
  return { events, skipped };
}
function detectPreviousInstanceUnclean({
  userData, currentInstanceId = null, log = () => {}, now = Date.now,
  readFile = readFileSync, exists = existsSync,
} = {}) {
  if (typeof userData !== 'string' || !userData)
    throw TypeError('Desktop previous instance check requires the userData directory');
  if (currentInstanceId !== null &&
      (typeof currentInstanceId !== 'string' || !UUID.test(currentInstanceId)))
    throw TypeError('Desktop previous instance check requires a valid current instance id');
  if (typeof log !== 'function' || typeof now !== 'function' ||
      typeof readFile !== 'function' || typeof exists !== 'function')
    throw TypeError('Desktop previous instance check requires log, clock and file functions');
  const detectedAt = new Date(now()).toISOString();
  const clean = (reason) => Object.freeze({ unclean: false, instanceId: null,
    lastEventKind: null, lastEventAt: null, detectedAt, reason });
  const ledgerPath = join(userData, DESKTOP_INSTANCE_LEDGER_FILENAME);
  const paths = [ledgerPath + DESKTOP_MAIN_HEARTBEAT_LEDGER_ROTATED_SUFFIX, ledgerPath];
  let text = '';
  let found = false;
  try {
    for (const path of paths) {
      if (!exists(path)) continue;
      found = true;
      const tail = readLedgerTail(path, readFile);
      if (tail === null) {
        log('Desktop previous instance ledger unreadable: ' + path);
        return clean('unreadable');
      }
      text += tail;
    }
  } catch (error) {
    log('Desktop previous instance ledger unreadable: ' + String(error?.message ?? error));
    return clean('unreadable');
  }
  if (!found) return clean('no-ledger');
  const { events, skipped } = parseLedgerEvents(text);
  if (skipped > 0)
    log('Desktop previous instance ledger skipped ' + skipped + ' invalid line(s)');
  // The most recent previous instance is the newest `instance-created`
  // that is not this boot's. Its last event of any kind is the last thing
  // it is known to have done before it stopped writing.
  let previous = null;
  for (const event of events) {
    if (event.kind === 'instance-created' && event.instanceId !== currentInstanceId)
      previous = { instanceId: event.instanceId, createdAt: event.at };
  }
  if (previous === null) return clean('no-previous-instance');
  let ended = false;
  let lastEvent = null;
  for (const event of events) {
    if (event.instanceId !== previous.instanceId) continue;
    if (event.kind === 'instance-ended' && event.at >= previous.createdAt) ended = true;
    if (lastEvent === null || event.at >= lastEvent.at) lastEvent = event;
  }
  if (ended) return clean('clean');
  return Object.freeze({ unclean: true, instanceId: previous.instanceId,
    lastEventKind: lastEvent?.kind ?? 'instance-created',
    lastEventAt: lastEvent?.at ?? previous.createdAt, detectedAt, reason: 'unclean' });
}
function createDesktopMainHeartbeat({
  log, instanceId = null, pid, intervalMs = DESKTOP_MAIN_HEARTBEAT_INTERVAL_MS,
  setIntervalImpl = setInterval, clearIntervalImpl = clearInterval, now = Date.now,
} = {}) {
  if (typeof log !== 'function')
    throw TypeError('Desktop main heartbeat requires a log function');
  if (instanceId !== null &&
      (typeof instanceId !== 'string' || !UUID.test(instanceId)))
    throw TypeError('Desktop main heartbeat requires a valid instance id');
  if (!Number.isSafeInteger(pid) || pid <= 0)
    throw TypeError('Desktop main heartbeat requires the owning process id');
  if (!Number.isSafeInteger(intervalMs) || intervalMs <= 0)
    throw TypeError('Desktop main heartbeat requires a positive interval');
  if (typeof setIntervalImpl !== 'function' || typeof clearIntervalImpl !== 'function' ||
      typeof now !== 'function')
    throw TypeError('Desktop main heartbeat requires clock and timer functions');
  let timer = null;
  let startedAtMs = null;
  const beat = () => {
    if (startedAtMs === null) return;
    const uptimeSeconds = Math.max(0, Math.floor((now() - startedAtMs) / 1000));
    try {
      log('Desktop main heartbeat: pid=' + pid + ' instance=' +
        (instanceId ?? 'unknown') + ' uptime=' + uptimeSeconds + 's');
    } catch {
      // A logging failure must never break the app: the next beat retries.
    }
  };
  const start = () => {
    if (timer !== null) return false;
    startedAtMs = now();
    timer = setIntervalImpl(beat, intervalMs);
    timer?.unref?.();
    return true;
  };
  const stop = () => {
    if (timer === null) return false;
    clearIntervalImpl(timer);
    timer = null;
    startedAtMs = null;
    return true;
  };
  return Object.freeze({ start, stop, tick: beat });
}
module.exports = {
  DESKTOP_MAIN_HEARTBEAT_INTERVAL_MS,
  DESKTOP_MAIN_HEARTBEAT_LEDGER_MAX_BYTES,
  detectPreviousInstanceUnclean,
  createDesktopMainHeartbeat,
};

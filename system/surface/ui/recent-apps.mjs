// Recent apps (MRU) for the launcher/dock: the launcher used to be pure
// catalog order and the dock only pinned+running, so an app the owner
// opens every day but never pinned was buried at its catalog position.
// This owner keeps a small most-recently-used list, persisted locally
// (no account, no gate, like accessibility settings), and orders the
// launcher recent-first with the catalog order as the stable tiebreak.
function defaultStorage() {
  try { return globalThis.localStorage ?? null; } catch { return null; }
}

export const RECENT_APPS_STORAGE_KEY = "ordax.recent-apps/1";
export const RECENT_APPS_LIMIT = 8;

const APP_ID_PATTERN = /^[a-z0-9][a-z0-9._-]{0,127}$/;

export function normalizeRecentAppIds(value) {
  if (!Array.isArray(value)) return Object.freeze([]);
  const seen = new Set();
  const ids = [];
  for (const entry of value) {
    if (typeof entry !== "string" || !APP_ID_PATTERN.test(entry)) continue;
    if (seen.has(entry)) continue;
    seen.add(entry);
    ids.push(entry);
    if (ids.length >= RECENT_APPS_LIMIT) break;
  }
  return Object.freeze(ids);
}

export function loadRecentAppIds(storage = defaultStorage()) {
  try {
    return normalizeRecentAppIds(JSON.parse(storage?.getItem(RECENT_APPS_STORAGE_KEY) ?? "null"));
  } catch {
    return normalizeRecentAppIds(null);
  }
}

export function recordRecentAppId(appId, storage = defaultStorage()) {
  if (typeof appId !== "string" || !APP_ID_PATTERN.test(appId)) {
    return loadRecentAppIds(storage);
  }
  const next = normalizeRecentAppIds([appId, ...loadRecentAppIds(storage)]);
  try { storage?.setItem(RECENT_APPS_STORAGE_KEY, JSON.stringify(next)); } catch { /* fail-soft */ }
  return next;
}

// Recent first (MRU order), then the rest in the caller's catalog order.
// Ids no longer in the catalog are dropped by construction: ordering is
// derived from the catalog list, never from storage alone.
export function orderAppsByRecency(apps, recentAppIds) {
  const rank = new Map(normalizeRecentAppIds(recentAppIds).map((id, index) => [id, index]));
  return [...apps].sort((a, b) => {
    const rankA = rank.get(a.id) ?? Number.POSITIVE_INFINITY;
    const rankB = rank.get(b.id) ?? Number.POSITIVE_INFINITY;
    return rankA - rankB;
  });
}

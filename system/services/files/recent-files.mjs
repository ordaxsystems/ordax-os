import {
  MAX_RECENT_FILES,
  RECENT_FILES_SCHEMA,
  assertRecentFilesPort,
  recentFileName,
  validateRecentFileEntries,
  validateRecentFilePath,
  validateRecentFilesSnapshot,
} from "../../contracts/recent-files.mjs";
import {
  assertRecentFilesStore,
  validateRecentFilesStorePayload,
} from "../../contracts/recent-files-store.mjs";
import { validateFileSpacePath } from "../../contracts/file-space.mjs";

function readClock(now) {
  const value = now();
  if (!Number.isSafeInteger(value) || value < 0) {
    throw new TypeError("Recent-files runtime clock must return a non-negative epoch millisecond");
  }
  return value;
}

function sameEntries(left, right) {
  if (left.length !== right.length) return false;
  return left.every(
    (entry, index) =>
      entry.path === right[index].path
      && entry.name === right[index].name
      && entry.openedAt === right[index].openedAt,
  );
}

export function createRecentFilesRuntime({ store = null, now = Date.now } = {}) {
  if (typeof now !== "function") {
    throw new TypeError("Recent-files runtime requires a clock function");
  }
  const durableStore = store === null ? null : assertRecentFilesStore(store);
  let persistence = durableStore?.scope ?? "session";
  let entries = Object.freeze([]);
  const listeners = new Set();

  if (durableStore) {
    try {
      entries = validateRecentFilesStorePayload(durableStore.load());
    } catch {
      entries = Object.freeze([]);
      persistence = "session";
    }
  }

  const getSnapshot = () => validateRecentFilesSnapshot({ persistence, entries });

  const emit = () => {
    const snapshot = getSnapshot();
    // A subscriber is a consumer, never a co-owner of the mutation: one
    // throwing listener must not make a completed record/remove/clear
    // throw after the fact, nor starve the listeners behind it (the Home
    // continuation repaint is one of them).
    for (const listener of [...listeners]) {
      try {
        listener(snapshot);
      } catch {
        // Isolated by design; the snapshot remains available via getSnapshot.
      }
    }
  };

  const persist = () => {
    if (!durableStore) {
      persistence = "session";
      return;
    }
    try {
      const saved = durableStore.save(entries) !== false;
      persistence = saved && durableStore.scope === "device" ? "device" : "session";
    } catch {
      persistence = "session";
    }
  };

  const replaceEntries = (next) => {
    const validated = validateRecentFileEntries(next);
    if (sameEntries(entries, validated)) return false;
    entries = validated;
    persist();
    emit();
    return true;
  };

  const port = {
    schema: RECENT_FILES_SCHEMA,
    getSnapshot,
    subscribe(listener) {
      if (typeof listener !== "function") {
        throw new TypeError("Recent-files listener must be a function");
      }
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    recordOpened(path) {
      const validatedPath = validateRecentFilePath(path);
      // openedAt is an ordering key before it is a clock reading: list
      // order is record order, and consumers such as the Home
      // continuation merge re-sort by openedAt. A wall clock that steps
      // backwards (RTC reset at boot, NTP correction) would stamp the
      // file opened just now older than the previous head and bury it.
      // Keep the stamp strictly monotonic against the newest entry on
      // record; the clock value wins whenever it is genuinely ahead.
      const reported = readClock(now);
      const newest = entries.reduce(
        (max, entry) => Math.max(max, entry.openedAt),
        0,
      );
      const openedAt = reported > newest ? reported : newest + 1;
      const entry = {
        path: validatedPath,
        name: recentFileName(validatedPath),
        openedAt,
      };
      const remaining = entries.filter((candidate) => candidate.path !== validatedPath);
      replaceEntries([entry, ...remaining].slice(0, MAX_RECENT_FILES));
      return getSnapshot();
    },
    remove(path) {
      const validatedPath = validateRecentFilePath(path);
      replaceEntries(entries.filter((entry) => entry.path !== validatedPath));
      return getSnapshot();
    },
    clear() {
      replaceEntries([]);
      return getSnapshot();
    },
    relocate(fromPath, toPath) {
      const source = validateFileSpacePath(fromPath);
      const target = validateFileSpacePath(toPath);
      if (source === "/" || target === "/") {
        throw new TypeError("Recent-files relocation cannot target the logical root");
      }
      if (source === target) return getSnapshot();

      const relocated = [];
      const seen = new Set();
      for (const entry of entries) {
        let nextPath = entry.path;
        if (entry.path === source) {
          nextPath = target;
        } else if (entry.path.startsWith(`${source}/`)) {
          nextPath = `${target}${entry.path.slice(source.length)}`;
        }
        const next = {
          path: validateRecentFilePath(nextPath),
          name: recentFileName(nextPath),
          openedAt: entry.openedAt,
        };
        if (seen.has(next.path)) continue;
        seen.add(next.path);
        relocated.push(next);
      }
      replaceEntries(relocated);
      return getSnapshot();
    },
  };

  assertRecentFilesPort(port);
  return Object.freeze(port);
}

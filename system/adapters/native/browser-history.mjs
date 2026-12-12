import {
  BROWSER_HISTORY_STORE_SCHEMA,
  assertBrowserHistoryStore,
  createEmptyBrowserHistoryStoreState,
  validateBrowserHistoryStoreState,
} from "../../contracts/browser-history-store.mjs";
import {
  BROWSER_HISTORY_SCHEMA,
  MAX_BROWSER_HISTORY_ENTRIES,
  MAX_BROWSER_HISTORY_TITLE_LENGTH,
  assertBrowserHistoryPort,
  validateBrowserHistoryId,
  validateBrowserHistoryUrl,
} from "../../contracts/browser-history.mjs";

const STORAGE_KEY = "ordax.native.browser-history.v1";
const RECORD_SCHEMA = "ordax.native.browser-history-record/1";

function resolveStorage(windowRef) {
  try {
    const storage = windowRef?.localStorage;
    if (
      storage
      && typeof storage.getItem === "function"
      && typeof storage.setItem === "function"
    ) {
      return storage;
    }
  } catch {
    // The privileged profile can be unavailable; retain an honest session fallback.
  }
  return null;
}

export function createNativeBrowserHistoryStore(windowRef = globalThis.window) {
  const storage = resolveStorage(windowRef);
  let memory = createEmptyBrowserHistoryStoreState();
  // An unreadable record is not an empty record: never overwrite bytes
  // this session could not read. Corrupt bytes read successfully may heal.
  let unreadable = false;
  let readAttempted = false;

  const store = {
    schema: BROWSER_HISTORY_STORE_SCHEMA,
    scope: storage ? "device" : "session",
    load() {
      if (!storage) return memory;
      readAttempted = true;
      let raw;
      try {
        raw = storage.getItem(STORAGE_KEY);
      } catch {
        unreadable = true;
        return memory;
      }
      if (raw === null) return memory;
      try {
        const record = JSON.parse(raw);
        if (!record || record.schema !== RECORD_SCHEMA) {
          memory = createEmptyBrowserHistoryStoreState();
          return memory;
        }
        memory = validateBrowserHistoryStoreState(record.state);
      } catch {
        memory = createEmptyBrowserHistoryStoreState();
      }
      return memory;
    },
    save(state) {
      memory = validateBrowserHistoryStoreState(state);
      if (!storage || unreadable) return false;
      if (!readAttempted) {
        try {
          storage.getItem(STORAGE_KEY);
        } catch {
          unreadable = true;
          return false;
        }
      }
      try {
        storage.setItem(
          STORAGE_KEY,
          JSON.stringify({ schema: RECORD_SCHEMA, state: memory }),
        );
        return true;
      } catch {
        return false;
      }
    },
  };

  assertBrowserHistoryStore(store);
  return Object.freeze(store);
}

// The history port (ordax.browser-history/1) had a contract and a store
// but no implementation: nothing could record a visit, so history was
// always empty. This runtime is that missing owner, over the store
// above. It is not eagerly imported by composition; the internet
// window adopts it when it opens.
export function createNativeBrowserHistory(
  windowRef = globalThis.window,
  { now = () => Date.now() } = {},
) {
  const store = createNativeBrowserHistoryStore(windowRef);
  let state = store.load();
  let destroyed = false;
  const listeners = new Set();

  const snapshot = () => Object.freeze({
    persistence: store.scope,
    entries: state.entries,
  });
  const publish = () => {
    store.save(state);
    const current = snapshot();
    for (const listener of [...listeners]) {
      try {
        listener(current);
      } catch {
        // A broken subscriber never blocks recording history.
      }
    }
  };
  const assertAlive = () => {
    if (destroyed) throw new TypeError("Browser history is destroyed");
  };

  const port = {
    schema: BROWSER_HISTORY_SCHEMA,
    getSnapshot: snapshot,
    subscribe(listener) {
      assertAlive();
      if (typeof listener !== "function") {
        throw new TypeError("Browser history listener must be a function");
      }
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    record(visit) {
      assertAlive();
      if (!visit || typeof visit !== "object" || Array.isArray(visit)) {
        throw new TypeError("Browser history visit must be an object");
      }
      const url = validateBrowserHistoryUrl(visit.url);
      const rawTitle = typeof visit.title === "string" ? visit.title.trim() : "";
      const title = (rawTitle || new URL(url).hostname)
        .slice(0, MAX_BROWSER_HISTORY_TITLE_LENGTH);
      let visitedAt = visit.visitedAt === undefined ? now() : visit.visitedAt;
      if (!Number.isSafeInteger(visitedAt) || visitedAt < 0) {
        throw new TypeError("Browser history visitedAt must be a non-negative epoch millisecond");
      }
      const newest = state.entries[0];
      // Clock skew or a late event must not break newest-first order.
      if (newest && visitedAt < newest.visitedAt) visitedAt = newest.visitedAt;
      if (newest && newest.url === url) {
        // Reload/redirect to the same page refreshes the entry in
        // place instead of flooding history with duplicates.
        state = Object.freeze({
          nextOrdinal: state.nextOrdinal,
          entries: Object.freeze([
            Object.freeze({ ...newest, title, visitedAt }),
            ...state.entries.slice(1),
          ]),
        });
      } else {
        state = Object.freeze({
          nextOrdinal: state.nextOrdinal + 1,
          entries: Object.freeze([
            Object.freeze({
              id: `history-${state.nextOrdinal}`,
              url,
              title,
              visitedAt,
            }),
            ...state.entries,
          ].slice(0, MAX_BROWSER_HISTORY_ENTRIES)),
        });
      }
      publish();
      return snapshot();
    },
    remove(id) {
      assertAlive();
      const validId = validateBrowserHistoryId(id);
      const entries = state.entries.filter((entry) => entry.id !== validId);
      if (entries.length === state.entries.length) return false;
      state = Object.freeze({
        nextOrdinal: state.nextOrdinal,
        entries: Object.freeze(entries),
      });
      publish();
      return true;
    },
    clear() {
      assertAlive();
      if (state.entries.length === 0) return snapshot();
      // nextOrdinal survives: ids are never reused after a clear.
      state = Object.freeze({
        nextOrdinal: state.nextOrdinal,
        entries: Object.freeze([]),
      });
      publish();
      return snapshot();
    },
    destroy() {
      destroyed = true;
      listeners.clear();
    },
  };

  assertBrowserHistoryPort(port);
  return Object.freeze(port);
}

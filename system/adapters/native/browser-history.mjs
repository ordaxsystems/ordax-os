import {
  BROWSER_HISTORY_STORE_SCHEMA,
  assertBrowserHistoryStore,
  createEmptyBrowserHistoryStoreState,
  validateBrowserHistoryStoreState,
} from "../../contracts/browser-history-store.mjs";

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

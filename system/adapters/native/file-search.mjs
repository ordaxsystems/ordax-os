import {
  FILE_SEARCH_STORE_SCHEMA,
  assertFileSearchStore,
  validateFileSearchStorePayload,
} from "../../contracts/file-search-store.mjs";

// Device-local persistence for the file-search index. Same fail-soft
// pattern as recent-files: denied/corrupt browser storage degrades to a
// session index; search itself never depends on an account or the cloud.
const STORAGE_KEY = "ordax.native.file-search-index.v1";
const RECORD_SCHEMA = "ordax.native.file-search-index-record/1";

function resolveStorage(windowRef) {
  try {
    const storage = windowRef?.localStorage;
    if (storage && typeof storage.getItem === "function" && typeof storage.setItem === "function") {
      return storage;
    }
  } catch {
    // Native browser policy may deny storage; the runtime remains session-scoped.
  }
  return null;
}

export function createNativeFileSearchStore(windowRef = globalThis.window) {
  const storage = resolveStorage(windowRef);
  let memory = Object.freeze([]);

  const store = {
    schema: FILE_SEARCH_STORE_SCHEMA,
    scope: storage ? "device" : "session",
    load() {
      if (!storage) return memory;
      try {
        const raw = storage.getItem(STORAGE_KEY);
        if (raw === null) return memory;
        const record = JSON.parse(raw);
        if (!record || record.schema !== RECORD_SCHEMA) {
          memory = Object.freeze([]);
          return memory;
        }
        memory = validateFileSearchStorePayload(record.entries);
      } catch {
        memory = Object.freeze([]);
      }
      return memory;
    },
    save(entries) {
      memory = validateFileSearchStorePayload(entries);
      if (!storage) return false;
      try {
        storage.setItem(
          STORAGE_KEY,
          JSON.stringify({ schema: RECORD_SCHEMA, entries: memory }),
        );
        return true;
      } catch {
        return false;
      }
    },
  };

  assertFileSearchStore(store);
  return Object.freeze(store);
}

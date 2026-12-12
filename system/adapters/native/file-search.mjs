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
      // Quota is shared with every other local record and the full index
      // (1.5M content chars, more once JSON-escaped) can exceed it.
      // All-or-nothing meant one quota failure lost persistence entirely
      // and every boot re-indexed from zero; degrade the persisted copy
      // instead (shorter text, then name-only) so the next boot still
      // starts from a usable index. The live in-memory index is untouched.
      for (const textCap of [Infinity, 1024, 0]) {
        const persisted = textCap === Infinity ? memory
          : validateFileSearchStorePayload(memory.map((entry) => (
            entry.text.length > textCap
              ? { ...entry, text: entry.text.slice(0, textCap) } : entry)));
        try {
          storage.setItem(
            STORAGE_KEY,
            JSON.stringify({ schema: RECORD_SCHEMA, entries: persisted }),
          );
          memory = persisted;
          return true;
        } catch { /* try the next, smaller rung */ }
      }
      return false;
    },
  };

  assertFileSearchStore(store);
  return Object.freeze(store);
}

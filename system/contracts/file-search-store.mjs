import { validateFileSearchIndexEntries } from "./file-search.mjs";

export const FILE_SEARCH_STORE_SCHEMA = "ordax.file-search-store/1";

const STORE_SCOPES = new Set(["device", "session"]);

export function assertFileSearchStore(store) {
  if (!store || typeof store !== "object" || store.schema !== FILE_SEARCH_STORE_SCHEMA) {
    throw new TypeError("A compatible file-search-store is required");
  }
  if (!STORE_SCOPES.has(store.scope)) {
    throw new TypeError("File-search-store scope must be device or session");
  }
  if (typeof store.load !== "function" || typeof store.save !== "function") {
    throw new TypeError("File-search-store must implement load() and save()");
  }
  return store;
}

export function validateFileSearchStorePayload(value) {
  if (value === null || value === undefined) return Object.freeze([]);
  return validateFileSearchIndexEntries(value);
}

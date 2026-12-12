import { resolveWebLocalStorage } from "./local-storage.mjs";
import {
  SYNC_STATE_STORE_SCHEMA,
  assertSyncStateStore,
  validateSyncStatePayload,
} from "../../contracts/sync-state-store.mjs";

const STORAGE_KEY = "ordax.sync-state.v1";

export function createWebSyncStateStore(windowRef = globalThis.window) {
  const storage = resolveWebLocalStorage(windowRef);
  let memory = null;
  // An unreadable record is not an empty record: never overwrite or delete
  // bytes this session could not read.
  let unreadable = false;
  let readAttempted = false;

  const store = {
    schema: SYNC_STATE_STORE_SCHEMA,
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
      try {
        memory = validateSyncStatePayload(raw);
      } catch {
        // Corrupt storage must not destroy the last good session payload.
      }
      return memory;
    },
    save(payload) {
      const validated = validateSyncStatePayload(payload);
      memory = validated;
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
        if (validated === null) {
          storage.removeItem?.(STORAGE_KEY);
        } else {
          storage.setItem(STORAGE_KEY, validated);
        }
        return true;
      } catch {
        return false;
      }
    },
  };

  assertSyncStateStore(store);
  return Object.freeze(store);
}

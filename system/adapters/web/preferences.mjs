import { resolveWebLocalStorage } from "./local-storage.mjs";
import {
  PREFERENCE_STORE_SCHEMA,
  assertPreferenceStore,
  recoverPreferenceRecord,
  validatePreferenceRecord,
} from "../../contracts/preference-store.mjs";

const STORAGE_KEY = "ordax.preferences.v1";

export function createWebPreferenceStore(windowRef = globalThis.window) {
  const storage = resolveWebLocalStorage(windowRef);
  let memory = validatePreferenceRecord({});
  // An unreadable record is not an empty record: never overwrite bytes
  // this session could not read. Corrupt bytes read successfully may heal.
  let unreadable = false;
  let readAttempted = false;

  const store = {
    schema: PREFERENCE_STORE_SCHEMA,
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
        memory = recoverPreferenceRecord(JSON.parse(raw));
      } catch {
        // Corrupt storage must not destroy the last good session snapshot.
      }
      return memory;
    },
    save(snapshot) {
      // Preserve entries absent from the snapshot (newer-version data);
      // a downgrade save must not silently overwrite them.
      const validated = validatePreferenceRecord({ ...memory, ...snapshot });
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
        storage.setItem(STORAGE_KEY, JSON.stringify(validated));
        return true;
      } catch {
        return false;
      }
    },
  };

  assertPreferenceStore(store);
  return Object.freeze(store);
}

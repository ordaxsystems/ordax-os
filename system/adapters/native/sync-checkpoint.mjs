import {
  SYNC_CHECKPOINT_STORE_SCHEMA,
  assertSyncCheckpointStore,
  validateSyncCheckpoint,
} from "../../contracts/sync-checkpoint-store.mjs";

const ENDPOINT = "/__ordax/native/sync-checkpoint";

export async function createNativeSyncCheckpointStore(windowRef = globalThis.window) {
  if (!windowRef || typeof windowRef.fetch !== "function") {
    throw new TypeError("Native sync checkpoint store requires window.fetch");
  }

  let memory = null;
  let durable = false;
  // An unreadable durable record is not an empty one: until a read has
  // succeeded this session must never POST over state it has not seen.
  let readConfirmed = false;
  const readDurable = async () => {
    const response = await windowRef.fetch(ENDPOINT, {
      method: "GET",
      cache: "no-store",
      credentials: "same-origin",
    });
    if (!response.ok) {
      throw new Error(
        `Native sync checkpoint persistence unavailable: ${response.status}`,
      );
    }
    const body = await response.json();
    return validateSyncCheckpoint(body?.checkpoint ?? null);
  };
  try {
    memory = await readDurable();
    readConfirmed = true;
    durable = true;
  } catch {
    // Continuity is optional for boot. Session memory remains usable,
    // but the unseen durable record stays untouched until a read lands.
  }

  let desiredRevision = 0;
  let durableRevision = 0;
  let drainPromise = null;
  let lastPersistError = null;

  const persist = async (checkpoint) => {
    if (!readConfirmed) {
      const unseen = await readDurable();
      if (unseen !== null
        && JSON.stringify(unseen) !== JSON.stringify(checkpoint)) {
        throw new Error(
          "Native sync checkpoint was unreadable at boot; refusing to overwrite unseen durable state",
        );
      }
      readConfirmed = true;
      if (unseen !== null) {
        durable = true;
        return true;
      }
    }
    const response = await windowRef.fetch(ENDPOINT, {
      method: "POST",
      cache: "no-store",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ checkpoint }),
    });
    if (!response.ok) {
      durable = false;
      throw new Error(`Native sync checkpoint persistence failed: ${response.status}`);
    }
    durable = true;
    return true;
  };

  const drainDesiredCheckpoint = async () => {
    while (durableRevision < desiredRevision) {
      const revision = desiredRevision;
      const checkpoint = memory;
      try {
        await persist(checkpoint);
        durableRevision = Math.max(durableRevision, revision);
        if (revision === desiredRevision) lastPersistError = null;
      } catch (error) {
        if (revision < desiredRevision) continue;
        lastPersistError = error instanceof Error
          ? error
          : new Error("Native sync checkpoint persistence failed");
        return false;
      }
    }
    return true;
  };

  const scheduleDrain = () => {
    if (drainPromise !== null) return drainPromise;
    drainPromise = Promise.resolve()
      .then(drainDesiredCheckpoint)
      .finally(() => {
        drainPromise = null;
      });
    return drainPromise;
  };

  const store = {
    schema: SYNC_CHECKPOINT_STORE_SCHEMA,
    get scope() {
      return durable ? "device" : "session";
    },
    load() {
      return memory;
    },
    save(value) {
      memory = validateSyncCheckpoint(value);
      desiredRevision += 1;
      scheduleDrain();
      return true;
    },
    async flush() {
      const targetRevision = desiredRevision;
      if (durableRevision >= targetRevision) return true;

      await scheduleDrain();
      if (durableRevision >= targetRevision) return true;

      await scheduleDrain();
      if (durableRevision < targetRevision) {
        throw lastPersistError ?? new Error("Native sync checkpoint persistence failed");
      }
      return true;
    },
  };

  assertSyncCheckpointStore(store);
  return Object.freeze(store);
}

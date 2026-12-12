import {
  FIRST_RUN_CURSOR_SCHEMA,
  assertFirstRunCursorPort,
  safeFirstRunResumeStep,
  validateFirstRunCursor,
} from "../../contracts/first-run-cursor.mjs";

const ENDPOINT = "/__ordax/native/first-run-cursor";

export async function createNativeFirstRunCursor(windowRef = globalThis.window, { signal = null } = {}) {
  if (!windowRef || typeof windowRef.fetch !== "function") {
    throw new TypeError("Native first-run cursor requires window.fetch");
  }
  const response = await windowRef.fetch(ENDPOINT, {
    method: "GET", credentials: "same-origin", cache: "no-store",
    ...(signal ? { signal } : {}),
  });
  if (!response.ok) throw new Error("First-run cursor unavailable");
  let snapshot;
  try {
    snapshot = validateFirstRunCursor(await response.json());
  } catch {
    // A legacy or corrupt checkpoint must not cost the whole boot its
    // cursor: resume honestly at welcome and keep saving progress,
    // instead of throwing into the optional probe and losing the port.
    snapshot = Object.freeze({ schema: FIRST_RUN_CURSOR_SCHEMA, step: "welcome" });
  }

  // Saves serialized: slow older POST never overwrites newer step.
  let saveQueue = Promise.resolve();
  const port = {
    schema: FIRST_RUN_CURSOR_SCHEMA,
    load() { return snapshot; },
    save(step) {
      const next = validateFirstRunCursor({
        schema: FIRST_RUN_CURSOR_SCHEMA,
        step: safeFirstRunResumeStep(step),
      });
      const write = saveQueue.catch(() => {}).then(async () => {
        const reply = await windowRef.fetch(ENDPOINT, {
          method: "POST", credentials: "same-origin", cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(next),
        });
        if (!reply.ok) throw new Error("First-run cursor persistence failed");
        snapshot = next;
        return snapshot;
      });
      saveQueue = write;
      return write;
    },
  };
  return Object.freeze(assertFirstRunCursorPort(port));
}

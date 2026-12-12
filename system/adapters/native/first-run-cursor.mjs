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
  let snapshot;
  try {
    const response = await windowRef.fetch(ENDPOINT, {
      method: "GET", credentials: "same-origin", cache: "no-store",
      ...(signal ? { signal } : {}),
    });
    if (!response.ok) throw new Error("First-run cursor unavailable");
    snapshot = validateFirstRunCursor(await response.json());
  } catch {
    // An unreadable checkpoint (legacy/corrupt payload, host error, or
    // the bounded bootstrap deadline) must not cost the whole session
    // its cursor: resume honestly at welcome and keep saving progress.
    // Throwing here made the optional probe drop the port entirely, so
    // every step of that session went uncheckpointed and the next boot
    // restarted at welcome again.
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

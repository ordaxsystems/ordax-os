import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Settings apply/save honesty: a control must not claim a value was saved
// before the persistence owner confirms it, and the Web settings status
// must distinguish pending / saved / session-only like the Native view.
const settingsTsx = readFileSync(
  new URL("../system/surface/workspace/components/central/settings.tsx", import.meta.url),
  "utf8",
);

test("web settings persistence status never claims saved for pending or unwritten state", () => {
  assert.ok(
    !/persistence\s*===\s*'session-only'\s*\?/.test(settingsTsx),
    "session-only ternary with a saved fallback claims saved while pending/not-written",
  );
  assert.ok(
    settingsTsx.includes("settings.preference.persistence.${persistence}"),
    "status copy comes from the catalogued persistence states",
  );
  assert.ok(
    /\['pending','saved','session-only'\]\.includes\(persistence\)/.test(settingsTsx),
    "no status is shown before the first confirmed write state exists",
  );
});

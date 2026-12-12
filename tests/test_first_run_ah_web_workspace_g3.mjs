import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { validateWorkspaceRecord } from "../system/contracts/workspace-store.mjs";
import { createWebWorkspaceStore } from "../system/adapters/web/workspace.mjs";

const firstRun = await readFile(
  new URL("../system/surface/ui/first-run.mjs", import.meta.url), "utf8");

// AH=B: leaving a step clears its message (async result re-sets on return).
test("AH B clears step message on leave", () => {
  assert.match(firstRun, /STEPS\[stepIndex\] === "network"\) \{[^}]*networkMessage = "";/s);
  assert.match(firstRun, /STEPS\[stepIndex\] === "account"\) \{[^}]*identityMessage = "";/s);
  assert.match(firstRun, /STEPS\[stepIndex\] === "spaces"\) spacesMessage = "";/);
});

// AH D2: validation that comes back marks aria-invalid (identity too).
test("AH D2 aria-invalid on identity validation return", () => {
  assert.match(firstRun, /identityValidationInvalid = true;\s*field\.setAttribute\("aria-invalid", "true"\)/);
  assert.match(firstRun, /if \(identityValidationInvalid\) email\.setAttribute\("aria-invalid", "true"\)/);
  assert.match(firstRun, /if \(identityValidationInvalid\) password\.setAttribute\("aria-invalid", "true"\)/);
});

// AH D2: typing clears connect/configure failure, not only validation.
test("AH D2 typing clears connect and configure failure", () => {
  assert.match(firstRun, /networkValidationInvalid \|\| \(networkMessage && !networkPending\)/);
  assert.match(firstRun, /localSessionValidationInvalid \|\| \(localSessionMessage && !localSessionPending\)/);
});

// G3=B: Web workspace window identity is the id; title is presentation only
// and never persisted as identity.
test("G3 web workspace identity by id, title not persisted", () => {
  const record = validateWorkspaceRecord({
    activeAreaId: "area-1",
    nextAreaOrdinal: 2,
    areas: [{
      id: "area-1", ordinal: 1, activeWindowId: "notes:2", nextWindowOrdinal: 3,
      windows: [{
        id: "notes:2", appId: "notes", title: "Notas — título localizado",
        minimized: false, maximized: false, placementOrdinal: 2,
        positionX: null, positionY: null, target: null,
      }],
    }],
  });
  const win = record.areas[0].windows[0];
  assert.equal(win.id, "notes:2");
  assert.equal(record.areas[0].activeWindowId, "notes:2");
  assert.equal("title" in win, false);

  const values = new Map();
  const storage = {
    getItem: (k) => values.get(k) ?? null,
    setItem: (k, v) => values.set(k, String(v)),
    removeItem: (k) => values.delete(k),
  };
  const store = createWebWorkspaceStore({ localStorage: storage });
  assert.equal(store.save(record), true);
  const loaded = store.load();
  assert.equal(loaded.areas[0].windows[0].id, "notes:2");
  assert.equal(loaded.areas[0].activeWindowId, "notes:2");
});

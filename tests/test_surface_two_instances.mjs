import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import {
  createSurfaceState,
  createWorkspaceSnapshot,
  externalRecordChanged,
  getActiveArea,
  reduceSurfaceState,
} from "../system/surface/ui/surface-state.mjs";

const host = { capabilityIds: [], connectivity: "online" };
const windowIds = (state) => getActiveArea(state).windows.map((item) => item.id);

test("second instance adopts the first instance's windows before writing", () => {
  let first = createSurfaceState(host, {}, null);
  let second = createSurfaceState(host, {}, null);
  first = reduceSurfaceState(first, { type: "app.launch", appId: "account" });
  const savedByFirst = createWorkspaceSnapshot(first);
  // The stale second instance adopts the saved record, then launches its own
  // window on top: neither window is lost from the next saved record.
  second = reduceSurfaceState(second, { type: "workspace.restore", record: savedByFirst });
  second = reduceSurfaceState(second, { type: "app.launch", appId: "settings" });
  assert.deepEqual(windowIds(second).sort(), ["account", "settings"]);
  assert.deepEqual(
    createWorkspaceSnapshot(second).areas[0].windows.map((item) => item.id).sort(),
    ["account", "settings"],
  );
});

test("second instance adopts saved preferences before applying its change", () => {
  let first = createSurfaceState(host, {}, null);
  let second = createSurfaceState(host, {}, null);
  first = reduceSurfaceState(first, {
    type: "preference.set", preferenceId: "appearance.theme", value: "dark",
  });
  second = reduceSurfaceState(second, {
    type: "preferences.restore", record: { ...first.preferences },
  });
  second = reduceSurfaceState(second, {
    type: "preference.set", preferenceId: "regional.locale", value: "en-US",
  });
  assert.equal(second.preferences["appearance.theme"], "dark");
  assert.equal(second.preferences["regional.locale"], "en-US");
  // Restoring the identical record is a no-op, preserving state identity.
  const restored = reduceSurfaceState(second, {
    type: "preferences.restore", record: { ...second.preferences },
  });
  assert.equal(restored, second);
});

test("invalid external records fail closed in the reducer", () => {
  const state = createSurfaceState(host, {}, null);
  assert.throws(
    () => reduceSurfaceState(state, { type: "workspace.restore", record: { areas: "x" } }),
    (error) => error?.name === "TypeError",
  );
});

test("inventory: Surface mount owns instance replacement and external adoption", () => {
  const surface = readFileSync(
    new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8",
  );
  // One live instance per root; the replaced instance is destroyed first.
  assert.match(surface, /liveSurfaceByRoot\.get\(root\)\?\.destroy\(\)/);
  // External records are adopted before a persist/preference write.
  assert.match(surface, /syncExternalRecords\(action\)/);
  assert.match(surface, /type: "workspace\.restore"/);
  assert.match(surface, /type: "preferences\.restore"/);
  // Destroy is idempotent, inert afterwards, and never overwrites a newer
  // external record; document state is restored only by the last instance.
  assert.match(surface, /if \(destroyed\) return;/);
  assert.match(surface, /externalIsNewer/);
  assert.match(surface, /documentInstances\.size === 0/);
  // No storage-event/BroadcastChannel sync exists to rely on instead.
  const roots = ["../system/surface/ui/", "../system/surface/workspace/"];
  let scanned = 0;
  for (const root of roots) {
    const walk = (dir) => {
      for (const entry of readdirSync(dir, { withFileTypes: true })) {
        const path = new URL(entry.name, dir);
        if (entry.isDirectory()) walk(new URL(`${entry.name}/`, dir));
        else if (/\.(mjs|js|tsx|ts)$/.test(entry.name)) {
          scanned += 1;
          assert.doesNotMatch(
            readFileSync(path, "utf8"),
            /BroadcastChannel|addEventListener\(["']storage/,
            entry.name,
          );
        }
      }
    };
    walk(new URL(root, import.meta.url));
  }
  assert.ok(scanned >= 130, `scanned ${scanned} files`);
});

test("a save the store did not retain is not an external wipe", () => {
  const observed = "{\"windows\":[]}";
  const current = "{\"windows\":[\"settings\"]}";
  // Store dropped the save (no owner partition / blocked partition): the
  // next load returns the previously observed record. Adopting it would
  // erase live windows on the next persist action (e.g. minimize), which
  // is exactly the dock-restore smoke failure this guards.
  assert.equal(externalRecordChanged(observed, observed, current), false);
  // Retained save reads back as the current record: no adoption.
  assert.equal(externalRecordChanged(observed, current, current), false);
  // Genuine external write differs from both: adopt.
  const external = "{\"windows\":[\"account\"]}";
  assert.equal(externalRecordChanged(observed, external, current), true);
  // External revert after this instance observed its retained save in the
  // store is also a genuine change, not absence of retention.
  assert.equal(externalRecordChanged(current, observed, current), true);
});

test("inventory: known records are observed from the store, never assumed from save", () => {
  const surface = readFileSync(
    new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8",
  );
  assert.match(surface, /externalRecordChanged\(\s*knownWorkspaceJson/);
  assert.match(surface, /externalRecordChanged\(\s*knownPreferenceJson/);
  assert.doesNotMatch(surface, /knownWorkspaceJson = JSON\.stringify\(snapshot\)/);
  assert.doesNotMatch(surface, /knownPreferenceJson = canonicalRecordJson\(state\.preferences\)/);
});

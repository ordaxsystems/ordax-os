import assert from "node:assert/strict";
import test from "node:test";
import { readFile } from "node:fs/promises";
import {
  RECENT_APPS_LIMIT,
  loadRecentAppIds,
  normalizeRecentAppIds,
  orderAppsByRecency,
  recordRecentAppId,
} from "../system/surface/ui/recent-apps.mjs";

const fakeStorage = () => {
  const map = new Map();
  return { getItem: (k) => map.get(k) ?? null, setItem: (k, v) => map.set(k, v) };
};

test("record is MRU, deduped and capped", () => {
  const storage = fakeStorage();
  recordRecentAppId("notes", storage);
  recordRecentAppId("store", storage);
  assert.deepEqual(recordRecentAppId("notes", storage), ["notes", "store"]);
  for (let i = 0; i < 20; i += 1) recordRecentAppId(`app-${i}`, storage);
  assert.equal(loadRecentAppIds(storage).length, RECENT_APPS_LIMIT);
  assert.equal(loadRecentAppIds(storage)[0], "app-19");
});

test("corrupt or hostile storage never breaks the launcher", () => {
  assert.deepEqual(normalizeRecentAppIds("nope"), []);
  assert.deepEqual(normalizeRecentAppIds([42, "", "OK ID", "notes", "notes"]), ["notes"]);
  const storage = { getItem: () => "{broken", setItem: () => { throw new Error("quota"); } };
  assert.deepEqual(loadRecentAppIds(storage), []);
  assert.deepEqual(recordRecentAppId("notes", storage), ["notes"]);
  assert.deepEqual(recordRecentAppId("bad id!", fakeStorage()), []);
});

test("ordering is recent-first, catalog order otherwise, unknown ids dropped", () => {
  const apps = [{ id: "settings" }, { id: "store" }, { id: "notes" }, { id: "music" }];
  assert.deepEqual(
    orderAppsByRecency(apps, ["music", "gone", "store"]).map((a) => a.id),
    ["music", "store", "settings", "notes"],
  );
  assert.deepEqual(orderAppsByRecency(apps, []).map((a) => a.id),
    ["settings", "store", "notes", "music"]);
});

test("surface wires recency into launcher order and launch recording", async () => {
  const surface = await readFile(
    new URL("../system/surface/ui/surface.mjs", import.meta.url), "utf8");
  assert.match(surface, /orderAppsByRecency\(catalog\.list\(\), loadRecentAppIds\(\)\)/);
  assert.match(surface, /recordRecentAppId\(appId\)/);
});

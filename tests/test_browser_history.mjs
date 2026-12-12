import assert from "node:assert/strict";
import test from "node:test";
import { validateBrowserHistorySnapshot } from "../system/contracts/browser-history.mjs";
import { createEmptyBrowserHistoryStoreState } from "../system/contracts/browser-history-store.mjs";
import {
  createNativeBrowserHistory,
  createNativeBrowserHistoryStore,
} from "../system/adapters/native/browser-history.mjs";

function localStorageWindow() {
  const values = new Map();
  return {
    localStorage: {
      getItem(key) {
        return values.has(key) ? values.get(key) : null;
      },
      setItem(key, value) {
        values.set(key, String(value));
      },
    },
    values,
  };
}

test("native history store survives recreation and rejects corrupt records", () => {
  const windowRef = localStorageWindow();
  const store = createNativeBrowserHistoryStore(windowRef);
  store.save({
    nextOrdinal: 2,
    entries: [{
      id: "history-1",
      url: "https://example.org/",
      title: "Example",
      visitedAt: 1,
    }],
  });

  const restored = createNativeBrowserHistoryStore(windowRef);
  assert.equal(restored.scope, "device");
  assert.equal(restored.load().entries[0].url, "https://example.org/");

  windowRef.values.set("ordax.native.browser-history.v1", "{broken");
  const corrupt = createNativeBrowserHistoryStore(windowRef);
  assert.deepEqual(corrupt.load(), createEmptyBrowserHistoryStoreState());
});

test("history snapshot validation requires newest-first stable entries", () => {
  assert.throws(
    () => validateBrowserHistorySnapshot({
      persistence: "device",
      entries: [
        { id: "history-1", url: "https://one.example/", title: "One", visitedAt: 1 },
        { id: "history-2", url: "https://two.example/", title: "Two", visitedAt: 2 },
      ],
    }),
    /newest first/,
  );
});

test("history runtime records, dedupes, persists and clears", () => {
  const windowRef = localStorageWindow();
  let clock = 1000;
  const history = createNativeBrowserHistory(windowRef, { now: () => clock });
  assert.equal(history.schema, "ordax.browser-history/1");
  assert.deepEqual(history.getSnapshot(), { persistence: "device", entries: [] });

  const seen = [];
  const unsubscribe = history.subscribe((snap) => seen.push(snap.entries.length));
  history.record({ url: "https://example.org/a", title: "A" });
  clock = 2000;
  // Reload of the same page refreshes in place, no duplicate.
  history.record({ url: "https://example.org/a", title: "A again" });
  clock = 1500;
  // Clock skew never breaks newest-first order.
  history.record({ url: "https://example.org/b" });
  const entries = history.getSnapshot().entries;
  assert.equal(entries.length, 2);
  assert.equal(entries[0].url, "https://example.org/b");
  assert.equal(entries[0].title, "example.org");
  assert.equal(entries[0].visitedAt, 2000);
  assert.equal(entries[1].title, "A again");
  assert.deepEqual(seen, [1, 1, 2]);
  unsubscribe();

  // A fresh runtime over the same storage sees the same history.
  const restored = createNativeBrowserHistory(windowRef);
  assert.equal(restored.getSnapshot().entries.length, 2);
  assert.equal(restored.remove(entries[0].id), true);
  assert.equal(restored.remove(entries[0].id), false);
  restored.clear();
  assert.deepEqual(restored.getSnapshot().entries, []);
  // Ids are never reused after a clear.
  restored.record({ url: "https://example.org/c", visitedAt: 3000 });
  assert.equal(restored.getSnapshot().entries[0].id, "history-3");

  assert.throws(() => restored.record({ url: "file:///etc/passwd" }), /http or https/);
  assert.throws(
    () => restored.record({ url: "https://user:secret@example.org/" }),
    /credentials/,
  );
  restored.destroy();
  assert.throws(
    () => restored.record({ url: "https://example.org/d" }),
    /destroyed/,
  );
});
